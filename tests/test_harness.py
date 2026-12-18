import json

import pytest

from interplane.harness import Harness, HarnessError, NotAvailable
from interplane.harness.ledger import Ledger
from interplane.harness import classes, mcp_server


def profile(sid, cnr=6.0, minima=(0.0,), sep=None, pitch=5.51):
    return dict(id=f'm-{sid}', kind='profile', case_id=None, site=sid, field='T26', pitch_nm=pitch, cnr=cnr,
                dark_minima=len(minima), minima_offsets_nm=list(minima), lamina_separation_nm=sep,
                dip_fwhm_nm=30.0, gap_nm=None)


class Fake:
    def __init__(self, sites):
        self.sites = sites

    def fields(self):
        return {}

    def triage(self, field, cfg):
        return [dict(id=s['site'], field='T26', y=0, x=0, measurements=[s]) for s in self.sites]

    def counterparts(self, site, cls, bounds):
        return [dict(id=f'c{i}', stack='sbf', y=i, x=i) for i in range(5)]

    def step(self, candidate, plane, previous):
        return dict(plane=plane, derived_class='fused', implied_outcome='persists')

    def view(self, *a):
        raise NotAvailable('no data in tests')


@pytest.fixture
def pair(tmp_path):
    sites = [profile('a'), profile('b', cnr=1.0), profile('c', minima=(-60.0, 60.0), sep=120.0),
             profile('d', minima=(-10.0, 10.0), sep=20.0)]
    ledger = Ledger(tmp_path / 'l.sqlite')
    backend = Fake(sites)
    return Harness('model', ledger, backend), Harness('researcher', ledger, backend)


def run_to_matched(h, site='a'):
    h.triage(field='T26')
    c = h.open_case(site=site)['id']
    h.classify(case=c, evidence=[f'm-{site}'])
    ids = [x['id'] for x in h.counterparts(case=c)][:3]
    h.choose_counterparts(case=c, ids=ids)
    return c, ids


def test_derivation_is_measurement_based():
    vocab = Harness.__new__(Harness)
    from interplane.harness.contract import _config
    v = _config()[1]
    assert classes.derive(profile('x'), v)[0] == 'fused'
    assert classes.derive(profile('x', cnr=1.0), v)[0] == 'indeterminate'
    assert classes.derive(profile('x', minima=(-60.0, 60.0), sep=120.0), v)[0] == 'separate'
    assert classes.derive(profile('x', minima=(-10.0, 10.0), sep=20.0), v)[0] == 'unclassified'
    assert classes.derive(profile('x', minima=(-80.0, 0.0, 80.0)), v)[0] == 'multilaminated'


def test_roles_are_enforced(pair):
    model, researcher = pair
    with pytest.raises(HarnessError):
        model.call('answer', consultation='q', choice='x')
    with pytest.raises(HarnessError):
        researcher.call('request', case='c', what='x', why='y')
    with pytest.raises(HarnessError):
        model.view(field='T26', layers=['drawing'])


def test_full_case_order_and_budget(pair):
    model, researcher = pair
    c, ids = run_to_matched(model)
    with pytest.raises(HarnessError):
        model.submit_verdict(case=c, observed=['m-a'], interpretation='too early')
    s = model.step(case=c, counterpart=ids[0], plane='0025')
    with pytest.raises(HarnessError):
        model.step(case=c, counterpart=ids[0], plane='0025')
    with pytest.raises(HarnessError):
        model.record_outcome(case=c, step=s['step'], outcome='splits')     # contradicts measurement
    model.record_outcome(case=c, step=s['step'], outcome='persists')
    with pytest.raises(HarnessError):
        model.submit_verdict(case=c, observed=['m-a'], interpretation='x')  # counterparts 2,3 lack outcomes
    for cp in ids[1:]:
        st = model.step(case=c, counterpart=cp, plane='0026')
        model.record_outcome(case=c, step=st['step'], outcome='persists')
    model.submit_verdict(case=c, observed=[s['measurement']['id']], interpretation='Fused course persists.')
    with pytest.raises(HarnessError):
        model.propose_rule(case=c, kind='tracer_prior', params={'bridge': 'long'})
    out = model.propose_rule(case=c, kind='tracer_prior', params={'bridge_max_nm': 400})
    assert out['evaluation'] is None and 'frozen' in out['pending']
    assert model.ledger.get('frozen', out['case']['rule'])['sha256']
    assert model.ledger.verify()


def test_budget_request_flow(pair):
    model, researcher = pair
    c, ids = run_to_matched(model)
    case = model.ledger.get('case', c)
    case['budget']['steps'] = 1
    model.ledger.put('case', c, case, c)
    model.step(case=c, counterpart=ids[0], plane='0025')
    with pytest.raises(HarnessError, match='budget'):
        model.step(case=c, counterpart=ids[1], plane='0025')
    r = model.request(case=c, what='2 more steps', why='counterparts 2 and 3 unstepped', extra_steps=2)
    with pytest.raises(HarnessError, match='waiting'):
        model.step(case=c, counterpart=ids[1], plane='0025')
    researcher.approve(request=r['waiting_on']['id'])
    model.step(case=c, counterpart=ids[1], plane='0025')


def test_indeterminate_closes_and_discovery_consults(pair):
    model, researcher = pair
    model.triage(field='T26')
    b = model.open_case(site='b')['id']
    assert model.classify(case=b, evidence=['m-b'])['state'] == 'indeterminate'
    d = model.open_case(site='d')['id']
    out = model.classify(case=d, evidence=['m-d'])
    assert out['case']['state'] == 'consulting'
    researcher.answer(consultation=out['waiting_on']['id'], choice='fused', note='laminae too close to resolve')
    assert model.ledger.get('case', d)['cls'] == 'fused'


def test_dispute_becomes_consultation(pair):
    model, researcher = pair
    model.triage(field='T26')
    c = model.open_case(site='c')['id']
    out = model.classify(case=c, evidence=['m-c'], dispute='multilaminated', note='third lamina at 200 nm')
    q = out['waiting_on']
    assert q['options'] == ['separate', 'multilaminated']
    researcher.answer(consultation=q['id'], choice='separate')
    assert model.ledger.get('case', c)['state'] == 'classified'


def test_mcp_lists_only_model_tools_and_reports_contract_errors(pair):
    model, _ = pair
    listed = mcp_server.handle(model, dict(jsonrpc='2.0', id=1, method='tools/list'))
    names = {t['name'] for t in listed['result']['tools']}
    assert 'answer' not in names and 'consult' in names and 'request' in names
    bad = mcp_server.handle(model, dict(jsonrpc='2.0', id=2, method='tools/call',
                                        params=dict(name='open_case', arguments=dict(site='nope'))))
    assert bad['result']['isError'] and 'Contract' in bad['result']['content'][0]['text']
    ok = mcp_server.handle(model, dict(jsonrpc='2.0', id=3, method='tools/call',
                                       params=dict(name='vocabulary', arguments={})))
    assert 'fused' in json.loads(ok['result']['content'][0]['text'])['classes']
