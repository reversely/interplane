"""Export the slide-7 comparison: one TEM window under the unmodified segmentation, minimum size alone,
and the submitted hysteresis + minimum size, each coloured against the expert drawing.

Masks come from evaluator.masks, exactly as the evaluator scores the field in its own held-out fold.
The full native field is processed; only the displayed window is cut, for the slide.

    uv run python scripts/export_comparison.py [--field T17]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interplane import sources  # noqa: E402
from interplane.harness import evaluator  # noqa: E402
from interplane.metrics import binary_metrics  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / 'web' / 'presentation' / 'data'
STATES = [('unmodified', 'Unmodified', {}),
          ('filter', 'Minimum size 476 nm', {'min_fragment_nm': 476.0}),
          ('submitted', 'Hysteresis 0.5 + 476 nm', {'extend_logit': 0.5, 'min_fragment_nm': 476.0})]
COLOURS = {'both': (20, 200, 150), 'drawing': (240, 170, 40), 'model': (225, 80, 180)}
W, H = 1000, 760


def window(changes):
    """Top-left of the W x H window holding the most pixels that differ between the states."""
    s = np.pad(changes.astype(np.int64).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    tot = s[H:, W:] - s[:-H, W:] - s[H:, :-W] + s[:-H, :-W]
    y, x = np.unravel_index(np.argmax(tot), tot.shape)
    return int(x), int(y)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--field', default='T17')
    a = ap.parse_args()
    group = sources.marked()[a.field]['group']
    image, truth, pitch = sources.tem_field(a.field)
    masks = {}
    for key, _, params in STATES:
        ruled, base = evaluator.masks('tracer_prior', group, a.field, evaluator.applicable('tracer_prior', params))
        masks[key] = ruled
    changes = (masks['unmodified'] != masks['filter']) | (masks['unmodified'] != masks['submitted'])
    x, y = window(changes)
    grey = np.asarray(image, dtype=np.float64)
    grey = (grey - grey.min()) / (np.ptp(grey) or 1) * 255
    out = dict(field=a.field, fold=group, pitch_nm=float(pitch), window=[x, y, W, H], states=[])
    for key, label, params in STATES:
        m = masks[key]
        rgb = np.repeat(grey[y:y + H, x:x + W, None], 3, 2)
        t, p = truth[y:y + H, x:x + W] > 0, m[y:y + H, x:x + W]
        for sel, c in ((t & p, 'both'), (t & ~p, 'drawing'), (~t & p, 'model')):
            rgb[sel] = rgb[sel] * 0.25 + np.array(COLOURS[c]) * 0.75
        Image.fromarray(rgb.astype(np.uint8)).save(OUT / f'compare-{key}.png')
        score = binary_metrics(m, truth > 0)
        out['states'].append(dict(key=key, label=label, params=params,
                                  **{k: round(float(score[k]), 4) for k in ('dice', 'precision', 'recall')}))
    (OUT / 'compare.json').write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
