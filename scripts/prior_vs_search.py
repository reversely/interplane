"""Where does the SBF-SEM fragment floor land on the TEM-only search curve? Training fields only.

Scores min_fragment_nm over a log grid (extend_logit 0.5 and 0) with the
harness evaluator's training scope, then counts how many blind random draws a
TEM-only search needs to match the SEM-derived floor. Held-out fields are
never read. Writes runs/prior_vs_search.json.
"""
import json
import time

import numpy as np

from interplane import sbf
from interplane.harness import evaluator
from interplane.paths import RUNS

GRID = [0, 100, 150, 200, 300, 400, 476, 600, 800, 1000, 1500, 2000, 3000, 5000, 8000, 12000, 20000]


def main():
    sem = sbf.fragment_floor(0.02)['floor_nm']
    out = dict(sem_floor_nm=sem, curves={})
    for extend in (0.5, 0.0):
        curve = []
        for floor in GRID:
            t = time.time()
            r = evaluator.training('tracer_prior', dict(extend_logit=extend, min_fragment_nm=float(floor)))
            curve.append(dict(floor_nm=floor, mean=r['mean_dice_change'], worst=r['worst_fold_dice_change'],
                              seconds=round(time.time() - t, 1)))
            print(extend, floor, curve[-1], flush=True)
        out['curves'][str(extend)] = curve
    # Blind search: floors drawn log-uniformly in [100, 20000] nm, interpolated on the grid (extend 0.5).
    c = out['curves']['0.5']
    xs = np.log([p['floor_nm'] for p in c[1:]]); ys = np.array([p['mean'] for p in c[1:]])
    target = next(p['mean'] for p in c if p['floor_nm'] == 476)
    rng = np.random.default_rng(0)
    draws = []
    for _ in range(10000):
        n = 0
        while True:
            n += 1
            if np.interp(rng.uniform(np.log(100), np.log(20000)), xs, ys) >= target * 0.95 or n == 1000:
                break
        draws.append(n)
    out['blind_search'] = dict(target=f'95% of the SEM floor gain ({target:+.4f})', range_nm=[100, 20000],
                               median_trials=float(np.median(draws)), mean_trials=float(np.mean(draws)),
                               p90_trials=float(np.percentile(draws, 90)))
    (RUNS / 'prior_vs_search.json').write_text(json.dumps(out, indent=1))
    print(json.dumps(out['blind_search'], indent=1))


if __name__ == '__main__':
    main()
