"""Valency MCP Bond literature search, through the Codex CLI's authenticated MCP connection.

Ported from the earlier harness (archive: nomad_harness/valency.py). Read-only: public paper sources
only, a declared result limit, and no model turn. OAuth material stays with the CLI.
"""
import json
import queue
import subprocess
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEARCH = {'semantic_search_papers', 'search_by_abstract', 'search_by_title', 'get_paper_by_id',
          'find_similar_papers'}
PUBLIC = {'pubmed', 'arxiv', 'biorxiv', 'medrxiv'}
UNAVAILABLE = 'Valency unavailable. Check `codex mcp list` and the Valency login.'


class Valency:
    """Start an ephemeral CLI protocol session. Never start a model turn or copy OAuth material."""

    def __enter__(self):
        self.process = subprocess.Popen(
            ['codex', 'app-server', '--stdio'], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, encoding='utf-8')
        self.inbox = queue.Queue()
        self.number = 0
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()
        try:
            self.rpc('initialize', dict(clientInfo=dict(name='interplane', version='1.0.0'),
                                        capabilities=dict(experimentalApi=True)))
            self.send(dict(method='initialized', params={}))
            result = self.rpc('thread/start', dict(ephemeral=True, sandbox='read-only', approvalPolicy='never'))
            self.thread = result['thread']['id']
            # An app-server thread can be open before the MCP connection advertises tools.
            deadline = time.monotonic()+20
            delay = .25
            while True:
                response = self.rpc('mcpServerStatus/list', dict(threadId=self.thread, serverName='valency'))
                servers = [r for r in response['data'] if r['name']=='valency']
                if len(servers)==1 and servers[0]['tools']:
                    self.tools = servers[0]['tools']
                    return self
                if len(servers)>1 or time.monotonic()>=deadline:
                    raise RuntimeError(UNAVAILABLE)
                time.sleep(min(delay,max(0,deadline-time.monotonic())))
                delay = min(2,delay*2)
        except BaseException:
            self.close()
            raise

    def read(self):
        try:
            for line in self.process.stdout:
                self.inbox.put(json.loads(line))
        finally:
            self.inbox.put(None)

    def send(self, message):
        self.process.stdin.write(json.dumps(message) + '\n')
        self.process.stdin.flush()

    def rpc(self, method, params):
        self.number += 1
        self.send(dict(id=self.number, method=method, params=params))
        deadline = time.monotonic() + 120
        while True:
            try:
                row = self.inbox.get(timeout=max(0, deadline-time.monotonic()))
            except queue.Empty:
                raise TimeoutError('No response to ' + method) from None
            if row is None:
                raise RuntimeError('Codex app-server closed during ' + method)
            if 'method' in row:
                if 'id' in row:
                    raise RuntimeError('Valency requested interaction. Check the CLI MCP login.')
                continue
            if row.get('id') != self.number:
                continue
            if 'error' in row:
                raise RuntimeError(f"{method} failed with code {row['error']['code']}")
            return row['result']

    def call(self, query, *, before_send=None):
        tool, args = query['tool'], query['arguments']
        if tool not in SEARCH or tool not in self.tools:
            raise ValueError('Unsupported read-only Valency operation')
        schema = self.tools[tool]['inputSchema']
        if set(schema.get('required', [])) - args.keys() or args.keys() - schema['properties'].keys():
            raise ValueError('Query does not match the installed Valency tool schema')
        if not args.get('sources') or not set(args['sources']) <= PUBLIC:
            raise ValueError('Explicit public paper sources are required')
        if tool != 'get_paper_by_id' and (type(args.get('limit')) is not int or not 1 <= args['limit'] <= 100):
            raise ValueError('Declare the maximum number of results for this search')
        if before_send is not None:
            before_send()
        answer = self.rpc('mcpServer/tool/call', dict(
            threadId=self.thread, server='valency', tool=tool, arguments=args))
        result = answer.get('structuredContent')
        if not isinstance(result, dict):
            content = answer.get('content', [])
            if len(content) != 1 or content[0].get('type') != 'text':
                raise ValueError('Valency did not return a structured record')
            result = json.loads(content[0]['text'])
        if answer.get('isError') or 'error' in result:
            error = result.get('error', {})
            raise RuntimeError(str(error.get('code', 'Valency error')) + ' ' + str(error.get('message', ''))[:250])
        return result

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=5)
        self.reader.join(timeout=2)
        self.process.stdout.close()

    def __exit__(self, *_):
        self.close()


def search(query, limit=8):
    """One semantic search of public sources. Returns the papers as short citable records."""
    with Valency() as v:
        result = v.call(dict(tool='semantic_search_papers',
                             arguments=dict(query=query, limit=limit, sources=sorted(PUBLIC))))
    papers = []
    for p in result.get('papers', []):
        first = (p.get('dates') or {}).get('first_available') or {}
        papers.append(dict(id=p['id'], source=p.get('source'), title=p.get('title', '').strip(),
                           authors=p.get('authors', [])[:3], date=first.get('value') or p.get('datestamp'),
                           url=p.get('url') or (f"https://pubmed.ncbi.nlm.nih.gov/{p['id']}/"
                                                if p.get('source') == 'pubmed' else None),
                           abstract=(p.get('abstract') or '')[:700]))
    return papers
