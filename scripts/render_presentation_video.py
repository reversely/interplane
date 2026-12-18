# Render the narrated presentation to MP4, frame by frame on a fake clock.
# Usage (with `interplane serve` running): uvx -p 3.12 --with playwright --with av --with pillow python scripts/render_presentation_video.py out.mp4 web/presentation/media/narration.m4a
import io, time, sys
from fractions import Fraction
import av
from PIL import Image
from playwright.sync_api import sync_playwright
END, FPS = 175.85, 30
OUT = sys.argv[1]; NARR = sys.argv[2]
out = av.open(OUT, 'w')
vs = out.add_stream('libx264', rate=FPS); vs.width, vs.height, vs.pix_fmt = 1440, 900, 'yuv420p'
vs.codec_context.time_base = Fraction(1, FPS); vs.options = {'crf': '14', 'preset': 'slow', 'tune': 'animation'}
a_in = av.open(NARR); arate = a_in.streams.audio[0].rate
as_ = out.add_stream('aac', rate=arate); as_.bit_rate = 192000
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=['--enable-gpu', '--use-angle=d3d11', '--ignore-gpu-blocklist', '--hide-scrollbars'])
    pg = b.new_page(viewport={'width': 1440, 'height': 900}); errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.clock.install(time=0)
    pg.goto('http://127.0.0.1:8788/presentation/#play')
    for _ in range(200):
        pg.clock.run_for(100); pg.wait_for_timeout(50)
        if pg.evaluate("document.querySelector('#message').hidden"): break
    pg.clock.run_for(1000)
    pg.mouse.move(1439, 899)
    cdp = pg.context.new_cdp_session(pg); cdp.send('Animation.enable'); rate = 0.2
    cdp.send('Animation.setPlaybackRate', {'playbackRate': rate})
    pg.evaluate("document.body.classList.add('playing')")
    n, clock_ms, t_real = 0, 0, time.time()
    while n / FPS < END:
        t = n / FPS
        target = round(t * 1000)
        if target > clock_ms: pg.clock.run_for(target - clock_ms); clock_ms = target
        pg.evaluate(f"renderAt({t})")
        png = pg.screenshot(type='jpeg', quality=95)
        fr = av.VideoFrame.from_image(Image.open(io.BytesIO(png)).convert('RGB')).reformat(format='yuv420p')
        fr.pts = n; fr.time_base = Fraction(1, FPS)
        for pk in vs.encode(fr): out.mux(pk)
        n += 1
        if n % 30 == 0:
            per = (time.time() - t_real) / 30; t_real = time.time()
            rate = max(0.02, min(1, (1 / FPS) / per)); cdp.send('Animation.setPlaybackRate', {'playbackRate': rate})
            if n % 300 == 0: print(f'{t:.0f}s {per*1000:.0f}ms/frame', flush=True)
    b.close()
for pk in vs.encode(None): out.mux(pk)
s = 0
for f in a_in.decode(audio=0):
    f.pts = s; f.time_base = Fraction(1, f.sample_rate); s += f.samples
    for pk in as_.encode(f): out.mux(pk)
for pk in as_.encode(None): out.mux(pk)
out.close(); print('done', n, 'errors', errs)
