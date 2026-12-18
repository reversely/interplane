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
}


def mcp_tools():
    return [dict(name=name, description=desc, inputSchema=schema) for name, (desc, schema) in TOOLS.items()]


def openai_tools():
    return [dict(type='function', function=dict(name=name, description=desc, parameters=schema))
            for name, (desc, schema) in TOOLS.items()]
