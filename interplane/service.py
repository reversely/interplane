"""HTTP binding of the harness for the researcher interfaces (port 8788 by default).

The interfaces in basement-membrane-segmentation (presentation, research
dashboard, microscopy workspace, studio) call this service. Models use the
MCP binding instead (``python -m interplane mcp``). Both reach the same verbs.

GET  /api/health
GET  /api/image/<field>                      full field, native resolution, lossless PNG
GET  /api/tile/<field>/<level>/<ty>/<tx>     512-px display tiles; level 0 is native, level n bins 2^n
GET  /api/mask/<field>                       segmentation outline overlay (TEM), transparent PNG
POST /api/<verb>                             any researcher verb with JSON arguments
"""
import json
import threading

import numpy as np
from flask import Flask, Response, jsonify, request
from scipy import ndimage

from .harness import Harness, HarnessError, NotAvailable
from .harness.backends import png
from .paths import RUNS

TILE = 512
ORIGINS = {f'http://127.0.0.1:{p}' for p in (8765, 8766, 8767)} | {f'http://localhost:{p}' for p in (8765, 8766, 8767)}
_lock = threading.Lock()


def _cached(name, build):
    path = RUNS / 'png' / name
    with _lock:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix('.part')
            tmp.write_bytes(build())
            tmp.replace(path)
    return path.read_bytes()


def create_app(harness=None):
    app = Flask(__name__)
    app.harness = harness or Harness('researcher')
    backend = app.harness.backend

    @app.after_request
    def cors(response):
        origin = request.headers.get('Origin')
        if origin in ORIGINS:
            response.headers['Access-Control-Allow-Origin'] = origin
            response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
            response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        return response

    def image_png(data):
        return Response(data, mimetype='image/png', headers={'Cache-Control': 'max-age=3600'})

    @app.get('/api/health')
    def health():
        return jsonify(ok=True, service='interplane', verbs=sorted(__import__('interplane.harness.contract',
                       fromlist=['ROLE_VERBS']).ROLE_VERBS['researcher']))

    @app.get('/api/image/<field>')
    def image(field):
        return image_png(_cached(f'{field}.png', lambda: png(backend._image(field)[0])))

    @app.get('/api/tile/<field>/<int:level>/<int:ty>/<int:tx>')
    def tile(field, level, ty, tx):
        def build():
            img = backend._image(field)[0]
            if level:
                f = 2 ** level
                h, w = img.shape[0] // f * f, img.shape[1] // f * f
                img = img[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3)).astype(np.uint8)
            part = img[ty * TILE:(ty + 1) * TILE, tx * TILE:(tx + 1) * TILE]
            if not part.size:
                raise HarnessError('Tile outside the field')
            return png(part)
        return image_png(_cached(f'tiles/{field}/{level}/{ty}_{tx}.png', build))

    @app.get('/api/mask/<field>')
    def mask(field):
        def build():
            m = backend.mask(field)
            edge = m & ~ndimage.binary_erosion(m)
            rgba = np.zeros(m.shape + (4,), np.uint8)
            rgba[edge] = (255, 170, 0, 255)
            return png(rgba)
        return image_png(_cached(f'{field}.mask.{backend.model}.png', build))

    @app.route('/api/<verb>', methods=['POST', 'OPTIONS'])
    def call(verb):
        if request.method == 'OPTIONS':
            return Response(status=204)
        try:
            args = request.get_json(silent=True) or {}
            with _lock:
                result = app.harness.call(verb, **args)
            return jsonify(ok=True, result=json.loads(json.dumps(result, default=str)))
        except NotAvailable as e:
            return jsonify(ok=False, pending=True, error=str(e))
        except (HarnessError, TypeError, ValueError) as e:
            return jsonify(ok=False, error=str(e))

    @app.errorhandler(NotAvailable)
    def pending(e):
        return jsonify(ok=False, pending=True, error=str(e)), 501

    @app.errorhandler(HarnessError)
    def contract(e):
        return jsonify(ok=False, error=str(e)), 400

    return app


def serve(port=8788, host='127.0.0.1'):
    from waitress import serve as run
    print(f'interplane service http://{host}:{port}/api/health', flush=True)
    run(create_app(), host=host, port=port, threads=6)
