"""Rebuild the bundled native acquisition windows from a pinned local NeXus release."""
import argparse
import hashlib
import io
import json
import os
import re
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "data"
COLLECTIONS = ROOT / ".state" / "collections"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def record(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def manifest():
    return json.loads((BUNDLE / "acquisitions.json").read_bytes())


def crop(folder, view, kind):
    """Authenticate bytes before passing them to HDF5. No paths supplied by a browser."""
    import h5py

    spec = view[kind]
    name = spec["filename"]
    if Path(name).name != name:
        raise ValueError("Invalid release filename")
    raw = (folder / name).read_bytes()
    if sha(raw) != spec["file_sha256"]:
        raise ValueError(f"Unrecognized release bytes in {name}")
    expected = (4068, 4638) if view["field"].startswith("S") else (2048, 2048)
    event = 1 if kind == "image" else 2
    with h5py.File(io.BytesIO(raw), "r") as file:
        group = file[f"entry1/measurement/event{event}/image1/image_2d"]
        source = group["real"]
        if source.shape != expected or source.dtype != np.uint8:
            raise ValueError(f"Unexpected native dimensions or type in {name}")
        if kind == "image":
            for axis, n, pitch in zip(("axis_i", "axis_j"), expected[::-1], view["pitch_nm"], strict=True):
                data = group[axis]
                unit = data.attrs["units"]
                if isinstance(unit, bytes):
                    unit = unit.decode()
                scale = {"nm": 1, "um": 1000, "µm": 1000}.get(unit)
                if (not scale or data.shape != (n,)
                        or not np.allclose(np.diff(data[:])*scale, pitch, rtol=1e-5)):
                    raise ValueError(f"Unverified {axis} calibration in {name}")
        x, y, w, h = view["crop"]
        values = source[y:y+h, x:x+w]
    if kind == "drawing":
        values = values > 0
    if sha(values.astype("uint8", copy=False).tobytes()) != spec["crop_sha256"]:
        raise ValueError(f"Unexpected native crop in {name}")
    out = io.BytesIO()
    Image.fromarray(values).save(out, "PNG")
    return out.getvalue()


def validate_pixel_file(data, view, kind, name):
    with Image.open(io.BytesIO(data)) as image:
        # Pillow mode 1 can back a True bool with 255. Canonical drawing bytes use 0/1.
        pixels = np.asarray(image).astype("uint8", copy=False)
        mode = "L" if kind == "image" else "1"
        if (image.format != "PNG" or image.mode != mode or
                image.size != tuple(view["crop"][2:]) or
                sha(pixels.tobytes()) != view[kind]["crop_sha256"]):
            raise ValueError(f"Decoded crop mismatch in {name}")


def make_receipt(release, files):
    """Check the complete decoded acquisition identity before accepting archived products."""
    products = {}
    for site, view in release["views"].items():
        for kind, suffix in (("image", ".png"), ("drawing", "-mask.png")):
            if kind not in view:
                continue
            name = site + suffix
            data = files[name]
            validate_pixel_file(data, view, kind, name)
            if name != "31-mask.png":
                validate_pixel_file((BUNDLE / name).read_bytes(), view, kind, name)
            products[name] = dict(sha256=sha(data), origin=f"NeXus {kind}")
    for name, expected in release["archive"].items():
        data = files[name]
        normalized = data.replace(b"\r\n", b"\n") if name == "study.json" else data
        if sha(normalized) != expected:
            raise ValueError(f"Changed archive product {name}")
        if name == "study.json":
            origin = "Archived S31 drawing-seeded tracks and TEM calibration"
            study = json.loads(data)
            for site, view in release["views"].items():
                if not view["field"].startswith("T"):
                    continue
                meta = study["tem"][site]
                if (meta["field"] != view["field"] or meta["crop"] != view["crop"]
                        or [meta["pitch"]]*2 != view["pitch_nm"]):
                    raise ValueError("Archived metadata and NeXus calibration disagree")
        else:
            origin = "Archived segmentation prediction"
        products[name] = dict(sha256=sha(data), origin=origin)
    return dict(version=1, release=release["release"], views=release["views"],
                axial_step_nm=None, products=products)


def names(release):
    for site, view in release["views"].items():
        yield site+".png"
        if "drawing" in view:
            yield site+"-mask.png"
    yield from release["archive"]


def verify(identifier):
    if not isinstance(identifier, str) or not re.fullmatch("[0-9a-f]{64}", identifier):
        raise ValueError("Expected a collection SHA-256")
    folder = COLLECTIONS / identifier
    if folder.resolve() != folder or not folder.is_dir():
        raise ValueError("Verified collection is unavailable")
    receipt = (folder / "collection.json").read_bytes()
    if sha(receipt) != identifier:
        raise ValueError("Collection receipt failed verification")
    release = manifest()
    paths = {name: folder/name for name in names(release)}
    if any(path.resolve() != path for path in paths.values()):
        raise ValueError("Unexpected linked collection product")
    files = {name: path.read_bytes() for name, path in paths.items()}
    if receipt != record(make_receipt(release, files)):
        raise ValueError("Collection products differ from receipt")
    return folder


def selected():
    identifier = os.environ.get("INTERPLANE_COLLECTION")
    return verify(identifier) if identifier is not None else BUNDLE


def rebuild(sem, tem):
    release = manifest()
    files = {}
    for site, view in release["views"].items():
        folder = sem if view["field"].startswith("S") else tem
        files[site+".png"] = crop(folder, view, "image")
        if "drawing" in view:
            files[site+"-mask.png"] = crop(folder, view, "drawing")
    for name in release["archive"]:
        files[name] = (BUNDLE/name).read_bytes()
    receipt = record(make_receipt(release, files))
    identifier = sha(receipt)
    folder = COLLECTIONS / identifier
    if not folder.exists():
        if COLLECTIONS.resolve() != COLLECTIONS:
            raise ValueError("Collection store must be inside the local workspace")
        COLLECTIONS.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory(dir=COLLECTIONS) as stage:
            staging = Path(stage) / "products"
            staging.mkdir()
            for name, data in files.items():
                (staging/name).write_bytes(data)
            (staging/"collection.json").write_bytes(receipt)
            try:
                staging.rename(folder)
            except FileExistsError:
                pass  # An identical concurrent import must pass verification too.
    return verify(identifier)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    tasks = parser.add_subparsers(dest="action", required=True)
    build = tasks.add_parser("import", help="Rebuild release crops from pinned local NeXus files")
    build.add_argument("--sem", type=Path, required=True, help="Directory containing SEM .nxs files")
    build.add_argument("--tem", type=Path, required=True, help="Directory containing TEM .nxs files")
    check = tasks.add_parser("verify", help="Recheck a collection in .state/collections")
    check.add_argument("identifier")
    args = parser.parse_args()
    try:
        folder = rebuild(args.sem, args.tem) if args.action == "import" else verify(args.identifier)
    except (OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))
    print(folder.name)


if __name__ == "__main__":
    main()
