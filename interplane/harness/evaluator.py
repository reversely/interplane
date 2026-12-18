"""Independent evaluation. Only the harness calls this; actors never receive held-out drawings.

freeze() records a digest of the rule before anything is scored. Applying a
rule to the segmentation (tracer prior, label rule, flag) and scoring it
against the control (same model, rule off, held-out region fields) is pending.
"""
import hashlib

from .contract import NotAvailable
from .ledger import canonical


def freeze(ledger, rule):
    digest = hashlib.sha256(canonical(rule).encode()).hexdigest()
    ledger.put('frozen', rule['id'], dict(rule=rule['id'], sha256=digest), rule['case_id'])
    ledger.event('harness', 'freeze', dict(rule=rule['id'], sha256=digest), rule['case_id'])
    return digest


def evaluate(ledger, rule, bounds):
    freeze(ledger, rule)
    raise NotAvailable(f'Rule application for kind {rule["kind"]!r} is not built yet; the rule is frozen '
                       f'and will be scored against: {bounds["control"]}')
