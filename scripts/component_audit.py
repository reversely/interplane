"""Which properties separate true from false predicted components? Training fields only.

For every fold, apply the current best rule to that fold's training fields and
describe each connected component: course length, mean width, tortuosity
(course length / end-to-end span) and darkness against a surrounding ring.
Reports how much false and true area each property would remove at quantile
cut-offs. Held-out fields are never read.
"""
import json
import sys

import numpy as np
from scipy import ndimage

from interplane import rules, sources
from interplane.harness import evaluator
from interplane.metrics import thin

EIGHT = np.ones((3, 3), bool)


def components(field, fold, extend, floor):
    rec = evaluator.folds()[fold]
    score = evaluator.fold_map(fold, field)
    image, truth, pitch = sources.tem_field(field)
    mask = rules.continuity(score, rec['thresholds']['overlap'], pitch, extend, floor)
    labels, n = ndimage.label(mask, EIGHT)
    skel = thin(mask)
    idx = np.arange(1, n + 1)
    area = ndimage.sum(np.ones_like(mask), labels, idx)
    course = ndimage.sum(skel, labels, idx) * pitch
    hit = ndimage.sum(truth > 0, labels, idx)
    ring = ndimage.binary_dilation(mask, iterations=max(1, int(round(100 / pitch)))) & ~mask
    rlab = ndimage.grey_dilation(labels, size=(2 * int(round(100 / pitch)) + 1,) * 2) * ring
    inside = ndimage.mean(image, labels, idx)
    around = ndimage.mean(image, rlab, idx)
    out = []
    for i, sl in enumerate(ndimage.find_objects(labels)):
        span = np.hypot(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start) * pitch
        out.append(dict(area=area[i], true=hit[i], course=course[i], width=area[i] * pitch ** 2 / max(course[i], pitch),
                        tort=course[i] / max(span, pitch), dark=1 - inside[i] / max(around[i], 1e-6)))
    return out


def main(extend=0.5, floor=476.0):
    rows = []
    for g, rec in evaluator.folds().items():
        for f in rec['train']:
            rows += components(f, g, extend, floor)
    area = np.array([r['area'] for r in rows]); true = np.array([r['true'] for r in rows]); false = area - true
    report = {}
    for key, side in (('width', 'above'), ('tort', 'above'), ('dark', 'below'), ('course', 'below')):
        v = np.array([r[key] for r in rows])
        cuts = {}
        for q in (5, 10, 20, 30):
            t = np.percentile(v, 100 - q if side == 'above' else q)
            drop = v > t if side == 'above' else v < t
            cuts[f'{key} {side} p{100 - q if side == "above" else q} = {t:.3g}'] = dict(
                false_removed=round(false[drop].sum() / false.sum(), 3), true_removed=round(true[drop].sum() / true.sum(), 3))
        report[key] = cuts
    print(json.dumps(dict(components=len(rows), true_area_fraction=round(true.sum() / area.sum(), 3), cuts=report), indent=1))


if __name__ == '__main__':
    main(*map(float, sys.argv[1:]))
