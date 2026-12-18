"""Minimal MCP server (JSON-RPC 2.0 over stdio) exposing the model's verbs.

The server always acts in the model role; researcher verbs are not exposed.
Register with Claude Code via .mcp.json at the repository root.
"""
import json
import sys
import traceback

from .contract import MODEL, Harness, HarnessError, NotAvailable
from .tools import TOOLS, mcp_tools

PROTOCOL = '2025-06-18'


def _content(result):
    blocks = []
    if isinstance(result, dict) and 'png_base64' in result:
        image = result.pop('png_base64')
        blocks.append(dict(type='image', data=image, mimeType='image/png'))
    blocks.insert(0, dict(type='text', text=json.dumps(result, indent=1, default=str)))
    return blocks


def handle(harness, message):
    method, mid = message.get('method'), message.get('id')
    if mid is None:                                   # notification
        return None
    if method == 'initialize':
        result = dict(protocolVersion=message.get('params', {}).get('protocolVersion', PROTOCOL),
                      capabilities=dict(tools={}), serverInfo=dict(name='interplane-harness', version='0.2.0'),
                      instructions='Bounded TEM -> SBF-SEM -> TEM cases. Classes are derived from measurements; '
                                   'consult the researcher on grey matters instead of guessing.')
    elif method == 'ping':
        result = {}
    elif method == 'tools/list':
        result = dict(tools=mcp_tools())
    elif method == 'tools/call':
        params = message.get('params', {})
        name, args = params.get('name'), params.get('arguments') or {}
        if name not in TOOLS:
            return dict(jsonrpc='2.0', id=mid, error=dict(code=-32602, message=f'Unknown tool {name}'))
        try:
            result = dict(content=_content(harness.call(name, **args)), isError=False)
        except NotAvailable as e:
            result = dict(content=[dict(type='text', text=f'Not available yet: {e}')], isError=True)
        except (HarnessError, TypeError, ValueError) as e:
            result = dict(content=[dict(type='text', text=f'Contract: {e}')], isError=True)
        except Exception as e:                        # a harness fault: answer this call, record it, keep serving
            detail = traceback.format_exc(limit=4)
            print(detail, file=sys.stderr, flush=True)
            harness.ledger.event('harness', 'fault', dict(verb=name, error=f'{type(e).__name__}: {e}'))
            result = dict(content=[dict(type='text', text=f'Harness fault ({type(e).__name__}: {e}); the call was '
                                                         'not completed and is recorded in the ledger.')], isError=True)
    else:
        return dict(jsonrpc='2.0', id=mid, error=dict(code=-32601, message=f'Unknown method {method}'))
    return dict(jsonrpc='2.0', id=mid, result=result)


def serve(stdin=sys.stdin, stdout=sys.stdout):
    harness = Harness(MODEL)
    for line in stdin:
        if not line.strip():
            continue
        try:
            reply = handle(harness, json.loads(line))
        except Exception:                             # never crash the session on one bad message
            mid = None
            try:
                mid = json.loads(line).get('id')
            except ValueError:
                pass
            reply = dict(jsonrpc='2.0', id=mid, error=dict(code=-32603, message=traceback.format_exc(limit=3)))
        if reply is not None:
            stdout.write(json.dumps(reply) + '\n')
            stdout.flush()
