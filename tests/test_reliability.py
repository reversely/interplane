"""Reliability of the harness itself: refusals, budgets, progress, one held-out score per digest, run bookkeeping."""
import json

import pytest

from interplane import agentrun
from interplane.harness import Harness, HarnessError, NotAvailable, evaluator
from interplane.harness.ledger import Ledger


def fake_training(calls):
    def training(kind, params, progress=None):
        params = evaluator.applicable(kind, params)
        calls.append((kind, params))
        if progress:
            progress(dict(step='scoring fold T01', detail='1 of 5'))
        change = 0.02 if params.get('min_fragment_nm') else -0.01
        return dict(header=dict(kind=kind, params=params, rule_sha256=evaluator.digest(dict(kind=kind, params=params))),
                    folds={}, mean_dice_change=change, worst_fold_dice_change=change)
    return training


@pytest.fixture
def model(tmp_path, monkeypatch):
    calls, scored = [], []
    monkeypatch.setattr(evaluator, 'training', fake_training(calls))

    def held_out(kind, params):
        scored.append(params)
        h = dict(kind=kind, params=params, rule_sha256=evaluator.digest(dict(kind=kind, params=params)))
        return dict(header=h, dice_change=0.005, rule_summary={}, control_summary={}, regions={}, fields={})
    monkeypatch.setattr(evaluator, 'held_out', held_out)
    h = Harness('model', Ledger(tmp_path / 'l.sqlite'), backend=object())
    h.calls, h.scored = calls, scored
    return h


def test_only_registered_corrections_are_accepted(model):
    with pytest.raises((HarnessError, NotAvailable)):
        model.trial(kind='tracer_prior', params={'bridge_max_nm': 400}, rationale='geometric gap bridging')
    with pytest.raises((HarnessError, NotAvailable)):
        model.trial(kind='retrain', params={'sbf_planes': ['0030']}, rationale='plane without an expert drawing')
    with pytest.raises((HarnessError, NotAvailable)):
        model.trial(kind='tracer_prior', params={'min_fragment_nm': 50000}, rationale='outside the registered range')
    assert model.calls == []
    assert set(model.corrections()['refused']) >= {'gap_bridging', 'held_out_tuning'}


def test_propagated_labels_are_off_by_default():
    assert evaluator.REGISTRY['switches']['propagated_labels']['enabled'] is False


def test_trials_are_budgeted_and_announce_progress(model):
    model.bounds['study']['trials'] = 2
    for floor in (476, 300):
        model.trial(kind='tracer_prior', params={'min_fragment_nm': floor}, rationale='floor from SBF-SEM runs')
    with pytest.raises(HarnessError, match='budget'):
        model.trial(kind='tracer_prior', params={'min_fragment_nm': 200}, rationale='one more than allowed')
    verbs = [e['verb'] for e in model.ledger.feed(0)]
    assert verbs.count('trial_started') == 2 and 'progress' in verbs and verbs.count('trial') == 2
    assert all(e['payload']['kind'] == 'tracer_prior' for e in model.ledger.feed(0) if e['verb'] == 'trial')


def test_rejected_corrections_cannot_reach_held_out(model):
    t = model.trial(kind='tracer_prior', params={'extend_logit': 0.5}, rationale='hysteresis alone')
    with pytest.raises(HarnessError, match='rejected'):
        model.submit_rule(trial=t['id'], rationale='try anyway')
    assert model.scored == []


def test_held_out_is_scored_once_per_digest(model):
    t = model.trial(kind='tracer_prior', params={'min_fragment_nm': 476}, rationale='floor from SBF-SEM runs')
    first = model.submit_rule(trial=t['id'], rationale='worst fold improved')
    again = model.submit_rule(trial=t['id'], rationale='same rule again')
    assert len(model.scored) == 1 and again['reused'] and again['submissions'] == first['submissions']


def test_agent_runs_are_listed_and_only_one_runs_at_a_time(tmp_path, monkeypatch):
    monkeypatch.setattr(agentrun, 'FOLDER', tmp_path)
    (tmp_path / 'run-a.json').write_text(json.dumps(dict(id='run-a', started=1.0, trials=4)))
    assert [r['state'] for r in agentrun.runs()] == ['finished']

    class Busy:
        def poll(self):
            return None
    monkeypatch.setitem(agentrun._active, 'run-b', Busy())
    with pytest.raises(RuntimeError, match='already active'):
        agentrun.start(trials=4)


def test_evaluator_reaches_the_training_module():
    from interplane import training as module
    assert evaluator.trainer is module and callable(evaluator.training)


def test_unexpected_faults_answer_the_call_and_are_recorded(tmp_path, monkeypatch):
    from interplane.harness import mcp_server
    h = Harness('model', Ledger(tmp_path / 'l.sqlite'), backend=object())

    def boom(**kwargs):
        raise KeyError('broken')
    monkeypatch.setattr(h, 'trials', boom)
    reply = mcp_server.handle(h, dict(jsonrpc='2.0', id=7, method='tools/call', params=dict(name='trials', arguments={})))
    assert reply['id'] == 7 and reply['result']['isError'] and 'fault' in reply['result']['content'][0]['text']
    assert [e['verb'] for e in h.ledger.feed(0)] == ['fault']


def test_trials_may_cite_evidence_fields_and_earlier_trials(model):
    model.ledger.put('evidence', 'sbf', dict(id='sbf', fragment_floor={'floor_nm': 476.0}))
    with pytest.raises(HarnessError, match='No evidence'):
        model.trial(kind='tracer_prior', params={'min_fragment_nm': 300}, rationale='unknown citation',
                    evidence=['sbf.nothing'])
    first = model.trial(kind='tracer_prior', params={'min_fragment_nm': 476}, rationale='floor from SBF-SEM runs',
                        evidence=['sbf.fragment_floor'])
    model.trial(kind='tracer_prior', params={'min_fragment_nm': 400}, rationale='a little below the floor',
                evidence=[first['id']])
