"""T2675: no board session sets a git identity with `git config user.*`.

Live (2026-11-30): 04ad52f9-82's free session ran `git config user.email "test@example.com" && git config
user.name "Test User"` in its worktree. A worktree shares `.git/config` with kuhy's checkout, so 44 commits of
~/src/todoImplementer reached origin as "Test User" until 2026-12-06.
"""

from __future__ import annotations

import json
import subprocess

import pytest
from test_t2631_free_fits_32k import FIT, _node
from todoimpl.runner.hooks import cache_guard

GUARD = FIT.with_name("guard.ts")
REFUSED = [
    'cd /x/04ad52f9-82/wt && git config user.email "test@example.com" && git config user.name "Test User"',
    "git config user.name kuhy",
    "git -C wt config --local user.email a@b.c",
    "git config --global user.name 'Someone'",
    "git config --worktree user.email x@y.z; git commit -m x",
]
ALLOWED = [
    "git config user.email",
    "git config --get user.name",
    "git config user.email 2>/dev/null || echo none",
    "git -c user.name=T -c user.email=t@x commit -qm x",
    "git config core.hooksPath .githooks",
    "git log --format='%an <%ae>' | head",
    "git config --unset user.email",
]


@pytest.mark.parametrize("command", REFUSED)
def test_t2675_setting_a_git_identity_is_refused(command: str) -> None:
    out = cache_guard.verdict({"tool_input": {"command": command}})
    assert out is not None
    assert out["hookSpecificOutput"]["permissionDecisionReason"] == cache_guard.IDENTITY_REASON  # type: ignore[index]


@pytest.mark.parametrize("command", ALLOWED)
def test_t2675_reading_or_a_per_command_identity_stays_free(command: str) -> None:
    assert cache_guard.verdict({"tool_input": {"command": command}}) is None


def test_t2675_pi_turns_refuse_the_same_commands_with_the_same_reasons() -> None:
    run = """
const g = await import(process.argv[1]);
let raw = "";
for await (const chunk of process.stdin) raw += chunk;
console.log(JSON.stringify({got: JSON.parse(raw).map((c) => g.refusal(c) ?? null)}));
"""
    commands = [*REFUSED, *ALLOWED, "rm -rf ~/.pub-cache"]
    done = subprocess.run(
        [_node(), "--input-type=module", "-e", run, str(GUARD)], input=json.dumps(commands),
        capture_output=True, text=True, timeout=30, check=True,
    )  # fmt: skip
    assert json.loads(done.stdout)["got"] == [cache_guard.refusal(c) for c in commands]
    assert [cache_guard.refusal(c) for c in REFUSED] == [cache_guard.IDENTITY_REASON] * len(REFUSED)
