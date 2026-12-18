"""Screen-record an autonomous agent run in the Study view, live, then the held-out measurements it leaves.

Run with the service up (python -m interplane serve):
    uvx --with playwright python scripts/record_demo.py [--trials 4] [--replay]
Clicks Start run and records the real run as it happens (headless Claude Code in the model role over
MCP; the harness retrains, scores and decides). --replay records the latest run without starting one.
System Chrome, temporary profile. Writes design/demo/: run.webm, one screenshot per step and steps.json
with captions and timestamps. An earlier recording there is moved to .state/archive/demo-<time>/ first.
"""
import argparse
import json
import shutil
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'design' / 'demo'


def retire_earlier():
    """Move an earlier recording out of the way, so the folder holds one run only. Never deletes."""
    if OUT.exists() and any(OUT.iterdir()):
        stamp = time.strftime('%Y%m%d-%H%M%S', time.localtime((OUT / 'steps.json').stat().st_mtime
                                                             if (OUT / 'steps.json').exists() else time.time()))
        target = ROOT / '.state' / 'archive' / f'demo-{stamp}'
        while target.exists():
            target = target.with_name(target.name + '-1')
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(OUT), str(target))
        print(f'earlier recording moved to {target.relative_to(ROOT)}', flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--base', default='http://127.0.0.1:8788')
    p.add_argument('--replay', action='store_true', help='record the latest run instead of starting one')
    p.add_argument('--trials', type=int, default=4, choices=(3, 4, 6, 8))
    p.add_argument('--timeout', type=int, default=3600)
    args = p.parse_args()
    retire_earlier()
    OUT.mkdir(parents=True)
    collections = json.load(urllib.request.urlopen(args.base + '/api/collections'))
    key = next(c['id'] for c in collections if c['title'].startswith('Human lung'))
    steps = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome')
        ctx = browser.new_context(viewport={'width': 1600, 'height': 1000}, record_video_dir=str(OUT / 'video'),
                                  record_video_size={'width': 1600, 'height': 1000})
        page = ctx.new_page()
        started = time.monotonic()

        def step(name, caption, full=False):
            page.wait_for_timeout(1500)
            path = OUT / f'{len(steps) + 1:02d}-{name}.png'
            page.screenshot(path=str(path), full_page=full)
            steps.append(dict(file=path.name, at_seconds=round(time.monotonic() - started, 1), caption=caption))
            print(f'{steps[-1]["at_seconds"]:>7}s {path.name}: {caption}', flush=True)

        page.goto(f'{args.base}/microscopy?collection={key}&view=study')
        page.wait_for_selector('#studyView .runbar')
        step('study', 'Study view: status bar, agent steps, trials and held-out measurements')
        if not args.replay:
            page.select_option('#studyView .controls select[aria-label="Trial budget"]', str(args.trials))
            page.get_by_role('button', name='Start run').click()
            page.wait_for_selector('#studyView .pill.on', timeout=60000)
            page.wait_for_selector('#studyView .steps .step', timeout=300000)
            step('first-step', 'The agent starts on its own: it reads the correction registry first')
            seen = set()
            while time.monotonic() - started < args.timeout:
                page.wait_for_timeout(4000)
                if not page.locator('#studyView .pill.on').count():
                    break
                note = page.locator('#studyView .now span').inner_text()
                trials = page.locator('#studyView .verdict').count()
                cards = page.locator('#studyView .steps .step').count()   # every contract call, incl. 3D and literature
                key_now = (note.split(' — ')[0], trials, cards)
                if key_now not in seen and len(seen) < 30:
                    seen.add(key_now)
                    step(f'live-{len(seen):02d}', note)
            step('finished', 'Run finished: the agent reports what it kept, what it rejected and why')
        page.get_by_role('tab', name='Held-out').click()
        step('held-out', 'Held-out: Dice and the measurements before and after, against the drawing')
        page.get_by_role('tab', name='3D').click()
        step('3d', '3D: every drawn-plane site the agent followed through the SBF-SEM block, with the measured outcome')
        page.get_by_role('tab', name='Collection').click()
        step('collection', 'Collection: the frozen correction applied to all 46 TEM fields, measured with and without it')
        page.get_by_role('tab', name='Ledger').click()
        step('ledger', 'Ledger: every call, trial start, progress step and score, hash-chained')

        evaluations = json.load(urllib.request.urlopen(urllib.request.Request(
            args.base + '/api/harness/evaluations', data=b'{}', method='POST',
            headers={'X-NOMAD': 'microscopy', 'Content-Type': 'application/json'})))['result']
        if evaluations:
            evaluation = evaluations[-1]
            worst = min(evaluation['fields'], key=lambda f: evaluation['fields'][f]['rule_dice'] - evaluation['fields'][f]['control_dice'])
            best = max(evaluation['fields'], key=lambda f: evaluation['fields'][f]['rule_dice'] - evaluation['fields'][f]['control_dice'])
            for field, label in ((best, 'largest gain'), (worst, 'largest loss')):
                page.goto(f'{args.base}/microscopy?collection={key}&view=tem&field={field}')
                page.wait_for_selector('#objects select')
                page.locator('#objects select').select_option(evaluation['trial'])
                page.wait_for_function("(document.body.dataset.overlay || '').includes('trial=')", timeout=180000)
                page.wait_for_timeout(1000)
                step(f'field-{field}', f'{field} ({label}) with the submitted correction: red removed, green added, orange corrected outline')
        ctx.close()
        page.video.save_as(str(OUT / 'run.webm'))
        page.video.delete()
        browser.close()
    (OUT / 'video').rmdir()                          # empty once the recording is saved as run.webm
    (OUT / 'steps.json').write_text(json.dumps(dict(video='run.webm', steps=steps), indent=1))


if __name__ == '__main__':
    main()
