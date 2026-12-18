"""Role-checked case verbs, lifecycle and budgets (docs/CONTRACT.md sections 3 and 6).

The harness, never the actor, issues measurement ids, enforces order and
budgets, pauses cases for consultation and hands proposed rules to the
evaluator. Science backends supply measurements; see backends.py.
"""
import json
import re
from functools import lru_cache

from ..paths import ROOT, STATE
from . import classes as derivation
from .ledger import Ledger

RESEARCHER, MODEL = 'researcher', 'model'
CASE_VERBS = {'fields', 'view', 'triage', 'open_case', 'classify', 'counterparts', 'choose_counterparts',
              'step', 'record_outcome', 'submit_verdict', 'propose_rule', 'consult', 'case', 'cases',
              'vocabulary', 'feed'}
# Study verbs: the 3D evidence, headed training trials (hill climbing) and one frozen held-out score per rule.
STUDY_VERBS = {'corrections', 'evidence', 'trial', 'trials', 'submit_rule', 'evaluations', 'literature',
               'report_discovery', 'discoveries', 'uncertainties', 'sbf_sites', 'follow',
               'follows', 'apply_to_collection', 'collection'}
ROLE_VERBS = {
    MODEL: CASE_VERBS | STUDY_VERBS | {'request'},
    RESEARCHER: CASE_VERBS | STUDY_VERBS | {'answer', 'approve', 'decline', 'accept_term', 'close_finding', 'findings', 'inbox'},
}
# state -> verbs that may move a case forward from it
NEXT = {
    'open': {'classify'},
    'classified': {'counterparts', 'choose_counterparts'},
    'matched': {'step'},
    'stepping': {'step', 'record_outcome', 'submit_verdict'},
    'verdict': {'propose_rule'},
}
ANYTIME = {'consult', 'request', 'case'}
TERMINAL = {'evaluated', 'closed', 'exhausted', 'indeterminate'}


class HarnessError(Exception):
    """The call broke the contract (role, order, vocabulary, budget or schema)."""


class NotAvailable(HarnessError):
    """The verb is part of the contract, but its science backend is not built yet."""


@lru_cache(maxsize=1)
def _config():
    return (json.loads((ROOT / 'config' / 'harness.json').read_text(encoding='utf-8')),
            json.loads((ROOT / 'config' / 'vocabulary.json').read_text(encoding='utf-8')))


PRIVATE = re.compile(r'\b(T\d{2}|00[23]\d|gap-\d+|short-\d+|(fol|lit|trial|rule|eval|disc)-[0-9a-f]+|nomad|nxs)\b', re.I)


class Harness:
    search = None                                    # literature search; None means Valency (tests inject one)

    def __init__(self, actor, ledger=None, backend=None):
        if actor not in ROLE_VERBS:
            raise HarnessError(f'Unknown role {actor!r}')
        self.actor = actor
        self.bounds, self.vocab = _config()
        self.ledger = ledger or Ledger(STATE / 'harness' / f"{self.bounds['study']['id']}.sqlite")
        if backend is None:
            from .backends import Backend
            backend = Backend()
        self.backend = backend

    # ------------------------------------------------------------ dispatch
    def call(self, verb, **kwargs):
        if verb not in ROLE_VERBS[self.actor]:
            raise HarnessError(f'{self.actor} may not call {verb}')
        return getattr(self, verb)(**kwargs)

    def _allowed(self, verb):
        if verb not in ROLE_VERBS[self.actor]:
            raise HarnessError(f'{self.actor} may not call {verb}')

    def _case(self, case_id, verb):
        case = self.ledger.get('case', case_id)
        if case is None:
            raise HarnessError(f'No case {case_id}')
        if case['state'] in TERMINAL:
            raise HarnessError(f'Case {case_id} is {case["state"]}')
        if case['state'] == 'consulting' and verb not in {'case'}:
            raise HarnessError(f'Case {case_id} is waiting for the researcher ({case["waiting_on"]})')
        if verb not in ANYTIME and verb not in NEXT.get(case['state'], set()):
            raise HarnessError(f'{verb} is not allowed while the case is {case["state"]}; '
                               f'next: {sorted(NEXT.get(case["state"], set()))}')
        return case

    def _save(self, case, verb, payload):
        self.ledger.put('case', case['id'], case, case['id'])
        self.ledger.event(self.actor, verb, payload, case['id'])
        return case

    def _measurement(self, case_id, kind, data):
        mid = self.ledger.new_id('m')
        record = dict(id=mid, kind=kind, case_id=case_id, **data)
        self.ledger.put('measurement', mid, record, case_id)
        return record

    def classes(self):
        accepted = {t['name']: t for t in self.ledger.all('term')}
        return {**self.vocab['classes'], **accepted}

    # ------------------------------------------------------------ observe
    def fields(self):
        self._allowed('fields')
        return self.backend.fields()

    def view(self, field, y=0, x=0, size=1024, layers=('image',)):
        self._allowed('view')
        if 'drawing' in layers and self.actor != RESEARCHER:
            raise HarnessError('Drawings are evaluator-only for the model')
        return self.backend.view(field, y, x, size, tuple(layers))

    def triage(self, field):
        self._allowed('triage')
        sites = self.backend.triage(field, self.bounds['triage'])
        for s in sites:
            self.ledger.put('site', s['id'], s)
            for m in s.get('measurements', []):
                self.ledger.put('measurement', m['id'], m)
        self.ledger.event(self.actor, 'triage', dict(field=field, sites=[s['id'] for s in sites]))
        return sites

    def vocabulary(self):
        self._allowed('vocabulary')
        return dict(classes=self.classes(), outcomes=self.vocab['outcomes'],
                    imaging_flags=self.vocab['imaging_flags'], references=self.vocab['references'],
                    status=self.vocab['status'], bounds={k: v for k, v in self.bounds.items() if k != 'status'})

    # ------------------------------------------------------------ study verbs
    def evidence(self):
        """SBF-SEM 3D measurements that bound rule parameters (registration, membrane run lengths)."""
        self._allowed('evidence')
        from .. import sbf
        record = self.ledger.get('evidence', 'sbf')
        if record is None:
            budget = self.bounds['study']['fragment_length_budget']
            record = dict(id='sbf', registration=sbf.registration(), fragment_floor=sbf.fragment_floor(budget),
                          method='Translation-only phase correlation on 8x-binned, flattened planes (estimation '
                                 'only); run lengths from the thinned 0031 drawing at 7 nm.')
            self.ledger.put('evidence', 'sbf', record)
            self.ledger.event('harness', 'evidence', dict(id='sbf', floor_nm=record['fragment_floor']['floor_nm']))
        return record

    def corrections(self):
        """The registry of documented corrections; the harness refuses anything else."""
        self._allowed('corrections')
        from . import evaluator
        r = evaluator.REGISTRY
        return dict(corrections=r['corrections'], switches=r['switches'], refused=r['refused'])

    def trial(self, kind, params, rationale, parent=None, evidence=()):
        """Score a candidate rule on training fields only. Every trial is a headed ledger record."""
        self._allowed('trial')
        from . import evaluator
        done = self.ledger.all('trial')
        budget = self.bounds['study']['trials']
        if len(done) >= budget:
            raise HarnessError(f'Trial budget of {budget} is spent; request more from the researcher')
        if not isinstance(rationale, str) or not 10 <= len(rationale) <= 400:
            raise HarnessError('Give a rationale of 10-400 characters')
        if parent is not None and self.ledger.get('trial', parent) is None:
            raise HarnessError(f'No trial {parent}')
        for e in evidence:                            # evidence id, id.field, or an earlier trial
            if any(self.ledger.get(kind, e.split('#')[0]) is not None for kind in ('trial', 'literature', 'measurement')):
                continue
            record = self.ledger.get('evidence', e.split('.')[0])
            if record is None or ('.' in e and e.split('.', 1)[1] not in record):
                raise HarnessError(f'No evidence {e}; cite "sbf", a field such as "sbf.fragment_floor", or a trial, literature, uncertainties or follow id')
        problem = derivation.check_rule(kind, params)
        if problem:
            raise HarnessError(problem)
        number = len(done) + 1
        self.ledger.event(self.actor, 'trial_started', dict(number=number, kind=kind, params=params, rationale=rationale))
        scored = evaluator.training(kind, params, progress=lambda d: self.ledger.event('harness', 'progress',
                                                                                      dict(d, trial=number)))
        record = dict(id=self.ledger.new_id('trial'), number=len(done) + 1, actor=self.actor, rationale=rationale,
                      parent=parent, evidence=list(evidence), budget=dict(used=len(done) + 1, of=budget), **scored)
        self.ledger.put('trial', record['id'], record)
        self.ledger.event(self.actor, 'trial', dict(trial=record['id'], kind=kind, params=scored['header']['params'],
                                                    mean_dice_change=record['mean_dice_change']))
        return record

    def trials(self):
        self._allowed('trials')
        return sorted(self.ledger.all('trial'), key=lambda t: t['number'])

    def submit_rule(self, trial, rationale):
        """Freeze a trial's rule and score the held-out regions once (same digest is never rescored)."""
        self._allowed('submit_rule')
        from . import evaluator
        t = self.ledger.get('trial', trial)
        if t is None:
            raise HarnessError(f'No trial {trial}')
        h = t['header']
        spent = len(self.ledger.all('evaluation'))
        limit = self.bounds['study']['held_out_submissions']
        for prior in self.ledger.all('evaluation'):
            if prior['header']['rule_sha256'] == h['rule_sha256']:
                self.ledger.event(self.actor, 'submit_rule', dict(trial=trial, reused=prior['id']))
                return dict(prior, reused=True, submissions=dict(used=spent, of=limit),
                            note='This rule digest was already scored; the stored score is returned and no '
                                 'submission is spent.')
        if spent >= limit:
            raise HarnessError('Held-out submissions are spent; the researcher must approve another')
        if t['worst_fold_dice_change'] <= 0:
            raise HarnessError(f"Trial {t['number']} was rejected on training (worst fold "
                               f"{100 * t['worst_fold_dice_change']:+.2f} pp); only kept corrections are scored held-out")
        rule = dict(id=self.ledger.new_id('rule'), case_id=None, kind=h['kind'], params=h['params'],
                    trial=trial, rationale=rationale, actor=self.actor)
        self.ledger.put('rule', rule['id'], rule)
        result = evaluator.evaluate(self.ledger, rule, self.bounds)
        result.update(trial=trial, training_mean_dice_change=t['mean_dice_change'],
                      submissions=dict(used=spent + 1, of=limit))
        self.ledger.put('evaluation', result['id'], result)
        self.ledger.event('harness', 'evaluated', dict(rule=rule['id'], evaluation=result['id'],
                                                       dice_change=result['dice_change']))
        return result

    def evaluations(self):
        self._allowed('evaluations')
        return self.ledger.all('evaluation')

    # ------------------------------------------------------------ case verbs
    def literature(self, query, rationale):
        """Search public papers through Valency MCP Bond. Budgeted; each search is a citable receipt."""
        self._allowed('literature')
        budget = self.bounds['study']['literature_searches']
        done = self.ledger.all('literature')
        query = ' '.join(str(query).split())
        if not 20 <= len(query) <= 300:
            raise HarnessError('A literature query is 20-300 characters of plain public language')
        if not rationale or len(rationale) > 400:
            raise HarnessError('Give a rationale of at most 400 characters')
        if PRIVATE.search(query):                            # the data are unpublished: nothing local leaves
            raise HarnessError('Literature queries go to an outside service: remove field, plane, site and record ids')
        if len(done) >= budget:
            raise HarnessError(f'Literature budget of {budget} searches is spent')
        if any(r['query'] == query for r in done):
            raise HarnessError('This query was already searched; cite its receipt')
        from .. import literature as lit
        try:
            papers = (self.search or lit.search)(query, 8)
        except Exception as e:                               # not charged: nothing was returned
            raise HarnessError(f'Literature search unavailable ({str(e)[:160]})') from None
        rid = self.ledger.new_id('lit')
        record = dict(id=rid, provider='Valency MCP Bond', query=query, rationale=rationale, actor=self.actor,
                      papers=papers, budget=dict(used=len(done) + 1, of=budget))
        self.ledger.put('literature', rid, record)
        self.ledger.event(self.actor, 'literature', dict(id=rid, query=query, papers=len(papers)))
        return record

    def apply_to_collection(self, trial):
        """Apply a correction already scored held-out to all TEM fields and measure each (once per digest)."""
        self._allowed('apply_to_collection')
        from .. import collection
        t = self.ledger.get('trial', trial)
        if t is None:
            raise HarnessError(f'No trial {trial}')
        digest = t['header']['rule_sha256']
        if not any(e['header']['rule_sha256'] == digest for e in self.ledger.all('evaluation')):
            raise HarnessError('Only a correction already frozen and scored held-out (submit_rule) is applied')
        if t['header']['kind'] != 'tracer_prior':
            raise HarnessError('Only post-processing corrections can be applied to the collection')
        for prior in self.ledger.all('collection'):
            if prior['rule_sha256'] == digest:
                return prior
        result = collection.apply(t['header']['params'],
                                  progress=lambda d: self.ledger.event('harness', 'progress', d))
        rid = self.ledger.new_id('coll')
        record = dict(id=rid, trial=trial, rule_sha256=digest, **result)
        self.ledger.put('collection', rid, record)
        self.ledger.event('harness', 'collection', dict(id=rid, trial=trial, fields=len(result['fields'])))
        return record

    def collection(self):
        self._allowed('collection')
        return self.ledger.all('collection')

    def uncertainties(self):
        """Recurring problems of the existing TEM segmentation, measured from its predictions (computed once)."""
        self._allowed('uncertainties')
        from . import evaluator
        record = self.ledger.get('measurement', 'uncertainties')
        if record is None:
            record = dict(id='uncertainties', kind='uncertainties', **evaluator.uncertainties())
            self.ledger.put('measurement', 'uncertainties', record)
            self.ledger.event('harness', 'uncertainties', dict(id='uncertainties', **record['recurring']))
        return record

    def sbf_sites(self):
        """Gaps and short runs of the expert-drawn membrane in SBF-SEM plane 0031, which follow() can track."""
        self._allowed('sbf_sites')
        from .. import navigate
        return dict(navigate.summary(), budget=dict(follows=self.bounds['study']['follows'],
                                                     used=len(self.ledger.all('follow'))))

    def follow(self, site, plane, rationale):
        """Take one drawn-plane site into one registered SBF-SEM plane; the harness measures and derives the outcome."""
        self._allowed('follow')
        from .. import navigate
        budget = self.bounds['study']['follows']
        done = self.ledger.all('follow')
        if not rationale or len(rationale) > 300:
            raise HarnessError('Give a rationale of at most 300 characters')
        try:
            navigate.site(site)
        except KeyError:
            raise HarnessError(f'No site {site}; call sbf_sites') from None
        if plane not in navigate.sources.SBF_PLANES:
            raise HarnessError(f'Plane must be one of {list(navigate.sources.SBF_PLANES)}')
        if any(f['site'] == site and f['plane'] == plane for f in done):
            raise HarnessError(f'{site} was already followed into plane {plane}')
        if len(done) >= budget:
            raise HarnessError(f'Follow budget of {budget} is spent')
        result = navigate.follow(site, plane)
        rid = self.ledger.new_id('fol')
        record = dict(id=rid, rationale=rationale, actor=self.actor, **result)
        self.ledger.put('follow', rid, record)
        self.ledger.put('measurement', rid, dict(record, kind='follow'))
        self.ledger.event(self.actor, 'follow', dict(id=rid, site=site, plane=plane, outcome=result['outcome']))
        return record

    def follows(self):
        self._allowed('follows')
        return self.ledger.all('follow')

    def report_discovery(self, observation, evidence, where=''):
        """Record a pattern the registry and vocabulary cannot explain, for the researcher. Changes nothing."""
        self._allowed('report_discovery')
        budget = self.bounds['study']['discoveries']
        done = self.ledger.all('discovery')
        if not observation or len(observation) > 600:
            raise HarnessError('Describe the observation in at most 600 characters')
        if not evidence:
            raise HarnessError('Cite the measurements behind it: evidence fields, trials, sites, follows or literature')
        for e in evidence:
            head = e.split('.')[0].split('#')[0]
            if not any(self.ledger.get(kind, head) is not None
                       for kind in ('evidence', 'trial', 'literature', 'measurement', 'evaluation', 'site')):
                raise HarnessError(f'Unknown evidence {e}')
        if len(done) >= budget:
            raise HarnessError(f'Discovery budget of {budget} reports is spent')
        rid = self.ledger.new_id('disc')
        record = dict(id=rid, observation=observation, evidence=list(evidence), where=where,
                      reported_by=self.actor, status='open')
        self.ledger.put('discovery', rid, record)
        self.ledger.event(self.actor, 'discovery', dict(id=rid, where=where, observation=observation[:160]))
        return record

    def discoveries(self):
        self._allowed('discoveries')
        return self.ledger.all('discovery')

    def open_case(self, site):
        self._allowed('open_case')
        record = self.ledger.get('site', site)
        if record is None:
            raise HarnessError(f'No site {site}; call triage first')
        if any(c['site'] == site and c['state'] not in TERMINAL for c in self.ledger.all('case')):
            raise HarnessError(f'Site {site} already has an open case')
        case = dict(id=self.ledger.new_id('case'), site=site, field=record['field'], state='open',
                    opened_by=self.actor, cls=None, flags=[], counterparts=[], steps=[],
                    budget=dict(steps=self.bounds['steps_per_case'], used=0), waiting_on=None, paused_from=None)
        return self._save(case, 'open_case', dict(site=site))

    def classify(self, case, evidence, dispute=None, note=''):
        """The harness derives the class from the cited profile; the actor confirms or disputes it."""
        self._allowed('classify')
        c = self._case(case, 'classify')
        self._cite(c, evidence)
        profiles = [self.ledger.get('measurement', m) for m in evidence]
        profiles = [m for m in profiles if m['kind'] == 'profile']
        if not profiles:
            raise HarnessError('Cite the site profile measurement')
        derived, reasons = derivation.derive(profiles[0], self.vocab)
        flags = ['low_contrast'] if derived != 'indeterminate' and profiles[0]['cnr'] < 2 * \
            self.vocab['thresholds']['min_cnr']['value'] else []
        c.update(cls=derived, derived=dict(cls=derived, reasons=reasons), flags=flags, evidence=list(evidence))
        payload = dict(derived=derived, reasons=reasons, flags=flags, dispute=dispute, note=note)
        if derived == 'indeterminate':
            c['state'] = 'indeterminate'
            return self._save(c, 'classify', payload)
        c['state'] = 'classified'
        self._save(c, 'classify', payload)
        if dispute is not None:
            if dispute not in self.classes():
                raise HarnessError(f'{dispute!r} is not in the vocabulary')
            if dispute != derived:
                return self._pause(c, 'consult', self._consultation(
                    c, f'Derived class {derived} ({"; ".join(reasons)}); {self.actor} disputes it as {dispute}: '
                       f'{note}', [derived, dispute]))
        if derived in ('unclassified',):
            return self._pause(c, 'consultation', self._consultation(
                c, f'Discovery: above the noise floor but no criterion matched ({"; ".join(reasons)}). '
                   'Assign a class or accept a new term with a measurable criterion.',
                sorted(k for k in self.classes() if k not in ('unclassified', 'indeterminate')), auto=True))
        return dict(case=c, derived=derived, reasons=reasons)

    def counterparts(self, case):
        self._allowed('counterparts')
        c = self._case(case, 'counterparts')
        site = self.ledger.get('site', c['site'])
        candidates = self.backend.counterparts(site, c['cls'], self.bounds)
        for cand in candidates:
            self.ledger.put('candidate', cand['id'], dict(cand, case_id=c['id']), c['id'])
        self.ledger.event(self.actor, 'counterparts', dict(candidates=[x['id'] for x in candidates]), c['id'])
        return candidates

    def choose_counterparts(self, case, ids):
        self._allowed('choose_counterparts')
        c = self._case(case, 'choose_counterparts')
        k = self.bounds['counterparts_k']
        if len(ids) != k or len(set(ids)) != k:
            raise HarnessError(f'Choose exactly {k} distinct counterparts')
        offered = {x['id'] for x in self.ledger.all('candidate', c['id'])}
        if not set(ids) <= offered:
            raise HarnessError('Counterparts must come from the ranked candidates for this case')
        c.update(counterparts=list(ids), state='matched')
        return self._save(c, 'choose_counterparts', dict(ids=ids))

    def step(self, case, counterpart, plane):
        self._allowed('step')
        c = self._case(case, 'step')
        if counterpart not in c['counterparts']:
            raise HarnessError('Unknown counterpart for this case')
        if plane not in self.bounds['planes']:
            raise HarnessError(f'Plane must be one of {self.bounds["planes"]}')
        if any(s['counterpart'] == counterpart and s['plane'] == plane for s in self.ledger.all('step', c['id'])):
            raise HarnessError('This counterpart and plane were already stepped')
        if c['budget']['used'] >= c['budget']['steps']:
            raise HarnessError('Step budget spent: call request to ask the researcher for more')
        result = self.backend.step(self.ledger.get('candidate', counterpart), plane, self.ledger.all('step', c['id']))
        m = self._measurement(c['id'], 'step', result)
        sid = self.ledger.new_id('step')
        self.ledger.put('step', sid, dict(id=sid, counterpart=counterpart, plane=plane, measurement=m['id'],
                                          outcome=None), c['id'])
        c['steps'].append(sid)
        c['budget']['used'] += 1
        c['state'] = 'stepping'
        self._save(c, 'step', dict(step=sid, counterpart=counterpart, plane=plane, measurement=m['id']))
        return dict(step=sid, measurement=m)

    def record_outcome(self, case, step, outcome, flags=()):
        self._allowed('record_outcome')
        c = self._case(case, 'record_outcome')
        s = self.ledger.get('step', step)
        if s is None or step not in c['steps']:
            raise HarnessError('Unknown step for this case')
        if outcome not in self.vocab['outcomes']:
            raise HarnessError(f'{outcome!r} is not an outcome {sorted(self.vocab["outcomes"])}')
        implied = self.ledger.get('measurement', s['measurement']).get('implied_outcome')
        if implied and implied != outcome:
            raise HarnessError(f'The measurements imply {implied!r}; consult the researcher to dispute it')
        s.update(outcome=outcome, flags=list(flags))
        self.ledger.put('step', step, s, c['id'])
        return self._save(c, 'record_outcome', dict(step=step, outcome=outcome, flags=list(flags)))

    def submit_verdict(self, case, observed, interpretation):
        self._allowed('submit_verdict')
        c = self._case(case, 'submit_verdict')
        steps = self.ledger.all('step', c['id'])
        missing = [cp for cp in c['counterparts'] if not any(s['counterpart'] == cp and s['outcome'] for s in steps)]
        if missing:
            raise HarnessError(f'Record at least one outcome for every counterpart; missing {missing}')
        if len(interpretation) > self.bounds['interpretation_max_chars']:
            raise HarnessError(f'Interpretation exceeds {self.bounds["interpretation_max_chars"]} characters')
        self._cite(c, observed)
        c.update(verdict=dict(observed=list(observed), interpretation=interpretation), state='verdict')
        return self._save(c, 'submit_verdict', c['verdict'])

    def propose_rule(self, case, kind, params):
        self._allowed('propose_rule')
        c = self._case(case, 'propose_rule')
        if kind not in self.bounds['rule_kinds']:
            raise HarnessError(f'Rule kind must be one of {self.bounds["rule_kinds"]}')
        problem = derivation.check_rule(kind, params)
        if problem:
            raise HarnessError(problem)
        rule = dict(id=self.ledger.new_id('rule'), case_id=c['id'], cls=c['cls'], kind=kind, params=params)
        self.ledger.put('rule', rule['id'], rule, c['id'])
        c.update(rule=rule['id'], state='proposed')
        self._save(c, 'propose_rule', rule)
        from . import evaluator
        try:
            result = evaluator.evaluate(self.ledger, rule, self.bounds)
        except NotAvailable as missing:
            self.ledger.event('harness', 'evaluation_pending', dict(rule=rule['id'], reason=str(missing)), c['id'])
            return dict(case=c, evaluation=None, pending=str(missing))
        c['state'] = 'evaluated'
        c['evaluation'] = result['id']
        self.ledger.put('case', c['id'], c, c['id'])
        self.ledger.event('harness', 'evaluated', dict(rule=rule['id'], evaluation=result['id']), c['id'])
        return dict(case=c, evaluation=result)

    # ------------------------------------------------------------ consultation
    def _consultation(self, c, question, options, auto=False):
        if not 2 <= len(options) <= 12:
            raise HarnessError('Offer between 2 and 12 options')
        q = dict(id=self.ledger.new_id('q'), case_id=c['id'], question=question, options=list(options),
                 asked_by='harness' if auto else self.actor, answer=None, note=None)
        self.ledger.put('consultation', q['id'], q, c['id'])
        return q

    def _pause(self, c, kind, item):
        c.update(paused_from=c['state'], state='consulting', waiting_on=item['id'])
        self._save(c, kind, item)
        return dict(case=c, waiting_on=item)

    def consult(self, case, question, options):
        self._allowed('consult')
        c = self._case(case, 'consult')
        return self._pause(c, 'consult', self._consultation(c, question, options))

    def request(self, case, what, why, extra_steps=0):
        self._allowed('request')
        c = self._case(case, 'request')
        r = dict(id=self.ledger.new_id('r'), case_id=c['id'], what=what, why=why,
                 extra_steps=int(extra_steps), decision=None)
        self.ledger.put('request', r['id'], r, c['id'])
        return self._pause(c, 'request', r)

    def _resume(self, case_id, item_id, verb, payload):
        c = self.ledger.get('case', case_id)
        if c['state'] != 'consulting' or c['waiting_on'] != item_id:
            raise HarnessError('That case is not waiting on this item')
        c.update(state=c['paused_from'], paused_from=None, waiting_on=None)
        return self._save(c, verb, payload)

    def answer(self, consultation, choice, note=''):
        self._allowed('answer')
        q = self.ledger.get('consultation', consultation)
        if q is None or q['answer'] is not None:
            raise HarnessError('No open consultation with that id')
        if choice not in q['options']:
            raise HarnessError(f'Choose one of {q["options"]}')
        q.update(answer=choice, note=note)
        self.ledger.put('consultation', q['id'], q, q['case_id'])
        c = self._resume(q['case_id'], q['id'], 'answer', dict(consultation=q['id'], choice=choice, note=note))
        if q['asked_by'] == 'harness' and choice in self.classes():      # discovery resolved
            c['cls'] = choice
            self._save(c, 'reclassify', dict(cls=choice, by='researcher'))
        elif choice in self.classes() and c.get('cls') != choice:          # dispute resolved
            c['cls'] = choice
            self._save(c, 'reclassify', dict(cls=choice, by='researcher', overrides=c['derived']))
        return dict(case=c, consultation=q)

    def approve(self, request, note=''):
        return self._decide(request, True, note)

    def decline(self, request, note=''):
        return self._decide(request, False, note)

    def _decide(self, request, ok, note):
        self._allowed('approve' if ok else 'decline')
        r = self.ledger.get('request', request)
        if r is None or r['decision'] is not None:
            raise HarnessError('No open request with that id')
        r.update(decision='approved' if ok else 'declined', note=note)
        self.ledger.put('request', r['id'], r, r['case_id'])
        c = self._resume(r['case_id'], r['id'], 'approve' if ok else 'decline', dict(request=r['id'], note=note))
        if ok:
            c['budget']['steps'] += r['extra_steps']
        elif c['budget']['used'] >= c['budget']['steps'] and c['state'] in ('matched', 'stepping'):
            c['state'] = 'exhausted'
        return self._save(c, 'budget', c['budget'])

    def accept_term(self, name, definition, source):
        self._allowed('accept_term')
        if name in self.classes():
            raise HarnessError(f'{name} already exists')
        term = dict(name=name, definition=definition, source=source, accepted_by=RESEARCHER)
        self.ledger.put('term', name, term)
        self.ledger.event(self.actor, 'accept_term', term)
        return term

    def close_finding(self, cls, status, note=''):
        self._allowed('close_finding')
        if status not in ('accepted', 'rejected', 'open'):
            raise HarnessError('status must be accepted, rejected or open')
        f = dict(cls=cls, status=status, note=note,
                 evaluations=[e['id'] for e in self.ledger.all('evaluation') if e.get('cls') == cls])
        self.ledger.put('finding', cls, f)
        self.ledger.event(self.actor, 'close_finding', f)
        return f

    # ------------------------------------------------------------ read
    def case(self, case):
        self._allowed('case')
        c = self.ledger.get('case', case)
        if c is None:
            raise HarnessError(f'No case {case}')
        return dict(case=c, steps=self.ledger.all('step', case),
                    consultations=self.ledger.all('consultation', case), requests=self.ledger.all('request', case))

    def cases(self, state=None):
        self._allowed('cases')
        return [c for c in self.ledger.all('case') if state is None or c['state'] == state]

    def inbox(self):
        self._allowed('inbox')
        return dict(consultations=[q for q in self.ledger.all('consultation') if q['answer'] is None],
                    requests=[r for r in self.ledger.all('request') if r['decision'] is None],
                    discoveries=[d for d in self.ledger.all('discovery') if d['status'] == 'open'])

    def findings(self):
        self._allowed('findings')
        return self.ledger.all('finding')

    def feed(self, since=0):
        self._allowed('feed')
        return self.ledger.feed(since)

    def _cite(self, c, ids):
        if not ids:
            raise HarnessError('Cite at least one harness-issued measurement id')
        for mid in ids:
            m = self.ledger.get('measurement', mid)
            if m is None:
                raise HarnessError(f'Unknown measurement {mid}')
            if m.get('case_id') not in (None, c['id']) and m.get('site') != c['site']:
                raise HarnessError(f'Measurement {mid} belongs to another case')
