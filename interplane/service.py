"""interplane service (port 8788): the microscopy workspace and the harness, on one origin.

Workspace (adapted from the sandbox microscopy desk; join, prediction and virtual-sectioning routes removed):
  GET  /                                         workspace interface
  GET  /api/collections        POST /api/collections (Import: calibrated greyscale PNG/TIFF)
  GET  /api/<key>                                manifest, revision history, draft
  GET  /api/<key>/tile/<name>/<layer>/<level>/<x>/<y>   display tiles from native arrays
  GET  /api/<key>/profile/<name>?line=x,y,x,y    nearest-native-pixel intensity profile
  POST /api/<key>/verify | draft | save          GET /api/<key>/revision/<n>

Harness (same verbs as the MCP binding; researcher role):
  POST /api/harness/<verb>                       any researcher verb, JSON arguments
  GET  /api/harness/overlay/<key>/<name>?trial=  segmentation outline, rule changes (full native size, PNG)
"""
import io
import json
import threading

import numpy as np
from flask import Flask, abort, jsonify, request, send_from_directory
from PIL import Image
from scipy import ndimage
from werkzeug.exceptions import HTTPException

from . import rules, sources
from .harness import Harness, HarnessError, NotAvailable
from .paths import ROOT, STATE
from .workspace import images, store

WORKSPACE = STATE / 'workspace'
_lock = threading.Lock()


def create_app(harness=None, root=WORKSPACE):
    store.initialize(root)
    web = ROOT / 'web'
    app = Flask(__name__, static_folder=str(web / 'workspace'), static_url_path='/assets')
    app.config.update(MAX_CONTENT_LENGTH=256 * 1024**2, MAX_FORM_PARTS=110)
    app.harness = harness or Harness('researcher')

    @app.before_request
    def check_request():
        if request.method == 'POST' and (request.headers.get('X-NOMAD') != 'microscopy'
                                         or request.headers.get('Sec-Fetch-Site') == 'cross-site'):
            abort(403)

    @app.after_request
    def headers(response):
        if response.mimetype != 'image/png':
            response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.description), error.code

    @app.errorhandler(NotAvailable)
    def pending(error):
        return jsonify(error=str(error), pending=True), 501

    @app.errorhandler(HarnessError)
    def contract(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(ValueError)
    def invalid(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(FileNotFoundError)
    def missing(error):
        return jsonify(error='Missing image artifact. Reimport the source.'), 409

    # ------------------------------------------------------------ pages
    @app.get('/')
    def dashboard():
        return send_from_directory(web / 'dashboard', 'index.html')

    @app.get('/dashboard/<path:name>')
    def dashboard_file(name):
        return send_from_directory(web / 'dashboard', name)

    @app.get('/microscopy')
    def index():
        return app.send_static_file('index.html')

    @app.get('/favicon.ico')
    def favicon():
        return '', 204

    @app.get('/instrument-sans.woff2')
    def font():
        return send_from_directory(web, 'instrument-sans.woff2')

    @app.get('/presentation/')
    def presentation():
        return send_from_directory(web / 'presentation', 'index.html')

    @app.get('/presentation/<path:name>')
    def presentation_file(name):
        return send_from_directory(web / 'presentation', name)

    @app.get('/interplane.svg')
    def logo():
        return send_from_directory(web, 'interplane.svg')

    # ------------------------------------------------------------ harness
    @app.get('/api/harness/health')
    def health():
        from .harness.contract import ROLE_VERBS
        return jsonify(ok=True, service='interplane', verbs=sorted(ROLE_VERBS['researcher']))

    @app.post('/api/harness/<verb>')
    def call(verb):
        args = request.get_json(silent=True) or {}
        with _lock:
            try:
                result = app.harness.call(verb, **args)
            except TypeError as e:
                raise HarnessError(f'Bad arguments for {verb}: {e}') from None
        return jsonify(result=json.loads(json.dumps(result, default=str)))

    @app.get('/api/harness/contract')
    def contract_view():
        from .harness import tools
        from .harness.contract import CASE_VERBS, NEXT, ROLE_VERBS, STUDY_VERBS, TERMINAL
        names = sorted(set().union(*ROLE_VERBS.values()))
        verbs = [dict(name=n, roles=sorted(r for r, vs in ROLE_VERBS.items() if n in vs),
                      group='study' if n in STUDY_VERBS else 'case' if n in CASE_VERBS else 'researcher',
                      description=tools.TOOLS.get(n, ('Researcher decision verb (answers, approvals, terms, findings).',))[0])
                 for n in names]
        bounds = {k: v for k, v in app.harness.bounds.items() if k != 'status'}
        return jsonify(result=dict(verbs=verbs, bounds=bounds, lifecycle=dict(
            next={k: sorted(v) for k, v in NEXT.items()}, terminal=sorted(TERMINAL))))

    @app.post('/api/harness/agent/start')
    def agent_start():
        from . import agentrun
        args = request.get_json(silent=True) or {}
        try:
            return jsonify(result=agentrun.start(trials=min(max(int(args.get('trials', 6)), 1), 12),
                                                 model=args.get('model')))
        except RuntimeError as e:
            raise HarnessError(str(e)) from None

    @app.get('/api/harness/agent/runs')
    def agent_runs():
        from . import agentrun
        return jsonify(result=agentrun.runs())

    @app.get('/api/harness/agent/<run>')
    def agent_turns(run):
        from . import agentrun
        return jsonify(result=agentrun.turns(run, int(request.args.get('after', 0))))

    @app.get('/api/harness/overlay/<key>/<name>')
    def overlay(key, name):
        rec = record(key, name)
        backend = app.harness.backend
        trial = request.args.get('trial')
        t = app.harness.ledger.get('trial', trial) if trial else None
        if trial and t is None:
            abort(404)
        from .harness import evaluator
        marked = sources.marked().get(name)
        with _lock:
            if t and marked:        # the field's own held-out fold, exactly as the evaluator scores it
                ruled, base = evaluator.masks(t['header']['kind'], marked['group'], name, t['header']['params'])
                model = f"trial {t['number']} on fold {marked['group']}"
            else:
                if t and t['header']['kind'] != 'tracer_prior':
                    raise HarnessError('Retraining corrections are shown on the drawn fields only')
                score, threshold, pitch, model = backend.segment(rec, images.array(root, rec['array']))
                base = score >= threshold
                ruled = rules.continuity(score, threshold, pitch, **t['header']['params']) if t else base
        rgba = np.zeros(base.shape + (4,), np.uint8)
        if t:
            rgba[ruled & ~base] = (90, 240, 160, 255)      # added by the rule
            rgba[base & ~ruled] = (255, 90, 120, 255)      # removed by the rule
            outline = ruled & ~ndimage.binary_erosion(ruled)
        else:
            outline = base & ~ndimage.binary_erosion(base)
        rgba[outline] = (255, 170, 0, 255)
        stroke = min(max(int(request.args.get('stroke', 0)), 0), 8)   # display only: thicken for small previews
        if stroke:
            grown = ndimage.grey_dilation(rgba, size=(2 * stroke + 1, 2 * stroke + 1, 1))
            rgba = np.where(rgba[..., 3:] > 0, rgba, grown)
        stream = io.BytesIO()
        Image.fromarray(rgba, 'RGBA').save(stream, 'PNG', compress_level=1)
        return stream.getvalue(), 200, {'Content-Type': 'image/png', 'X-Segmentation': model}

    # ------------------------------------------------------------ workspace
    @app.get('/api/collections')
    def collections():
        with store.database(root) as db:
            rows = db.execute("SELECT id, json_extract(manifest,'$.title') AS title FROM collections ORDER BY rowid DESC")
            return jsonify([dict(row) for row in rows])

    @app.post('/api/collections')
    def upload():
        form = request.form
        title = form.get('title', '').strip()
        if not title or len(title) > 100:
            raise ValueError('Name the collection.')
        kind = form.get('kind')
        pitch = [images.spacing(form.get(axis)) for axis in ('x', 'y')]
        step = images.spacing(form['step']) if kind == 'SBF-SEM' and form.get('step') else None
        parent = form.get('parent')
        manifest = store.catalog(root, parent) if parent else dict(
            records=[], step_nm=None, repeats=[], origin='Browser import', depth_note='Unknown')
        if parent:
            manifest['parent'] = parent
            if kind == 'SBF-SEM' and any(r['kind'] == kind for r in manifest['records']):
                raise ValueError('Start a new collection for a second stack.')
        if kind == 'SBF-SEM':
            manifest.update(step_nm=step, depth_note='User supplied' if step else 'Unknown')
        manifest['title'] = title
        names = {r['name'] for r in manifest['records']}
        for item in images.uploaded(root, request.files.getlist('files'), kind, pitch):
            if kind != 'SBF-SEM':
                index = 1
                while f'{kind[0]}{index:02}' in names:
                    index += 1
                item['name'] = f'{kind[0]}{index:02}'
                names.add(item['name'])
            manifest['records'].append(item)
        return jsonify(id=store.register(root, manifest))

    @app.get('/api/<key>')
    def snapshot(key):
        manifest = store.catalog(root, key)
        with store.database(root) as db:
            rows = db.execute("SELECT revision,created,json_extract(state,'$.authored') AS authored "
                              'FROM revisions WHERE collection=? ORDER BY revision DESC', (key,))
            history = [dict(row) for row in rows]
            draft = db.execute('SELECT * FROM drafts WHERE collection=? AND client=?',
                               (key, request.args.get('client'))).fetchone()
            return jsonify(manifest=manifest, history=history, base=store.latest_revision(db, key), draft=(
                dict(state=json.loads(draft['state']), stamp=draft['stamp'], base=draft['base'])
                if draft else None))

    def record(key, name):
        for item in store.catalog(root, key)['records']:
            if item['name'] == name:
                return item
        abort(404)

    @app.get('/api/<key>/tile/<name>/<layer>/<int:level>/<int:x>/<int:y>')
    def tile(key, name, layer, level, x, y):
        data = images.tile(root, record(key, name), layer, level, x, y)
        return data, 200, {'Content-Type': 'image/png', 'Cache-Control': 'private,max-age=86400,immutable'}

    @app.get('/api/<key>/profile/<name>')
    def sample(key, name):
        line = [int(x) for x in request.args['line'].split(',')]
        return jsonify(images.profile(root, record(key, name), line))

    @app.post('/api/<key>/verify')
    def validate_files(key):
        manifest = store.catalog(root, key)
        for item in manifest['records']:
            images.verify(root, item)
        return jsonify(count=len(manifest['records']))

    @app.post('/api/<key>/<action>')
    def save(key, action):
        manifest = store.catalog(root, key)
        payload = request.get_json()
        try:
            store.validate(manifest, payload['state'])
            client, stamp, base = payload['client'], payload['stamp'], payload['base']
            if (not isinstance(client, str) or len(client) != 36 or type(stamp) is not int
                    or not 0 < stamp < 2**53 or type(base) is not int or not 0 <= base < 2**31):
                raise ValueError('Invalid draft identity.')
            if action == 'save':
                return jsonify(revision=store.commit(root, key, payload))
            if action != 'draft':
                abort(404)
            with store.database(root) as db:
                db.execute("""INSERT INTO drafts SELECT ?,?,?,?,? WHERE NOT EXISTS
                    (SELECT 1 FROM checkpoints WHERE collection=? AND client=? AND stamp>=?)
                    ON CONFLICT(collection,client) DO UPDATE SET
                    stamp=excluded.stamp,base=excluded.base,state=excluded.state
                    WHERE excluded.stamp>drafts.stamp""",
                           (key, client, stamp, base, store.packed(payload['state']), key, client, stamp))
            return jsonify(stamp=stamp)
        except FileExistsError as exc:
            return jsonify(error=str(exc)), 409
        except (KeyError, TypeError, OverflowError):
            raise ValueError('Incomplete or invalid workspace.') from None

    @app.get('/api/<key>/revision/<int:number>')
    def revision(key, number):
        manifest = store.catalog(root, key)
        with store.database(root) as db:
            row = db.execute('SELECT * FROM revisions WHERE collection=? AND revision=?', (key, number)).fetchone()
        if not row:
            abort(404)
        state = json.loads(row['state'])
        result = dict(collection=key, revision=number, created=row['created'], state=state)
        if 'export' in request.args:
            result.update(manifest=manifest, coordinates='zero-based pixel centres, x right, y down',
                          profiles={r['name']: images.profile(root, r, state['views'][r['name']]['line'])
                                    for r in manifest['records'] if 'line' in state['views'].get(r['name'], {})})
            return jsonify(result), 200, {'Content-Disposition': f'attachment; filename={key}-r{number}.json'}
        return jsonify(result)

    return app


def serve(port=8788, host='127.0.0.1'):
    from waitress import serve as run
    print(f'interplane workspace http://{host}:{port}/', flush=True)
    run(create_app(), host=host, port=port, threads=6)
