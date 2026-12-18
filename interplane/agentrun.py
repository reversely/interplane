"""Agent runs: headless Claude Code in the model role, restricted to the interplane MCP tools.

The service starts one run at a time. Claude decides every call; the harness
enforces the contract (roles, budgets, training-only trials, one frozen
held-out score per rule). The stream of turns is kept for replay.
"""
import json
import shutil
import subprocess
import threading
import time
import uuid

from .paths import ROOT, RUNS

FOLDER = RUNS / 'agent'
BRIEF = """You are the model in the interplane harness for basal-lamina segmentation in human-lung TEM.
Goal: improve held-out segmentation with one numeric rule justified by SBF-SEM 3D evidence.
Work only through the interplane tools. Before each call, say in one sentence why.
1. Call vocabulary, then evidence. State what the 3D evidence implies for a 2D segmentation rule.
2. Hill-climb with trial (training regions only; at most {trials} trials). Start from the evidence,
   change one parameter at a time, and give each trial a rationale and the parent trial id.
   Prefer rules that help the worst fold, not only the mean.
3. Submit the best trial once with submit_rule. Report the held-out change against the control,
   including any region that got worse, in at most five sentences."""

_lock = threading.Lock()
_active = {}


def start(trials=8, max_turns=40, model=None):
    with _lock:
        if any(p.poll() is None for p in _active.values()):
            raise RuntimeError('An agent run is already active')
        exe = shutil.which('claude')
        if not exe:
            raise RuntimeError('Claude Code CLI not found on PATH')
        run = 'run-' + uuid.uuid4().hex[:10]
        FOLDER.mkdir(parents=True, exist_ok=True)
        log = (FOLDER / f'{run}.jsonl').open('w', encoding='utf-8')
        cmd = [exe, '-p', BRIEF.format(trials=trials), '--mcp-config', str(ROOT / '.mcp.json'),
               '--strict-mcp-config', '--allowedTools', 'mcp__interplane',
               '--disallowedTools', 'Bash,Edit,Write,Read,Glob,Grep,WebFetch,WebSearch,Agent,NotebookEdit',
               '--output-format', 'stream-json', '--verbose', '--max-turns', str(max_turns)]
        if model:
            cmd += ['--model', model]
        meta = dict(id=run, started=time.time(), trials=trials, max_turns=max_turns, model=model,
                    brief=BRIEF.format(trials=trials))
        (FOLDER / f'{run}.json').write_text(json.dumps(meta, indent=1))
        _active[run] = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL)
        return meta


def runs():
    out = []
    for p in sorted(FOLDER.glob('run-*.json')):
        meta = json.loads(p.read_text())
        proc = _active.get(meta['id'])
        meta['state'] = 'running' if proc and proc.poll() is None else 'finished'
        out.append(meta)
    return sorted(out, key=lambda m: m['started'], reverse=True)


def turns(run, after=0):
    """Readable turns from the stream: agent text, tool calls with arguments, tool results."""
    path = FOLDER / f'{run}.jsonl'
    if not path.exists():
        raise FileNotFoundError(run)
    items = []
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        kind = msg.get('type')
        if kind == 'assistant':
            for block in msg['message'].get('content', []):
                if block.get('type') == 'text' and block['text'].strip():
                    items.append(dict(kind='say', text=block['text']))
                elif block.get('type') == 'tool_use':
                    items.append(dict(kind='call', id=block['id'], verb=block['name'].split('__')[-1],
                                      args=block.get('input', {})))
        elif kind == 'user':
            for block in msg['message'].get('content', []):
                if isinstance(block, dict) and block.get('type') == 'tool_result':
                    content = block.get('content')
                    text = content if isinstance(content, str) else ' '.join(
                        c.get('text', '') for c in content or [] if isinstance(c, dict))
                    items.append(dict(kind='result', id=block['tool_use_id'], error=bool(block.get('is_error')),
                                      text=text[:1200]))
        elif kind == 'result':
            items.append(dict(kind='end', text=msg.get('result', ''), turns=msg.get('num_turns'),
                              cost_usd=msg.get('total_cost_usd'), seconds=(msg.get('duration_ms') or 0) / 1000))
    proc = _active.get(run)
    return dict(run=run, state='running' if proc and proc.poll() is None else 'finished',
                items=items[after:], total=len(items))
