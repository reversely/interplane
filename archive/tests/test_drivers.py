"""Offline protocol tests. No CLI process, account or external request required."""

import base64
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from interplane import drivers

IMAGE = base64.b64encode(b"\x89PNG\r\n\x1a\nmarker").decode()
PACKET = {
    "question": "What alters this projected intensity?",
    "pose": {"anchor": "30", "station": 68, "ribbon": 45},
    "preview_png": IMAGE,
    "guidance": "Keep my edit",
    "refs": [3],
}
TOOLS = {
    "inspect": {
        "description": "Inspect a station",
        "input_schema": {
            "type": "object",
            "properties": {"station": {"type": "integer"}},
            "required": ["station"],
        },
    }
}
DECISION = {
    "op": "inspect",
    "args_json": '{"station":4}',
    "reason": "Two possible strands.",
    "expectation": "A fold would change orientation.",
    "decision_rule": "Check tracking if ambiguous.",
    "evidence_refs": [3],
}
USAGE = {
    "input_tokens": 12,
    "output_tokens": 20,
    "cache_read_input_tokens": 3,
    "private": "redact",
}
KEY = "fake-private-key"


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    def unexpected(*args, **kwargs):
        pytest.fail("Unmocked provider access")

    monkeypatch.setattr(drivers, "_ENV", tmp_path / ".env")
    monkeypatch.setattr(drivers.shutil, "which", lambda _: "codex")
    monkeypatch.setattr(drivers.subprocess, "run", unexpected)
    monkeypatch.setattr(drivers.http.client, "HTTPSConnection", unexpected)
    for name in (
        "ANTHROPIC_API_KEY",
        "INTERPLANE_CLAUDE_MODEL",
        "INTERPLANE_CODEX_MODEL",
        "CODEX_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)


def test_server_configuration_only(monkeypatch):
    assert not drivers.status()["claude"]["available"]
    drivers._ENV.write_text("ANTHROPIC_API_KEY=" + KEY)
    info = drivers.status()
    assert info["claude"] == {"available": True, "model": "claude-opus-5-5"}
    assert KEY not in json.dumps(info)
    monkeypatch.setenv("INTERPLANE_CLAUDE_MODEL", "claude-opus-other")
    monkeypatch.setenv("INTERPLANE_CODEX_MODEL", "--other-option")
    for backend in ("claude", "codex", "unknown"):
        with pytest.raises(ValueError, match="unavailable"):
            drivers.decide(backend, PACKET, TOOLS)


def test_codex_read_only_stdin_image_and_cleanup(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("INTERPLANE_CODEX_MODEL", "gpt-5.5")
    root = []

    def run(cmd, **kw):
        root.append(Path(kw["cwd"]))
        assert cmd[:4] == ["codex", "--ask-for-approval", "never", "exec"]
        assert cmd[cmd.index("--model") + 1] == "gpt-5.5"
        assert cmd[cmd.index("--sandbox") + 1] == "read-only"
        assert {
            "--ignore-user-config",
            "--ephemeral",
            "--json",
            "shell_tool",
            "hooks",
            "apps",
            "plugins",
        } <= set(cmd)
        assert "ANTHROPIC_API_KEY" not in kw["env"]
        assert kw["timeout"] and kw["check"] and kw["stderr"] == subprocess.DEVNULL
        assert not kw.get("shell")
        assert PACKET["question"] not in str(cmd)
        context = kw["input"].decode()
        assert PACKET["guidance"] in context and IMAGE not in context
        assert json.loads(context.splitlines()[-1])["packet"]["pose"] == PACKET["pose"]
        assert (root[0] / "preview.png").read_bytes() == base64.b64decode(IMAGE)
        schema = json.loads((root[0] / "decision.json").read_text())
        assert schema["properties"]["op"]["enum"] == list(TOOLS)
        events = [
            {"type": "turn.started"},
            {
                "type": "item.completed",
                "item": {"type": "agent_message", "text": json.dumps(DECISION)},
            },
            {"type": "turn.completed", "usage": USAGE},
        ]
        return SimpleNamespace(
            stdout=b"\n".join(json.dumps(e).encode() for e in events)
        )

    monkeypatch.setattr(drivers.subprocess, "run", run)
    result, usage = drivers.decide("codex", PACKET, TOOLS)
    assert result["args"] == {"station": 4} and result["evidence_refs"] == [3]
    assert usage["model"] == "gpt-5.5" and usage["output_tokens"] == 20
    assert "private" not in usage and not root[0].exists()
    assert PACKET["preview_png"] == IMAGE


@pytest.mark.parametrize(
    "status,stop,model",
    [
        (200, "end_turn", "claude-opus-5-5"),
        (302, "end_turn", "claude-opus-5-5"),
        (200, "max_tokens", "claude-opus-5-5"),
        (200, "end_turn", "other-model"),
    ],
)
def test_claude_structured_output_and_no_redirect(monkeypatch, status, stop, model):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    calls = []

    class Connection:
        def __init__(self, host, timeout):
            assert host == "api.anthropic.com" and timeout

        def request(self, method, url, body, headers):
            assert (method, url) == ("POST", "/v1/messages") and headers[
                "x-api-key"
            ] == KEY
            assert KEY not in body
            data = json.loads(body)
            assert data["model"] == "claude-opus-5-5"
            assert data["output_config"]["format"]["type"] == "json_schema"
            img, text = data["messages"][0]["content"]
            assert img["source"]["data"] == IMAGE
            assert json.loads(text["text"])["operations"] == TOOLS
            assert json.loads(text["text"])["packet"]["pose"] == PACKET["pose"]
            assert IMAGE not in text["text"]
            calls.append(url)

        def getresponse(self):
            reply = {
                "stop_reason": stop,
                "model": model,
                "content": [{"type": "text", "text": json.dumps(DECISION)}],
                "usage": USAGE,
            }
            return SimpleNamespace(status=status, read=lambda _: json.dumps(reply))

        def close(self):
            calls.append("closed")

    monkeypatch.setattr(drivers.http.client, "HTTPSConnection", Connection)
    if (status, stop, model) == (200, "end_turn", "claude-opus-5-5"):
        result, usage = drivers.decide("claude", PACKET, TOOLS)
        assert result["args"] == {"station": 4} and usage["input_tokens"] == 12
        assert KEY not in json.dumps([result, usage])
    else:
        with pytest.raises(ValueError, match="invalid proposal"):
            drivers.decide("claude", PACKET, TOOLS)
    assert calls == ["/v1/messages", "closed"]


@pytest.mark.parametrize(
    "changes",
    [
        {"op": "shell"},
        {"args_json": "[]"},
        {"args_json": '{"v":NaN}'},
        {"args_json": '{"v":1,"v":2}'},
        {"evidence_refs": [True]},
        {"reason": ""},
        {"extra": KEY},
    ],
)
def test_invalid_proposal_redacted(monkeypatch, changes):
    monkeypatch.setattr(
        drivers, "_codex", lambda *a: (json.dumps(DECISION | changes), USAGE)
    )
    with pytest.raises(ValueError, match="invalid proposal") as err:
        drivers.decide("codex", {}, TOOLS)
    assert KEY not in str(err.value)


def test_timeout_redaction_and_invalid_preview(monkeypatch):
    def slow(*args, **kwargs):
        raise subprocess.TimeoutExpired(KEY, 1)

    monkeypatch.setattr(drivers.subprocess, "run", slow)
    with pytest.raises(ValueError, match="timed out") as err:
        drivers.decide("codex", {}, TOOLS)
    assert KEY not in str(err.value)
    with pytest.raises(ValueError, match="preview"):
        drivers.decide("codex", {"preview_png": "invalid"}, TOOLS)


@pytest.mark.parametrize(
    "item_type", ["agent_message", "command_execution", "mcp_tool_call"]
)
def test_reject_extra_actions(monkeypatch, item_type):
    def run(*args, **kwargs):
        events = [
            {
                "type": "item.completed",
                "item": {"type": item_type, "text": json.dumps(DECISION)},
            },
            {
                "type": "item.completed",
                "item": {"type": "agent_message", "text": json.dumps(DECISION)},
            },
            {"type": "turn.completed", "usage": USAGE},
        ]
        return SimpleNamespace(
            stdout=b"\n".join(json.dumps(x).encode() for x in events)
        )

    monkeypatch.setattr(drivers.subprocess, "run", run)
    with pytest.raises(ValueError, match="invalid proposal"):
        drivers.decide("codex", {}, TOOLS)


def test_no_provider_fallback(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setattr(drivers.shutil, "which", lambda _: None)
    with pytest.raises(ValueError, match="unavailable"):
        drivers.decide("codex", {}, TOOLS)
