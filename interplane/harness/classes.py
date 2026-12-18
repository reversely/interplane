"""Derive a class from harness measurements using the criteria in config/vocabulary.json.

Membership is computed, not judged: the actor can confirm the derived class or
dispute it, and a dispute becomes a consultation with the researcher.
"""


def _t(vocab, key):
    return vocab['thresholds'][key]['value']


def derive(m, vocab):
    """Return (class, reasons) for one profile measurement."""
    cnr = m.get('cnr')
    if cnr is None:
        return 'indeterminate', ['no contrast measurement']
    if cnr < _t(vocab, 'min_cnr'):
        return 'indeterminate', [f'cnr {cnr:.2f} < {_t(vocab, "min_cnr")}']
    minima = m.get('minima_offsets_nm', [])
    n = m.get('dark_minima', len(minima))
    reasons = [f'cnr {cnr:.2f}', f'{n} dark minima']
    if m.get('gap_nm') and 0 < m['gap_nm'] <= _t(vocab, 'max_gap_nm'):
        return 'discontinuous', reasons + [f'gap {m["gap_nm"]:.0f} nm']
    if n >= 3:
        window = _t(vocab, 'multilamina_window_nm')
        if max(minima) - min(minima) <= window:
            return 'multilaminated', reasons + [f'laminae within {window:.0f} nm']
    if n == 2:
        sep = m.get('lamina_separation_nm') or 0
        need = max(_t(vocab, 'min_separation_nm'), 3 * m['pitch_nm'])
        if sep >= need:
            return 'separate', reasons + [f'separation {sep:.0f} nm >= {need:.0f} nm']
        return 'unclassified', reasons + [f'separation {sep:.0f} nm < {need:.0f} nm']
    if n == 1:
        return 'fused', reasons + [f'dip width {m.get("dip_fwhm_nm", 0):.0f} nm']
    return 'unclassified', reasons


TRANSITIONS = {('fused', 'separate'): 'splits', ('separate', 'fused'): 'merges'}


def outcome(previous, current):
    """Outcome implied by a change of derived class between consecutive planes."""
    if current == 'indeterminate':
        return 'leaves_plane'
    if previous == current:
        return 'persists'
    if current == 'discontinuous':
        return 'interrupts'
    if current in ('thickened', 'multilaminated'):
        return 'thickens'
    return TRANSITIONS.get((previous, current))


def check_rule(kind, params):
    """Rules must be quantitative so the evaluator can apply them."""
    if not isinstance(params, dict) or not params:
        return 'params must be a non-empty object'
    if kind == 'tracer_prior':
        bad = [k for k, v in params.items() if isinstance(v, bool) or not isinstance(v, (int, float))]
        return f'tracer_prior parameters must be numbers: {bad}' if bad else None
    if kind in ('label_rule', 'flag'):
        if not isinstance(params.get('when'), dict) or not params['when']:
            return f'{kind} needs a measurable "when" condition'
        if kind == 'label_rule' and not params.get('label'):
            return 'label_rule needs a "label"'
    return None
