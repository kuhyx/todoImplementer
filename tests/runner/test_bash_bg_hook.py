"""T2646: a Bash call with `run_in_background` is denied, pointing to `run_job`; `jobs` adds the hook."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from todoimpl.runner import dartside, policy
from todoimpl.runner.hooks import bash_bg


def _run(payload: object) -> str:
    done = subprocess.run(
        [sys.executable, str(policy.BASH_BG_HOOK)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


def test_t2646_a_background_call_is_denied_with_the_run_job_text() -> None:
    out = json.loads(
        _run(
            {
                "tool_name": "Bash",
                "tool_input": {"command": "python3 - <<'EOF'\nEOF", "run_in_background": True},
            }
        )
    )
    spec = out["hookSpecificOutput"]
    assert spec["hookEventName"] == "PreToolUse"
    assert spec["permissionDecision"] == "deny"
    assert "run_job" in spec["permissionDecisionReason"]


def test_t2646_a_400000_ms_background_call_is_denied_too() -> None:
    call = {"command": "flutter test", "timeout": 400000, "run_in_background": True}
    assert bash_bg.verdict({"tool_input": call}) is not None


def test_t2646_a_plain_call_and_garbage_pass_silently() -> None:
    assert _run({"tool_input": {"command": "git status"}}) == ""
    assert _run({"tool_input": {"command": "ls", "run_in_background": False}}) == ""
    assert _run({"tool_input": "x"}) == ""
    done = subprocess.run(
        [sys.executable, str(policy.BASH_BG_HOOK)],
        input="not json",
        capture_output=True,
        text=True,
        check=False,
    )
    assert (done.returncode, done.stdout) == (0, "")


def test_t2646_the_settings_carry_both_hooks_only_with_run_job() -> None:
    plain = json.loads(policy.turn_settings(hooks_off=False))
    assert [h["matcher"] for h in plain["hooks"]["PreToolUse"]] == [
        "Read",
        "Bash",
    ]  # Bash: cache_guard (T2673)
    assert "bash_bg.py" not in json.dumps(plain)
    assert "Stop" not in plain["hooks"]
    jobs = json.loads(policy.turn_settings(hooks_off=True, jobs=True))
    assert [h["matcher"] for h in jobs["hooks"]["PreToolUse"]] == ["Read", "Bash", "Bash"]
    assert "bash_bg.py" in jobs["hooks"]["PreToolUse"][2]["hooks"][0]["command"]
    assert "stop_bg.py" in jobs["hooks"]["Stop"][0]["hooks"][0]["command"]
    assert jobs["env"] == plain["env"]


def test_the_hooks_are_the_dart_program_when_it_is_built() -> None:
    program = Path.home() / dartside.BUILT / "run_hooks/bundle/bin/run_hook"
    program.parent.mkdir(parents=True)
    program.touch()
    dart = json.loads(policy.turn_settings(hooks_off=False, jobs=True))["hooks"]
    said = [hook["hooks"][0]["command"] for hook in [*dart["PreToolUse"], *dart["Stop"]]]
    assert said == [f"{program} {name}" for name in ("shrink_read", "cache_guard", "bash_bg", "stop_bg")]
    side = Path.home() / dartside.PYTHON_SIDE
    side.parent.mkdir(parents=True)
    side.touch()
    assert ".py" in json.dumps(policy.turn_settings(hooks_off=False))
