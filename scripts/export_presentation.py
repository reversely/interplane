"""Snapshot one recorded study into web/presentation/data/harness.json for the presentation.

    uv run python scripts/export_presentation.py [--study registry-4]

The presentation types no harness numbers by hand. This copies the study's ledger records
verbatim (evidence, trials, frozen rule, held-out evaluation, the main ledger events) and the
run's own result line (model, turns, time, cost, final report), with the ledger head hash.
"""
import argparse
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'web' / 'presentation' / 'data' / 'harness.json'
SHOWN = {'evidence', 'trial_started', 'trial', 'freeze', 'evaluated'}


def text(s):
    # Some agent rationales were stored with a lost micro sign ("98 \ufffdm"); show it as µ.
    return s.replace('\ufffd', 'µ') if isinstance(s, str) else s


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--study', default='registry-4')
    study = p.parse_args().study
    db = sqlite3.connect(f"file:{ROOT / '.state' / 'harness' / (study + '.sqlite')}?mode=ro", uri=True)
    records = {}
    for kind, rid, data in db.execute('select kind, id, data from records'):
        records.setdefault(kind, {})[rid] = json.loads(data)
    events = [dict(seq=s, actor=a, verb=v, payload=json.loads(pl), hash=h)
              for s, a, v, pl, h in db.execute('select seq, actor, verb, payload, hash from events order by seq')]
    (ev,) = records['evaluation'].values()
    rule = records['rule'][ev['rule']]
    trials = sorted(records['trial'].values(), key=lambda t: t['number'])

    runs = sorted((ROOT / '.state' / 'runs' / 'agent' / study).glob('run-*.jsonl'))
    result = [json.loads(line) for line in runs[-1].read_text(encoding='utf-8').splitlines()
              if '"type":"result"' in line][-1]
    model = next(iter(result.get('modelUsage') or result.get('model_usage_since_last_result') or {}), None)

    out = dict(
        study=study,
        source=dict(ledger_head=events[-1]['hash'], run=runs[-1].stem),
        run=dict(model=model, turns=result.get('num_turns'), seconds=round(result.get('duration_ms', 0) / 1000),
                 cost_usd=result.get('total_cost_usd'), report=text(result.get('result'))),
        evidence=records['evidence']['sbf'],
        trials=[dict(id=t['id'], number=t['number'], kind=t['header']['kind'], params=t['header']['params'],
                     rationale=text(t['rationale']), mean_dice_change=t['mean_dice_change'],
                     worst_fold_dice_change=t['worst_fold_dice_change']) for t in trials],
        rule=dict(id=rule['id'], trial=rule['trial'], params=rule['params'],
                  sha256=records['frozen'][rule['id']]['sha256']),
        evaluation=dict(id=ev['id'], control=ev['control'], control_summary=ev['control_summary'],
                        rule_summary=ev['rule_summary'], dice_change=ev['dice_change'],
                        interruption_error=ev['interruption_error'], regions=ev['regions'],
                        region_fields={g: f['fields'] for g, f in ev['header']['folds'].items()},
                        fields=ev['fields']),
        events=[e for e in events if e['verb'] in SHOWN])
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')
    print(f'wrote {OUT.relative_to(ROOT)}: {study}, {runs[-1].stem}, ledger head {out["source"]["ledger_head"][:12]}')


if __name__ == '__main__':
    main()
