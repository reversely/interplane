"""Immutable native arrays, display pyramids and calibrated profile sampling."""
import hashlib
import io
import math
import os
import uuid
from pathlib import Path

import numpy as np
from PIL import Image, ImageSequence

TILE = 512
MAX_PIXELS = 64_000_000


def digest(data):
    return hashlib.sha256(data).hexdigest()


def spacing(value):
    try:
        number = float(value)
    except (ValueError, TypeError):
        raise ValueError("Supply a positive pixel size in nm.") from None
    if not 0.0001 <= number <= 1_000_000:
        raise ValueError("Spacing must be between 0.0001 and 1,000,000 nm.")
    return number


def store_array(root, pixels):
    pixels = np.ascontiguousarray(pixels)
    if pixels.ndim != 2 or pixels.dtype not in (np.uint8, np.uint16):
        raise ValueError("Use unsigned 8-bit or 16-bit greyscale images.")
    if min(pixels.shape) < 2 or pixels.size > MAX_PIXELS:
        raise ValueError("Use planes of 2 × 2 pixels or larger, up to 64 megapixels.")
    identity = digest(memoryview(pixels))
    height, width = pixels.shape
    key = f"{identity}-{width}x{height}-{pixels.itemsize}"
    folder = root / "arrays" / key
    folder.mkdir(parents=True, exist_ok=True)
    level = 0
    while True:
        target = folder / f"{level}.npy"
        valid = False
        if target.exists():
            try:
                saved = np.load(target, allow_pickle=False, mmap_mode="r")
                valid = saved.dtype == pixels.dtype and np.array_equal(saved, pixels)
                del saved
            except (ValueError, OSError, EOFError):
                valid = False
        if not valid:
            temporary = folder / f"{uuid.uuid4()}.tmp"
            with temporary.open("wb") as handle:
                np.save(handle, pixels, allow_pickle=False)
            os.replace(temporary, target)
        if max(pixels.shape) <= TILE:
            return key, level
        image = Image.fromarray(pixels)
        if pixels.dtype == np.uint16:
            image = image.convert("I")
        pixels = np.asarray(image.reduce(2), dtype=pixels.dtype)
        level += 1


def add_image(root, pixels, *, name, kind, source, source_hash, pitch, drawing=None, **metadata):
    key, level = store_array(root, pixels)
    entry = dict(name=name, kind=kind, source=source, file_sha256=source_hash,
                 width=pixels.shape[1], height=pixels.shape[0], pitch=list(map(spacing, pitch)),
                 bits=pixels.itemsize * 8, array=key, levels=level, **metadata)
    if drawing is not None:
        if drawing.shape != pixels.shape:
            raise ValueError("Drawing and raw image dimensions differ.")
        entry["drawing"] = store_array(root, (drawing > 0).astype(np.uint8) * 255)[0]
    return entry


def uploaded(root, files, kind, pitch):
    if kind not in ("TEM", "SEM", "SBF-SEM") or not files:
        raise ValueError("Choose an acquisition type and at least one image.")
    records = []
    total = 0
    for file in files:
        raw = file.read()
        checksum = digest(raw)
        source = Path(file.filename).name[:180]
        try:
            with Image.open(io.BytesIO(raw), formats=["TIFF", "PNG"]) as image:
                for frame, plane in enumerate(ImageSequence.Iterator(image), 1):
                    total += plane.width * plane.height
                    if total > 220_000_000 or len(records) >= 96:
                        raise ValueError("Limit a collection to 96 planes and 220 megapixels.")
                    if plane.mode not in ("L", "I;16", "I;16B", "I;16L"):
                        raise ValueError("Convert colour or signed data to unsigned greyscale first.")
                    if plane.getexif().get(274, 1) != 1:
                        raise ValueError("Normalize the image orientation before import.")
                    pixels = np.asarray(plane, dtype=np.uint8 if plane.mode == "L" else np.uint16)
                    if kind == "SBF-SEM" and records and pixels.shape != shape:
                        raise ValueError("All serial planes must have the same dimensions.")
                    shape = pixels.shape
                    name = f"{len(records)+1:04}" if kind == "SBF-SEM" else f"{kind[0]}{len(records)+1:02}"
                    records.append(add_image(root, pixels, name=name, kind=kind, source=source,
                                             source_hash=checksum, pitch=pitch, frame=frame,
                                             calibration="User supplied"))
        except (OSError, Image.DecompressionBombError, SyntaxError, EOFError) as exc:
            raise ValueError(f"Cannot decode {source} as a greyscale PNG or TIFF.") from exc
    return records


def array(root, key, level=0):
    return np.load(root / "arrays" / key / f"{level}.npy", mmap_mode="r", allow_pickle=False)


def verify(root, record):
    for layer in ("array", "drawing"):
        if layer not in record:
            continue
        data = array(root, record[layer])
        if (data.shape != (record["height"], record["width"]) or
                digest(data) != record[layer].split("-")[0]):
            raise ValueError(f"Invalid {layer} in {record['name']}")
        for level in range(1, record["levels"]+1):
            scale = 2**level
            expected = tuple(math.ceil(size/scale) for size in data.shape)
            reduced = array(root, record[layer], level)
            if reduced.shape != expected or reduced.dtype != data.dtype:
                raise ValueError(f"Invalid display pyramid in {record['name']}")


def tile(root, record, layer, level, x, y):
    if layer not in ("array", "drawing") or layer not in record or level > record["levels"]:
        raise ValueError("Unknown layer or resolution.")
    data = array(root, record[layer], level)
    patch = data[y*TILE:(y+1)*TILE, x*TILE:(x+1)*TILE]
    if not patch.size:
        raise ValueError("Tile outside acquisition.")
    if layer == "drawing":
        image = Image.new("RGBA", (patch.shape[1], patch.shape[0]), (255, 171, 56))
        image.putalpha(Image.fromarray(patch))
    else:
        image = Image.fromarray(patch if patch.dtype == np.uint8 else (patch >> 8).astype(np.uint8))
    stream = io.BytesIO()
    image.save(stream, "PNG", compress_level=1)
    return stream.getvalue()


def checked_line(record, line):
    if (not isinstance(line, list) or len(line) != 4 or
            any(type(v) is not int or not 0 <= v < bound for v, bound in
                zip(line, [record["width"], record["height"]] * 2))):
        raise ValueError("Select two points within the native image.")
    if line[:2] == line[2:]:
        raise ValueError("Draw a longer profile.")
    return line


def profile(root, record, line):
    x, y, end_x, end_y = checked_line(record, line)
    dx, dy = end_x-x, end_y-y
    length = math.hypot(dx*record["pitch"][0], dy*record["pitch"][1])
    steps = max(abs(dx), abs(dy))
    if steps > 65535:
        raise ValueError("Choose a profile shorter than 65,536 pixels.")
    data = array(root, record["array"])
    cols = np.rint(np.linspace(x, end_x, steps+1)).astype(int)
    rows = np.rint(np.linspace(y, end_y, steps+1)).astype(int)
    return dict(line=line, length_nm=length, step_nm=length/steps,
                method="Nearest native pixel at uniform distances along line, inclusive",
                values=data[rows, cols].tolist())
