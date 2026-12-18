"""Render the figures. `name` writes design/assets/name.png; `name:dark` writes the presentation's
dark variant to web/presentation/data/name-dark.png."""
import sys, pathlib
from playwright.sync_api import sync_playwright
DARK = {
 'computing': """body{background:#091015!important} text{fill:#f5f8f8!important} .st,.pk{fill:#bcc9d1!important} .lb{fill:#85f5d2!important}
  .c,.x,.db{fill:#0f1a21!important;stroke:#ffffff80!important} .pkg{fill:#ffffff0a!important;stroke:#ffffff45!important} .b{stroke:#ffffff45!important}
  .w,.wd{stroke:#85f5d2!important} marker path{fill:#85f5d2!important}""",
 'contracts': """body{background:#091015!important} .doc{background:#0f1a21!important;border-color:#ffffff45!important;color:#e8eef0!important;column-rule-color:#ffffff25!important}
  .head{color:#bcc9d1!important;border-color:#ffffff60!important} code,pre{background:#ffffff12!important;color:#e8eef0!important} pre{border-color:#85f5d2!important}
  td,th{border-color:#ffffff25!important} .cl>span:first-child,h3 b{color:#8a9aa6!important} em{color:#85f5d2!important}""",
}
here = pathlib.Path(__file__).resolve().parent
with sync_playwright() as p:
    b = p.chromium.launch(headless=True); pg = b.new_page(viewport={'width': 1600, 'height': 100}, device_scale_factor=2)
    for arg in sys.argv[1:]:
        name, _, theme = arg.partition(':')
        pg.goto((here / f'{name}.html').as_uri()); pg.wait_for_timeout(300)
        if theme == 'dark':
            pg.add_style_tag(content=DARK[name]); pg.wait_for_timeout(100)
            out = here.parents[1] / 'web' / 'presentation' / 'data' / f'{name}-dark.png'
        else:
            out = here.parent / 'assets' / f'{name}.png'
        pg.screenshot(path=str(out), full_page=True)
    b.close()
