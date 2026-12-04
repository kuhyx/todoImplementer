"""T2652: a Bash call that waits is denied by the hook with a reason naming the wait, not the rest of it."""

from __future__ import annotations

from todoimpl.runner import waitdeny
from todoimpl.runner.hooks import bash_bg


def _reason(command: str) -> str | None:
    out = bash_bg.verdict({"tool_name": "Bash", "tool_input": {"command": command}})
    return None if out is None else str(out["hookSpecificOutput"]["permissionDecisionReason"])  # type: ignore[index]


def test_t2652_a_compound_call_with_sleep_says_only_the_wait_was_refused() -> None:
    reason = _reason("Xvfb :99 -screen 0 1280x800x24 >/tmp/x.log 2>&1 & sleep 2 && DISPLAY=:99 xdpyinfo")
    assert reason is not None
    assert "only because this command waits" in reason
    assert "no sandbox" in reason
    assert "NEXT call" in reason


def test_t2652_tail_pid_and_inotifywait_are_waits_too() -> None:
    assert _reason("tail --pid 42 -f log") is not None
    assert _reason("inotifywait -e close_write f") is not None


def test_t2652_a_plain_call_and_a_word_containing_sleep_pass() -> None:
    assert _reason("systemd-run --user --unit=xvfb Xvfb :99") is None
    assert _reason("grep -rn nosleep src") is None


def test_t2652_the_hook_pattern_is_waitdenys() -> None:
    assert bash_bg.WAIT_COMMAND.pattern == waitdeny.WAIT_COMMAND.pattern
