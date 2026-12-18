"""Controller-free policy checks plus a reproducible, synthetic decision benchmark."""

import random
from collections import Counter

import pytest

from interplane import operations as ops
from interplane import policy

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


def setup_case(limit=10):
    p = {
        "geometry": 0,
        "selection": {"view": "gap", "x": 437, "y": 352, "w": 344, "h": 165},
        "pose": POSE.copy(),
        "objective": "Investigate this apparent gap.",
        "limit": limit,
        "used": 0,
        "edits": {},
        "previous": {},
    }
    return p, [{"seq": 1, "kind": "created", "geometry": 0}]


def record(events, p, kind, **fields):
    events.append(
        {"seq": len(events) + 1, "geometry": p["geometry"], "kind": kind, **fields}
    )


def propose(p, events):
    p["used"] += 1
    record(events, p, "turn")
    d = policy.local(p, events)
    assert d == policy.local(p, events)
    assert all(1 <= n < len(events) for n in d["evidence_refs"])
    assert all(d[k].strip() for k in ("reason", "decision_rule", "expectation"))
    ops.validate(d["op"], d["args"])
    return d


def test_released_gap_runs_without_automatic_edits():
    p, events = setup_case()
    for _ in range(p["limit"]):
        d = propose(p, events)
        r = ops.execute(d["op"], d["args"], p, events)
        record(events, p, "operation", result=r, **d)
        if d["op"] in ops.CUTS:
            p["pose"] = r["pose"]
        if d["op"] == "finish":
            break
    actions = [e for e in events if "op" in e]
    assert any(e["op"] in ops.CUTS for e in actions)
    assert actions[-1]["op"] == "finish"
    assert "nm" in actions[-1]["args"]["verdict"]
    assert not p["edits"]


@pytest.mark.parametrize(
    ("question", "op"),
    [
        ("Measure intensity", "profile"),
        ("Check drift", "register_faces"),
        ("Inspect strand identity", "check_tracking"),
        ("Measure band width", "acquire_virtual_tem"),
        ("Trace an independent strand", "independent_track"),
    ],
)
def test_question_and_anchor_drive_first_measurement(question, op):
    p, events = setup_case()
    p["objective"] = question
    p["pose"].update(anchor="30", station=87, ribbon=65)
    p["selection"].update(view="29", x=17, y=41)
    d = propose(p, events)
    assert d["op"] == op
    if op == "profile":
        assert d["args"] == p["selection"]
    if op == "register_faces":
        assert d["args"] == {"anchor": "30", "station": 87}
    if op == "acquire_virtual_tem":
        assert d["args"] == p["pose"]


def test_same_observation_alters_action_with_different_ribbon_width():
    p, events = setup_case()
    p["objective"] = "Check contour identity"
    record(
        events,
        p,
        "operation",
        op="check_tracking",
        args={"station": 142},
        result={"peak_face": "26", "steps_nm": [55]},
    )
    record(
        events,
        p,
        "operation",
        op="register_faces",
        args={"anchor": "28", "station": 142},
        result={},
    )
    assert propose(p, events)["args"]["face"] == "26"
    p["pose"]["ribbon"] = 65
    assert propose(p, events)["args"]["face"] == "28"


def test_causal_alternatives_need_measured_support():
    p, events = setup_case()
    p["objective"] = "Why does apparent width change?"
    d = propose(p, events)
    assert d["op"] == "acquire_virtual_tem"
    record(events, p, "operation", result={"width_nm": 41, "support": 0.92}, **d)
    d = propose(p, events)
    assert d["op"] == "hypotheses" and "92.0%" in d["args"]["alternatives"]


@pytest.mark.parametrize(
    ("text", "op"),
    [
        ("Omit S0028", "acquire_virtual_tem"),
        ("Tilt to 35 degrees", "acquire_virtual_tem"),
        ("Tilt to 99 degrees", "review"),
        ("Leave the edge alone", "review"),
        ("Check tracking at station 134", "check_tracking"),
        ("revisit registration", "register_faces"),
    ],
)
def test_human_guidance_is_not_a_note(text, op):
    p, events = setup_case()
    record(events, p, "note", reason=text)
    assert propose(p, events)["op"] == "acquire_virtual_tem"
    record(events, p, "guidance", reason=text)
    d = propose(p, events)
    assert d["op"] == op and d["evidence_refs"] == [4]


def test_correction_invalidates_old_proposal():
    p, events = setup_case()
    record(
        events,
        p,
        "operation",
        op="optimize_contour",
        args={"face": "28", "station": 142},
        result={"points": []},
    )
    p["geometry"] = 1
    record(
        events, p, "edit", op="edit", args={"face": "28", "points": [[142, 520, 722]]}
    )
    d = propose(p, events)
    assert (
        d["op"] == "compare_fixed_pose"
        and d["args"] == p["pose"]
        and d["evidence_refs"] == [3]
    )


@pytest.mark.parametrize("limit", [1, 2, 3, 4, 5])
def test_short_limits_preserve_a_summary(limit):
    p, events = setup_case(limit)
    for _ in range(limit):
        d = propose(p, events)
        record(events, p, "operation", result={}, **d)
    assert d["op"] == "finish" and d["args"]["verdict"]


# Truth keys and cut responses stay outside the observations passed to local().
# These are synthetic instrument receipts, not simulated microscopy images.
KNOWN = ("drift", "wrong strand", "angle", "slab")
AMBIGUOUS = ("tie", "unsupported")


def observe(case, op, args, events):
    if op == "register_faces":
        return {"raw": [120 if case == "drift" else 20], "global": [10]}
    if op == "check_tracking":
        return {"peak_face": "29", "steps_nm": [85 if case == "wrong strand" else 10]}
    if op == "optimize_contour":
        return {"points": [[142, 500, 711]], "unsupported": []}
    if op not in ops.CUTS:
        return {}
    supported = case != "unsupported" and args["omit"] == "none"
    matched = (
        op == "compare_contours"
        and case == "wrong strand"
        and events[args["proposal"] - 1]["args"]["face"] == "29"
    )
    effect = (
        matched
        or (case == "drift" and args["registration"] == "raw")
        or (case == "angle" and args["angle"] != 0)
        or (case == "slab" and args["slab"] == 35)
    )
    return {
        "support": float(supported),
        "width_nm": (70 if effect else 50) if supported else None,
        "common": int(supported and op == "compare_contours"),
        "changed": int(matched),
        "max_delta_nm": 20 if matched else 0,
    }


def options(p, events):
    # Draw once without replacement from this finite subset of legal requests.
    yield "independent_track", {}
    yield "register_faces", {"anchor": "28", "station": 142}
    yield "check_tracking", {"station": 142}
    yield "profile", p["selection"]
    for face in ("28", "29"):
        for op in ("optimize_contour", "review"):
            yield op, {"face": face, "station": 142}
    for e in events:
        if e.get("op") == "optimize_contour":
            yield "compare_contours", {**POSE, "proposal": e["seq"]}
    for patch in (
        {},
        {"angle": 30},
        {"slab": 35},
        {"omit": "28"},
        {"omit": "29"},
        {"registration": "raw"},
        {"slab": 0},
    ):
        yield "acquire_virtual_tem", {**POSE, **patch}


def benchmark(case, mode, seed=0):
    p, events = setup_case()
    p["objective"] = "Compare drift, tracking, width, slab and face support."
    rng = random.Random(seed)
    fixed = [
        ("profile", p["selection"]),
        ("register_faces", {"anchor": "28", "station": 142}),
        ("check_tracking", {"station": 142}),
        ("optimize_contour", {"face": "28", "station": 142}),
        ("compare_contours", {**POSE, "proposal": 5}),
        ("acquire_virtual_tem", {**POSE, "angle": 30}),
        ("acquire_virtual_tem", {**POSE, "slab": 35}),
        ("acquire_virtual_tem", {**POSE, "omit": "28"}),
        ("review", {"face": "28", "station": 142}),
    ]
    taken = []
    for i in range(10):
        p["used"] = i + 1
        if mode == "adaptive" or i == 9:
            d = policy.local(p, events)
            op, args = d["op"], d["args"]
        elif mode == "fixed":
            op, args = fixed[i]
        else:
            op, args = rng.choice([a for a in options(p, events) if a not in taken])
        ops.validate(op, args)
        if op == "compare_contours":
            ops.proposal(events, args["proposal"], p["geometry"])
        r = observe(case, op, args, events)
        record(events, p, "operation", result=r, op=op, args=args)
        if op in ops.CUTS:
            p["pose"] = {k: args[k] for k in ops.POSE_FIELDS}
        taken.append((op, args))
        if op == "finish":
            break
    assert op == "finish" and len(taken) == 10
    # An informative comparison needs a measured baseline and a changed outcome.
    # A paired trial includes its own baseline, even when no separate cut was run.
    cuts = [e for e in events if e.get("op") in ops.CUTS]
    nominal = any(
        e["result"]["width_nm"] == 50
        and all(e["args"][k] == v for k, v in POSE.items())
        for e in cuts
    )
    perturbed = any(e["result"]["width_nm"] == 70 for e in cuts)
    paired = any(e.get("result", {}).get("max_delta_nm") == 20 for e in events)
    return Counter(
        useful=int(case in KNOWN and (paired or (nominal and perturbed))),
        abstentions=int(
            case in AMBIGUOUS
            and (
                "No width estimate" in args["verdict"]
                or "Median widths tied" in args["verdict"]
                or "no measurable width" in args["verdict"]
            )
        ),
        reviews=sum(op == "review" for op, _ in taken),
        wrong_edits=sum(op in ("edit", "accept") for op, _ in taken),
        turns=len(taken),
    )


def test_policy_benchmark():
    for mode, n in (("adaptive", 1), ("fixed", 1), ("random", 100)):
        results = [
            benchmark(case, mode, seed)
            for seed in range(n)
            for case in KNOWN + AMBIGUOUS
        ]
        totals = sum(results, Counter())
        print(mode, n, dict(totals))
        assert totals["turns"] == 60 * n and totals["wrong_edits"] == 0
        assert totals["abstentions"] <= 2 * n
        if mode == "adaptive":
            assert totals["useful"] == 4 and totals["abstentions"] == 2
