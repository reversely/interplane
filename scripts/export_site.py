"""Export the interface, exactly as served, as a static read-only site with the recorded runs.

The pages and scripts are the live ones (web/dashboard, web/workspace, web/presentation). A service
worker (web/static/sw.js) answers their /api calls from files written here:

  data/collections.json, data/snapshot.json, data/contract.json      workspace and contract
  data/tiles/<name>/<layer>/<level>/<x>_<y>.png                       display tiles, as the service makes them
  data/overlay/<name>/<key>[-s3].png                                  segmentation overlays, one per correction
  data/studies/<study>.json + data/studies/index.json                 every finished recorded run and its ledger

Nothing is computed differently from the service: tiles and overlays come from its own routes (Flask test
client), study data from the harness's read verbs. Live runs, imports and saves are refused in the copy.

    PYTHONPATH=. uv run python scripts/export_site.py --base /interplane/ [--out docs/site]
"""
import argparse
import hashlib
import json
import math
import re
import shutil
from pathlib import Path

from interplane import agentrun
from interplane.harness.contract import STATE, Harness
from interplane.harness.ledger import Ledger
from interplane.service import create_app

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'web'
READS = ['trials', 'evaluations', 'follows', 'collection', 'inbox']
TEXT = {'.html', '.js', '.css', '.json'}
ABSOLUTE = re.compile(r'''(["'`(])/(api/|assets/|dashboard/|presentation/|interplane\.svg|instrument-sans\.woff2|microscopy)''')


def rewrite(text, base):
    """Absolute paths of the service become paths under the site base; /microscopy becomes a folder."""
    text = ABSOLUTE.sub(lambda m: m.group(1) + base + (m.group(2) + '/' if m.group(2) == 'microscopy' else m.group(2)), text)
    text = text.replace('href="/"', f'href="{base}"')
    return text


def copy_tree(src, dst, base, boot=None):
    for p in src.rglob('*'):
        if p.is_dir() or '__pycache__' in p.parts:
            continue
        target = dst / p.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        if p.suffix in TEXT:
            text = rewrite(p.read_text(encoding='utf-8'), base)
            if p.suffix == '.html' and boot:
                text = text.replace('<head>', '<head>\n' + boot, 1)
            target.write_text(text, encoding='utf-8', newline='\n')
        else:
            shutil.copy(p, target)


def params_key(kind, params):
    return hashlib.sha1(json.dumps([kind, params], sort_keys=True).encode()).hexdigest()[:10]


def finished_studies():
    out = []
    for folder in sorted((agentrun.RUNS / 'agent').iterdir(), key=lambda p: int(p.name.rsplit('-', 1)[-1])):
        db = STATE / 'harness' / f'{folder.name}.sqlite'
        metas = sorted(folder.glob('run-*.json'))
        if not metas or not db.exists():
            continue
        agentrun.FOLDER = folder
        meta = json.loads(metas[-1].read_text())
        turns = agentrun.turns(meta['id'])
        if any(i['kind'] == 'end' for i in turns['items']):
            out.append((folder.name, db, meta, turns))
    return out


def correction_name(kind, params):
    """As harness.js correctionName."""
    if kind == 'retrain':
        planes = params.get('sbf_planes') or []
        return 'retrain with SBF-SEM ' + ', '.join(planes) if planes else 'retrain, no SBF-SEM'
    parts = []
    if float(params.get('extend_logit') or 0):
        parts.append(f"hysteresis {params['extend_logit']:g}")
    if float(params.get('min_fragment_nm') or 0):
        parts.append(f"min size {round(params['min_fragment_nm'])} nm")
    return ' + '.join(parts) or 'no change'


def pp(v):
    return f"{'+' if v >= 0 else '−'}{abs(100 * v):.2f} pp"


def median(xs):
    xs = sorted(x for x in xs if x is not None)
    return xs[len(xs) // 2] if xs else None


def guide_steps(records):
    """Guide text from the recorded data only; every number below is read from a run's ledger or stream."""
    d = records[-1]
    end = next(i for i in reversed(d['turns']['items']) if i['kind'] == 'end')
    trials = d['trials']
    e = d['evaluations'][-1]
    submitted = {x['trial'] for x in d['evaluations']}
    fails = [t for t in trials if t['worst_fold_dice_change'] <= 0]
    name = lambda t: correction_name(t['header']['kind'], t['header']['params'])
    chosen = correction_name(e['header']['kind'], e['header']['params'])
    f = d['follows']
    count = lambda kind, o: sum(1 for x in f if x['kind'] == kind and x['outcome'] == o)
    steps = [
        dict(url='', title='Recorded runs of the harness',
             text=['This is the interplane interface, read-only. It replays ' + str(len(records)) + ' recorded autonomous runs; '
                   'nothing here runs a model or needs an API key.',
                   'In each run an agent proposes documented corrections to the basal-lamina segmentation, and the harness '
                   'scores every one against the same pipeline without it.']),
        dict(url='microscopy/?view=study', focus='#studyView .col.agent', title='What the agent did',
             text=[f"The latest run: {end['turns']} turns, {round(end['seconds'])} s, ${end['cost_usd']:.2f}. Each card is one "
                   'harness call with the agent\'s reason for it; open a card for the exact arguments and reply.',
                   'The agent never sees images, only the measurements the harness returns.']),
        dict(url='microscopy/?view=study', focus='#studyView .col.trials-col', title='Every correction is scored',
             text=[f"The agent tried {len(trials)} corrections. The harness scored each on the training regions: a correction "
                   'passes only if its worst region improves.',
                   f"{len(fails)} failed (" + '; '.join(name(t) for t in fails) + '). '
                   f"It submitted {chosen}." if fails else f"It submitted {chosen}."]),
        dict(url='microscopy/?view=study', tab='Held-out', focus='#studyView .measure-col', title='Held-out score, once',
             text=[f"The submitted correction was frozen and scored once on held-out regions: Dice "
                   f"{100 * e['control_summary']['dice']:.1f}% → {100 * e['rule_summary']['dice']:.1f}% ({pp(e['dice_change'])})."]
                  + ([f"Interruptions differ from the expert drawings by {e['interruption_error']['control']} → "
                      f"{e['interruption_error']['rule']} per 10 µm. Each row compares a field with its drawing."]
                     if e.get('interruption_error') else [])),
    ]
    if f:
        sites, planes = len({x['site'] for x in f}), sorted({x['plane'] for x in f})
        steps.append(dict(url='microscopy/?view=study', tab='3D', focus='#studyView .measure-col', title='Checked in 3D',
                          text=[f"{len(f)} follows: {sites} gaps and short runs in the drawn SBF-SEM plane, traced into planes "
                                + ' and '.join(planes) + '.',
                                f"Short runs present {count('short', 'present')}, absent {count('short', 'absent')}. Gaps closed "
                                f"{count('gap', 'closed')}, partial {count('gap', 'partial')}, open {count('gap', 'open')}, "
                                f"lost {count('gap', 'lost')}."]))
    if d['collection']:
        c = d['collection'][-1]['fields']
        fresh = [v for v in c.values() if not v['in_training']]
        steps.append(dict(url='microscopy/?view=study', tab='Collection', focus='#studyView .measure-col', title='Applied to every field',
                          text=[f"The researcher applied the frozen correction to all {len(c)} TEM fields. On the {len(fresh)} fields never "
                                f"used in training, median interruptions per 10 µm went "
                                f"{median(v['control']['interruptions_per_10um'] for v in fresh)} → "
                                f"{median(v['corrected']['interruptions_per_10um'] for v in fresh)}.",
                                'These fields have no drawings, so this is a measured change, not an accuracy score.']))
    gains = sorted(e['fields'].items(), key=lambda kv: kv[1]['rule_dice'] - kv[1]['control_dice'])
    best, worse = gains[-1], [k for k, v in gains if v['rule_dice'] < v['control_dice']]
    m = best[1].get('morphology')
    t_number = next(t['number'] for t in trials if t['id'] == e['trial'])
    steps.append(dict(url=f'microscopy/?field={best[0]}', segmentation=True, correction=f'Trial {t_number} ', title='On the image',
                      text=[f"Field {best[0]}, held out: Dice {pp(best[1]['rule_dice'] - best[1]['control_dice'])}"
                            + (f", interruptions {m['control']['interruptions_per_10um']} → {m['rule']['interruptions_per_10um']} per 10 µm "
                               f"(drawing {m['drawing']['interruptions_per_10um']})" if m else '') + '.',
                            'Orange outlines the segmentation; green is what the correction added, red what it removed. '
                            f"Dice fell on {len(worse)} of {len(gains)} held-out fields (" + ', '.join(worse) + ').']))
    steps.append(dict(url='microscopy/?field=0031', drawing=True, title='The SBF-SEM block',
                      text=['Plane 0031 is the one SBF-SEM plane with an expert drawing (orange). The agent follows its gaps and '
                            'short runs into the registered neighbouring planes.',
                            'Use ← and → to step through the planes.']))
    earlier = [r for r in records[:-1] if r['evaluations']]
    outcomes = {}
    for r in earlier:
        x = r['evaluations'][-1]
        outcomes.setdefault((correction_name(x['header']['kind'], x['header']['params']), pp(x['dice_change'])), []).append(r)
    steps.append(dict(url=f"microscopy/?view=study&run={records[-2]['run']['id']}", title='Earlier runs',
                      text=[f"{len(records) - 1} earlier runs, before the 3D step existed. Pick any of them in the run menu."]
                           + [f"{len(v)} submitted {k[0]}: held-out {k[1]}." for k, v in outcomes.items()]))
    return steps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='/interplane/')
    ap.add_argument('--out', type=Path, default=ROOT / 'docs' / 'site')
    ap.add_argument('--pages-only', action='store_true', help='rebuild pages, runs and guide; keep exported images')
    a = ap.parse_args()
    base, out = a.base, a.out
    keep = out / '.images'
    if a.pages_only:                               # set the images aside while the site is rebuilt
        keep.mkdir()
        for name in ['tiles', 'overlay', 'collections.json', 'contract.json', 'snapshot.json']:
            (out / 'data' / name).replace(keep / name)
    else:
        shutil.rmtree(out, ignore_errors=True)
    for p in list(out.iterdir()) if out.exists() else []:
        if p != keep:
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    data = out / 'data'
    (data / 'studies').mkdir(parents=True)

    # pages, exactly as served, with the service worker bootstrap
    boot = (f'<script>window.STATIC_BASE = {json.dumps(base)}</script><script src="{base}boot.js"></script>'
            f'<script src="{base}guide-steps.js"></script><script type="module" src="{base}guide.js"></script>')
    copy_tree(WEB / 'dashboard', out / 'dashboard', base, boot)
    (out / 'dashboard' / 'index.html').replace(out / 'index.html')      # served at /
    copy_tree(WEB / 'workspace', out / 'assets', base)
    (out / 'microscopy').mkdir()
    (out / 'assets' / 'index.html').replace(out / 'microscopy' / 'index.html')
    html = (out / 'microscopy' / 'index.html')
    html.write_text(html.read_text(encoding='utf-8').replace('<head>', '<head>\n' + boot, 1), encoding='utf-8', newline='\n')
    copy_tree(WEB / 'presentation', out / 'presentation', base, boot)
    for name in ['interplane.svg', 'instrument-sans.woff2', 'instrument-sans-OFL.txt']:
        shutil.copy(WEB / name, out / name)
    copy_tree(WEB / 'static', out, base)
    (out / '.nojekyll').write_text('')
    for p in [out / 'dashboard' / 'overview.original.html']:
        p.unlink(missing_ok=True)

    # the copy's run picker reloads with ?run=, so every view reads one study's ledger
    js = out / 'assets' / 'harness.js'
    text = js.read_text(encoding='utf-8')
    live = "pick.onchange = () => { run = pick.value; seen = 0; doneTrials = 0; steps.replaceChildren(); poll() }"
    assert live in text
    first = 'run ||= runs[0]?.id'                 # open the run named in the page URL
    assert first in text
    text = text.replace(first, "run ||= new URLSearchParams(location.search).get('run') || runs[0]?.id")
    js.write_text(text.replace(live, "pick.onchange = () => { const u = new URL(location.href); u.searchParams.set('view', 'study'); "
                               "u.searchParams.set('run', pick.value); location.assign(u) }"), encoding='utf-8', newline='\n')

    app_js = out / 'assets' / 'app.js'               # the address bar keeps the chosen run
    text = app_js.read_text(encoding='utf-8')
    live = "  history.replaceState({},'', "
    assert text.count(live) == 1
    app_js.write_text(text.replace(live, "  { const r = new URLSearchParams(location.search).get('run'); if (r) q.set('run', r) }\n" + live),
                      encoding='utf-8', newline='\n')

    # recorded runs
    studies = finished_studies()
    index = []
    overlays = {}                                  # params key -> (study, trial id, kind) to render once
    for study, db, meta, turns in studies:
        h = Harness('researcher', ledger=Ledger(db), backend=object())
        record = {verb: h.call(verb) for verb in READS}
        record['feed'] = h.call('feed', since=0)
        meta.update(state='finished', study=study)
        record['run'], record['turns'] = meta, turns
        record['overlays'] = {}
        for t in record['trials']:
            k = params_key(t['header']['kind'], t['header']['params'])
            record['overlays'][t['id']] = k
            overlays.setdefault(k, (study, t['id'], t['header']['kind']))
        record['evaluated'] = [record['overlays'][e['trial']] for e in record['evaluations']]
        (data / 'studies' / f'{study}.json').write_text(json.dumps(record, default=str), encoding='utf-8')
        index.append(dict(study=study, run=meta['id'], started=meta['started']))
    (data / 'studies' / 'index.json').write_text(json.dumps(index, indent=1), encoding='utf-8')
    steps = guide_steps([json.loads((data / 'studies' / f'{s}.json').read_text()) for s, *_ in studies])
    (out / 'guide-steps.js').write_text('window.GUIDE_STEPS = ' + json.dumps(steps, indent=1, ensure_ascii=False), encoding='utf-8')

    if a.pages_only:
        for p in keep.iterdir():
            p.replace(data / p.name)
        keep.rmdir()
        print('rebuilt pages in', out)
        return

    # workspace snapshot, tiles and overlays from the service's own routes
    latest = studies[-1]
    app = create_app(harness=Harness('researcher', ledger=Ledger(latest[1])))
    client = app.test_client()
    collections = client.get('/api/collections').get_json()
    (data / 'collections.json').write_text(json.dumps(collections), encoding='utf-8')
    (data / 'contract.json').write_text(json.dumps(client.get('/api/harness/contract').get_json()), encoding='utf-8')
    key = collections[0]['id']
    snap = client.get(f'/api/{key}').get_json()
    snap['draft'] = None
    (data / 'snapshot.json').write_text(json.dumps(snap), encoding='utf-8')
    tiles = 0
    for r in snap['manifest']['records']:
        for layer in ['array', 'drawing']:
            if not r.get(layer):
                continue
            for level in range(r['levels'] + 1):
                nx, ny = math.ceil(r['width'] / 2**level / 512), math.ceil(r['height'] / 2**level / 512)
                folder = data / 'tiles' / r['name'] / layer / str(level)
                folder.mkdir(parents=True, exist_ok=True)
                for y in range(ny):
                    for x in range(nx):
                        res = client.get(f'/api/{key}/tile/{r["name"]}/{layer}/{level}/{x}/{y}')
                        assert res.status_code == 200, (r['name'], layer, level, x, y, res.get_json())
                        (folder / f'{x}_{y}.png').write_bytes(res.data)
                        tiles += 1
    print('tiles', tiles)

    tem = [r for r in snap['manifest']['records'] if r['kind'] != 'SBF-SEM']
    evaluated = {k for s in studies for k in json.loads((data / 'studies' / f'{s[0]}.json').read_text())['evaluated']}
    rendered = refused = 0
    for r in tem:
        folder = data / 'overlay' / r['name']
        folder.mkdir(parents=True, exist_ok=True)
        jobs = [('control', None, None)] + [(k, *v) for k, v in overlays.items()]
        for k, study, trial, kind in [(j[0], j[1], j[2], j[3]) if j[1] else (j[0], None, None, None) for j in jobs]:
            strokes = [0, 3] if r.get('drawing') and (k == 'control' or k in evaluated) else [0]
            if study:
                app.harness.ledger = Ledger(STATE / 'harness' / f'{study}.sqlite')
            for stroke in strokes:
                q = '?' + '&'.join(([f'trial={trial}'] if trial else []) + ([f'stroke={stroke}'] if stroke else []))
                res = client.get(f'/api/harness/overlay/{key}/{r["name"]}' + (q if q != '?' else ''))
                name = k + (f'-s{stroke}' if stroke else '')
                if res.status_code == 200:
                    (folder / f'{name}.png').write_bytes(res.data)
                    rendered += 1
                else:
                    (folder / f'{name}.json').write_text(json.dumps(res.get_json()), encoding='utf-8')
                    refused += 1
        print('overlays', r['name'], rendered, refused, flush=True)
    print('wrote', out)


if __name__ == '__main__':
    main()
