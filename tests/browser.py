"""Record a clean-room browser walkthrough via visible controls using only local operations."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright, expect


def launch(root):
    proc = subprocess.Popen(
        [sys.executable, "-m", "interplane", "--port", "0", "--root", str(root)],
        stdout=subprocess.PIPE, text=True,
    )
    url = proc.stdout.readline().strip()
    if not url.startswith("http://127.0.0.1:"):
        proc.terminate()
        raise RuntimeError("Studio did not start")
    return proc, url


def exercise(browser, root, out):
    errors = []
    proc, url = launch(root)
    ctx = browser.new_context(viewport={"width": 1440, "height": 930},
                              record_video_dir=out, record_video_size={"width":1440,"height":930})
    p = ctx.new_page()
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.set_default_timeout(18000)
    def click(name):
        p.get_by_role("button", name=name, exact=True).click()
    def snap(name):
        p.screenshot(path=out / (name+".png"))
    def drag(canvas, start, end):
        r = p.locator(canvas).bounding_box()
        def point(x,y):
            p.mouse.move(r["x"]+x*r["width"],r["y"]+y*r["height"],steps=12)
        point(*start)
        p.mouse.down()
        point(*end)
        p.mouse.up()
    try:
        p.goto(url)
        expect(p.locator("#objective")).to_have_text("New investigation")
        expect(p.locator("#gallery button").first).to_be_visible()
        expect(p.locator("#investigate")).to_be_in_viewport()
        expect(p.locator("#start")).to_be_disabled()
        snap("gallery")
        p.get_by_role("button", name="T44").click()
        expect(p.locator("#pitch")).to_contain_text("nm/px")
        click("Investigate in 3D")
        expect(p.locator("#alert")).to_contain_text("Drag")
        expect(p.locator("#dialog")).not_to_be_visible()
        p.locator("#drawing").check()
        drag("#image",(.36,.4),(.65,.59))
        expect(p.locator("#profileInfo")).to_contain_text("samples")
        click("Investigate in 3D")
        expect(p.locator("#question")).to_have_value("")
        for el in p.locator("#setup input,#setup select").all():
            expect(el).to_have_value("")
        for k,v in dict(anchor="27",registration="local",renderer="occupancy",omit="none").items():
            p.locator("#set-"+k).select_option(v)
        for k,v in dict(station=110,depth=5,slab=62,angle=16,spacing=56,ribbon=42).items():
            p.locator("#set-"+k).fill(str(v))
        objective="Compare registration at the marked station."
        p.locator("#question").fill(objective)
        snap("setup")
        click("Open reconstruction")
        expect(p.locator("#images img")).to_be_visible()
        expect(p.locator("#objective")).to_have_text(objective)
        expect(p.locator("#assume")).to_contain_text("56 nm steps")
        snap("reconstruction")
        click("Save experiment")
        expect(p.locator("[data-trial]")).to_have_count(1)
        snap("comparison")
        click("Return to current")
        expect(p.locator("#history")).not_to_be_visible()
        parent=p.url
        other=browser.new_page(viewport={"width":1100,"height":840})
        other.on("pageerror", lambda e: errors.append(str(e)))
        other.goto(parent)
        expect(other.locator("#objective")).to_have_text(objective)
        other.get_by_role("button", name="Source", exact=True).click()
        other.locator("#message").fill("Check registration before interpreting width.")
        other.locator("#post").click()
        expect(p.locator("#feed")).to_contain_text("Check registration before")
        expect(p.locator("#geometry")).to_be_visible()
        click("Start agent")
        p.locator("#provider").select_option("local")
        p.locator("#limit").fill("5")
        click("Start")
        click("Pause")
        expect(p.locator("#state")).to_have_text("paused")
        click("Resume")
        p.locator("#actions button").click()
        click("Follow agent")
        expect(p.locator("#feed")).to_contain_text("Offline policy")
        snap("follow")
        click("Return to my view")
        expect(p.locator("#geometry")).to_be_visible()
        expect(other.locator("#image")).to_be_visible()
        expect(other.locator("#drawing")).to_be_checked()
        if p.locator("#stop").is_visible():
            click("Stop")
        click("Source contours")
        expect(p.locator("#station")).to_have_value("110")
        click("Edit points")
        drag("#image",(.5,.5),(.515,.52))
        click("Save correction")
        p.locator("#why").fill("Test local sensitivity with an explicit human correction.")
        click("Confirm")
        expect(p.locator("#feed")).to_contain_text("Recomputed after",timeout=30000)
        p.locator("[data-trial]").first.click()
        expect(p.locator("#support")).to_contain_text("rows changed")
        snap("correction")
        click("Export")
        click("Replay numerical operations")
        expect(p.locator("#proof")).to_contain_text("verified",timeout=30000)
        snap("replay")
        p.locator("#close").click()
        click("Branch here")
        p.locator("#question").fill("Is the revised width sensitive to depth?")
        click("Open branch")
        expect(p.locator("#objective")).to_have_text("Is the revised width sensitive to depth?")
        expect(other.locator("#objective")).to_have_text(objective)
        other.close()
        branch=p.url.replace(url,"")
        proc.terminate()
        proc.wait()
        proc,url=launch(root)
        p.goto(url+branch)
        expect(p.locator("#objective")).to_have_text("Is the revised width sensitive to depth?")
        expect(p.locator("#images img").first).to_be_visible()
        snap("restored")
        p.set_viewport_size({"width":390,"height":850})
        p.goto(url)
        expect(p.locator("#investigate")).to_be_in_viewport()
        click("Demo profile")
        expect(p.locator("#question")).not_to_have_value("")
        p.locator("#set-anchor").select_option("26")
        p.locator("#set-station").fill("67")
        p.locator("#question").fill("Test another station")
        click("Open reconstruction")
        expect(p.locator('[data-pose="station"]')).to_have_value("67")
        expect(p.locator("#images img").first).to_be_visible()
        snap("mobile")
        assert not errors,errors
    except Exception:
        print(p.locator("body").inner_text()[-950:],errors)
        snap("failure")
        raise
    finally:
        ctx.close()
        p.video.save_as(out/"walkthrough.webm")
        p.video.delete()
        proc.terminate()
        proc.wait()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--channel",default="msedge")
    parser.add_argument("--output",type=Path,default=Path("test-results/browser"))
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as root, sync_playwright() as pw:
        b=pw.chromium.launch(channel=args.channel)
        exercise(b,root,args.output)
        b.close()
    print("Browser walkthrough passed.")
