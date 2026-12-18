"""Image-only initialization, missing evidence, directional shifts and post-fit review."""
import hashlib
import json

import numpy as np
import pytest

from interplane import tracking, collection


def images(vertical=False,gap=False):
    noise = np.random.default_rng(142).normal(scale=9,size=(120,230))
    base = np.clip(170+noise,0,255).astype(np.uint8)
    base[53:58,:] = 30
    frames = {}
    for i,name in enumerate(collection.FACES):
        image = np.roll(base,2*i,axis=0)
        if gap:
            image[:,80:148] = 180
        frames[name] = image.T if vertical else image
    return frames


@pytest.mark.parametrize("vertical",[False,True])
def test_centred_high_contrast_band_under_known_shifts(vertical):
    result = tracking.fit(images(vertical),7)
    assert result["axis"]==("y" if vertical else "x")
    assert len(result["continuous_stations"])==result["stations"]
    assert result["continuous_cycle_nm"]==result["cycle_nm"]==0
    for i,face in enumerate(collection.FACES):
        expected = [-2*i,0] if vertical else [0,-2*i]
        assert result["raw_to_seed_px"][i]==expected
        assert result["diagnostics"][face]["coverage"]==1
        for point in result["paths"][face]:
            assert point[0 if vertical else 1]==55+2*i


def test_unsupported_samples_are_never_exposed_as_geometry():
    result = tracking.fit(images(gap=True),7)
    for face,points in result["paths"].items():
        assert 0<result["diagnostics"][face]["coverage"]<1
        for station in range(18,26):
            assert points[station] is None
            assert station not in result["continuous_stations"]
    frames = images()
    frames["28"][:] = 128
    result = tracking.fit(frames,7)
    assert not any(result["paths"]["28"])
    assert not any(result["paths"]["31"])
    assert result["cycle_nm"] is None and not result["continuous_stations"]
    assert "No qualifying" in result["diagnostics"]["28"]["reason"]
    assert "lost support" in result["diagnostics"]["29"]["reason"]


def test_replacing_seeded_reference_cannot_affect_the_frozen_fit():
    frozen = tracking._freeze(tracking.fit(images(),7))
    good = [[[0,55+2*i],[229,55+2*i]] for i in range(7)]
    bad = [[[0,1],[229,1]] for _ in range(7)]
    a,b = tracking._review(frozen,good),tracking._review(frozen,bad)
    assert a["fit_sha256"]==b["fit_sha256"]==hashlib.sha256(frozen).hexdigest()
    assert a["paths"]==b["paths"]
    assert a["reference"]["within_fraction"]==1
    assert b["reference"]["within_fraction"]==0
    assert a["reference"]["median_distance_nm"]==0
    assert b["reference"]["median_distance_nm"]==66*7


def test_released_track_is_retained_despite_large_reference_disagreement():
    result = tracking.independent()
    json.dumps(result,allow_nan=False)
    assert result["identity"]=="unverified" and result["axis"]=="x"
    assert set(result["paths"])==set(collection.FACES)
    for face,points in result["paths"].items():
        info = result["diagnostics"][face]
        assert len(points)==result["stations"]==242
        assert info["supported"]==sum(point is not None for point in points)
        assert 0<info["coverage"]<1
        assert all(0<=x<1024 and 0<=y<960 for x,y in filter(None,points))
    assert result["reference"]["within_28_nm"]==0
    assert result["reference"]["median_distance_nm"]>1000
    assert result["diagnostics"]["25"]["cycle_p90_nm"]>result["cycle_nm"]
    assert 0<len(result["continuous_stations"])<result["diagnostics"]["25"]["cycle_pairs"]
    result["paths"].clear()
    assert tracking.independent()["paths"]


def test_non_numeric_face_names_and_fewer_planes_keep_order_and_scale():
    names = ["first","middle","last"]
    frames = dict(zip(names,images().values()))
    result = tracking.fit(frames,4.25)
    assert result["faces"]==names
    assert result["seed_face"]=="first" and result["review_face"]=="last"
    assert result["pitch_nm"]==4.25 and result["cycle_nm"]==0
    references = [[[0,1],[229,1]] for _ in names]
    reviewed = tracking._review(tracking._freeze(result),references)
    assert reviewed["reference"]["median_distance_nm"]==(59-1)*4.25
