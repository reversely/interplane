"""A user selection and explicit scientific choices are required at every entry point."""
from uuid import uuid4

import pytest

from interplane import collection, ledger, operations
from interplane.__main__ import create_app, PROTOCOL


def inputs():
    return dict(
        request_id=uuid4().hex,
        action="create",
        actor="Researcher",
        objective="Compare deviations on the reference trace.",
        selection=dict(view="bend", x=27, y=34, w=111, h=64),
        pose=dict(anchor="27", station=110, depth=5, angle=16, spacing=56, ribbon=42,
                  slab=62, omit="none", registration="local", renderer="occupancy"),
    )


@pytest.mark.parametrize("key", ["objective", "pose", "selection", *operations.POSE_FIELDS])
def test_incomplete_start_never_fills_from_a_profile(tmp_path, key):
    studio = ledger.Studio(tmp_path)
    client = create_app(studio).test_client()
    payload = inputs()
    (payload if key in payload else payload["pose"]).pop(key)
    response = client.post("/api/command", headers={"X-Interplane": PROTOCOL}, json=payload)
    assert response.status_code == 400
    assert not studio.list()


def test_custom_study_uses_separate_scales_and_station_residuals(tmp_path):
    studio = ledger.Studio(tmp_path)
    req = inputs()
    run = studio.snapshot(studio.command(req)["id"])
    assert run["plan"]["backend"] is None
    for key in ["pose", "selection", "objective"]:
        assert run["plan"][key] == req[key]
    r = operations.execute("register_faces", dict(anchor="27",station=110),
                           run["plan"],run["events"])
    assert r["station_nm"]["global"] != r["global"]
    for i, face in enumerate(collection.FACES[1:-1]):
        assert r["station_nm"]["global"][i] <= r["peaks"]["global"][i]["nm"]
    packet = ledger.packet(run["plan"],run["events"])
    assert packet["source_field_calibration"]["pitch"] == collection.FIELDS["bend"]["pitch"]
    assert packet["serial_nm_per_pixel"]["27"] == collection.FIELDS["27"]["pitch"]
    assert packet["serial_nm_per_pixel"]["27"] != packet["source_field_calibration"]["pitch"]
    assert packet["registration_face_order"] == collection.FACES[1:-1]
    assert "hypotheses" not in packet
    assert packet["question"] == req["objective"]


def test_alternatives_come_from_the_researcher():
    result = operations.execute("hypotheses", {"alternatives":"Intensity drift\nAngle effect"},
                                {"edits":{}}, [])
    assert result["alternatives"] == ["Intensity drift","Angle effect"]
    with pytest.raises(ValueError):
        operations.execute("hypotheses", {"alternatives":"Repeated\nRepeated"}, {"edits":{}}, [])
