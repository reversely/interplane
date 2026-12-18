"""Synthetic data and adapter conformance. The test double only checks signatures."""
import json
import numpy as np
import pytest
from interplane import controls


def test_report_and_partial_support():
    report = controls.report()
    json.dumps(report,allow_nan=False)
    assert report["status"]=="passed"
    assert all(row["passed"] for row in report["checks"])
    assert len(report["structures"])==16
    assert len(report["apertures"])==6
    for row in report["structures"]:
        assert row["coverage"]==1
        if row["name"]=="adjacent":
            assert row["pairs"]==0 and row["mae_nm"] is None
        if row["name"]=="inclined":
            assert row["partial_pixels"]>0
    assert report["physical"]["status"]=="unavailable"
    assert [r["missed"] for r in report["apertures"]]==[200,428,0,0,0,0]
    assert np.round([r["missing_range"] for r in report["apertures"]],3).tolist()==[
        [0,.65],[0,.75],[.622,.971],[.566,1],[.911,1],[.730,1]]
    report["checks"].clear()
    assert controls.report()["checks"]


def test_known_shape_membership():
    z,y,x = np.ogrid[-5:6,-100:101,-130:131]
    for name in controls.SHAPES:
        truth = controls.phantom(name,z,y,x)
        assert truth.shape==(11,201,261)
        assert truth.dtype==np.bool_
    taper = controls.phantom("tapered",z,y,x)[5]
    assert np.all(np.diff(taper.sum(axis=1))>=0)
    assert not controls.phantom("aperture",z,y,x)[5,100].any()
    assert controls.phantom("thickened",z,y,x)[5,100].sum()==89


class Dummy:
    name = "test-double"
    version = "1"

    def propagate(self, potential_zyx_v, spec):
        assert spec.voltage_kv==200
        return np.ones(potential_zyx_v.shape[1:])


def test_potential_contract_does_not_pass_through_sem_pixels():
    spec = controls.PotentialSpec((1,1,1),"synthetic","known constant",200,
                                  0.,1.,"ideal",1.,100.,"test only")
    potential = np.ones((3,7,8))
    detector,meta = controls.simulate_potential(Dummy(),potential,spec)
    assert detector.shape==(7,8) and meta["spec"]["calibration"]=="test only"
    with pytest.raises(ValueError):
        controls.simulate_potential(None,potential,spec)
    with pytest.raises(ValueError):
        controls.simulate_potential(Dummy(),potential.astype(np.uint8),spec)
    bad = Dummy()
    bad.propagate = lambda *_: np.array([[np.nan]])
    with pytest.raises(ValueError):
        controls.simulate_potential(bad,potential,spec)
