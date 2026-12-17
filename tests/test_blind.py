"""Predictions cannot consume their held evidence, even after a separate trial reveals it."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from flask import Flask

from interplane import blind


SEM = dict(lag=1, sigma=12, limit=96)
TEM = dict(anchor="27", station=132, angles=[-5, 12], spacing=70, slab=50, depth=5, ribbon=46,
           registration="global", references=["T39", "T44"], columns=[250, 500, 750], row=380,
           start=348, end=412, guard=2, radius=160)


def client(root):
    app = Flask("test_blind")
    app.testing = True
    blind.register(app, root)
    return app.test_client()


@pytest.fixture
def local_fit(monkeypatch):
    # Avoid starting multiple new interpreters for the API-only tests.
    monkeypatch.setattr(blind, "run_fit",
                        lambda site, sources, settings: blind.canonical(blind.fit(site, sources, settings)))


def post(c, action, saved=None, status=200, **kwargs):
    body = dict(action=action, **kwargs)
    if saved:
        body.update(id=saved["id"], sha=saved["sha"])
    r = c.post("/api/blind", json=body, headers={"X-Interplane": "1"})
    assert r.status_code == status, r.get_json().get("error")
    return r.get_json()


@pytest.fixture
def faces(monkeypatch):
    a = np.random.default_rng(555).integers(256, size=(160, 144), dtype=np.uint8)
    images = {"27": a, "29": np.roll(a, (4, -6), axis=(0, 1))}
    opened = []

    def read(name):
        opened.append(name)
        return images[name]

    monkeypatch.setattr(blind, "read", read)
    return images, opened


def test_sem_no_held_face_until_explicit_reveal(tmp_path, faces):
    images, opened = faces
    c = client(tmp_path)
    old = post(c, "freeze", site="28", settings=SEM)
    assert opened == ["27", "29"]
    assert old["lock"]["shift_xy"] == [6, -4]
    assert old["lock"]["window_xywh"] == [3, 2, 138, 156]
    assert "report" not in old and "28" not in old["lock"]["sources"]
    assert post(c, "verify", old) == old
    assert post(c, "open", old) == old
    post(c, "reveal", id=old["id"], sha="x", status=409)
    assert "28" not in opened
    images["28"] = np.roll(images["27"], (2, -3), axis=(0, 1))
    scored = post(c, "reveal", old)
    assert scored["lock"] == old["lock"]
    r = scored["report"]
    assert r["pixels"] == 138*156
    assert r["metrics"]["registered"]["mae"] == 0
    assert r["metrics"]["linear"]["mae"] > 0
    assert post(client(tmp_path), "verify", old) == scored
    images["28"] = 255 - images["28"]
    new = post(c, "freeze", site="28", settings=SEM)
    assert old["id"] != new["id"] and old["sha"] == new["sha"]
    assert "report" not in new
    assert post(c, "reveal", old) == scored
    post(c, "verify", old, status=409)
    assert post(c, "reveal", new)["report"]["metrics"]["registered"]["mae"] > 0


def test_tem_interval_cannot_change_lock(tmp_path, monkeypatch, local_fit):
    c = client(tmp_path)
    raw = np.full((760, 1000), 123, dtype=np.uint8)
    src = raw.copy()
    def guarded_read(name):
        assert name != "T11"  # Same overlap group as the target
        return raw if name == "T17" else src
    monkeypatch.setattr(blind, "read", guarded_read)
    refs = {f"serial_{i}": np.ones((81, 161)) for i in TEM["angles"]}
    refs.update({f"pose_{i}": np.frombuffer(b'{"pixel_nm":5}', dtype="uint8") for i in TEM["angles"]})
    monkeypatch.setattr(blind, "serial_references", lambda settings: refs)
    old = post(c, "freeze", site="T17", settings=TEM)
    assert old["lock"]["window_xywh"] == [0, 348, 95, 64]
    raw[346:414] = 255 - raw[346:414]
    assert post(c, "freeze", site="T17", settings=TEM)["lock"] == old["lock"]
    for key in ("above", "below"):
        flank = blind.context("T17", TEM)[key]
        assert flank.base is None and flank.shape == (346, 1000)
    tem = old["lock"]["rankings"]["tem"]
    assert {row["parent"] for row in tem} == {"T44","T39"}
    assert [row["weight"] for row in tem] == [.5, .5]
    assert old["lock"]["rankings"]["serial"][0]["ties"] == [12]
    assert post(c, "reveal", old)["report"]["metrics"]["linear"]["mae"] == 9


def test_changed_sources_refuse_reveal(tmp_path, faces, local_fit):
    images, opened = faces
    c = client(tmp_path)
    saved = post(c, "freeze", site="28", settings=SEM)
    images["27"][0, 0] ^= 255
    post(c, "reveal", saved, status=409)
    assert "28" not in opened
    assert post(c, "open", saved) == saved


def test_concurrent_reveal_and_immutable_rows(tmp_path, faces, local_fit):
    images, opened = faces
    images["28"] = images["27"]
    c = client(tmp_path)
    saved = post(c, "freeze", site="28", settings=SEM)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda app: post(app, "reveal", saved), [c, client(tmp_path)]))
    assert results[0] == results[1]
    with sqlite3.connect(tmp_path / "blind.sqlite3") as db:
        for table in ("forecasts", "observations"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone() == (1,)
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(f"UPDATE {table} SET body = 'edit'")
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(f"DELETE FROM {table}")
    with pytest.raises(ValueError):
        blind.checked(b"{}", "bad digest")


def test_request_policy(tmp_path):
    c = client(tmp_path)
    assert c.get("/api/blind").status_code == 405
    assert c.post("/api/blind", json={}).status_code == 403
    assert c.post("/api/blind", headers={"X-Interplane": "1"}, data="{}").status_code == 403
    post(c, "freeze", site="../../data/25", status=409)
    post(c, "freeze", site="31", status=409)
    post(c, "open", id="0"*32, status=409)
    post(c, "overwrite", status=400)


def test_released_tem_controls_can_be_replayed(tmp_path):
    c = client(tmp_path)
    saved = post(c, "freeze", site="T11", settings=TEM)
    lock = saved["lock"]
    assert set(lock["excluded_fields"]) == {"T11", "T17"}
    assert {m["pose"]["angle"] for m in lock["serial_models"]} == set(TEM["angles"])
    assert set(lock["images"]) == {"serial", "tem", "linear", "nearest", "constant"}
    assert len(lock["rankings"]["serial"]) == 1
    assert all(blind.decode(v).shape == (64,59) for v in lock["images"].values())
    scored = post(c, "reveal", saved)
    assert scored["report"]["pixels"] == 64*59
    assert post(c, "verify", saved) == scored



def test_explicit_settings_and_nonadjacent_faces(tmp_path, faces, local_fit):
    images, opened = faces
    images["26"], images["30"] = images["27"], images["29"]
    c = client(tmp_path)
    post(c, "freeze", site="28", status=409)
    post(c, "freeze", site="T17", settings=dict(TEM, references=["T11"]), status=409)
    post(c, "freeze", site="T17", settings=dict(TEM, angles=[]), status=409)
    assert not opened
    r = post(c, "freeze", site="28", settings=dict(SEM, lag=2))
    assert opened == ["26", "30"]
    assert r["lock"]["settings"]["lag"] == 2


def exercise_browser(root, screenshots, channel="chrome"):
    """Run explicitly with a local browser. The studio and evidence go in a disposable root."""
    from threading import Thread

    from playwright.sync_api import sync_playwright
    from werkzeug.serving import make_server

    from interplane.__main__ import create_app
    from interplane.ledger import Studio

    server = make_server("127.0.0.1", 0, create_app(Studio(root)), threaded=True)
    url = f"http://127.0.0.1:{server.server_port}"
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=channel, headless=True)
            p = browser.new_page(viewport={"width": 1400, "height": 856})
            p.set_default_timeout(45000)
            errors, requests = [], []
            p.on("pageerror", lambda exc: errors.append(str(exc)))
            p.on("request", lambda req: requests.append(req.url))
            p.goto(url+"/blind")
            p.select_option("#blind-site", "28")
            for key, value in SEM.items():
                p.fill(f"#blind-{key}", str(value))
            p.click("#blind-freeze")
            p.wait_for_selector("#blind-reveal")
            p.locator("#blind-prediction").evaluate("img => img.decode()")
            assert not any("/api/image/" in name or "/api/catalog" in name for name in requests)
            assert not p.locator("#blind-observed").count()
            p.screenshot(path=screenshots/"frozen.png")
            p.click("#blind-reveal")
            p.wait_for_selector("#blind-observed")
            assert "949400" in "".join(ch for ch in p.locator("#blind-body").inner_text() if ch.isdigit())
            p.screenshot(path=screenshots/"revealed.png")
            p.click("#blind-verify")
            p.wait_for_selector("#blind-dialog [role=status]:has-text('matched')")
            saved = p.locator("#blind-dialog details a").get_attribute("href")
            p.evaluate("localStorage.clear()")
            p.goto(url+saved)
            p.wait_for_selector("#blind-observed")
            p.click("#blind-close")
            p.goto(url)
            p.click("#blind")
            p.set_viewport_size({"width": 390, "height": 844})
            p.select_option("#blind-site", "T17")
            for key, value in TEM.items():
                if key in ("anchor","registration"):
                    p.select_option(f"#blind-{key}", value)
                elif key == "references":
                    for name in value:
                        p.check(f"#blind-{name}")
                else:
                    p.fill(f"#blind-{key}", ",".join(map(str,value)) if isinstance(value,list) else str(value))
            p.click("#blind-freeze")
            p.wait_for_selector("#blind-reveal")
            p.click("#blind-reveal")
            p.wait_for_selector("#blind-observed")
            assert p.locator("#blind-body tbody tr").first.is_visible()
            p.screenshot(path=screenshots/"tem.png")
            p.select_option("#blind-method", "tem")
            p.click("#blind-dialog details summary")
            p.locator("#blind-dialog details").scroll_into_view_if_needed()
            p.screenshot(path=screenshots/"inputs.png")
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as folder:
        exercise_browser(Path(folder), Path("test-results/blind"))
