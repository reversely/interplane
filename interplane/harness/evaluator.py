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

from .. import heads, rules, sources
from ..metrics import binary_metrics, region_mean
from ..paths import ROOT, RUNS
from .contract import NotAvailable
from .ledger import canonical

APPLICABLE = {'tracer_prior': {'extend_logit', 'min_fragment_nm'}}
LIMITS = {'extend_logit': (0.0, 5.0), 'min_fragment_nm': (0.0, 20000.0)}


def digest(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


def freeze(ledger, rule):
    d = digest(dict(kind=rule['kind'], params=rule['params']))
    ledger.put('frozen', rule['id'], dict(rule=rule['id'], sha256=d), rule.get('case_id'))
    ledger.event('harness', 'freeze', dict(rule=rule['id'], sha256=d), rule.get('case_id'))
    return d


def applicable(kind, params):
    """Return params with defaults, or raise NotAvailable naming what cannot be applied."""
    allowed = APPLICABLE.get(kind, set())
    unknown = set(params) - allowed
    if not allowed or unknown:
        raise NotAvailable(f'The rule is frozen, but parameters {sorted(unknown) or kind} have no application yet '
                           f'(applicable to tracer_prior: {sorted(APPLICABLE["tracer_prior"])})')
    for k, v in params.items():
        lo, hi = LIMITS[k]
        if not lo <= v <= hi:
            raise NotAvailable(f'{k} must lie in [{lo}, {hi}]')
    return {k: float(params.get(k, 0.0)) for k in sorted(allowed)}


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
    return dict(kind=kind, params=params, rule_sha256=digest(dict(kind=kind, params=params)), scope=scope,
                segmentation='joint', commit=_commit(),
                folds={g: dict(model_sha256=r['sha256'], threshold=r['thresholds']['overlap'],
                               fields=r['train'] if scope == 'training' else r['test']) for g, r in f.items()})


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


def _score(fold, fields, params):
    threshold = folds()[fold]['thresholds']['overlap']
    rows = {}
    for f in fields:
        truth, pitch = _truth(f)
        rows[f] = binary_metrics(rules.continuity(fold_map(fold, f), threshold, pitch, **params), truth)
    return rows


def training(kind, params):
    """Per-fold training-field scores, rule against control. No held-out field is read."""
    params = applicable(kind, params)
    per_fold = {}
    for g, rec in folds().items():
        on, off = _score(g, rec['train'], params), _score(g, rec['train'], {})
        a, b = _summary(on), _summary(off)
        per_fold[g] = dict(rule=a, control=b, dice_change=round(a['dice'] - b['dice'], 6))
    changes = [v['dice_change'] for v in per_fold.values()]
    return dict(header=header(kind, params, 'training'), folds=per_fold,
                mean_dice_change=round(float(np.mean(changes)), 6),
                worst_fold_dice_change=round(float(np.min(changes)), 6))


def held_out(kind, params):
    """Score every fold's held-out region once: rule on versus control."""
    params = applicable(kind, params)
    on, off = {}, {}
    for g, rec in folds().items():
        on.update(_score(g, rec['test'], params))
        off.update(_score(g, rec['test'], {}))
    groups = _groups()
    regions = {}
    for f in on:
        regions.setdefault(groups[f], []).append(f)
    a, b = _summary(on), _summary(off)
    return dict(header=header(kind, params, 'held_out'), rule_summary=a, control_summary=b,
                dice_change=round(a['dice'] - b['dice'], 6),
                regions={g: dict(rule=_summary({f: on[f] for f in fs}), control=_summary({f: off[f] for f in fs}))
                         for g, fs in sorted(regions.items())},
                fields={f: dict(rule_dice=round(on[f]['dice'], 6), control_dice=round(off[f]['dice'], 6))
                        for f in sorted(on)})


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
