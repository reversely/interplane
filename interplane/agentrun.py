"""Agent runs: headless Claude Code in the model role, restricted to the interplane MCP tools.

The service starts one run at a time. Claude decides every call; the harness
enforces the contract (roles, budgets, training-only trials, one frozen
held-out score per rule). The stream of turns is kept for replay.
"""
import json
import os
import shutil
import subprocess
import threading
import time
import uuid

from .paths import ROOT, RUNS

FOLDER = RUNS / 'agent' / json.loads((ROOT / 'config' / 'harness.json').read_text())['study']['id']   # runs per study
BRIEF = """You are the model role in the interplane harness. The data are human-lung TEM fields (2D) with
expert drawings of the basal lamina, and a registered SBF-SEM block (3D, 7 planes) with one expert-drawn plane.

Goal: make the automated basal-lamina segmentation measure the membrane more correctly (interruptions,
continuity, thickness), using only corrections from the harness registry. The harness measures and
scores; you decide what to try. You never see images or drawings, only measurements.

1. 2D: find where the existing segmentation struggles (uncertainties) and read the registry (corrections)
   and the trials already run.
2. 3D: use the SBF-SEM block to explain it. Read the evidence, list the drawn-plane sites (sbf_sites) and
   follow at most {follows} of them into neighbouring planes, to learn whether short stretches are real
   membrane and whether gaps are openings or the sheet leaving the section.
3. Literature: at most {searches} searches, in plain public language, for how the problem is handled.
4. Back to 2D: run at most {trials} trials. Each must use a registered correction; its rationale (at most
   400 characters) says which evidence sets its values, and evidence cites the ids (sbf fields, fol-, lit-,
   uncertainties, earlier trials). Prefer changes that help every fold over changes that help on average.
5. Submit at most one correction for held-out scoring (submit_rule), only if its worst fold improved, then
   apply it to the whole collection of TEM fields (apply_to_collection).
6. If you find a pattern no registered correction can address, report it (report_discovery) with its evidence.
7. Before each call, say in one sentence why. End with a report of at most six sentences: what the 3D
   evidence showed, what you kept, what you rejected and why, the measured effect, and what remains unknown."""
RUN_TOOLS = ('uncertainties', 'corrections', 'evidence', 'sbf_sites', 'follow', 'literature', 'trial', 'trials',
             'submit_rule', 'evaluations', 'apply_to_collection', 'report_discovery', 'discoveries', 'follows')   # the study, nothing else
_lock = threading.Lock()


def _brief(trials):
    study = json.loads((ROOT / 'config' / 'harness.json').read_text())['study']
    return BRIEF.format(trials=trials, follows=min(12, study['follows']), searches=study['literature_searches'])


_active = {}


def start(trials=6, max_turns=60, model=None):
    with _lock:
        if any(p.poll() is None for p in _active.values()):
            raise RuntimeError('An agent run is already active')
        exe = shutil.which('claude')
        if not exe:
            raise RuntimeError('Claude Code CLI not found on PATH')
        run = 'run-' + uuid.uuid4().hex[:10]
        FOLDER.mkdir(parents=True, exist_ok=True)
        log = (FOLDER / f'{run}.jsonl').open('w', encoding='utf-8')
        cmd = [exe, '-p', _brief(trials), '--mcp-config', str(ROOT / '.mcp.json'),
               '--strict-mcp-config', '--allowedTools', ','.join(f'mcp__interplane__{v}' for v in RUN_TOOLS),
               '--disallowedTools', 'Bash,Edit,Write,Read,Glob,Grep,WebFetch,WebSearch,Agent,NotebookEdit',
               '--output-format', 'stream-json', '--verbose', '--max-turns', str(max_turns)]
        if model:
            cmd += ['--model', model]
        meta = dict(id=run, started=time.time(), trials=trials, max_turns=max_turns, model=model,
                    brief=_brief(trials))
        (FOLDER / f'{run}.json').write_text(json.dumps(meta, indent=1))
        env = dict(os.environ, MCP_TOOL_TIMEOUT='3600000')   # retraining trials run for minutes
        _active[run] = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL, env=env)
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
                                      text=text[:40000]))
        elif kind == 'result':
            final = (msg.get('result') or '').strip()
            if items and items[-1]['kind'] == 'say' and items[-1]['text'].strip() == final:
                items.pop()                       # the closing message is shown once, as the report
            items.append(dict(kind='end', text=msg.get('result', ''), turns=msg.get('num_turns'),
                              cost_usd=msg.get('total_cost_usd'), seconds=(msg.get('duration_ms') or 0) / 1000))
    proc = _active.get(run)
    meta = json.loads((FOLDER / f'{run}.json').read_text())
    return dict(run=run, question=meta.get('question'), state='running' if proc and proc.poll() is None else 'finished',
                items=items[after:], total=len(items))
