"""Screen-record the demo: an agent run through the 2D -> 3D -> 2D loop, then the evidence it leaves.

Run with the service up (python -m interplane serve):
    uvx --with playwright python scripts/record_demo.py [--question "..."] [--trials 8]
--question types a researcher's question into the Study view and starts a real agent run
(headless Claude Code, model role over MCP); without it the recorder replays the latest run. System Chrome, temporary profile. Writes design/demo/: a .webm
screen recording, one screenshot per step and steps.json with the step captions.
"""
import argparse
import json
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / 'design' / 'demo'


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--base', default='http://127.0.0.1:8788')
    p.add_argument('--question', help="ask the agent this question (starts a real run); omit to replay the latest run")
    p.add_argument('--trials', type=int, default=8)
    p.add_argument('--timeout', type=int, default=1800)
    args = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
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

        page.goto(args.base + '/')
        page.wait_for_selector('#imagePreviews canvas')
        step('dashboard', 'Dashboard: the question, the current frozen result and the four image arms')

        page.goto(f'{args.base}/microscopy?collection={key}&view=study')
        page.wait_for_selector('#studyView .col')
        step('study', 'Study view: agent, trials and held-out score, ledger')
        if args.question:
            page.locator('#studyView textarea').press_sequentially(args.question, delay=25)
            page.fill('#studyView input[type=number]', str(args.trials))
            step('question', 'The researcher asks a question')
            page.get_by_role('button', name='Start run').click()
            page.wait_for_selector('#studyView .transcript .question', timeout=60000)
            page.wait_for_selector('#studyView .transcript details.call', timeout=300000)
            step('first-call', 'The agent makes its first contract call')
            last, shots = 0, 0
            while time.monotonic() - started < args.timeout:
                page.wait_for_timeout(5000)
                if page.locator('#studyView .transcript .end').count():
                    break
                n = page.locator('#studyView .transcript details.call').count()
                if n >= last + 4 and shots < 12:
                    last, shots = n, shots + 1
                    step(f'progress-{shots:02d}', f'{n} contract calls so far')
            step('finished', 'Run finished: the agent answers, separating measurement from interpretation')
            page.locator('#studyView .transcript details.call').last.click()
            step('last-call', 'Each call expands to its arguments and the harness response')

        page.goto(args.base + '/#experiments')
        page.wait_for_selector('#trialTable table')
        page.locator('#experiments').scroll_into_view_if_needed()
        step('experiments', 'Experiments: every trial is a headed record; matched held-out comparisons below')
        page.locator('#matched').scroll_into_view_if_needed()
        step('matched', 'Matched comparisons: rule against rule off by region, with wins')
        page.locator('#contract').scroll_into_view_if_needed()
        step('contract', 'Harness contract: verbs, roles and what the harness does for each')
        page.locator('#worklog').scroll_into_view_if_needed()
        step('worklog', 'Worklog: the hash-chained ledger of every call')

        evaluation = json.load(urllib.request.urlopen(urllib.request.Request(
            args.base + '/api/harness/evaluations', data=b'{}', method='POST',
            headers={'X-NOMAD': 'microscopy', 'Content-Type': 'application/json'})))['result'][-1]
        worst = min(evaluation['fields'], key=lambda f: evaluation['fields'][f]['rule_dice'] - evaluation['fields'][f]['control_dice'])
        best = max(evaluation['fields'], key=lambda f: evaluation['fields'][f]['rule_dice'] - evaluation['fields'][f]['control_dice'])
        for field, label in ((best, 'largest gain'), (worst, 'largest loss')):
            page.goto(f'{args.base}/microscopy?collection={key}&view=tem&field={field}')
            page.wait_for_selector('#objects select')
            page.locator('#objects select').select_option(evaluation['trial'])
            page.wait_for_function("document.getElementById('status').textContent===''", timeout=180000)
            step(f'field-{field}', f'Back to 2D: {field} ({label}) with the frozen rule. Green added, red removed, orange outline')
        ctx.close()
        video = page.video.path()
        browser.close()
    (OUT / 'steps.json').write_text(json.dumps(dict(video=str(Path(video).relative_to(OUT)), steps=steps), indent=1))


if __name__ == '__main__':
    main()
