"""Exercise pinning, axes, content addressing and runtime selection without external data."""
import io
import json

import h5py
import numpy as np
import pytest
from PIL import Image

from interplane import source


def test_authenticate_before_loading_and_verify_both_axes(tmp_path):
    folder = tmp_path
    name = "toy.nxs"
    path = folder / name
    with h5py.File(path, "w") as f:
        g = f.create_group("entry1/measurement/event1/image1/image_2d")
        g.create_dataset("real", shape=(2048,2048), dtype=np.uint8, fillvalue=42)
        for axis, step in (("axis_i", 3.), ("axis_j", 4.)):
            g.create_dataset(axis, data=np.arange(2048)*step/1000).attrs["units"] = "um"
    spec = dict(filename=name, file_sha256=source.sha(path.read_bytes()),
                crop_sha256=source.sha(bytes([42])*6))
    view = dict(field="T17", image=spec, pitch_nm=[3.,4.], crop=[9,7,2,3])
    data = source.crop(folder, view, "image")
    source.validate_pixel_file(data, view, "image", name)
    view["pitch_nm"][1] = 3.
    with pytest.raises(ValueError, match="axis_j"):
        source.crop(folder, view, "image")
    path.write_bytes(b"invalid hdf")
    with pytest.raises(ValueError, match="release bytes"):
        source.crop(folder, view, "image")


def test_fail_closed_without_creating_collection(tmp_path, monkeypatch):
    monkeypatch.setattr(source, "COLLECTIONS", tmp_path/"collections")
    with pytest.raises(FileNotFoundError):
        source.rebuild(tmp_path, tmp_path)
    assert not source.COLLECTIONS.exists()
    monkeypatch.delenv("INTERPLANE_COLLECTION", raising=False)
    assert source.selected() == source.BUNDLE
    for identifier in ("", "../invalid", "0"*64):
        monkeypatch.setenv("INTERPLANE_COLLECTION", identifier)
        with pytest.raises(ValueError):
            source.selected()


@pytest.fixture
def released_windows(tmp_path, monkeypatch):
    # The checkout already includes every pinned window except the extra S31 drawing.
    release = source.manifest()
    release["views"]["31"].pop("drawing")
    monkeypatch.setattr(source, "manifest", lambda: release)
    monkeypatch.setattr(source, "COLLECTIONS", tmp_path/"collections")
    images = {}
    for site, view in release["views"].items():
        for kind, suffix in (("image",".png"), ("drawing","-mask.png")):
            if kind in view:
                images[view[kind]["filename"]] = (source.BUNDLE / (site+suffix)).read_bytes()
    monkeypatch.setattr(source, "crop", lambda root, view, kind: images[view[kind]["filename"]])
    return images


def test_rebuild_selection_and_reopen(tmp_path, monkeypatch, released_windows):
    folder = source.rebuild(tmp_path, tmp_path)
    assert source.rebuild(tmp_path, tmp_path) == folder
    assert source.verify(folder.name) == folder
    monkeypatch.setenv("INTERPLANE_COLLECTION", folder.name)
    assert source.selected() == folder
    receipt = json.loads((folder/"collection.json").read_bytes())
    assert receipt["axial_step_nm"] is None
    assert receipt["products"]["study.json"]["origin"].startswith("Archived")
    assert receipt["products"]["gap-prediction.png"]["origin"].startswith("Archived")
    assert not list(folder.glob("*.nxs"))
    (folder/"gap-prediction.png").write_bytes(b"replacement")
    with pytest.raises(ValueError, match="archive"):
        source.selected()
    with pytest.raises(ValueError, match="archive"):
        source.rebuild(tmp_path, tmp_path)


def test_no_archive_for_changed_crop(tmp_path, released_windows):
    key = source.manifest()["views"]["gap"]["image"]["filename"]
    original = Image.open(io.BytesIO(released_windows[key]))
    wrong = np.asarray(original).copy()
    wrong[0,0] ^= 1
    buf = io.BytesIO()
    Image.fromarray(wrong).save(buf, "PNG")
    released_windows[key] = buf.getvalue()
    with pytest.raises(ValueError, match="Decoded crop"):
        source.rebuild(tmp_path, tmp_path)
    assert not source.COLLECTIONS.exists()
