"""Group-held-out benchmark on the nine marked TEM fields (five regions).

``reproduce`` scores the saved heads in models/ and checks per-field Dice
against the recorded reference. ``refit`` retrains a model from the source
files with the same protocol and reports the same table.
"""
import json
import time
from pathlib import Path

import numpy as np

from . import heads, sources
from .metrics import binary_metrics, calibrate, region_mean
from .paths import MODELS, ROOT, RUNS

MODELS_SPEC = {'linear': ('we_overlap', 'linear', 'final'),
               'joint': ('joint', 'tanh', 'middle')}
REFERENCE = {'linear': 'overlap-archive', 'joint': 'overlap-centerline-course-depth-examples-head'}


def manifest():
    return json.loads((MODELS / 'MANIFEST.json').read_text())


def folds():
    marked = sources.marked()
    return {g: dict(train=sorted(f for f, m in marked.items() if m['group'] != g),
                    test=sorted(f for f, m in marked.items() if m['group'] == g)) for g in sources.groups()}


def _field_groups():
    return {f: m['group'] for f, m in sources.marked().items()}


def _score_test(head, threshold, fields, out=None):
    rows = {}
    for f in fields:
        image, mask, pitch = sources.tem_field(f)
        score = heads.overlap_scores(head, image, pitch)
        if out is not None:
            np.save(out / f'{f}.npy', score)
        rows[f] = binary_metrics(score >= threshold, mask)
    return rows


def reproduce(model, log=print):
    folder, kind, block = MODELS_SPEC[model]
    man = manifest()
    spec = man['we_overlap' if model == 'linear' else 'joint']
    per_field = {}
    for g, rec in spec.items():
        head = heads.Head.load(ROOT / rec['file'], kind, block)
        threshold = rec['threshold'] if model == 'linear' else rec['thresholds']['overlap']
        per_field.update(_score_test(head, threshold, rec['test']))
        log(f'{model} {g}: ' + ', '.join(f"{f} {per_field[f]['dice']:.4f}" for f in rec['test']))
    ref = {f: v[REFERENCE[model]] for f, v in man['reference_scores'].items()}
    return _table(model, per_field, ref)


def refit(model, out: Path | None = None, log=print):
    out = out or RUNS / f'refit-{model}-{time.strftime("%Y%m%d-%H%M%S")}'
    out.mkdir(parents=True, exist_ok=True)
    groups = _field_groups()
    per_field, receipts = {}, {}
    for g, fold in folds().items():
        data = {f: sources.tem_field(f) for f in fold['train']}
        rows = {}
        for f, (image, mask, pitch) in data.items():
            ids = heads.sample_indices(mask, heads.field_seed(f))
            rows[f] = dict(ids=ids, y=mask.ravel()[ids], final=heads.assemble(image, pitch, ids, 'final'))
            if model == 'joint':
                rows[f]['middle'] = heads.assemble(image, pitch, ids, 'middle')
        y = np.concatenate([r['y'] for r in rows.values()])
        teacher = heads.fit_linear(np.concatenate([r['final'] for r in rows.values()]), y, 'final')
        if model == 'linear':
            head, info = teacher, {}
        else:
            weights, sites, lengths = [], [], []
            for f, r in rows.items():
                image, mask, pitch = data[f]
                w = heads.course_weights(mask, r['ids'])
                w *= heads.difficulty_weights(teacher.rows(r['final']), r['y'])
                weights.append(w)
                skeleton = np.flatnonzero(heads.thin(mask))
                sites.append(heads.assemble(image, pitch, skeleton, 'middle'))
                lengths.append(len(skeleton))
            head, history = heads.fit_tanh(np.concatenate([r['middle'] for r in rows.values()]), y,
                                           np.concatenate(weights), np.concatenate(sites), lengths,
                                           progress=lambda h: log(f'{g} epoch {h["epoch"]} bce {h["bce"]:.5f} '
                                                                  f'penalty {h["penalty"]:.5f}'))
            info = dict(history=history, skeleton_sites=dict(zip(rows, lengths)))
        maps = {f: heads.overlap_scores(head, image, pitch) for f, (image, mask, pitch) in data.items()}
        threshold = calibrate(maps, {f: d[1] for f, d in data.items()}, {f: groups[f] for f in data})
        head.save(out / f'{g}.npz')
        per_field.update(_score_test(head, threshold, fold['test']))
        receipts[g] = dict(train=fold['train'], test=fold['test'], threshold=threshold, **info)
        log(f'{model} {g}: threshold {threshold:.4f}; ' +
            ', '.join(f"{f} {per_field[f]['dice']:.4f}" for f in fold['test']))
    ref = {f: v[REFERENCE[model]] for f, v in manifest()['reference_scores'].items()}
    table = _table(model, per_field, ref)
    (out / 'results.json').write_text(json.dumps(dict(folds=receipts, **table), indent=1))
    return table


def _table(model, per_field, reference):
    groups = _field_groups()
    rows = {f: dict(dice=m['dice'], precision=m['precision'], recall=m['recall'],
                    reference_dice=reference[f]['dice'], difference=m['dice'] - reference[f]['dice'])
            for f, m in sorted(per_field.items())}
    return dict(model=model, fields=rows,
                five_region=dict(dice=region_mean(per_field, groups),
                                 precision=region_mean(per_field, groups, 'precision'),
                                 recall=region_mean(per_field, groups, 'recall'),
                                 reference_dice=region_mean(reference, groups)),
                max_abs_difference=max(abs(r['difference']) for r in rows.values()))
