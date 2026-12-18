"""Scoring arithmetic and skeleton geometry, independent of any model code."""
import numpy as np


def binary_metrics(mask, truth):
    if mask.shape != truth.shape or mask.dtype != bool or truth.dtype != bool:
        raise ValueError('Masks must be boolean arrays with identical shape')
    predicted, painted = int(mask.sum()), int(truth.sum())
    hit = int(np.count_nonzero(mask & truth))
    return dict(dice=2 * hit / (predicted + painted) if predicted + painted else None,
                precision=hit / predicted if predicted else None,
                recall=hit / painted if painted else 0.0,
                predicted=predicted, painted=painted, intersection=hit)


def calibrate(scores, masks, groups):
    """Threshold maximizing equal-region mean Dice over training fields (exact tie sweep; mask = score >= t)."""
    if set(scores) != set(masks) or set(scores) != set(groups) or not scores:
        raise ValueError('Calibration needs matching, non-empty field sets')
    per_region = {g: sum(v == g for v in groups.values()) for g in set(groups.values())}
    cutoffs, increments = [], []
    for field, score in scores.items():
        mask = masks[field]
        values, inverse = np.unique(score.ravel(), return_inverse=True)
        counts = np.bincount(inverse, minlength=len(values))[::-1]
        hits = np.bincount(inverse, weights=mask.ravel(), minlength=len(values))[::-1]
        dice = 2 * np.cumsum(hits) / (np.cumsum(counts) + int(mask.sum()))
        weight = 1 / (len(per_region) * per_region[groups[field]])
        cutoffs.append(values[::-1])
        increments.append(np.diff(np.r_[0., dice]) * weight)
    values, deltas = np.concatenate(cutoffs), np.concatenate(increments)
    order = np.argsort(-values, kind='stable')
    values, deltas = values[order], deltas[order]
    starts = np.r_[0, np.flatnonzero(values[1:] != values[:-1]) + 1]
    means = np.r_[0., np.cumsum(np.add.reduceat(deltas, starts))]
    thresholds = np.r_[float('inf'), values[starts]]
    return float(thresholds[np.flatnonzero(means >= means.max() - 1e-12)[0]])


def region_mean(per_field, groups, key='dice'):
    """Mean within each region, then equal weight across regions.

    Undefined values (precision of an empty prediction) are left out of their
    region; a region with none defined is left out; None if nothing is defined.
    Dice is always defined on drawn fields, so the scored endpoint is unaffected.
    """
    by = {}
    for f, m in per_field.items():
        if m[key] is not None:
            by.setdefault(groups[f], []).append(m[key])
    return float(np.mean([np.mean(v) for v in by.values()])) if by else None


def thin(mask):
    """Zhang-Suen thinning with zero exterior."""
    a = np.pad(mask.astype(np.uint8), 1)
    y, x = a.nonzero()
    offsets = [(-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1)]
    while True:
        n = y.size
        for stage in (0, 1):
            s = [a[y + i, x + j] for i, j in offsets]
            k = sum(s)
            transitions = sum((1 - u) * v for u, v in zip(s, s[1:] + s[:1]))
            u, r, d, l = s[::2]
            keep = (u * r * d | r * d * l) if stage == 0 else (u * r * l | u * d * l)
            remove = (k >= 2) & (k <= 6) & (transitions == 1) & (keep == 0)
            a[y[remove], x[remove]] = 0
            y, x = y[~remove], x[~remove]
        if n == len(y):
            return a[1:-1, 1:-1].astype(bool)
