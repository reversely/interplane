"""Isolated native-pixel forecasts. Only the evaluator can attach an observation.

POST /api/blind with action=options for non-image choices. Freeze requires an
explicit site and settings. SEM lag counts planes on either side. Sigma and
translation limit are pixels. TEM rows are [start, end), guard counts rows,
reference columns and row are crop-local pixels. Radius, ribbon, slab, spacing
and depth are in nm. Tilt lists use degrees. The anchor is a face key and
the station is a zero-based index on the original trace. The serial candidates
use occupancy to predict contrast, with no exploratory edits or TEM drawings.

Open uses the trial id. Reveal and verify additionally require the frozen sha.
Every new trial records settings and pixels together. Older reports lacking
explicit settings can be viewed, but do not inherit a new protocol on replay.
"""
import base64
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import uuid
import zlib
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from flask import jsonify, request
from PIL import Image
from scipy.ndimage import gaussian_filter, gaussian_filter1d, map_coordinates, shift


# Worker reads public calibration only. Source selection is handled by the controller.
VIEWS = json.loads((Path(__file__).resolve().parents[1]/"data"/"acquisitions.json").read_bytes())["views"]
FACES = sorted((key for key in VIEWS if key.isdigit()), key=int)
SEM = FACES[1:-1]
TEM = {v["field"]: (k, v["pitch_nm"][0], *v["crop"][:2])
       for k, v in VIEWS.items() if v["field"].startswith("T")}
# Original overlap groups from docs/reference/nomad_inputs.json in the pinned study.
GROUP = {"T11": "T01", "T17": "T01", "T39": "T32", "T44": "T40"}


def options():
    from . import collection
    return dict(faces=FACES, sem=SEM, stations=len(collection.TRACES[0]),
                tem={key: dict(group=GROUP[key], references=parents(key),
                               height=VIEWS[v[0]]["crop"][3], pitch=v[1]) for key,v in TEM.items()})


def validate(site, s):
    """Reject implicit instrument settings before reading source or target data."""
    if not isinstance(s, dict):
        raise ValueError("Supply the prediction settings")

    def number(key, low, high, integer=False):
        value = s.get(key)
        if type(value) not in ((int,) if integer else (int, float)) or not low <= value <= high:
            raise ValueError(f"Choose {key} between {low} and {high}")

    if site in SEM:
        if set(s) != {"lag", "sigma", "limit"}:
            raise ValueError("Specify flank distance, Gaussian scale and translation limit")
        index = FACES.index(site)
        number("lag", 1, min(index, len(FACES)-1-index), True)
        number("sigma", .1, 100)
        number("limit", 1, min(VIEWS[site]["crop"][2:])//2, True)
        return
    if site not in TEM:
        raise ValueError("Choose a released site")
    required = {"anchor", "registration", "station", "spacing", "slab", "depth", "ribbon",
                "angles", "references", "columns", "row", "radius", "start", "end", "guard"}
    if set(s) != required:
        raise ValueError("Complete the interval and reference settings")
    if s["anchor"] not in FACES or s["registration"] not in ("raw", "global", "local"):
        raise ValueError("Choose an anchor face and alignment")
    info = options()
    number("station", 0, info["stations"]-1, True)
    number("spacing", .1, 1000)
    number("slab", 0, 500)
    number("depth", -3*s["spacing"], 3*s["spacing"])
    number("ribbon", 1, 400)
    number("radius", TEM[site][1], 400)
    height = info["tem"][site]["height"]
    number("guard", 1, height//2-3, True)
    number("start", s["guard"]+2, height-s["guard"]-4, True)
    number("end", s["start"]+2, height-s["guard"]-2, True)
    if ((s["end"]-s["start"]-1)/2+s["guard"]+2)*TEM[site][1] > 200:
        raise ValueError("Shorten the interval or guards to fit the serial projection")
    refs = s["references"]
    if (not isinstance(refs, list) or not refs or any(k not in parents(site) for k in refs)
            or len(set(refs)) != len(refs)):
        raise ValueError("Select distinct references outside the held overlap group")
    number("row", 0, min(VIEWS[TEM[k][0]]["crop"][3] for k in refs)-1)
    for key, low, high in (("angles", -90, 90),
                           ("columns", 0, min(VIEWS[TEM[k][0]]["crop"][2] for k in refs)-1)):
        items = s[key]
        if (not isinstance(items,list) or not 1 <= len(items) <= 12 or
                any(type(v) not in (int,float) or not low <= v <= high for v in items)
                or len(set(items)) != len(items)):
            raise ValueError(f"Choose 1–12 distinct {key} between {low} and {high}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def encode(pixels):
    buf = io.BytesIO()
    Image.fromarray(np.rint(pixels).astype("uint8")).save(buf, "PNG", compress_level=1)
    return base64.b64encode(buf.getvalue()).decode()


def decode(text):
    with Image.open(io.BytesIO(base64.b64decode(text))) as im:
        return np.asarray(im)


def read(name):
    from . import collection
    key = TEM[name][0] if name in TEM else name
    with Image.open(collection.DATA / f"{key}.png") as im:
        expected = tuple(VIEWS[key]["crop"][2:])
        if im.size != expected or im.mode != "L":
            raise ValueError("Unexpected acquisition dimensions or pixel type")
        return np.asarray(im)


def serial_references(settings):
    """User-selected independent serial geometry. No TEM selection or exploratory edit."""
    from . import science

    refs = {}
    for angle in settings["angles"]:
        pose = {key: settings[key] for key in ("anchor", "station", "ribbon", "depth",
                                              "slab", "spacing", "registration")}
        pose.update(angle=angle, omit="none", renderer="occupancy")
        product = science.render({}, pose, selection=None)
        pixels = zlib.decompress(base64.b64decode(product["occupancy_zlib"]))
        refs[f"serial_{angle}"] = np.frombuffer(pixels, "<f4").reshape(len(product["stations_nm"]), -1)
        info = {k: product[k] for k in
                ("pose", "version", "geometry_digest", "digest", "pixel_nm", "ribbon_nm", "face_sources")}
        refs[f"pose_{angle}"] = np.frombuffer(canonical(info), dtype="uint8")
    return refs


def parents(site):
    return [name for name in TEM if GROUP[name] != GROUP[site]]


def neighbors(site, settings):
    i, lag = FACES.index(site), settings["lag"]
    return [FACES[i-lag], FACES[i+lag]]


def context(site, settings):
    validate(site, settings)
    if site in SEM:
        return {name: read(name) for name in neighbors(site, settings)}
    start, end, guard = settings["start"], settings["end"], settings["guard"]
    if site in TEM:
        raw = read(site)
        # Independent copies prevent access to hidden rows via ndarray.base.
        return {"above": raw[:start-guard].copy(), "below": raw[end+guard:].copy(),
                **{name: read(name) for name in settings["references"]}, **serial_references(settings)}
    raise ValueError("Choose a released interior face or TEM interval")


def translation(a, b, settings):
    """Signed integer translation in y,x to add to the second image."""
    def highpass(x):
        return np.fft.rfft2(x - gaussian_filter(x, settings["sigma"]))

    corr = np.fft.irfft2(highpass(a) * highpass(b).conj(), s=a.shape)
    peak = np.array(np.unravel_index(corr.argmax(), corr.shape))
    dims = np.array(a.shape)
    delta = np.where(peak > dims/2, peak-dims, peak)
    if np.max(abs(delta)) > settings["limit"] or np.ptp(corr) == 0:
        raise ValueError("No supported translation within the chosen limit")
    return delta


def predict_interval(site, sources, lock):
    """Native-pixel local interval. Use two permitted rows on each flank for retrieval."""
    _, pitch, x, y = TEM[site]
    top, bottom = sources["above"][-2:].astype(float), sources["below"][:2].astype(float)
    settings = lock["settings"]
    start, end, guard = settings["start"], settings["end"], settings["guard"]
    radius = int(settings["radius"] / pitch)
    profile = np.vstack([top, bottom]).mean(axis=0)
    dark = gaussian_filter1d(profile, 55/pitch)-gaussian_filter1d(profile, 10/pitch)
    cx = int(np.argmax(dark[radius:-radius]))+radius
    cols = slice(cx-radius, cx+radius+1)
    flanks = np.vstack([top, bottom])[:, cols]
    t = np.arange(1+guard, end-start+guard+1)[:, None] / (end-start+2*guard+1)
    maps = {"linear": (1-t)*flanks[1]+t*flanks[2],
            "nearest": np.where(t < .5, flanks[1], flanks[2]),
            "constant": np.full((end-start, len(flanks[0])), flanks.mean())}

    # Candidate and target coordinates share physical pitch, never pixel indices.
    rows = np.r_[start-guard-2:start-guard, end+guard:end+guard+2, start:end]
    dy = (rows-((start+end-1)/2))*pitch
    dx = np.arange(-radius, radius+1)*pitch
    results = {"serial": [], "tem": []}
    def consider(parent, frame, step, poses):
        candidates = []
        for label, px, py in poses:
            coords = np.broadcast_arrays(py+dy[:, None]/step, px+dx[None, :]/step)
            values = map_coordinates(frame, coords, output=float, order=1, cval=np.nan)
            if not np.isfinite(values[:4]).all():
                continue
            centred = values-values[:4].mean()
            slope = np.mean(centred[:4]*(flanks-flanks.mean())) / max(np.mean(centred[:4]**2), 1e-8)
            gain = float(np.clip(slope, .0, 3.))
            estimate = np.clip(flanks.mean()+gain*centred, 0, 255)
            distance = float(np.mean(abs(estimate[:4]-flanks)))
            record = dict(parent=parent, pose=label, distance=distance, gain=gain,
                          offset=float(flanks.mean()-gain*values[:4].mean()))
            candidates.append((record, estimate[4:]))
        return candidates

    for other in settings["references"]:
        options = [(i, i, settings["row"]) for i in settings["columns"]]
        candidates = consider(other, sources[other], TEM[other][1], options)
        results["tem"].append(candidates)
    serial = []
    for angle in settings["angles"]:
        occupancy = sources[f"serial_{angle}"]
        contrast = np.where(occupancy >= 0, 255*(1-occupancy), np.nan)
        metadata = json.loads(sources[f"pose_{angle}"].tobytes())
        height, width = occupancy.shape
        serial.extend(consider(f"S{FACES[0]}–{FACES[-1]}", contrast, metadata["pixel_nm"],
                               [(angle, (width-1)/2, (height-1)/2)]))
    results["serial"].append(serial)

    rankings = {}
    for kind, sets in results.items():
        winners = []
        for candidates in sets:
            if not candidates:
                continue
            candidates.sort(key=lambda pair: pair[0]["distance"])
            best, output = candidates[0]
            best["ties"] = [r["pose"] for r, _ in candidates[1:] if r["distance"] == best["distance"]]
            best["alternatives"] = [r for r, _ in candidates[1:]]
            winners.append((best, output))
        winners.sort(key=lambda pair: pair[0]["distance"])
        if not winners or any(not np.isfinite(v).all() for _, v in winners):
            raise ValueError("Insufficient common projection support")
        weights = np.exp([-m["distance"]/35 for m, _ in winners])
        maps[kind] = np.zeros_like(maps["linear"])
        for (row, image), weight in zip(winners, weights/weights.sum()):
            row["weight"] = float(weight)
            maps[kind] += weight*image
        rankings[kind] = [row for row, _ in winners]
    width = 2*radius+1
    lock.update(field=site, pitch_nm=pitch, origin_xy=[x, y], excluded=0,
                window_xywh=[cx-radius, start, width, end-start], guard_rows=guard,
                group=GROUP[site], excluded_fields=[k for k in TEM if k not in parents(site)],
                context_rows=rows[:4].tolist(), rankings=rankings,
                serial_models=[json.loads(sources[f"pose_{i}"].tobytes()) for i in settings["angles"]])
    return maps


def fit(site, sources, settings):
    """Pure fit. No workspace, tracking, geometry, candidate or target lookup."""
    expected = (neighbors(site, settings) if site in SEM else [
        "above", "below", *settings["references"], *[f"serial_{i}" for i in settings["angles"]], *[f"pose_{i}" for i in settings["angles"]]])
    if sorted(sources) != sorted(expected):
        raise ValueError("Unexpected prediction inputs")
    lock = dict(site=site, version="native-intensity/3", settings=settings,
                sources={key: digest(v.tobytes()) for key, v in sources.items()})
    if site in SEM:
        a, b = [sources[key].astype("f") for key in expected]
        delta = translation(a, b, settings)
        # Assume uniform drift across the gap. Exclude all unsupported pixels.
        dy, dx = (np.ceil(abs(delta)/2)).astype(int).tolist()
        left = shift(a, -delta/2, order=1, cval=np.nan)
        right = shift(b, delta/2, order=1, cval=np.nan)
        aligned = (left+right)/2
        region = np.s_[dy:a.shape[0]-dy, dx:a.shape[1]-dx]
        if not np.isfinite(aligned[region]).all():
            raise ValueError("Unsupported pixels inside score window")
        maps = {"registered": aligned[region], "linear": ((a+b)/2)[region], "nearest": a[region]}
        lock.update(field=f"S{site}", pitch_nm=VIEWS[site]["pitch_nm"][0], origin_xy=VIEWS[site]["crop"][:2],
                    shift_xy=delta[::-1].tolist(), excluded=int(a.size-aligned[region].size),
                    window_xywh=[dx, dy, a.shape[1]-2*dx, a.shape[0]-2*dy])
    else:
        maps = predict_interval(site, sources, lock)
    lock["images"] = {key: encode(m) for key, m in maps.items()}
    return lock


def run_fit(site, sources, settings):
    """Fresh interpreter, only context arrays on stdin. No inherited viewer state."""
    packet = io.BytesIO()
    np.savez(packet, **sources)
    try:
        return subprocess.run(
            [sys.executable, "-I", str(Path(__file__).resolve()), site, canonical(settings).decode()],
            input=packet.getvalue(), capture_output=True, check=True, timeout=45,
        ).stdout
    except subprocess.SubprocessError as exc:
        raise ValueError("Unable to fit a supported prediction from these sources") from exc


def score(lock):
    """Open native target pixels only after retrieving and verifying a committed lock."""
    x, y, w, h = lock["window_xywh"]
    observed = read(lock["site"])[y:y+h, x:x+w].copy()
    metrics = {}
    for name, image in lock["images"].items():
        error = decode(image).astype(float) - observed
        # Compare the two forward differences of intensity at each interior pixel.
        dx = np.diff(error, axis=1)[:-1]
        dy = np.diff(error, axis=0)[:, :-1]
        metrics[name] = {
            "mae": float(np.mean(abs(error))),
            "rmse": float(np.sqrt(np.mean(error**2))),
            "gradient_mae": float(np.mean(np.hypot(dx, dy))),
        }
    return dict(observation=encode(observed), target_sha256=digest(observed.tobytes()),
                pixels=w*h, gradients=(w-1)*(h-1), metrics=metrics)


def checked(blob, expected):
    if digest(blob) != expected:
        raise ValueError("Saved evidence failed verification")
    return json.loads(blob)


def experiment(db, operation, args):
    if operation == "freeze":
        site = args.get("site")
        if type(site) is not str or site not in (*SEM, *TEM):
            raise ValueError("Choose a released site")
        settings = args.get("settings")
        payload = run_fit(site, context(site, settings), settings)
        key = uuid.uuid4().hex
        with db:
            db.execute("INSERT INTO forecasts VALUES (?,?,?,?)",
                       (key, datetime.now(timezone.utc).isoformat(), digest(payload), payload))
    else:
        key = args.get("id")
        if not isinstance(key, str) or len(key) != 32:
            raise ValueError("Choose a saved prediction")

    row = db.execute("SELECT created, sha, body FROM forecasts WHERE id=?", (key,)).fetchone()
    if row is None:
        raise ValueError("Prediction unavailable in this workspace")
    created, sha, body = row
    lock = checked(body, sha)
    result = dict(id=key, created=created, sha=sha, lock=lock)

    if operation in ("reveal", "verify"):
        if args.get("sha") != sha:
            raise ValueError("Prediction has changed. Reopen the saved lock.")
        settings = lock.get("settings")
        sources = context(lock["site"], settings)
        if lock["sources"] != {k: digest(v.tobytes()) for k, v in sources.items()}:
            raise ValueError("Source pixels have changed since freeze")
        if operation == "verify" and run_fit(lock["site"], sources, settings) != body:
            raise ValueError("Replay disagrees with the frozen prediction")

    query = "SELECT revealed, sha, body FROM observations WHERE id=?"
    saved = db.execute(query, (key,)).fetchone()
    if operation == "reveal" and not saved:
        report = canonical(dict(lock_sha256=sha, **score(lock)))
        with db:
            db.execute("INSERT OR IGNORE INTO observations VALUES (?,?,?,?)",
                       (key, datetime.now(timezone.utc).isoformat(), digest(report), report))
        saved = db.execute(query, (key,)).fetchone()
    if saved:
        revealed, checksum, blob = saved
        report = checked(blob, checksum)
        if report["lock_sha256"] != sha:
            raise ValueError("Scores belong to another prediction")
        if operation == "verify" and canonical(dict(lock_sha256=sha, **score(lock))) != blob:
            raise ValueError("Current target or scores disagree with the saved observation")
        result.update(revealed=revealed, score_sha=checksum, report=report)
    return result


def register(app, root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    path = root / "blind.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        for table, timestamp in (("forecasts", "created"), ("observations", "revealed")):
            db.executescript(f"""
                CREATE TABLE IF NOT EXISTS {table}
                   (id TEXT PRIMARY KEY, {timestamp} TEXT, sha TEXT, body BLOB);
                CREATE TRIGGER IF NOT EXISTS immutable_{table} BEFORE UPDATE ON {table}
                   BEGIN SELECT RAISE(ABORT, 'Immutable experiment'); END;
                CREATE TRIGGER IF NOT EXISTS preserve_{table} BEFORE DELETE ON {table}
                   BEGIN SELECT RAISE(ABORT, 'Immutable experiment'); END;
            """)

    @app.get("/blind")
    def blind_workspace():
        # A clean entry point for readers who have not opened the exploratory workspace.
        return """<!doctype html><html lang="en"><head><meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Locked prediction</title><link rel="icon" href="data:,">
        <link rel="stylesheet" href="/web/style.css">
        <script type="module" src="/web/blind.js"></script></head>
        <body><header><button id="open-locked">Blind test</button>
        <a href="/" style="color:var(--mint)">Explore acquisitions</a></header></body></html>"""

    @app.post("/api/blind")
    def blind():
        if request.headers.get("X-Interplane") != "1" or request.mimetype != "application/json":
            return jsonify(error="Use JSON with X-Interplane enabled"), 403
        args = request.get_json(silent=True)
        if args == {"action": "options"}:
            return jsonify(options())
        if not isinstance(args, dict) or args.get("action") not in ("freeze", "open", "verify", "reveal"):
            return jsonify(error="Unknown prediction operation"), 400
        try:
            with closing(sqlite3.connect(path)) as db:
                result = experiment(db, args["action"], args)
            response = jsonify(result)
            response.headers["Cache-Control"] = "no-store"
            return response
        except ValueError as exc:
            return jsonify(error=str(exc)), 409
        except OSError:
            return jsonify(error="Required released crop unavailable"), 409


if __name__ == "__main__":
    with np.load(io.BytesIO(sys.stdin.buffer.read()), allow_pickle=False) as packet:
        sys.stdout.buffer.write(canonical(fit(sys.argv[1], dict(packet), json.loads(sys.argv[2]))))
