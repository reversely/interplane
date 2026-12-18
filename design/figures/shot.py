import sys, pathlib
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(headless=True); pg = b.new_page(viewport={'width': 1600, 'height': 100}, device_scale_factor=2)
    for name in sys.argv[1:]:
        pg.goto(pathlib.Path(name + '.html').resolve().as_uri()); pg.wait_for_timeout(300)
        pg.screenshot(path=f'../assets/{name}.png', full_page=True)
    b.close()
