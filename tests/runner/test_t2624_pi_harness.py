"""T2624: with `claude-free` gone, free turns run on pi through `piturn.py`, which speaks Claude's stream."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
from typing import Any

import pytest
from todoimpl.runner import freegate, freeroute, piargs, pistream, piturn


def _lines(out: io.StringIO) -> list[dict[str, Any]]:
    return [json.loads(line) for line in out.getvalue().splitlines()]


def test_t2624_parse_reads_the_board_argv() -> None:
    argv = [
        "-p", "do it", "--model", "x", "--output-format", "stream-json", "--verbose",
        "--include-partial-messages", "--add-dir", "/a", "/b", "--strict-mcp-config",
        "--mcp-config", json.dumps({"mcpServers": {"peer": {"command": "py", "args": [], "env": {}}}}),
        "--resume", "sid-1", "--settings", json.dumps({"env": {"BASH_MAX_TIMEOUT_MS": "600000"}}),
        "--disallowedTools", "Bash(git push:*)", "Bash(tail --pid*)",
    ]  # fmt: skip
    got = piargs.parse(argv)
    assert (got.prompt, got.output, got.partial, got.resume, got.bash_cap) == (
        "do it",
        "stream-json",
        True,
        "sid-1",
        600,
    )
    assert got.deny == ["Bash(git push:*)", "Bash(tail --pid*)"]
    assert "peer" in got.mcp
    assert piargs.bash_rules(got.deny) == [{"p": "git push", "w": True}, {"p": "tail --pid", "w": False}]


def test_t2624_a_lone_p_takes_the_prompt_from_stdin() -> None:
    got = piargs.parse(["-p", "--input-format", "stream-json", "--settings", "/not/json"])
    assert got.prompt is None
    assert got.stdin_json
    assert got.bash_cap == 0


def test_t2624_pi_events_become_claude_stream_lines(tmp_path: Path) -> None:
    out = io.StringIO()
    turn = pistream.Turn(piargs.parse(["--output-format", "stream-json"]), out, tmp_path)
    turn.on_event({"type": "response", "command": "get_state", "data": {"sessionId": "s-1"}})
    call = {"type": "toolCall", "id": "c1", "name": "write", "arguments": {"path": "a.txt", "content": "x"}}
    turn.on_event(
        {"type": "message_end", "message": {"role": "assistant", "content": [call], "usage": {"input": 7}}}
    )
    result = {"role": "toolResult", "toolCallId": "c1", "content": [{"type": "text", "text": "ok"}]}
    turn.on_event({"type": "message_end", "message": result})
    answer = {"role": "assistant", "content": [{"type": "text", "text": "DONE"}], "stopReason": "stop"}
    turn.on_event({"type": "message_end", "message": answer})
    turn.on_event({"type": "agent_end"})
    lines = _lines(out)
    assert [ln["type"] for ln in lines] == ["system", "assistant", "user", "assistant", "result"]
    assert {ln["session_id"] for ln in lines} == {"s-1"}
    use = lines[1]["message"]["content"][0]
    assert (use["name"], use["input"]["file_path"]) == ("Write", "a.txt")
    assert lines[1]["message"]["usage"]["input_tokens"] == 7
    assert lines[2]["message"]["content"][0]["tool_use_id"] == "c1"
    assert (lines[-1]["is_error"], lines[-1]["result"], lines[-1]["num_turns"]) == (False, "DONE", 2)


def test_t2624_a_steered_peer_message_is_replayed_with_its_uuid(tmp_path: Path) -> None:
    out = io.StringIO()
    turn = pistream.Turn(piargs.parse(["--output-format", "stream-json"]), out, tmp_path)
    turn.steer("also this", "u-1")
    turn.on_event({"type": "message_start", "message": {"role": "user", "content": "the task"}})
    turn.on_event(
        {
            "type": "message_start",
            "message": {"role": "user", "content": [{"type": "text", "text": "also this"}]},
        }
    )
    (line,) = _lines(out)
    assert (line["type"], line["uuid"], line["isReplay"]) == ("user", "u-1", True)


def test_t2624_a_model_error_ends_as_an_error_result(tmp_path: Path) -> None:
    out = io.StringIO()
    turn = pistream.Turn(piargs.parse(["--output-format", "stream-json"]), out, tmp_path)
    bad = {"role": "assistant", "content": [], "stopReason": "error", "errorMessage": "429 rate limited"}
    turn.on_event({"type": "message_end", "message": bad})
    turn.on_event({"type": "agent_end"})
    turn.on_event({"type": "agent_end"})  # one result only
    (line,) = [ln for ln in _lines(out) if ln["type"] == "result"]
    assert line["is_error"]
    assert "429" in line["result"]


def test_t2624_state_dir_leaves_a_read_only_run_dir(tmp_path: Path) -> None:
    run = tmp_path / "run"
    (run / "wt").mkdir(parents=True)
    assert piturn.state_dir(run / "wt") == run
    run.chmod(0o555)
    try:
        if os.access(run, os.W_OK):
            pytest.skip("running as root: every dir is writable")
        assert piturn.state_dir(run / "wt").is_relative_to(Path.home() / ".cache" / "todoimpl" / "pi")
    finally:
        run.chmod(0o755)


def _fake_pi(tmp_path: Path) -> Path:
    pi = tmp_path / "bin" / "pi"
    pi.parent.mkdir(parents=True)
    pi.write_text("// cli.js\n", encoding="utf-8")
    node = pi.parent / "node"
    node.write_text("#!/bin/sh\n", encoding="utf-8")
    node.chmod(0o755)
    return pi


def test_t2624_the_harness_is_claude_free_else_pi(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TODOIMPL_FREE_CLAUDE", raising=False)
    monkeypatch.delenv("TODOIMPL_FREE_NO_PI", raising=False)
    monkeypatch.setenv("PATH", "/nonexistent")
    monkeypatch.delenv("TODOIMPL_PI", raising=False)
    assert freegate.harness() is None
    assert freegate.harness_name() == "no free harness"
    monkeypatch.setenv("TODOIMPL_PI", str(_fake_pi(tmp_path)))
    found = freegate.harness()
    assert found is not None
    assert found[1].endswith("piturn.py")
    assert freegate.harness_name() == "pi"
    assert "through pi" in freeroute.banner(freeroute.FREE, "implement", "opus", "free-best")
    monkeypatch.setenv("TODOIMPL_FREE_CLAUDE", "/x/claude-free")
    assert freegate.harness() == ["/x/claude-free"]


def test_t2624_the_free_route_runs_piturn_when_claude_free_is_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TODOIMPL_FREE_CLAUDE", raising=False)
    monkeypatch.delenv("TODOIMPL_FREE_NO_PI", raising=False)
    monkeypatch.setenv("PATH", "/nonexistent")
    monkeypatch.setenv("TODOIMPL_PI", str(_fake_pi(tmp_path)))
    wt = tmp_path / "run" / "wt"
    wt.mkdir(parents=True)
    argv = list(freeroute.build("implement", "do it", wt).argv)
    at = next(i for i, a in enumerate(argv) if a.endswith("piturn.py"))
    assert piargs.parse(argv[at + 1 :]).prompt is not None
