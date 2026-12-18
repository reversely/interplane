"""interplane command line: fetch sources, encode tokens, reproduce or refit the TEM heads."""
import argparse
import json
import sys
import time

from . import benchmark, encoder, sources


def _fetch(args):
    print('verified encoder', encoder.ensure_weights(), flush=True)
    fields = list(sources.manifest()['fields']) if args.fields == ['all'] else args.fields
    for f in fields:
        sources.tem_field(f, fetch=True)
        print('verified TEM', f, flush=True)
    if args.sbf:
        for name in sources.SBF_FILES:
            sources.sbf_plane(name, fetch=True)
            print('verified SBF-SEM', name, flush=True)


def _encode(args):
    fields = sorted(sources.marked()) if args.fields == ['marked'] else args.fields
    for f in fields:
        image = sources.sbf_plane(f) if f in sources.SBF_PLANES else sources.tem_field(f)[0]
        started = time.monotonic()
        key = encoder.extract(image, progress=lambda i, n: (i % 50 == 0 or i == n) and
                              print(f'{f}: {i}/{n} tiles, {time.monotonic() - started:.0f}s', flush=True))
        print(f'{f}: tokens {key}', flush=True)


def _report(table):
    for f, r in table['fields'].items():
        print(f"{f}  dice {r['dice']:.4f}  reference {r['reference_dice']:.4f}  diff {r['difference']:+.2e}")
    s = table['five_region']
    print(f"five-region dice {s['dice']:.4%} (reference {s['reference_dice']:.4%}); "
          f"precision {s['precision']:.4%}, recall {s['recall']:.4%}")
    print(f"max |per-field difference| {table['max_abs_difference']:.2e}")


def main(argv=None):
    p = argparse.ArgumentParser(prog='interplane')
    sub = p.add_subparsers(dest='command', required=True)
    f = sub.add_parser('fetch', help='download and verify NOMAD source files')
    f.add_argument('fields', nargs='*', default=['all'])
    f.add_argument('--sbf', action='store_true', help='also fetch the SBF-SEM planes')
    e = sub.add_parser('encode', help='extract frozen tokens (blocks 6 and 12, stride 112)')
    e.add_argument('fields', nargs='*', default=['marked'], help='TEM fields, "marked", or SBF-SEM planes such as 0031')
    r = sub.add_parser('reproduce', help='score the saved heads in models/')
    r.add_argument('model', choices=sorted(benchmark.MODELS_SPEC))
    t = sub.add_parser('refit', help='retrain a model from source files and score it')
    t.add_argument('model', choices=sorted(benchmark.MODELS_SPEC))
    c = sub.add_parser('case', help='researcher: call any researcher verb, e.g. case answer \'{"consultation":"q-..","choice":"fused"}\'')
    c.add_argument('verb')
    c.add_argument('arguments', nargs='?', default='{}', help='JSON object of arguments')
    sub.add_parser('pending', help='researcher: open consultations and requests')
    sub.add_parser('mcp', help='serve the model verbs over MCP (stdio)')
    sub.add_parser('import-lung', help='register the verified NOMAD lung subset as a workspace collection')
    w = sub.add_parser('serve', help='HTTP service for the researcher interfaces')
    w.add_argument('--port', type=int, default=8788)
    o = sub.add_parser('tools', help='print model tool schemas')
    o.add_argument('--openai', action='store_true')
    args = p.parse_args(argv)
    if args.command == 'fetch':
        _fetch(args)
    elif args.command == 'encode':
        _encode(args)
    elif args.command == 'reproduce':
        table = benchmark.reproduce(args.model)
        _report(table)
        print(json.dumps(table['five_region']))
    elif args.command == 'case':
        from .harness import Harness
        result = Harness('researcher').call(args.verb, **json.loads(args.arguments))
        if isinstance(result, dict):
            result.pop('png_base64', None)
        print(json.dumps(result, indent=1, default=str))
    elif args.command == 'pending':
        from .harness import Harness
        h = Harness('researcher')
        print(json.dumps(dict(consultations=[q for q in h.ledger.all('consultation') if q['answer'] is None],
                              requests=[r for r in h.ledger.all('request') if r['decision'] is None]), indent=1))
    elif args.command == 'import-lung':
        from .paths import STATE
        from .workspace import lung, store
        root = STATE / 'workspace'
        store.initialize(root)
        print('Human lung collection', store.register(root, lung.lung(root)), flush=True)
    elif args.command == 'mcp':
        from .harness.mcp_server import serve
        serve()
    elif args.command == 'serve':
        from .service import serve
        serve(args.port)
    elif args.command == 'tools':
        from .harness import tools
        print(json.dumps(tools.openai_tools() if args.openai else tools.mcp_tools(), indent=1))
    elif args.command == 'refit':
        _report(benchmark.refit(args.model))
    return 0


if __name__ == '__main__':
    sys.exit(main())
