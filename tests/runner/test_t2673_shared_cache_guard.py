"""T2673: no board session deletes a cache every repo on the machine shares.

Live (2026-12-05 14:36): a0aa663f-17's free session ran `rm -rf build .dart_tool ~/.pub-cache/hosted/pub.dev
~/.cache/flutter`; tunedeck's deploy (a0aa663f-5) then failed on every Retry, its packages gone from the
pub cache.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest
from test_t2631_free_fits_32k import FIT, _node
from todoimpl.runner import policy
from todoimpl.runner.hooks import cache_guard

GUARD = FIT.with_name("guard.ts")
REFUSED = [
    "cd wt/app && rm -rf build .dart_tool ~/.pub-cache/hosted/pub.dev ~/.cache/flutter && flutter pub get",
    "rm -rf ~/.pub-cache",
    "rm -r $HOME/.gradle/caches",
    'rm -rf "${HOME}/.npm/_cacache"',
    "rm -rf /home/kuhy/.cargo/registry",
    "true; rm -f ~/.m2/repository/x.jar",
    "flutter pub cache clean -f",
    "fvm dart pub cache clean",
]
ALLOWED = [
    "rm -rf build .dart_tool node_modules",
    "rm -rf /home/kuhy/.cache/todoImplementer/a0aa663f-0/children/a0aa663f-17/wt/build",
    "ls ~/.pub-cache/hosted/pub.dev",
    "PUB_CACHE=$PWD/.pub-cache flutter pub get",
    "rm -rf ./.gradle-home ~/.gradlew-notes.txt",
    "flutter pub get && rm -rf build",
]


@pytest.mark.parametrize("command", REFUSED)
def test_t2673_deleting_a_shared_cache_is_refused(command: str) -> None:
    out = cache_guard.verdict({"tool_input": {"command": command}})
    assert out is not None
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"  # type: ignore[index]


@pytest.mark.parametrize("command", ALLOWED)
def test_t2673_the_worktrees_own_files_stay_free(command: str) -> None:
    assert cache_guard.verdict({"tool_input": {"command": command}}) is None


def test_t2673_the_hook_runs_as_a_script_and_fails_open() -> None:
    hook = str(policy.CACHE_HOOK)
    data = json.dumps({"tool_input": {"command": REFUSED[0]}})
    done = subprocess.run([sys.executable, hook], input=data, capture_output=True, text=True, check=True)
    assert "deny" in done.stdout
    done = subprocess.run(
        [sys.executable, hook], input="not json", capture_output=True, text=True, check=True
    )
    assert done.stdout == ""


def test_t2673_every_claude_turn_carries_the_hook() -> None:
    for settings in (
        policy.turn_settings(hooks_off=False),
        policy.HOOKS_OFF,
        policy.turn_settings(hooks_off=False, jobs=True),
    ):
        assert "cache_guard.py" in settings


def test_t2673_pi_turns_refuse_the_same_commands_with_the_same_reason() -> None:
    run = """
const g = await import(process.argv[1]);
let raw = "";
for await (const chunk of process.stdin) raw += chunk;
console.log(JSON.stringify({hits: JSON.parse(raw).map((c) => g.sharedCache(c)), reason: g.REASON}));
"""
    done = subprocess.run(
        [_node(), "--input-type=module", "-e", run, str(GUARD)], input=json.dumps(REFUSED + ALLOWED),
        capture_output=True, text=True, timeout=30, check=True,
    )  # fmt: skip
    got = json.loads(done.stdout)
    assert got["hits"] == [True] * len(REFUSED) + [False] * len(ALLOWED)
    assert got["reason"] == cache_guard.REASON
    board = FIT.with_name("board.ts").read_text(encoding="utf-8")
    assert 'from "./guard.ts"' in board
    assert "sharedCache(" in board
