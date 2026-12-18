"""Record the demo: drive the live workspace through the 2D -> 3D -> 2D loop and save a screenshot per step.

Run with the service up (python -m interplane serve):
    uvx --with playwright python scripts/record_demo.py [--base http://127.0.0.1:8788]
Uses system Chrome in a temporary profile. Writes design/demo/NN-step.png and a video.
"""
import argparse
import json
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / 'design' / 'demo'


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--base', default='http://127.0.0.1:8788')
    p.add_argument('--field', default='T46')
    args = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    key = json.load(urllib.request.urlopen(args.base + '/api/collections'))[-1]['id']
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome')
        ctx = browser.new_context(viewport={'width': 1600, 'height': 1000}, record_video_dir=str(OUT / 'video'),
                                  record_video_size={'width': 1600, 'height': 1000})
        page = ctx.new_page()
        shots = []

        def shot(name, note):
            page.wait_for_timeout(1200)
            path = OUT / f'{len(shots) + 1:02d}-{name}.png'
            page.screenshot(path=str(path))
            shots.append(dict(file=path.name, note=note))

        page.goto(f'{args.base}/?collection={key}')
        page.wait_for_selector('.gallery img')
        shot('collection', 'Collection: 13 TEM fields and 7 SBF-SEM planes, native arrays verified by SHA-256')

        page.goto(f'{args.base}/?collection={key}&view=tem&field={args.field}')
        page.wait_for_selector('#objects button')
        page.get_by_role('button', name='Segmentation').click()
        page.wait_for_function("document.getElementById('status').textContent===''", timeout=120000)
        shot('segmentation', f'2D: held-out joint segmentation of {args.field} (orange outline)')

        page.locator('#objects select').select_option(index=1 + 2)  # trial #3
        page.wait_for_function("document.getElementById('status').textContent===''", timeout=120000)
        shot('rule-overlay', 'Rule applied: green pixels added by the extension, red removed by the fragment floor')

        page.goto(f'{args.base}/?collection={key}&view=serial&field=0031')
        page.wait_for_selector('#strip button')
        page.get_by_role('button', name='Drawings').click()
        shot('sbf-0031', '3D: SBF-SEM plane 0031 with the basal-lamina drawing that sets the fragment floor')

        page.get_by_role('button', name='2D → 3D → 2D study').click()
        page.wait_for_selector('#content table')
        page.wait_for_timeout(2500)
        shot('study', 'Study panel: SBF-SEM evidence, headed trials on training regions, frozen held-out score')
        page.locator('#content h3', has_text='3 · Held-out').scroll_into_view_if_needed()
        shot('held-out', 'Held-out score: rule against the same model with the rule off')
        page.keyboard.press('Escape')

        page.get_by_role('button', name='Ledger').click()
        page.wait_for_selector('#content table')
        shot('ledger', 'Ledger: every verb call, hash-chained')
        ctx.close()
        browser.close()
    (OUT / 'shots.json').write_text(json.dumps(shots, indent=1))
    print('\n'.join(f"{s['file']}: {s['note']}" for s in shots))


if __name__ == '__main__':
    main()
