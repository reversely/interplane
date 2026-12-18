"""Science behind the verbs. All analysis runs on full-resolution source arrays.

Built:   fields, view (native-resolution window onto a full field), triage (sites from the
         joint segmentation with normal intensity profiles).
Pending: counterparts and step (SBF-SEM plane registration and seeded ridge tracking).
"""
import base64
import json
import struct
import zlib
from functools import lru_cache

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from .. import heads, sources
from ..metrics import thin
from ..paths import MODELS, ROOT, RUNS
from .contract import HarnessError, NotAvailable

VIEW_MAX = 1024


def png(pixels: np.ndarray) -> bytes:
    """Encode uint8 gray (H x W), RGB (H x W x 3) or RGBA (H x W x 4) as PNG, losslessly."""
    pixels = np.ascontiguousarray(pixels, dtype=np.uint8)
    h, w = pixels.shape[:2]
    channels = 1 if pixels.ndim == 2 else pixels.shape[2]
    colour = {1: 0, 3: 2, 4: 6}[channels]
    rows = pixels.reshape(h, w * channels)
    raw = np.hstack((np.zeros((h, 1), np.uint8), rows)).tobytes()
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, colour, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


@lru_cache(maxsize=1)
def _models():
    return json.loads((MODELS / 'MANIFEST.json').read_text())


class Backend:
    model = 'joint'

    # ---------------------------------------------------------------- fields
    def fields(self):
        man = sources.manifest()
        tem = [dict(id=f, modality='TEM', group=e.get('group'), role=e['role'],
                    pitch_nm=e['image']['axis_i_step_nm'], shape=man['shape_yx'], has_drawing='drawing' in e)
               for f, e in man['fields'].items()]
        sbf = [dict(id=p, modality='SBF-SEM', pitch_nm=sources.SBF_PITCH_NM, shape=list(sources.SBF_SHAPE),
                    has_drawing=p == '0031') for p in sources.SBF_PLANES]
        return dict(tem=tem, sbf=sbf, note='Analysis uses full arrays; view returns native-resolution windows.')

    def _image(self, field):
        if field in sources.SBF_FILES and field.isdigit():
            return sources.sbf_plane(field), None, sources.SBF_PITCH_NM
        if field not in sources.manifest()['fields']:
            raise HarnessError(f'Unknown field {field}')
        return sources.tem_field(field)

    # ---------------------------------------------------------------- view
    def view(self, field, y, x, size, layers):
        image, drawing, pitch = self._image(field)
        size = int(size)
        if not 16 <= size <= VIEW_MAX:
            raise HarnessError(f'Window size must be 16..{VIEW_MAX} native pixels (no resampling)')
        y, x = int(np.clip(y, 0, image.shape[0] - size)), int(np.clip(x, 0, image.shape[1] - size))
        win = np.s_[y:y + size, x:x + size]
        rgb = np.repeat(image[win][..., None], 3, axis=2)
        if 'segmentation' in layers:
            if field not in sources.manifest()['fields']:
                raise NotAvailable('SBF-SEM segmentation is part of the pending 3D engine')
            mask = self.mask(field)[win]
            edge = mask & ~ndimage.binary_erosion(mask)
            rgb[edge] = (255, 170, 0)
        if 'drawing' in layers and drawing is not None:
            edge = drawing[win] & ~ndimage.binary_erosion(drawing[win])
            rgb[edge] = (0, 200, 255)
        return dict(field=field, y=y, x=x, size=size, pitch_nm=pitch, layers=list(layers),
                    window_of=list(image.shape), png_base64=base64.b64encode(png(rgb)).decode())

    # ---------------------------------------------------------------- segmentation
    def _head(self, field):
        entry = sources.manifest()['fields'][field]
        group = entry.get('group')
        rec = _models()['joint'].get(group)
        if rec is None or field not in rec['test']:
            raise NotAvailable(f'{field} has no held-out joint head yet (46-field manifest extension pending)')
        return heads.Head.load(ROOT / rec['file'], 'tanh', 'middle'), rec['thresholds']['overlap']

    def scores(self, field):
        path = RUNS / 'scores' / self.model / f'{field}.npy'
        if path.exists():
            return np.load(path)
        head, _ = self._head(field)
        image, _, pitch = sources.tem_field(field)
        score = heads.overlap_scores(head, image, pitch)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.save(path, score)
        return score

    def mask(self, field):
        _, threshold = self._head(field)
        return self.scores(field) >= threshold

    def segment(self, record, image):
        """(logits, threshold, pitch_nm, model) for any workspace record at native size.

        NOMAD fields with a held-out head use that head (never one trained on the field).
        Any other image (uploads, unmarked fields) uses the mean logit of the five fold
        heads and the mean of their thresholds. The encoder runs once per image (cached).
        """
        pitch = float(np.mean(record['pitch']))
        name = record['name']
        if name in sources.manifest()['fields'] and record.get('source', '').startswith('TEM_nxs'):
            try:
                _, threshold = self._head(name)
                return self.scores(name), threshold, pitch, f'joint held-out head ({sources.manifest()["fields"][name]["group"]})'
            except NotAvailable:
                pass
        image = np.asarray(image)
        if image.dtype != np.uint8:
            image = (image >> 8).astype(np.uint8)
        path = RUNS / 'scores' / 'ensemble' / f"{record['array']}.npy"
        folds = _models()['joint']
        threshold = float(np.mean([r['thresholds']['overlap'] for r in folds.values()]))
        if path.exists():
            return np.load(path), threshold, pitch, 'joint five-fold mean'
        from .. import encoder
        encoder.extract(image)
        total = np.zeros(image.shape, np.float64)
        for rec in folds.values():
            total += heads.overlap_scores(heads.Head.load(ROOT / rec['file'], 'tanh', 'middle'), image, pitch)
        score = (total / len(folds)).astype(np.float32)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.save(path, score)
        return score, threshold, pitch, 'joint five-fold mean'

    # ---------------------------------------------------------------- triage
    def triage(self, field, cfg):
        if field not in sources.manifest()['fields']:
            raise HarnessError('Triage starts from a TEM field')
        image, _, pitch = sources.tem_field(field)
        score = self.scores(field)
        skeleton = thin(self.mask(field))
        points = np.argwhere(skeleton)
        if len(points) < 10:
            return []
        stations = _spread(points, cfg['sites_per_field'], cfg['station_spacing_nm'] / pitch, seed=int(field[1:]))
        tree = cKDTree(points)
        sites = []
        for i, (py, px) in enumerate(stations):
            near = points[tree.query_ball_point((py, px), r=max(5, 100 / pitch))]
            normal = _normal(near)
            profile = _profile(image, (py, px), normal, cfg['profile_half_length_nm'], pitch)
            sid = f'{field}-s{i:02d}'
            m = dict(id=f'm-{sid}-profile', kind='profile', case_id=None, site=sid, field=field,
                     y=int(py), x=int(px), normal=[float(v) for v in normal], pitch_nm=pitch,
                     segmentation_score=float(score[py, px]), **profile)
            sites.append(dict(id=sid, field=field, y=int(py), x=int(px), pitch_nm=pitch,
                              segmentation=self.model, measurements=[m]))
        return sites

    # ---------------------------------------------------------------- 3D (pending)
    def counterparts(self, site, cls, bounds):
        raise NotAvailable('SBF-SEM counterpart search needs the 3D engine (plane registration, '
                           'SBF segmentation) which is not built yet')

    def step(self, candidate, plane, previous):
        raise NotAvailable('Stepping needs plane registration and the seeded ridge tracker, not built yet')


def _spread(points, n, spacing, seed):
    """Farthest-point selection along the skeleton, at least `spacing` pixels apart."""
    rng = np.random.default_rng(seed)
    chosen = [points[rng.integers(len(points))]]
    dist = np.linalg.norm(points - chosen[0], axis=1)
    while len(chosen) < n:
        i = int(np.argmax(dist))
        if dist[i] < spacing:
            break
        chosen.append(points[i])
        dist = np.minimum(dist, np.linalg.norm(points - points[i], axis=1))
    return chosen


def _normal(near):
    d = near - near.mean(axis=0)
    if len(near) < 3:
        return np.array([1.0, 0.0])
    _, vecs = np.linalg.eigh(d.T @ d)
    return vecs[:, 0]                       # smallest variance = across the membrane


def _profile(image, centre, normal, half_nm, pitch):
    """Intensity across the membrane at native pitch; dark (electron-dense) dips are candidate laminae."""
    n = int(round(half_nm / pitch))
    t = np.arange(-n, n + 1)
    coords = np.array(centre)[:, None] + normal[:, None] * t[None, :]
    values = ndimage.map_coordinates(image.astype(np.float32), coords, order=1, mode='reflect')
    baseline = float(np.median(values))
    mad = float(np.median(np.abs(values - baseline))) or 1.0
    smooth = ndimage.uniform_filter1d(values, 3)
    minima = [i for i in range(1, len(smooth) - 1)
              if smooth[i] < smooth[i - 1] and smooth[i] <= smooth[i + 1] and smooth[i] < baseline - 2 * mad]
    deepest = int(np.argmin(smooth))
    half = (baseline + smooth[deepest]) / 2
    left = deepest
    while left > 0 and smooth[left] < half:
        left -= 1
    right = deepest
    while right < len(smooth) - 1 and smooth[right] < half:
        right += 1
    by_depth = sorted(minima, key=lambda i: smooth[i])
    separation = float(abs(t[by_depth[0]] - t[by_depth[1]]) * pitch) if len(by_depth) >= 2 else None
    contrast = float(baseline - smooth[deepest])
    return dict(offsets_nm=[float(v) for v in t * pitch], intensity=[float(v) for v in values],
                dark_minima=len(minima), minima_offsets_nm=[float(t[i] * pitch) for i in minima],
                lamina_separation_nm=separation, dip_fwhm_nm=float((right - left) * pitch),
                dip_contrast=contrast, noise_mad=mad, cnr=contrast / mad, gap_nm=None)
