"""Navigate the SBF-SEM block: take a 2D site in the drawn plane 0031 into neighbouring registered planes.

Sites come from the expert drawing of plane 0031:
  gap    the mutual-nearest ends of two drawn runs within max_gap_nm (the TEM interruption definition);
  short  a drawn run shorter than SHORT_NM (the kind of piece a minimum-size correction removes).
Neighbouring planes have no drawing. Their membrane comes from one joint head trained on every drawn TEM
region plus the 0031 drawing, with the TEM-calibrated threshold. No TEM field is ever scored with it.

follow() moves a site into a plane with the measured translation registration and measures, inside a
corridor that allows for drift between planes, whether segmented membrane is there. The harness derives
the outcome from those numbers; the agent only chooses the site and the plane.
"""
import json
from functools import lru_cache

import numpy as np
from scipy import ndimage

from . import heads, morphology, sbf, sources, training
from .metrics import thin
from .paths import RUNS

PITCH = sbf.PIXEL_NM
SHORT_NM = 1000.0
CORRIDOR_NM = 70.0                 # half-width allowed for drift of the course between planes
FOLD = 'navigate'                  # cache key of the navigation head
DRAWN = '0031'
OUTCOMES = dict(
    gap=dict(closed='membrane crosses at least 80% of the gap', open='membrane crosses at most 20% of the gap',
             partial='membrane crosses between 20% and 80% of the gap',
             lost='the course next to the gap is not found in this plane'),
    short=dict(present='membrane covers at least half of the run', absent='membrane covers less than half'))


def definition():
    return dict(short_nm=SHORT_NM, corridor_nm=CORRIDOR_NM, max_gap_nm=morphology.definition()['max_gap_nm'],
                pitch_nm=PITCH, outcomes=OUTCOMES,
                head=f'joint head on all {len(sources.marked())} drawn TEM fields + the 0031 drawing; '
                     'threshold calibrated on TEM only')


def head():
    return training.cached_fit(FOLD, sorted(sources.marked()), [DRAWN])


@lru_cache(maxsize=8)
def membrane(plane):
    """Segmented membrane (bool) of one full native plane, cached next to the navigation head."""
    out, receipt = head()
    path = out / f'sbf-{plane}.npy'
    if not path.exists():
        h = heads.Head.load(out / 'head.npz', 'tanh', 'middle')
        np.save(path, heads.overlap_scores(h, sources.sbf_plane(plane), PITCH))
    return np.load(path) >= receipt['threshold']


def offset(plane):
    """(dy, dx) in native pixels that carries a point of plane 0031 to the same tissue in `plane`."""
    planes = list(sources.SBF_PLANES)
    shifts = {(r['source'], r['target']): (r['dy_px'], r['dx_px']) for r in sbf.registration()}
    dy = dx = 0.0
    i, j = planes.index(DRAWN), planes.index(plane)
    for k in range(min(i, j), max(i, j)):                 # each pair maps planes[k] onto planes[k + 1]
        sy, sx = shifts[(planes[k], planes[k + 1])]
        sign = -1 if j < i else 1
        dy, dx = dy + sign * sy, dx + sign * sx
    return dy, dx


@lru_cache(maxsize=1)
def sites():
    """Gaps and short runs of the drawn membrane in plane 0031, in a fixed order."""
    skeleton = thin(sources.sbf_plane(f'{DRAWN}_Basalamina'))
    labels, n = ndimage.label(skeleton, morphology.EIGHT)
    out = []
    for k, g in enumerate(sorted(morphology.gap_sites(skeleton, labels, PITCH, definition()['max_gap_nm']),
                                 key=lambda g: (g['y'], g['x'])), 1):
        out.append(dict(id=f'gap-{k:02d}', kind='gap', y=g['y'], x=g['x'], length_nm=g['length_nm'],
                        ends=g['ends']))
    objects = ndimage.find_objects(labels)
    shorts = []
    for lab, sl in enumerate(objects, 1):
        pts = np.argwhere(labels[sl] == lab) + [sl[0].start, sl[1].start]
        length = morphology._course_nm(labels[sl] == lab, PITCH)
        if length < SHORT_NM:
            c = pts.mean(0)
            shorts.append(dict(kind='short', y=int(c[0]), x=int(c[1]), length_nm=round(length, 1),
                               points=pts.tolist()))
    for k, s in enumerate(sorted(shorts, key=lambda s: (s['y'], s['x'])), 1):
        out.append(dict(id=f'short-{k:02d}', **s))
    return out


def site(site_id):
    for s in sites():
        if s['id'] == site_id:
            return s
    raise KeyError(site_id)


def _near(mask, points, radius):
    """For each point, whether `mask` has a pixel within `radius` (points outside the plane count as absent)."""
    dist = _distance(mask)
    pts = np.rint(points).astype(int)
    inside = (pts[:, 0] >= 0) & (pts[:, 1] >= 0) & (pts[:, 0] < mask.shape[0]) & (pts[:, 1] < mask.shape[1])
    hit = np.zeros(len(pts), bool)
    hit[inside] = dist[pts[inside, 0], pts[inside, 1]] <= radius
    return hit


_DIST = {}


def _distance(mask):
    key = id(mask)
    if key not in _DIST:
        _DIST.clear()
        _DIST[key] = ndimage.distance_transform_edt(~mask)
    return _DIST[key]


def follow(site_id, plane):
    """Measure one site in one plane. Returns the numbers and the outcome the harness derives from them."""
    if plane not in sources.SBF_PLANES:
        raise ValueError(f'Plane must be one of {list(sources.SBF_PLANES)}')
    s = site(site_id)
    dy, dx = offset(plane)
    mask = membrane(plane)
    radius = CORRIDOR_NM / PITCH
    _, receipt = head()
    result = dict(site=site_id, kind=s['kind'], plane=plane, length_nm=s['length_nm'],
                  offset_px=[round(dy, 1), round(dx, 1)], corridor_nm=CORRIDOR_NM,
                  head_sha256=receipt['head_sha256'], threshold=receipt['threshold'])
    if s['kind'] == 'gap':
        a, b = (np.array(e, float) + [dy, dx] for e in s['ends'])
        steps = max(2, int(np.ceil(np.hypot(*(b - a)))))
        line = a + (b - a) * np.linspace(0, 1, steps + 1)[:, None]
        anchors = _near(mask, np.array([a, b]), radius)
        crossed = float(_near(mask, line[1:-1], radius).mean())
        outcome = ('lost' if not anchors.all() else 'closed' if crossed >= 0.8 else
                   'open' if crossed <= 0.2 else 'partial')
        result.update(anchors_found=int(anchors.sum()), crossed_fraction=round(crossed, 3), outcome=outcome)
    else:
        pts = np.array(s['points'], float) + [dy, dx]
        covered = float(_near(mask, pts, radius).mean())
        result.update(covered_fraction=round(covered, 3), outcome='present' if covered >= 0.5 else 'absent')
    result['meaning'] = OUTCOMES[s['kind']][result['outcome']]
    return result


def summary():
    """Counts of the drawn-plane sites, for the agent's first look (no plane measured yet)."""
    all_sites = sites()
    gaps = [s for s in all_sites if s['kind'] == 'gap']
    shorts = [s for s in all_sites if s['kind'] == 'short']
    brief = lambda s: {k: s[k] for k in ('id', 'kind', 'y', 'x', 'length_nm')}
    return dict(definition=definition(), planes=list(sources.SBF_PLANES), drawn_plane=DRAWN,
                gaps=len(gaps), short_runs=len(shorts),
                gap_length_nm_median=float(np.median([g['length_nm'] for g in gaps])) if gaps else None,
                short_length_nm_median=float(np.median([s['length_nm'] for s in shorts])) if shorts else None,
                sites=[brief(s) for s in all_sites])


if __name__ == '__main__':
    print(json.dumps({k: v for k, v in summary().items() if k != 'sites'}, indent=1))
