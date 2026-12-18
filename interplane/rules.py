"""Rules that change a segmentation, applied identically on every field.

continuity: the 3D finding that the basal lamina is a continuous sheet, so its
section is a long course. Two numbers:

  extend_logit     pixels within this many logits below the threshold join the
                   mask when 8-connected to a confident segment (hysteresis).
  min_fragment_nm  connected segments whose bounding-box diagonal is shorter
                   than this are removed.

The control is the same score map thresholded with the rule off.
"""
import numpy as np
from scipy import ndimage

EIGHT = np.ones((3, 3), bool)
EXTEND_GRID = (0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0)


def continuity(score, threshold, pitch_nm, extend_logit=0.0, min_fragment_nm=0.0):
    mask = score >= threshold
    if extend_logit > 0:
        labels, n = ndimage.label(score >= threshold - extend_logit, EIGHT)
        keep = np.zeros(n + 1, bool)
        keep[np.unique(labels[mask])] = True
        keep[0] = False
        mask = keep[labels]
    if min_fragment_nm > 0:
        labels, n = ndimage.label(mask, EIGHT)
        diag = np.zeros(n + 1)
        for i, (a, b) in enumerate(ndimage.find_objects(labels), 1):
            diag[i] = np.hypot(a.stop - a.start, b.stop - b.start) * pitch_nm
        mask &= diag[labels] >= min_fragment_nm
    return mask
