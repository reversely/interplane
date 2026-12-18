"""Per-image morphology of a segmented basal lamina: thickness, continuity and interruptions.

Everything is measured on the full native field. The segmentation only says
*where* the membrane runs; thickness comes from the image itself.

  course        length of the segmented centre line (thinned mask; diagonal steps count sqrt 2)
  thickness     full width at half depth of the electron-dense dip across the membrane, from the
                image, at stations every `station_nm` along the course. Stations whose dip is
                below the noise floor (contrast/MAD < min_cnr) are counted but not measured.
  interruptions pairs of centre-line ends on different pieces that are each other's nearest end
                and lie within `max_gap_nm`. Length is the straight distance between the ends.
  continuity    course / (course + interrupted length): 1.0 means no interruption.

Parameters come from config/vocabulary.json (min_cnr, max_gap_nm) so the definition is shared
with the case vocabulary and printed in every result.
"""
import json
from functools import lru_cache

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from .metrics import thin
from .paths import ROOT

EIGHT = np.ones((3, 3), bool)


@lru_cache(maxsize=1)
def definition():
    t = json.loads((ROOT / 'config' / 'vocabulary.json').read_text())['thresholds']
    return dict(min_cnr=t['min_cnr']['value'], max_gap_nm=t['max_gap_nm']['value'],
                station_nm=200.0, profile_half_nm=300.0, dip_search_nm=100.0)


def _course_nm(skeleton, pitch):
    s = skeleton.astype(np.uint8)
    straight = (s[:, 1:] & s[:, :-1]).sum() + (s[1:, :] & s[:-1, :]).sum()
    diagonal = (s[1:, 1:] & s[:-1, :-1]).sum() + (s[1:, :-1] & s[:-1, 1:]).sum()
    return float((straight + np.sqrt(2) * diagonal) * pitch)


def _ends(skeleton):
    n = ndimage.convolve(skeleton.astype(np.uint8), EIGHT.astype(np.uint8), mode='constant') - 1
    return np.argwhere(skeleton & (n == 1))


def _stations(points, spacing_px):
    """Greedy thinning of skeleton points so stations are at least `spacing_px` apart."""
    if not len(points):
        return points
    tree = cKDTree(points)
    taken = np.zeros(len(points), bool)
    keep = []
    for i in range(len(points)):
        if taken[i]:
            continue
        keep.append(i)
        taken[tree.query_ball_point(points[i], spacing_px)] = True
    return points[keep]


def _dip(image, centre, normal, d, pitch):
    n = int(round(d['profile_half_nm'] / pitch))
    t = np.arange(-n, n + 1)
    coords = np.asarray(centre, float)[:, None] + normal[:, None] * t[None, :]
    v = ndimage.uniform_filter1d(ndimage.map_coordinates(image, coords, order=1, mode='reflect'), 3)
    base = float(np.median(v))
    mad = float(np.median(np.abs(v - base))) or 1.0
    w = int(round(d['dip_search_nm'] / pitch))
    k = n - w + int(np.argmin(v[n - w:n + w + 1]))
    depth = base - v[k]
    if depth / mad < d['min_cnr']:
        return None
    half = base - depth / 2
    left, right = k, k
    while left > 0 and v[left] < half:
        left -= 1
    while right < len(v) - 1 and v[right] < half:
        right += 1
    return float((right - left) * pitch)


def gap_sites(skeleton, labels, pitch, max_gap_nm):
    """Interruptions: mutual-nearest ends of different pieces within max_gap_nm, longest first."""
    ends = _ends(skeleton)
    gaps = []
    if len(ends) > 1:
        owner = labels[ends[:, 0], ends[:, 1]]
        et = cKDTree(ends)
        best = {}
        for i, e in enumerate(ends):
            for j in et.query_ball_point(e, max_gap_nm / pitch):
                if owner[j] != owner[i]:
                    dist = float(np.hypot(*(ends[j] - e)))
                    if i not in best or dist < best[i][1]:
                        best[i] = (j, dist)
        for i, (j, dist) in best.items():
            if i < j and best.get(j, (None,))[0] == i:
                y, x = (ends[i] + ends[j]) / 2
                gaps.append(dict(y=int(y), x=int(x), length_nm=round(dist * pitch, 1),
                                 ends=[ends[i].tolist(), ends[j].tolist()]))
    gaps.sort(key=lambda g: -g['length_nm'])
    return gaps


def measure(image, mask, pitch):
    """Thickness, continuity and interruptions of `mask` on `image` (both full native fields)."""
    d = definition()
    skeleton = thin(mask)
    labels, pieces = ndimage.label(skeleton, EIGHT)
    course = _course_nm(skeleton, pitch)
    image = image.astype(np.float32)

    # thickness from the image, at stations along the course
    points = np.argwhere(skeleton)
    tree = cKDTree(points) if len(points) else None
    widths, unmeasured = [], 0
    for c in _stations(points, d['station_nm'] / pitch):
        near = points[tree.query_ball_point(c, max(3.0, 100 / pitch))]
        if len(near) < 3:
            unmeasured += 1
            continue
        _, vecs = np.linalg.eigh(np.cov((near - near.mean(0)).T))
        w = _dip(image, c, vecs[:, 0], d, pitch)
        if w is None:
            unmeasured += 1
        else:
            widths.append(w)

    gaps = gap_sites(skeleton, labels, pitch, d['max_gap_nm'])
    interrupted = sum(g['length_nm'] for g in gaps)
    q = np.percentile(widths, [10, 50, 90]).round(1).tolist() if widths else [None] * 3
    return dict(
        definition=d, pitch_nm=pitch,
        course_um=round(course / 1000, 2), pieces=int(pieces),
        thickness_nm=dict(p10=q[0], median=q[1], p90=q[2], measured=len(widths), below_noise=unmeasured),
        continuity=round(course / (course + interrupted), 4) if course else None,
        interruptions=dict(count=len(gaps), per_10um=round(len(gaps) / course * 1e4, 2) if course else None,
                           median_nm=float(np.median([g['length_nm'] for g in gaps])) if gaps else None,
                           sites=gaps))
