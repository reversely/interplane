"""Retrain one region's joint head, optionally adding expert-drawn SBF-SEM planes to its training rows.

The recipe is the joint protocol in heads.py and benchmark.refit, unchanged:
4096 drawn + 4096 unmarked rows per image, course weights on drawn rows,
ranked-difficulty weights from a W+E teacher on unmarked rows, the centerline
penalty over every training drawing, and a threshold calibrated on the TEM
training fields only (SBF-SEM rows train the head but never set the threshold).

The control for any retraining correction is this same function with no SBF-SEM
plane, so treated and control models differ only in the added rows.
"""
import hashlib
import json
import time

import numpy as np

from . import heads, sources
from .metrics import calibrate
from .paths import RUNS

SBF_PITCH_NM = 7.0
SBF_SEED = 31          # fixed row-sampling seed for SBF-SEM planes (TEM fields use their number)


def _sbf(plane):
    if plane != '0031':
        raise ValueError('Only plane 0031 has an expert drawing')
    return sources.sbf_plane(plane), sources.sbf_plane(f'{plane}_Basalamina'), SBF_PITCH_NM


def _rows(image, mask, pitch, seed):
    ids = heads.sample_indices(mask, seed)
    return dict(ids=ids, y=mask.ravel()[ids], final=heads.assemble(image, pitch, ids, 'final'),
                middle=heads.assemble(image, pitch, ids, 'middle'), mask=mask, image=image, pitch=pitch)


def fit(train_fields, sbf_planes=(), log=None):
    """Return (head, threshold, receipt) for one fold."""
    log = log or (lambda *_: None)
    started = time.monotonic()
    groups = {f: m['group'] for f, m in sources.marked().items()}
    data = {f: sources.tem_field(f) for f in train_fields}
    rows = {f: _rows(img, m, p, heads.field_seed(f)) for f, (img, m, p) in data.items()}
    for plane in sbf_planes:
        rows[f'sbf:{plane}'] = _rows(*_sbf(plane), SBF_SEED)
    log(f'rows assembled for {len(rows)} images')
    y = np.concatenate([r['y'] for r in rows.values()])
    teacher = heads.fit_linear(np.concatenate([r['final'] for r in rows.values()]), y, 'final')
    weights, sites, lengths = [], [], []
    for r in rows.values():
        w = heads.course_weights(r['mask'], r['ids'])
        w *= heads.difficulty_weights(teacher.rows(r['final']), r['y'])
        weights.append(w)
        skeleton = np.flatnonzero(heads.thin(r['mask']))
        sites.append(heads.assemble(r['image'], r['pitch'], skeleton, 'middle'))
        lengths.append(len(skeleton))
    head, history = heads.fit_tanh(np.concatenate([r['middle'] for r in rows.values()]), y,
                                   np.concatenate(weights), np.concatenate(sites), lengths,
                                   progress=lambda h: log(f'epoch {h["epoch"]}/{heads.EPOCHS}'))
    maps = {f: heads.overlap_scores(head, img, p) for f, (img, m, p) in data.items()}
    threshold = calibrate(maps, {f: d[1] for f, d in data.items()}, {f: groups[f] for f in data})
    receipt = dict(train=list(train_fields), sbf_planes=list(sbf_planes), threshold=threshold,
                   rows={k: int(len(r['ids'])) for k, r in rows.items()}, history=history,
                   seconds=round(time.monotonic() - started, 1))
    return head, threshold, maps, receipt


def content_sha256(path):
    """Hash of the saved arrays (names, dtypes, shapes, bytes); zip timestamps do not affect it."""
    h = hashlib.sha256()
    with np.load(path, allow_pickle=False) as a:
        for k in sorted(a.files):
            v = np.ascontiguousarray(a[k])
            h.update(f'{k}:{v.dtype.str}:{v.shape}'.encode())
            h.update(v.tobytes())
    return h.hexdigest()


def folder(fold, sbf_planes):
    key = hashlib.sha256(json.dumps(dict(fold=fold, sbf=sorted(sbf_planes), recipe='joint-v1')).encode()).hexdigest()[:16]
    return RUNS / 'retrain' / f'{fold}-{key}'


def cached_fit(fold, train_fields, sbf_planes=(), log=None):
    """Fit once per (fold, planes); later calls load the saved head, threshold and training maps."""
    out = folder(fold, sbf_planes)
    done = out / 'receipt.json'
    if not done.exists():
        head, threshold, maps, receipt = fit(train_fields, sbf_planes, log)
        out.mkdir(parents=True, exist_ok=True)
        head.save(out / 'head.npz')
        for f, m in maps.items():
            np.save(out / f'{f}.npy', m)
        receipt['head_sha256'] = content_sha256(out / 'head.npz')
        done.write_text(json.dumps(receipt, indent=1))
    receipt = json.loads(done.read_text())
    return out, receipt


def score_map(fold, sbf_planes, field):
    """Logit map for `field` from the (fold, planes) head; cached next to the head."""
    out = folder(fold, sbf_planes)
    path = out / f'{field}.npy'
    if not path.exists():
        head = heads.Head.load(out / 'head.npz', 'tanh', 'middle')
        image, _, pitch = sources.tem_field(field)
        np.save(path, heads.overlap_scores(head, image, pitch))
    return np.load(path)
