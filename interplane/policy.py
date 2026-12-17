"""Offline evidence selection. The controller owns execution and authorizations."""

import math
import re

from .operations import CUTS, POSE_FIELDS, validate


def _decision(op, args, reason, expectation, rule, *sources):
    validate(op, args)
    refs = list(dict.fromkeys(e["seq"] for e in sources if e))
    return {
        "op": op,
        "args": args,
        "reason": reason,
        "expectation": expectation,
        "decision_rule": rule,
        "evidence_refs": refs,
    }


def _result(event):
    return (event.get("result") or {}) if event else {}


def _finish(question, history):
    """Report measured outcomes, including absent support, without a diagnostic label."""
    findings = []
    refs = []
    for e in reversed(history):
        r = _result(e)
        if not r or e.get("op") in {"hypotheses", "finish", "commission"}:
            continue
        if e.get("op") in CUTS:
            a = e["args"]
            trial = f"S{a['anchor']} at station {a['station']}, {a['angle']}°, slab {a['slab']} nm"
            if a["omit"] != "none":
                trial += f", excluding S{a['omit']}"
            if r.get("width_nm") is None:
                fact = f"{trial} yielded no measurable width"
            else:
                fact = f"{trial} yielded {r['width_nm']} nm"
            if r.get("support") is not None:
                fact += f" with {r['support']:.1%} pixel support"
            if r.get("common") and r.get("max_delta_nm") is not None:
                fact += f". The largest paired change was {r['max_delta_nm']} nm over {r['common']} shared rows"
        else:
            fact = r.get("summary", "")
        if not fact:
            continue
        findings.append(f"#{e['seq']} {fact[:180].rstrip('.')}.")
        refs.append(e)
        if len(refs) == 3:
            break
    if not findings:
        findings.append("No measured observation is available for this question.")
    widths = [_result(e).get("width_nm") for e in history if e.get("op") in CUTS]
    measured = [w for w in widths if w is not None]
    if widths and not measured:
        findings.insert(0, f"No width estimate was supported in {len(widths)} trials.")
    elif len(measured) > 1 and len(set(measured)) == 1:
        findings.insert(
            0,
            f"Median widths tied at {measured[0]} nm across {len(measured)} measurable trials.",
        )
    if widths:
        refs.extend(e for e in history if e.get("op") in CUTS)
    verdict = " ".join(reversed(findings))
    return _decision(
        "finish",
        {"verdict": verdict},
        f"For “{question[:140]}” the available record supports only the reported observations. {verdict}",
        "An independent observation could test whether these results persist.",
        "Reopen if the researcher supplies new evidence or revises the selected geometry.",
        *refs,
    )


def _explicit(text, pose):
    """Numeric directions and omission use the active tool schema as authority."""
    patch = {}
    for field, terms in (
        ("angle", "angle|tilt"),
        ("slab", "slab|thickness"),
        ("depth", "depth"),
        ("spacing", "spacing|pitch"),
        ("ribbon", "ribbon"),
        ("station", "station"),
    ):
        match = re.search(rf"\b(?:{terms})\s*(?:to|of|=|:)?\s*(-?\d+)\b", text)
        if match:
            patch[field] = int(match[1])
    found = re.search(r"\b(?:s|face\s*)0*(\d+)\b", text)
    if found and re.search(r"\b(?:omit|drop|exclude|leave out)\b", text):
        patch["omit"] = found[1]
    elif found and "anchor" in text:
        patch["anchor"] = found[1]
    if patch:
        validate("acquire_virtual_tem", {**pose, **patch})
    return patch


def local(plan, events):
    """Rank legal, untried observations for this question and geometry."""
    question = plan["objective"].strip()
    if not question:
        raise ValueError("Supply an investigation question.")
    history = [
        e
        for e in events
        if e.get("geometry") == plan["geometry"]
        and e["kind"]
        in {
            "operation",
            "recomputed",
            "edit",
            "accept",
            "reject",
            "guidance",
            "created",
        }
    ]
    remaining = plan["limit"] - plan["used"]
    if remaining <= 0:
        return _finish(question, history)
    pose = plan["pose"]
    aim = next(
        (e for e in reversed(history) if e["kind"] in ("guidance", "created")), None
    )
    guidance = aim and aim["kind"] == "guidance"
    text = (aim["reason"] if guidance else question).lower()
    topic = text[:130]
    station = pose["station"]
    anchor = pose["anchor"]
    ribbon = pose["ribbon"]
    focus = {"face": anchor, "station": station}
    region = plan["selection"]

    def latest(op):
        return next(
            (
                e
                for e in reversed(history)
                if e.get("op") == op
                and e.get("args", {}).get("station", station) == station
            ),
            None,
        )

    def review(reason, *refs):
        return _decision(
            "review",
            focus,
            reason,
            f"Native pixels at S{focus['face']}, station {station}, may resolve the question.",
            "Keep the current revision until the researcher confirms the interpretation.",
            *refs,
        )

    if (
        guidance
        and history[-1] == aim
        and re.search(r"\b(?:avoid|never|don.t|not|stop|alone)\b", text)
    ):
        return review("Confirm the researcher's restriction before continuing.", aim)
    try:
        patch = _explicit(text, pose)
    except ValueError:
        return (
            review("The requested change falls outside this instrument's range.", aim)
            if not latest("review")
            else _finish(question, history)
        )
    if guidance and latest("review") and latest("review")["seq"] > aim["seq"]:
        return _finish(question, history)
    if guidance and history[-1] == aim and patch:
        if set(patch) == {"station"} and re.search("track|drift", text):
            return _decision(
                "check_tracking",
                patch,
                "Inspect the requested station.",
                "Registered steps may identify a local discrepancy.",
                "Inspect neighbouring faces if a step stands out.",
                aim,
            )
        return _decision(
            "acquire_virtual_tem",
            {**pose, **patch},
            "Apply the requested settings to the active geometry.",
            "The new cut will expose the effect on support and width.",
            "Compare with the prior cut only on shared measured rows.",
            aim,
        )
    edit = latest("edit") or latest("accept")
    paired = latest("compare_fixed_pose")
    if edit and not paired:
        return _decision(
            "compare_fixed_pose",
            pose,
            "The researcher changed the geometry. Hold the cutting plane fixed.",
            "An intersecting correction may alter the projected width.",
            "Measure only paired rows before assigning an effect to this edit.",
            edit,
        )

    # Each candidate has a reason to exist in the question or a recorded observation.
    options = []

    def offer(priority, op, args, reason, expectation, rule, *refs):
        if any(e.get("op") == op and e["args"] == args for e in history):
            return
        options.append(
            (priority, _decision(op, args, reason, expectation, rule, aim, *refs))
        )

    alignment = bool(re.search("drift|align|regist|translation|shift", text))
    paths = bool(
        re.search("track|strand|boundary|contour|edge|path|route|identity", text)
    )
    native = bool(re.search("intens|profile|contrast|pixel|native|gr[ae]y", text))
    loss = bool(re.search("omit|exclude|interrupt|gap|aperture|missing|support", text))
    angle = bool(re.search("angle|tilt|oblique|orient|fold|width|thick", text))
    slab = bool(re.search("slab|overlap|band|thick", text))
    projected = bool(
        loss
        or angle
        or slab
        or patch
        or re.search("cut|section|project|geometry|ribbon|spacing", text)
    )
    geometry_interest = paths or alignment or loss or bool(edit)
    if native or not (geometry_interest or projected):
        offer(
            85,
            "profile",
            region,
            f"Inspect the selected field for “{topic}”.",
            "The native row can show whether a contrast feature crosses the selection.",
            "Check the range before interpreting structure from intensity alone.",
        )
    if "independent" in text and paths:
        offer(
            100,
            "independent_track",
            {},
            "Test the requested independent route.",
            "An independently initialized path may diverge from the current trace.",
            "Check identity at divergences before treating a path as confirmed.",
        )
    reg = latest("register_faces")
    track = latest("check_tracking")
    r = _result(reg)
    gain = max(
        (a - b for a, b in zip(r.get("raw", []), r.get("global", []))), default=0
    )
    peak = max(_result(track).get("steps_nm", []), default=0)
    if geometry_interest:
        offer(
            92 if alignment else 65,
            "register_faces",
            {"anchor": anchor, "station": station},
            f"Measure displacement around S{anchor}, station {station}.",
            "A shared translation should reduce midpoint errors.",
            "Compare local and global alignment before inferring a shape change.",
        )
        offer(
            93 if paths or paired else 64,
            "check_tracking",
            {"station": station},
            f"Inspect the registered step at station {station}."
            + (
                f" The largest reduction in median error is {gain:.1f} nm."
                if reg
                else ""
            ),
            "Aligned adjacent traces can still separate locally.",
            "Inspect large steps against the assumed ribbon width.",
            reg,
            edit,
            paired,
        )
    if peak >= ribbon and _result(track).get("peak_face"):
        focus["face"] = _result(track)["peak_face"]
    proposed = latest("optimize_contour")
    rejected = latest("reject")
    comparison = latest("compare_contours")
    if track and (paths or peak >= ribbon or loss) and not proposed and not paired:
        offer(
            87 if peak >= ribbon else 58,
            "optimize_contour",
            focus,
            f"Largest step {peak:.1f} nm against a {ribbon} nm ribbon. Inspect native edges at S{focus['face']}.",
            "Paired edges may support an alternate path with the same endpoints.",
            "Retain human constraints and compare before adopting changes.",
            track,
        )
    if (
        proposed
        and (not rejected or rejected["seq"] < proposed["seq"])
        and not comparison
    ):
        result = _result(proposed)
        if result.get("unsupported") and not latest("review"):
            return review(
                f"{len(result['unsupported'])} proposed stations lack support.",
                proposed,
            )
        if result.get("points"):
            offer(
                99,
                "compare_contours",
                {**pose, "proposal": proposed["seq"]},
                f"Test {len(result['points'])} proposed changes at the current pose.",
                "A route-dependent width changes with the candidate contour.",
                "Record differences only on common measured rows.",
                proposed,
            )

    # Use a measured reference pose. Every automatic perturbation changes one field.
    cuts = [
        e
        for e in history
        if e.get("op") in CUTS
        and all(e["args"].get(k) == pose[k] for k in ("station", "anchor"))
    ]
    reference = next(
        (
            e
            for e in reversed(cuts)
            if e.get("actor", "local") not in ("local", "codex", "claude", "system")
        ),
        None,
    )
    reference = reference or (cuts[0] if cuts else None)
    if projected or (reg and gain >= ribbon):
        if not reference:
            offer(
                91 if not geometry_interest else 74,
                "acquire_virtual_tem",
                pose,
                f"Measure the selected pose at S{anchor}, station {station}, before changing it.",
                "The reference cut establishes available support and measurable widths.",
                "Restrict comparisons to supported rows.",
            )
        else:
            base = {k: reference["args"][k] for k in POSE_FIELDS}
            out = _result(reference)

            def vary(priority, key, value, reason):
                if base[key] != value:
                    offer(
                        priority,
                        "acquire_virtual_tem",
                        {**base, key: value},
                        reason,
                        f"Changing {key} alone can alter the measured width or available support.",
                        "Compare the same geometry over shared positions.",
                        reference,
                        reg if key == "registration" else None,
                    )

            for key, value in patch.items():
                vary(
                    96,
                    key,
                    value,
                    f"Test the requested {key} against the reference cut.",
                )
            if out.get("width_nm") is None:
                if base["omit"] != "none":
                    vary(
                        94,
                        "omit",
                        "none",
                        "Restore the omitted observation before inferring an interruption.",
                    )
                if base["slab"]:
                    vary(
                        93,
                        "slab",
                        0,
                        "Inspect a thin section because the reference lacked measurable width.",
                    )
            if loss:
                vary(
                    80,
                    "omit",
                    anchor,
                    f"Test whether loss of S{anchor} removes measurement support.",
                )
            if angle:
                # In-plane run of one spacing projects a rise of one ribbon width.
                tilt = round(math.degrees(math.atan2(ribbon, base["spacing"])))
                tilt = max(1, min(tilt, POSE_FIELDS["angle"]["maximum"]))
                vary(
                    79,
                    "angle",
                    0 if base["angle"] else tilt,
                    "Compare obliquity at fixed geometry and slab.",
                )
            if slab:
                vary(
                    78,
                    "slab",
                    base["slab"] // 2
                    if base["slab"]
                    else min(ribbon, POSE_FIELDS["slab"]["maximum"]),
                    "Isolate the effect of integration thickness on overlapping signals.",
                )
            if reg and (alignment or gain >= ribbon):
                vary(
                    83,
                    "registration",
                    "global" if base["registration"] == "raw" else "raw",
                    f"Test alignment sensitivity after a maximum median change of {gain:.1f} nm.",
                )
    if (
        re.search("why|hypothes|explain|cause", text)
        and reference
        and not latest("hypotheses")
    ):
        support = _result(reference).get("support")
        if support is not None:
            alternatives = (
                f"At S{anchor}, station {station}, the observation persists under a controlled pose change.\n"
                f"The observation changes with section geometry or coverage relative to the {support:.1%} supported reference."
            )
            offer(
                89,
                "hypotheses",
                {"alternatives": alternatives},
                f"Separate explanations of “{topic}” using the measured reference.",
                "The alternatives differ in their response to a controlled perturbation.",
                "Require matched coverage before favoring either interpretation.",
                reference,
            )
    if (
        not latest("review")
        and (remaining == 1 or not options or guidance)
        and (
            peak >= ribbon
            or (reference and _result(reference).get("width_nm") is None)
            or (guidance and not options)
            or (paths and proposed and not options)
        )
    ):
        return review(
            "Request a researcher check where the available observations cannot establish identity.",
            track,
            reference,
            proposed,
            aim,
        )
    if not options:
        return _finish(question, history)
    return max(options, key=lambda entry: entry[0])[1]
