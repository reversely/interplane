"""Independent evaluation. Only the harness calls this; actors never receive drawings or per-field truth.

Two scopes, never mixed:

  training  each leave-one-region-out fold's *training* fields, scored with
            that fold's head (in-sample maps). Used by trials for hill climbing.
  held_out  each fold's held-out region, scored once per frozen rule digest,
            against the control (same model, same threshold, rule off).

Every result carries a header: rule digest, model file hashes, thresholds,
fields per fold and the code commit, so any number can be traced to inputs.
"""
import hashlib
import json
import subprocess
from functools import lru_cache

import numpy as np

from .. import heads, morphology, rules, sources
from .. import training as trainer
from ..metrics import binary_metrics, region_mean
from ..paths import ROOT, RUNS
from .contract import NotAvailable
from .ledger import canonical

REGISTRY = json.loads((ROOT / 'config' / 'corrections.json').read_text())
APPLICABLE, LIMITS, VALUES = {}, {}, {}
for _name, _c in REGISTRY['corrections'].items():
    APPLICABLE.setdefault(_c['kind'], set()).add(_c['parameter'])
    if 'range' in _c:
        LIMITS[_c['parameter']] = tuple(_c['range'])
    else:
        VALUES[_c['parameter']] = [sorted(v) for v in _c['values']]
DEFAULTS = {'extend_logit': 0.0, 'min_fragment_nm': 0.0, 'sbf_planes': []}


def digest(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


def freeze(ledger, rule):
    d = digest(dict(kind=rule['kind'], params=rule['params']))
    ledger.put('frozen', rule['id'], dict(rule=rule['id'], sha256=d), rule.get('case_id'))
    ledger.event('harness', 'freeze', dict(rule=rule['id'], sha256=d), rule.get('case_id'))
    return d


def applicable(kind, params):
    """Return params with defaults, or raise NotAvailable naming what the registry does not allow."""
    allowed = APPLICABLE.get(kind, set())
    unknown = set(params) - allowed
    if not allowed or unknown:
        listed = {k: sorted(v) for k, v in APPLICABLE.items()}
        raise NotAvailable(f'The rule is frozen, but parameters {sorted(unknown) or kind} have no application yet: '
                           f'only registered corrections are accepted {listed} (config/corrections.json)')
    out = {}
    for k in sorted(allowed):
        v = params.get(k, DEFAULTS[k])
        if k in LIMITS:
            lo, hi = LIMITS[k]
            if not isinstance(v, (int, float)) or not lo <= v <= hi:
                raise NotAvailable(f'{k} must lie in [{lo}, {hi}]')
            v = float(v)
        else:
            v = sorted(v) if isinstance(v, (list, tuple)) else v
            if v not in VALUES[k]:
                raise NotAvailable(f'{k} must be one of {VALUES[k]}')
            if 'propagated' in k and not REGISTRY['switches']['propagated_labels']['enabled']:
                raise NotAvailable('Propagated labels are switched off in config/corrections.json')
        out[k] = v
    return out


@lru_cache(maxsize=1)
def folds():
    return json.loads((ROOT / 'models' / 'MANIFEST.json').read_text())['joint']


def _commit():
    try:
        return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True,
                              timeout=10).stdout.strip() or None
    except OSError:
        return None


def header(kind, params, scope):
    f = folds()
    per_fold = {}
    for g, r in f.items():
        entry = dict(fields=r['train'] if scope == 'training' else r['test'])
        if kind == 'retrain':
            for side, planes in (('rule', params['sbf_planes']), ('control', [])):
                receipt = json.loads((trainer.folder(g, planes) / 'receipt.json').read_text())
                entry[side] = dict(head_sha256=receipt['head_sha256'], threshold=receipt['threshold'],
                                   sbf_planes=receipt['sbf_planes'], fit_seconds=receipt['seconds'])
        else:
            entry.update(model_sha256=r['sha256'], threshold=r['thresholds']['overlap'])
        per_fold[g] = entry
    return dict(kind=kind, params=params, rule_sha256=digest(dict(kind=kind, params=params)), scope=scope,
                segmentation='joint' if kind != 'retrain' else 'joint, retrained per fold',
                registry_sha256=hashlib.sha256((ROOT / 'config' / 'corrections.json').read_bytes()).hexdigest(),
                switches={k: v['enabled'] for k, v in REGISTRY['switches'].items()},
                commit=_commit(), folds=per_fold)


def fold_map(fold, field):
    """Joint overlap logits for `field` from the head trained without region `fold` (cached)."""
    path = RUNS / 'foldmaps' / f'{fold}_{field}.npy'
    if not path.exists():
        rec = folds()[fold]
        head = heads.Head.load(ROOT / rec['file'], 'tanh', 'middle')
        image, _, pitch = sources.tem_field(field)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.part.npy')
        np.save(tmp, heads.overlap_scores(head, image, pitch))
        tmp.replace(path)
    return np.load(path)


@lru_cache(maxsize=16)
def _truth(field):
    _, mask, pitch = sources.tem_field(field)
    return mask, pitch


def _groups():
    return {f: m['group'] for f, m in sources.marked().items()}


def _summary(rows):
    groups = _groups()
    sub = {f: groups[f] for f in rows}
    means = {k: region_mean(rows, sub, k) for k in ('dice', 'precision', 'recall')}
    return {k: None if v is None else round(v, 6) for k, v in means.items()}


def masks(kind, fold, field, params):
    """(rule mask, control mask) for one field under one fold, for either correction kind."""
    truth, pitch = _truth(field)
    if kind == 'retrain':
        rec = folds()[fold]
        scope = 'train' if field in rec['train'] else 'test'
        out = []
        for planes in (params['sbf_planes'], []):
            label = f"retraining {fold} {'with SBF-SEM ' + ', '.join(planes) if planes else 'control'}"
            _, receipt = trainer.cached_fit(fold, rec['train'], planes,
                                             log=lambda m, label=label: _report(dict(step=label, detail=m)))
            out.append(trainer.score_map(fold, planes, field) >= receipt['threshold'])
        return out[0], out[1]
    threshold = folds()[fold]['thresholds']['overlap']
    score = fold_map(fold, field)
    return rules.continuity(score, threshold, pitch, **params), score >= threshold


_PROGRESS = [None]


def _report(d):
    if _PROGRESS[0]:
        _PROGRESS[0](d)


def _morph_brief(m):
    return dict(course_um=m['course_um'], pieces=m['pieces'], continuity=m['continuity'],
                interruptions_per_10um=m['interruptions']['per_10um'], thickness_median_nm=m['thickness_nm']['median'])


@lru_cache(maxsize=64)
def _drawn_morphology(field):
    image, truth, pitch = sources.tem_field(field)
    return _morph_brief(morphology.measure(image, truth, pitch))


def _score(kind, fold, fields, params, morph=False):
    """Per-field metrics for rule and control; with morph, measured morphology for rule, control and drawing."""
    on, off, shape = {}, {}, {}
    for f in fields:
        truth, pitch = _truth(f)
        a, b = masks(kind, fold, f, params)
        on[f], off[f] = binary_metrics(a, truth), binary_metrics(b, truth)
        if morph:
            image = sources.tem_field(f)[0]
            shape[f] = dict(rule=_morph_brief(morphology.measure(image, a, pitch)),
                            control=_morph_brief(morphology.measure(image, b, pitch)), drawing=_drawn_morphology(f))
    return on, off, shape


def _interruption_error(shape, groups):
    """Equal-region mean |segmented - drawn| interruptions per 10 um, for rule and control."""
    out = {}
    for side in ('rule', 'control'):
        rows = {f: dict(e=abs((v[side]['interruptions_per_10um'] or 0) - (v['drawing']['interruptions_per_10um'] or 0)))
                for f, v in shape.items()}
        out[side] = round(region_mean(rows, {f: groups[f] for f in rows}, 'e'), 3) if rows else None
    return out


def training(kind, params, progress=None):
    """Per-fold training-field scores, rule against control. No held-out field is read."""
    params = applicable(kind, params)
    per_fold = {}
    _PROGRESS[0] = progress
    try:
        for i, (g, rec) in enumerate(folds().items()):
            _report(dict(step=f'scoring fold {g}', detail=f'{i + 1} of {len(folds())}'))
            per_fold[g] = _fold(kind, g, rec, params)
    finally:
        _PROGRESS[0] = None
    changes = [v['dice_change'] for v in per_fold.values()]
    return dict(header=header(kind, params, 'training'), folds=per_fold,
                mean_dice_change=round(float(np.mean(changes)), 6),
                worst_fold_dice_change=round(float(np.min(changes)), 6))


def _fold(kind, g, rec, params):
    on, off, _ = _score(kind, g, rec['train'], params)
    a, b = _summary(on), _summary(off)
    return dict(rule=a, control=b, dice_change=round(a['dice'] - b['dice'], 6))


def held_out(kind, params):
    """Score every fold's held-out region once: rule on versus control, with measured morphology."""
    params = applicable(kind, params)
    on, off, shape = {}, {}, {}
    for g, rec in folds().items():
        a, b, m = _score(kind, g, rec['test'], params, morph=True)
        on.update(a); off.update(b); shape.update(m)
    groups = _groups()
    regions = {}
    for f in on:
        regions.setdefault(groups[f], []).append(f)
    a, b = _summary(on), _summary(off)
    return dict(header=header(kind, params, 'held_out'), rule_summary=a, control_summary=b,
                dice_change=round(a['dice'] - b['dice'], 6),
                interruption_error=_interruption_error(shape, groups),
                regions={g: dict(rule=_summary({f: on[f] for f in fs}), control=_summary({f: off[f] for f in fs}))
                         for g, fs in sorted(regions.items())},
                fields={f: dict(rule_dice=round(on[f]['dice'], 6), control_dice=round(off[f]['dice'], 6),
                                morphology=shape[f]) for f in sorted(on)})


def evaluate(ledger, rule, bounds):
    """Case path: freeze the rule, then score held-out regions (reusing a prior score of the same digest)."""
    d = freeze(ledger, rule)
    params = applicable(rule['kind'], rule['params'])
    for prior in ledger.all('evaluation'):
        if prior['header']['rule_sha256'] == digest(dict(kind=rule['kind'], params=params)):
            return dict(prior, id=prior['id'], reused=True)
    result = dict(id=ledger.new_id('eval'), rule=rule['id'], frozen_sha256=d, control=bounds['control'],
                  **held_out(rule['kind'], params))
    ledger.put('evaluation', result['id'], result, rule.get('case_id'))
    return result


def uncertainties(short_nm=1000.0):
    """Recurring problems of the existing segmentation, from its predictions only (no drawing is read).

    Each field is segmented by the head that never trained on its region (the control the trials use).
    Reports pieces, short pieces (< short_nm) and their share of the course, and interruptions.
    """
    from scipy import ndimage
    from .. import morphology
    from ..metrics import thin
    out = {}
    for g, rec in folds().items():
        threshold = rec['thresholds']['overlap']
        for f in rec['test']:
            image, _, pitch = sources.tem_field(f)
            mask = fold_map(g, f) >= threshold
            skeleton = thin(mask)
            labels, n = ndimage.label(skeleton, morphology.EIGHT)
            lengths = np.array([morphology._course_nm(labels[sl] == k, pitch)
                                for k, sl in enumerate(ndimage.find_objects(labels), 1)])
            gaps = morphology.gap_sites(skeleton, labels, pitch, morphology.definition()['max_gap_nm'])
            short = lengths[lengths < short_nm]
            course = float(lengths.sum())
            out[f] = dict(region=g, pitch_nm=pitch, course_um=round(course / 1000, 2), pieces=int(n),
                          short_pieces=int(short.size), short_share_of_course=round(float(short.sum()) / course, 4)
                          if course else None, short_median_nm=round(float(np.median(short)), 1) if short.size else None,
                          interruptions=len(gaps), interruptions_per_10um=round(len(gaps) / course * 1e4, 2) if course else None,
                          gap_median_nm=float(np.median([x['length_nm'] for x in gaps])) if gaps else None)
    total_pieces = sum(v['pieces'] for v in out.values())
    return dict(fields=out, short_nm=short_nm,
                recurring=dict(pieces=total_pieces, short_pieces=sum(v['short_pieces'] for v in out.values()),
                               fields_with_more_than_5_interruptions_per_10um=sorted(
                                   f for f, v in out.items() if (v['interruptions_per_10um'] or 0) > 5)),
                source='control segmentation (held-out fold heads); drawings not read')
