"""Exercise session isolation, concurrent human actions and durable controller state.

All SQLite roots are private pytest fixtures. Provider calls are always replaced.
"""

import copy
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from interplane import drivers, ledger
from interplane import operations as ops
from interplane.__main__ import PROTOCOL, create_app, ownership

POSE = {
    "anchor": "28",
    "ribbon": 50,
    "station": 142,
    "angle": 0,
    "slab": 70,
    "spacing": 70,
    "depth": 0,
    "omit": "none",
    "registration": "global",
    "renderer": "occupancy",
}

REGION = {"view": "gap", "x": 437, "y": 352, "w": 344, "h": 165}
POINT = {"face": "28", "points": [[142, 530, 721]], "reason": "Track the inner strand."}
USAGE = {"input_tokens": 103, "output_tokens": 27, "model": "fixture"}
HEADERS = {"X-Interplane": PROTOCOL}


def payload(action, actor="Ada", **kwargs):
    return {"request_id": uuid4().hex, "actor": actor, "action": action, **kwargs}


def command(studio, ident, action, revision=0, **kwargs):
    return studio.command(payload(action, id=ident, revision=revision, **kwargs))


def create(studio, **kwargs):
    return studio.command(
        payload("create", selection=REGION, pose=POSE, objective="Test a gap", **kwargs)
    )["id"]


def remote(studio, ident, limit=3):
    command(studio, ident, "start", backend="claude", limit=limit, consent=True)


def proposal(op="profile", args=None, refs=None):
    return {
        "op": op,
        "args": REGION if args is None else args,
        "reason": "Separate alternatives.",
        "expectation": "Tracking changes the width.",
        "decision_rule": "Inspect adjacent strands.",
        "evidence_refs": [1] if refs is None else refs,
    }, USAGE


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(
        drivers,
        "status",
        lambda: {
            k: {"available": True, "model": "fixture"} for k in ("claude", "codex")
        },
    )

    def unexpected(*args, **kwargs):
        pytest.fail("Unexpected provider access")

    monkeypatch.setattr(drivers, "decide", unexpected)
    return ledger.Studio(tmp_path)


def test_two_clients_duplicate_id_stale_revision_and_immutable_history(desk):
    ident = create(desk)
    req = payload("edit", id=ident, revision=0, **POINT)
    with ThreadPoolExecutor(2) as pool:
        one, two = pool.map(desk.command, [req, req])
    assert one == two == {"id": ident, "cursor": 2}
    with pytest.raises(ledger.Conflict):
        desk.command({**req, "reason": "Changed payload"})
    with pytest.raises(ledger.Conflict):
        command(desk, ident, "edit", actor="Bea", **POINT)
    for statement in ("UPDATE history SET seq=seq", "DELETE FROM history"):
        with pytest.raises(sqlite3.IntegrityError), desk.db(True) as db:
            db.execute(statement)
    snap = desk.snapshot(ident)
    assert snap["plan"]["edits"] == {"28/142": [530, 721]}
    assert ledger.verify(snap, True) == snap["events"][1]["hash"]


@pytest.mark.parametrize(
    "intervention,status",
    [
        ("pause", "paused"),
        ("cancel", "cancelled"),
        ("edit", "queued"),
        ("guidance", "queued"),
        ("note", "queued"),
    ],
)
def test_intervene_during_remote_decision(desk, monkeypatch, intervention, status):
    ident = create(desk)
    remote(desk, ident)
    calls = []
    waiting = threading.Event()
    release = threading.Event()

    def decide(backend, packet, tools):
        calls.append(packet)
        assert backend == "claude" and packet["preview_png"]
        assert not {"edit", "accept", "reject"} & tools.keys()
        waiting.set()
        assert release.wait(10)
        return proposal()

    monkeypatch.setattr(drivers, "decide", decide)
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(desk.tick, ident)
        try:
            assert waiting.wait(10)
            # A second worker cannot spend another turn on this investigation.
            desk.tick(ident)
            if intervention == "edit":
                command(desk, ident, "edit", actor="Bea", **POINT)
            elif intervention in {"note", "guidance"}:
                command(desk, ident, intervention, reason="Try tilt 25", actor="Bea")
            else:
                command(desk, ident, intervention)
        finally:
            release.set()
        job.result(timeout=10)
    doc = desk.snapshot(ident)
    p = doc["plan"]
    last = doc["events"][-1]
    assert len(calls) == 1 and p["status"] == status
    assert (p["used"], p["input_tokens"], p["output_tokens"]) == (1, 103, 27)
    assert last["usage"] == USAGE and last["input_revision"] == 0
    assert last["kind"] == ("operation" if intervention == "note" else "discarded")
    if intervention == "edit":
        assert p["edits"] == {"28/142": [530, 721]} and p["dirty"]
        assert not any(e.get("op") == "profile" for e in doc["events"])
    if intervention == "guidance":
        desk.tick(ident)
        assert calls[1]["guidance"][-1]["reason"] == "Try tilt 25"
        assert calls[1]["remaining"] == 2
    ledger.verify(doc, True)
    assert len(calls) == (2 if intervention == "guidance" else 1)


def test_branch_every_event_preserves_selected_state(desk):
    ident = create(desk, snapshot={"zoom": 3.5})
    command(desk, ident, "note", reason="Review station", snapshot={"zoom": 8})
    command(
        desk,
        ident,
        "operation",
        op="acquire_virtual_tem",
        args={**POSE, "angle": 20},
        reason="Tilt control",
    )
    command(desk, ident, "edit", **POINT)
    desk.recut(ident)
    command(desk, ident, "start", revision=1, backend="local", limit=2)
    desk.tick(ident)
    command(desk, ident, "cancel", revision=1)
    parent = desk.snapshot(ident)
    assert parent["events"][3]["stale"] == [3]
    assert parent["events"][4]["kind"] == "recomputed"
    for e in parent["events"]:
        branch = create(desk, parent=ident, through=e["seq"], actor="Bea")
        child = desk.snapshot(branch)
        ledger.verify(child, True)
        assert child["manifest"]["inherited"] == e["hash"]
        p = child["plan"]
        assert p["edits"] == e["edits"] and p["pose"] == e["pose"]
        assert p["owner"] == "Bea" and p["status"] == "ready" and p["used"] == 0
        command(
            desk, branch, "edit", actor="Bea", **{**POINT, "points": [[142, 495, 721]]}
        )
    assert desk.snapshot(ident) == parent
    for through in [0, len(parent["events"]) + 1, True]:
        with pytest.raises(ValueError):
            create(desk, parent=ident, through=through)


def test_proposal_cannot_overwrite_a_newer_manual_point(desk):
    ident = create(desk)
    command(
        desk,
        ident,
        "operation",
        op="optimize_contour",
        args={"face": "28", "station": 142},
        reason="Check edges",
    )
    command(desk, ident, "edit", **POINT)
    with pytest.raises(ValueError):
        command(desk, ident, "accept", revision=1, proposal=2, reason="Stale")
    command(
        desk,
        ident,
        "operation",
        revision=1,
        op="optimize_contour",
        args={"face": "28", "station": 142},
        reason="Repeat with correction fixed",
    )
    changed = desk.snapshot(ident)["events"][-1]["result"]["points"]
    assert all(index != 142 for index, x, y in changed)
    command(
        desk, ident, "accept", revision=1, proposal=4, reason="Accept the other changes"
    )
    after = desk.snapshot(ident)
    assert after["plan"]["edits"]["28/142"] == [530, 721]
    ledger.verify(after, True)


def test_stale_recomputation_cannot_publish_over_newer_edit(desk, monkeypatch):
    ident = create(desk)
    command(desk, ident, "edit", **POINT)
    execute = ops.execute

    def changed(op, args, p, events):
        command(
            desk, ident, "edit", revision=1, **{**POINT, "points": [[142, 516, 711]]}
        )
        return execute(op, args, p, events)

    with monkeypatch.context() as m:
        m.setattr(ops, "execute", changed)
        desk.recut(ident)
    before = desk.snapshot(ident)
    assert before["events"][-1]["kind"] == "discarded"
    assert before["plan"]["dirty"] and before["plan"]["edits"] == {"28/142": [516, 711]}
    desk.recut(ident)
    final = desk.snapshot(ident)
    assert not final["plan"]["dirty"] and final["events"][-1]["geometry"] == 2
    ledger.verify(final, True)


@pytest.mark.parametrize("inflight", [True, False])
def test_crash_resume_consent_ownership_and_budget(
    desk, tmp_path, monkeypatch, inflight
):
    class LostProcess(BaseException):
        pass

    calls = []

    def decide(*_):
        calls.append("request")
        if inflight and len(calls) == 1:
            raise LostProcess()
        return proposal()

    monkeypatch.setattr(drivers, "decide", decide)
    with ownership(tmp_path):
        with pytest.raises(RuntimeError), ownership(tmp_path):
            pytest.fail("Duplicate storage owner")
        ident = create(desk)
        remote(desk, ident, limit=2)
        if inflight:
            with pytest.raises(LostProcess):
                desk.tick(ident)
    with ownership(tmp_path):
        reopened = ledger.Studio(tmp_path)
        reopened.recover()
        reopened.tick(ident)
        p = reopened.snapshot(ident)["plan"]
        assert p["status"] == "paused" and p["used"] == len(calls) == int(inflight)
        with pytest.raises(ValueError):
            command(reopened, ident, "resume")
        command(reopened, ident, "resume", consent=True)
        for _ in range(3):
            reopened.tick(ident)
        final = reopened.snapshot(ident)
        assert final["plan"]["status"] == "exhausted" and len(calls) == 2
        with pytest.raises(ledger.Conflict):
            command(reopened, ident, "resume", consent=True)
        ledger.verify(final, True)
        assert len(calls) == 2


@pytest.mark.parametrize(
    "op,args,refs",
    [
        ("edit", POINT, [1]),
        ("accept", {"proposal": 1}, [1]),
        ("acquire_virtual_tem", {**POSE, "angle": 999}, [1]),
        ("profile", REGION, [True]),
        ("profile", REGION, [3]),
        ("profile", REGION, [999]),
        ("profile", {"extra": "field"}, [1]),
    ],
)
def test_illegal_agent_requests_still_account_for_usage(
    desk, monkeypatch, op, args, refs
):
    ident = create(desk)
    remote(desk, ident)
    monkeypatch.setattr(drivers, "decide", lambda *_: proposal(op, args, refs))
    desk.tick(ident)
    doc = desk.snapshot(ident)
    p = doc["plan"]
    assert p["status"] == "failed" and p["used"] == 1 and not p["edits"]
    assert p["input_tokens"] == 103 and p["output_tokens"] == 27
    assert doc["events"][-1]["kind"] == "failed"
    assert not any("product" in e for e in doc["events"])


@pytest.mark.parametrize(
    "key,value",
    [
        ("used", 100),
        ("pose", {**POSE, "angle": 27}),
        ("owner", "Bea"),
        ("input_tokens", 500),
        ("backend", "claude"),
        ("status", "completed"),
    ],
)
def test_replay_verifies_controller_metadata(desk, key, value):
    doc = desk.snapshot(create(desk))
    doc["plan"][key] = value
    with pytest.raises(ValueError):
        ledger.verify(doc, True)


def test_wrong_product_chain_and_version_fail_independently(desk, monkeypatch):
    ident = create(desk)
    command(
        desk,
        ident,
        "operation",
        op="profile",
        args=REGION,
        reason="Check local intensity",
    )
    original = desk.snapshot(ident)
    doc = copy.deepcopy(original)
    e = doc["events"][-1]
    e["result"]["values"][0] += 1
    with pytest.raises(ValueError):
        ledger.verify(doc)
    # Even an internally consistent replacement receipt cannot reproduce the pixels.
    e["product"] = ledger.digest(e["result"])
    e.pop("hash")
    e["hash"] = ledger.digest(e)
    with pytest.raises(ValueError):
        ledger.verify(doc, True)
    monkeypatch.setattr(ops, "VERSION", "unavailable-version")
    with pytest.raises(ValueError):
        ledger.verify(original, True)
    with pytest.raises(ledger.Conflict):
        command(desk, ident, "edit", **POINT)
    assert desk.snapshot(ident) == original


def test_user_pose_committed_during_recut_is_preserved(desk, monkeypatch):
    ident = create(desk)
    command(desk, ident, "edit", **POINT)
    newer = {**POSE, "angle": 38}
    execute = ops.execute

    def intervening_cut(op, args, p, events):
        if op == "compare_fixed_pose":
            command(
                desk,
                ident,
                "operation",
                revision=1,
                op="acquire_virtual_tem",
                args=newer,
                reason="User angle",
            )
        return execute(op, args, p, events)

    with monkeypatch.context() as m:
        m.setattr(ops, "execute", intervening_cut)
        desk.recut(ident)
    doc = desk.snapshot(ident)
    assert doc["plan"]["pose"] == newer
    assert doc["events"][-1]["args"]["angle"] == 0
    assert not doc["plan"]["dirty"]
    ledger.verify(doc, True)


def test_api_origin_checks_and_validation(desk):
    client = create_app(desk).test_client()
    ident = create(desk)
    url = "/api/runs/" + ident
    d = payload("start", id=ident, revision=0, backend="claude", limit=2)
    assert client.get(url, base_url="http://bad.example").status_code == 403
    for headers in [
        {},
        {**HEADERS, "Origin": "https://bad.example"},
        {**HEADERS, "Sec-Fetch-Site": "cross-site"},
    ]:
        assert client.post("/api/command", headers=headers, json=d).status_code == 403
    assert (
        client.post("/api/command", headers=HEADERS, data="string").status_code == 403
    )
    assert (
        client.post(
            "/api/command", headers=HEADERS, json={**d, "consent": "yes"}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/command",
            headers=HEADERS,
            json={**d, "consent": True, "extra": "x" * 65000},
        ).status_code
        == 413
    )
    for key, value in [
        ("actor", "SYSTEM"),
        ("actor", "local"),
        ("limit", True),
        ("limit", 0),
        ("limit", 31),
        ("request_id", " "),
        ("backend", "other"),
    ]:
        bad = {**d, "backend": "local", key: value}
        assert client.post("/api/command", headers=HEADERS, json=bad).status_code == 400
    assert (
        client.post(
            "/api/command", headers=HEADERS, json={**d, "revision": True}
        ).status_code
        == 409
    )
    assert client.get(url).json["plan"]["cursor"] == 1
    assert client.get(url + "/verify").json["operations"] == 0
    assert client.get(url + "?download").headers["Cache-Control"] == "no-store"
    assert client.get("/api/image/missing").status_code == 400


@pytest.mark.parametrize("bad", [[], ["invalid"], "invalid", False, 16, {}])
def test_reject_non_object_payloads(desk, bad):
    client = create_app(desk).test_client()
    for endpoint in ("/api/preview", "/api/command"):
        assert client.post(endpoint, headers=HEADERS, json=bad).status_code == 400
    assert desk.list() == []


def test_preview_requires_integer_revision_and_never_publishes(desk, monkeypatch):
    client = create_app(desk).test_client()
    ident = create(desk)
    doc = desk.snapshot(ident)
    monkeypatch.setattr(ops, "execute", lambda *_: {"preview": True})
    for rev in (False, 0.0, "0", 1, None):
        data = {"id": ident, "revision": rev, "pose": POSE}
        assert client.post("/api/preview", headers=HEADERS, json=data).status_code in (
            400,
            409,
        )
    for record in ({"event": 1, "revision": 0}, {"revision": 0}):
        data = {"id": ident, "pose": POSE, **record}
        assert (
            client.post("/api/preview", headers=HEADERS, json=data).status_code == 200
        )
    assert desk.snapshot(ident) == doc


def test_portable_replay_in_an_empty_studio_without_a_model(
    tmp_path, desk, monkeypatch
):
    ident = create(desk)
    calls = []

    def decide(*_):
        calls.append("fixture")
        return proposal("finish", {"verdict": "Unresolved"})

    monkeypatch.setattr(drivers, "decide", decide)
    remote(desk, ident)
    desk.tick(ident)
    assert len(calls) == 1
    client = create_app(desk).test_client()
    exported = client.get("/api/runs/" + ident + "?download").json
    assert exported["plan"]["status"] == "completed"
    empty = ledger.Studio(tmp_path / "empty")
    other = create_app(empty).test_client()
    response = other.post("/api/replay", headers=HEADERS, json=exported)
    assert response.status_code == 200
    assert response.json == {"head": exported["events"][-1]["hash"], "operations": 1}
    exported["events"][-1]["usage"]["input_tokens"] += 1
    assert other.post("/api/replay", headers=HEADERS, json=exported).status_code == 400
    assert empty.list() == [] and len(calls) == 1


def test_pending_edit_recovers_once_and_blocks_local_turns(desk, tmp_path):
    ident = create(desk)
    command(desk, ident, "start", backend="local", limit=1)
    command(desk, ident, "edit", **POINT)
    reopened = ledger.Studio(tmp_path)
    reopened.recover()
    reopened.tick(ident)
    assert reopened.snapshot(ident)["plan"]["used"] == 0
    reopened.recut(ident)
    reopened.recut(ident)
    reopened.tick(ident)
    restarted = ledger.Studio(tmp_path)
    restarted.recover()
    restarted.recover()
    restarted.tick(ident)
    doc = restarted.snapshot(ident)
    assert doc["plan"]["status"] == "completed"
    assert doc["plan"]["used"] == 1
    assert sum(e["kind"] == "recomputed" for e in doc["events"]) == 1
    assert doc["plan"]["edits"] == {"28/142": [530, 721]}
    assert ledger.verify(doc, True) == doc["events"][-1]["hash"]


def test_pause_and_resume_before_old_response_returns(desk, monkeypatch):
    ident = create(desk)
    remote(desk, ident)

    def response(*_):
        command(desk, ident, "pause")
        command(desk, ident, "resume", consent=True)
        return proposal()

    monkeypatch.setattr(drivers, "decide", response)
    desk.tick(ident)
    first = desk.snapshot(ident)
    assert (
        first["events"][-1]["kind"] == "discarded"
        and first["plan"]["status"] == "queued"
    )
    monkeypatch.setattr(
        drivers, "decide", lambda *_: proposal("finish", {"verdict": "Unresolved"})
    )
    desk.tick(ident)
    final = desk.snapshot(ident)
    assert final["plan"]["status"] == "completed"
    assert final["plan"]["input_tokens"] == 206 and final["plan"]["output_tokens"] == 54
    assert [e["op"] for e in final["events"] if "op" in e] == ["finish"]
    ledger.verify(final, True)
