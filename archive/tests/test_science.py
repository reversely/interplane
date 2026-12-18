"""Independent checks of the released registration example, DP, finite rays and edits."""
import base64
import json
import zlib

import numpy as np
import pytest

from interplane import projection as p, science as s, tem, virtual_section

POSE = dict(anchor="28",ribbon=50,station=142, angle=0, depth=0, spacing=70, registration="global",
            omit="none", renderer="occupancy", slab=70)
ROI = dict(view="gap", x=400, y=210, w=240, h=300)


def array(row):
    return np.frombuffer(zlib.decompress(base64.b64decode(row["occupancy_zlib"])),
                         dtype="<f4").reshape(81,161)


def test_worked_registration_regression():
    r = s.registration("28",142)
    assert r["stations"]==284
    assert r["raw"]==[75.53,145.08,85.62,86.74,92.54]
    assert r["global"]==[16.82,16.63,8.24,22.31,24.94]
    assert r["shifts"]["global"]==[[0,0],[-1,-1],[13,10],[-5,-2],[0,-7],[3,13],[1,6]]
    assert r["local"]!=r["global"]
    cycle = s.registration("31",142)["cycle"]
    assert [item["face"] for item in cycle["steps"]]==list(s.FACES[-2::-1]+s.FACES[1:])
    assert cycle["error_nm"]==pytest.approx(138.06,abs=.01)
    assert any(item["at_limit"] for item in cycle["steps"])
    for key, shifts in r["shifts"].items():
        np.testing.assert_allclose(np.add(shifts,r["inverse"][key]),0)
        assert len(r["background_ncc"][key])==6
    # Public report is a snapshot.
    r["shifts"]["global"][1][0] = 42
    assert s.registration("28",142)["shifts"]["global"][1][0]==-1


def test_route_preserves_locks_and_has_an_abstention_state():
    locked = {"28/142":[528,730]}
    result = s.optimize(locked,"28",142)
    assert result["points"] and result["locked"]==[133,142,151]
    for key,limit in [(result,70),(result["constrained"],21)]:
        for station,x,y in key["points"]:
            assert station not in result["locked"]
            assert np.linalg.norm([x,y]-s.TRACES[3,station])*7 <= limit+1e-8
        assert len(key["edge_pairs"])==19
    _,supported,_ = s._solve(np.zeros((7,21)),np.arange(-10,11),np.zeros(7),
                              np.array([True]+[False]*5+[True]),10)
    assert supported.tolist()==[True]+[False]*5+[True]
    json.dumps(result,allow_nan=False)


def test_fixed_pose_direct_and_proposed_edits_reach_the_comparison():
    old = s.render({},POSE,ROI)
    edit = s.render({"28/142":[535,730]},POSE,ROI)
    route = {f"28/{i}":[x,y] for i,x,y in s.optimize({},"28",142)["points"]}
    proposal = s.render(route,POSE,ROI)
    control = s.render({"31/142":[535,730]},POSE,ROI)
    assert old["faces"]==["27","28","29"]
    assert old["width_nm"]==50 and old["coverage"]==1
    assert old["tem_pitch_nm"]==pytest.approx(3.377049552)
    assert old["pairs"]>0 and old["mismatch_nm"]!=proposal["mismatch_nm"]
    assert old["digest"]==control["digest"] and old["image"]==control["image"]
    assert old["geometry_digest"]!=control["geometry_digest"]
    assert old["full_flags"][40]=="multiple" and old["flags"][40]=="measured"
    for change in (edit,proposal):
        assert old["matrix"]==change["matrix"]
        assert old["digest"]!=change["digest"]
        assert old["image"]!=change["image"] and np.any(array(old)!=array(change))
        assert old["widths"]!=change["widths"] and old["tem_widths"]==change["tem_widths"]
        assert change["face_sources"]["28"]["edits"]
    json.dumps(proposal,allow_nan=False)


def test_no_extrapolation_and_no_zero_weight_contamination():
    omitted = s.render({},POSE|dict(omit="28"),ROI)
    assert omitted["support"]==omitted["pairs"]==0
    assert not omitted["faces"] and np.all(array(omitted)==-1)
    assert set(omitted["flags"])=={"unsupported"}
    exact = s.render({},POSE|dict(omit="29",slab=0))
    assert exact["support"]==1 and exact["faces"]==["28"]
    assert exact["tem_width_nm"] is None
    out = s.render({},POSE|dict(depth=175,spacing=50))
    assert out["support"]==0 and out["width_nm"] is None


def test_registration_changes_geometry_and_keeps_pose():
    raw = s.render({},POSE|dict(registration="raw"))
    global_ = s.render({},POSE)
    assert raw["width_nm"]==40
    assert raw["matrix"]==global_["matrix"]
    assert global_["widths"]!=raw["widths"]
    np.testing.assert_allclose(np.array(raw["matrix"])[:2,3],s.TRACES[3,142]*7)
    np.testing.assert_allclose(np.sum(global_["face_weights"],axis=1),1,atol=1e-6)


def test_sheet_angle_and_finite_support_match_reference():
    # Independent analytic 50 nm sheet. Infer support from rays, not mask extent.
    sdf = np.broadcast_to(abs(np.arange(-160,161)*p.GRID)-25.,(7,161,321))
    for angle in (0,15,30):
        for h in (0,70):
            data,_,_,_ = p.integrate(sdf,None,70,angle,0,h,None,False,3)
            expected = 50/np.cos(np.radians(angle))+h*np.tan(np.radians(angle))
            assert abs((data[40]>0).sum()*p.PIXEL-expected)<=p.PIXEL+2
            legacy,valid = virtual_section.section(sdf,(70,p.GRID,p.GRID),(210,280,560),
                                                  angle,p.PIXEL,h,(81,161))
            np.testing.assert_array_equal(np.isfinite(data),valid)
            np.testing.assert_allclose(data,legacy)
    def error(step):
        cut,_,_,_ = p.integrate(sdf,None,70,25,0,70,None,False,3,step)
        a = np.deg2rad(25)
        lo,hi = [(p.X*np.cos(a)+offset)/np.sin(a) for offset in (-25,25)]
        analytic = np.maximum(0,np.minimum(35,hi)-np.maximum(-35,lo))/70
        return np.max(abs(cut[40]-analytic))
    assert error(1)<error(7)


def test_attenuation_setting_sensitivity_and_noise():
    valid = np.ones((30,30),bool)
    settings = p.DETECTOR | dict(dose=0)
    for depth in (0.,.5,1.):
        np.testing.assert_allclose(p.expose(valid*depth,valid,settings),np.exp(-depth))
    intensity = np.zeros((7,2,2))
    intensity[4] = 255
    dark = p.inferred_stain(intensity,70,settings,None)
    bright = p.inferred_stain(intensity,70,settings|dict(polarity="bright"),None)
    np.testing.assert_allclose(dark+bright,1)
    assert not np.array_equal(dark,p.inferred_stain(intensity,70,settings|dict(depth_nm=50),None))
    pose = POSE|dict(renderer="attenuation")
    first = s.render({},pose)
    assert first==s.render({},pose)
    assert first["image"]!=s.render({},POSE)["image"]
    assert first["widths"]==s.render({},POSE)["widths"]
    assert first["digest"]!=s.render({"28/142":[535,730]},pose)["digest"]


def test_amplitude_backend_uniform_phantom():
    volume = np.full((20,41,41),.01)
    camera = tem.Camera(pixels=9,pitch=1.,twist=0.,convergence=0.)
    np.testing.assert_allclose(tem.expose(volume,(2,2,2),0,camera),np.exp(-.4))
    with pytest.raises(ValueError,match="potential"):
        s.render({},POSE|dict(renderer="physical"))


def test_registration_follows_selected_face_station_and_crop_edges():
    a = s.registration("26",100)
    b = s.registration("29",142)
    assert a["anchor"]=="26" and a["station"]==100
    assert a["local_roi_xywh"]!=b["local_roi_xywh"]
    assert a["shifts"]["global"]==b["shifts"]["global"]
    assert a["shifts"]["local"]!=b["shifts"]["local"]
    assert a["cycle"]["steps"][-1]["face"]=="26"
    assert b["cycle"]["steps"][-1]["face"]=="29"
    edge = s.registration("25",0)
    x,y,w,h = edge["local_roi_xywh"]
    width,height = s.collection.FIELDS["25"]["crop"][2:]
    assert 0<=x<=width-w and 0<=y<=height-h
    assert edge["cycle"]["error_nm"] is None
    json.dumps(edge,allow_nan=False)


def test_noncentral_pose_controls_frame_ribbon_and_sampling():
    pose = POSE|dict(anchor="26",station=101,spacing=62,ribbon=37,slab=0)
    cut = s.render({},pose)
    large = s.render({},pose|dict(ribbon=83))
    deeper = s.render({},pose|dict(depth=62))
    assert cut["faces"]==["26"] and deeper["faces"]==["27"]
    np.testing.assert_allclose(np.array(cut["matrix"])[:2,3],s.TRACES[1,101]*s.PITCH)
    assert cut["ribbon_nm"]==37 and large["ribbon_nm"]==83
    assert cut["matrix"]==large["matrix"]
    assert cut["geometry_digest"]!=large["geometry_digest"]
    assert cut["width_nm"]<large["width_nm"]
    assert s.render({},pose|dict(omit="26"))["support"]==0
    assert s.render({},pose|dict(anchor="31",depth=1))["support"]==0
    assert s.render({},pose|dict(anchor="25",depth=-1))["support"]==0


@pytest.mark.parametrize("key",["anchor","ribbon"])
def test_pose_has_no_implicit_anchor_or_ribbon(key):
    with pytest.raises(ValueError):
        s.render({}, {k:v for k,v in POSE.items() if k!=key})
