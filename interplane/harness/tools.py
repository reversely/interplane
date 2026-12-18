"""JSON tool schemas for the model's verbs. Runtime-neutral: MCP now, OpenAI-style function calling later."""

S = {'type': 'string'}
IDS = {'type': 'array', 'items': S}


def _obj(props, required=()):
    return {'type': 'object', 'properties': props, 'required': list(required), 'additionalProperties': False}


TOOLS = {
    'vocabulary': ('Classes with their measurable criteria and sources, outcomes, rule kinds and case bounds.', _obj({})),
    'fields': ('List TEM fields and SBF-SEM planes with pixel pitch and shape.', _obj({})),
    'view': ('Native-resolution window (<=1024 px, no resampling) onto a full field as PNG. Layers: image, '
             'segmentation.', _obj({'field': S, 'y': {'type': 'integer'}, 'x': {'type': 'integer'},
                                    'size': {'type': 'integer'},
                                    'layers': {'type': 'array', 'items': {'enum': ['image', 'segmentation']}}},
                                   ['field'])),
    'triage': ('Sites along the segmented membrane of a TEM field, each with a measured normal profile.',
               _obj({'field': S}, ['field'])),
    'open_case': ('Open a bounded case on one triaged site.', _obj({'site': S}, ['site'])),
    'classify': ('Harness derives the class from the cited profile measurement. Confirm by omitting dispute; '
                 'pass dispute=<class> with a note to ask the researcher.',
                 _obj({'case': S, 'evidence': IDS, 'dispute': S, 'note': S}, ['case', 'evidence'])),
    'counterparts': ('Ranked SBF-SEM counterpart candidates for the case class.', _obj({'case': S}, ['case'])),
    'choose_counterparts': ('Choose exactly K candidates.', _obj({'case': S, 'ids': IDS}, ['case', 'ids'])),
    'step': ('Register and track one counterpart on one plane; returns harness measurements.',
             _obj({'case': S, 'counterpart': S, 'plane': S}, ['case', 'counterpart', 'plane'])),
    'record_outcome': ('Record the per-plane outcome (must agree with the measured outcome, or consult).',
                       _obj({'case': S, 'step': S, 'outcome': S, 'flags': IDS}, ['case', 'step', 'outcome'])),
    'submit_verdict': ('Verdict: observed = harness measurement ids; interpretation <= 600 characters.',
                       _obj({'case': S, 'observed': IDS, 'interpretation': S},
                            ['case', 'observed', 'interpretation'])),
    'propose_rule': ('Quantitative rule for the class (tracer_prior numbers, label_rule/flag with a measurable '
                     '"when"). The harness freezes and scores it against the control.',
                     _obj({'case': S, 'kind': {'enum': ['tracer_prior', 'label_rule', 'flag']},
                           'params': {'type': 'object'}}, ['case', 'kind', 'params'])),
    'consult': ('Ask the researcher about a grey or underspecified matter. Pauses the case until answered.',
                _obj({'case': S, 'question': S, 'options': IDS}, ['case', 'question', 'options'])),
    'request': ('Ask the researcher to exceed a budget. Pauses the case.',
                _obj({'case': S, 'what': S, 'why': S, 'extra_steps': {'type': 'integer'}}, ['case', 'what', 'why'])),
    'case': ('Current case record with steps, consultations and requests.', _obj({'case': S}, ['case'])),
    'cases': ('List cases, optionally by state.', _obj({'state': S})),
    'feed': ('Ledger events after a sequence number.', _obj({'since': {'type': 'integer'}})),
    'evidence': ('SBF-SEM 3D evidence: consecutive-plane registration and the run lengths of the drawn basal '
                 'lamina in plane 0031, with the fragment-length floor they imply.', _obj({})),
    'corrections': ('The registry of scientifically documented corrections the harness accepts: kind, parameter, '
                    'allowed values, what it does, citation and the conditions under which it is acceptable. '
                    'Anything not listed is refused.', _obj({})),
    'trial': ('Score one registered correction on TRAINING regions only (five leave-one-region-out folds), '
              'correction against the same pipeline without it. Kinds: tracer_prior {extend_logit 0-5 '
              '(hysteresis), min_fragment_nm 0-20000 (minimum size)}; retrain {sbf_planes: [] or ["0031"]} '
              '(retrain every fold with the expert-drawn SBF-SEM plane added; takes several minutes). '
              'evidence cites what set the values: "sbf", a field such as "sbf.fragment_floor", or an earlier '
              'trial id. Budgeted; every trial is a headed ledger record.',
              _obj({'kind': {'enum': ['tracer_prior', 'retrain']}, 'params': {'type': 'object'}, 'rationale': S,
                    'parent': S, 'evidence': IDS}, ['kind', 'params', 'rationale'])),
    'uncertainties': ('Recurring problems of the existing TEM segmentation, measured from its predictions only: per '
                      'field pieces, short pieces (< 1 um) and their share of the course, interruptions. Citable as '
                      '"uncertainties".', _obj({})),
    'sbf_sites': ('Sites of the expert-drawn membrane in SBF-SEM plane 0031 that can be followed through the '
                  'registered block: gaps (two drawn runs ending within 1 um) and short runs (< 1 um). Lists the '
                  'planes, outcome definitions and the follow budget.', _obj({})),
    'follow': ('Follow one sbf_sites site into one registered SBF-SEM plane (0025-0031). The harness measures '
               'segmented membrane in a corridor around the site and returns the outcome: gap closed / open / '
               'partial / lost, short run present / absent. Budgeted; the id (fol-...) is citable evidence.',
               _obj({'site': S, 'plane': S, 'rationale': S}, ['site', 'plane', 'rationale'])),
    'apply_to_collection': ('Apply a correction already scored held-out to every TEM field of the collection '
                            '(46) and measure interruptions, length and thickness with and without it. Annotated '
                            'fields are in the collection head\'s training data; held-out scores remain the evaluation.',
                            _obj({'trial': S}, ['trial'])),
    'collection': ('Collection measurements recorded so far.', _obj({})),
    'follows': ('Every follow so far with its measurements and outcome.', _obj({})),
    'literature': ('Search public papers (PubMed, arXiv, bioRxiv, medRxiv) through Valency MCP Bond: one '
                   'semantic query of 20-300 characters in plain public language, no local data. Returns up to 8 '
                   'papers. Budgeted; the receipt id (lit-...) can be cited as evidence.',
                   _obj({'query': S, 'rationale': S}, ['query', 'rationale'])),
    'report_discovery': ('Report a pattern the registry cannot correct or explain (for the researcher; changes '
                         'nothing). observation <= 600 characters; evidence = ids of the measurements behind it.',
                         _obj({'observation': S, 'evidence': IDS, 'where': S}, ['observation', 'evidence'])),
    'discoveries': ('Discoveries reported so far.', _obj({})),
    'trials': ('All trials so far with their headers and per-fold training results.', _obj({})),
    'submit_rule': ('Freeze one trial and have the harness score the HELD-OUT regions once against the control. '
                    'Two submissions per study.', _obj({'trial': S, 'rationale': S}, ['trial', 'rationale'])),
    'evaluations': ('Held-out evaluations so far.', _obj({})),
}


def mcp_tools():
    return [dict(name=name, description=desc, inputSchema=schema) for name, (desc, schema) in TOOLS.items()]


def openai_tools():
    return [dict(type='function', function=dict(name=name, description=desc, parameters=schema))
            for name, (desc, schema) in TOOLS.items()]
