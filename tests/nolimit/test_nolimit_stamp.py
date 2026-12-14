"""A repo with the gate-stamp tool gates through its steps, so the visit's push passes its pre-push hook.

Live (screen-locker, leetcode-guard, diet-guard, habit_stack, home-guard; `nolimit-push`): the visit gated
with the CLAUDE.md `test`, which never stamps the tree, then pushed; the repo's pre-push hook refused it with
"no stamp", "stamped tree is X" or "the change needs the FULL suite".
"""

from __future__ import annotations

import json
import stat
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from nolimitfakes import kuhy_repo, remote_log
from todoimpl.errors.sources import state_base
from todoimpl.nolimit import fixes, repos, run, stamp, status, steps

if TYPE_CHECKING:
    from runnerfakes import Env

NOW = 1_800_000_000.0
HOOK = "#!/bin/bash\nexec bash scripts/check_gate_stamp.sh check\n"


def _tool(log: Path, listing: str = "one\\ntwo", fail: str = "", nap: int = 0) -> str:
    """Return a scripts/check_gate_stamp.sh that stamps the tree once both ids passed (like the real one)."""
    return f"""#!/bin/bash
gd=$(git rev-parse --git-dir); tree=$(git rev-parse 'HEAD^{{tree}}')
case "$1" in
  full) printf '{listing}\\n'; echo "ignored chatter" >&2 ;;
  step)
    echo "step $2" >> {log}; sleep {nap}
    [ "$2" = "{fail}" ] && {{ echo "FAILED $2" >&2; exit 1; }}
    echo "$tree $2" >> "$gd/gate-steps"
    [ "$(grep -c "^$tree " "$gd/gate-steps")" -ge 2 ] && echo "$tree" > "$gd/gate-stamp"
    exit 0 ;;
  write) echo "write" >> {log}; echo "$tree" > "$gd/gate-stamp" ;;
  check) read -r have < "$gd/gate-stamp" 2>/dev/null || {{ echo "no stamp in $gd/gate-stamp" >&2; exit 1; }}
         [ "$have" = "$tree" ] || {{ echo "stamped tree is $have" >&2; exit 1; }} ;;
esac
"""


def _repo(world: Env, monkeypatch: pytest.MonkeyPatch, tool: str) -> repos.Repo:
    monkeypatch.setattr(fixes, "autofix", lambda _wt: [("fix-demo", "echo x >> README.md")])
    monkeypatch.setattr(fixes, "setup", lambda _wt: [])
    checkout = kuhy_repo(world, files={"README.md": "demo\n", stamp.TOOL: tool}, test="false")
    hook = checkout / ".git" / "hooks" / "pre-push"
    hook.write_text(HOOK, encoding="utf-8")
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR)
    found = repos.load(checkout)
    assert found is not None
    return found


def _signatures() -> list[str]:
    path = state_base() / "app-errors" / "nolimit.json"
    rows = json.loads(path.read_text(encoding="utf-8"))["errors"] if path.exists() else []
    return [r["signature"] for r in rows if r.get("open", True)]


def test_the_stamp_tools_steps_are_the_gate_and_the_push_passes_the_hook(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = world.tmp / "steps.log"
    repo = _repo(world, monkeypatch, _tool(log))
    assert run.visit(repo, NOW) == status.PUSHED  # `test: false` never ran
    assert log.read_text(encoding="utf-8").splitlines() == ["step one", "step two"]
    assert remote_log(world)[0] == "Apply lint and format autofixes"
    assert _signatures() == []


def test_without_the_stamp_steps_the_hook_refuses_the_push(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The old behaviour as the witness of the cause: a gate that does not stamp ends in `nolimit-push`."""
    repo = _repo(world, monkeypatch, _tool(world.tmp / "steps.log"))
    monkeypatch.setattr(stamp, "present", lambda _tree: False)
    monkeypatch.setitem(repo.commands, "test", "true")
    assert run.visit(repo, NOW) == status.RED
    assert _signatures() == ["nolimit-push"]
    assert remote_log(world) == ["commands", "init"]


def test_a_red_step_stops_the_gate_and_nothing_is_pushed(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    log = world.tmp / "steps.log"
    repo = _repo(world, monkeypatch, _tool(log, fail="one"))
    assert run.visit(repo, NOW) == status.RED
    assert log.read_text(encoding="utf-8").splitlines() == ["step one"]
    assert remote_log(world) == ["commands", "init"]
    assert [s.startswith("nolimit-gate") for s in _signatures()] == [True]


def test_a_step_that_cannot_finish_in_60_s_is_filed_as_a_slow_step(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(world, monkeypatch, _tool(world.tmp / "steps.log", nap=30))
    real = steps.run
    monkeypatch.setattr(steps, "run", lambda n, c, cwd, **kw: real(n, c, cwd, limit=2, **kw))
    assert run.visit(repo, NOW) == status.SLOW
    rows = json.loads((state_base() / "app-errors" / "slow-steps.json").read_text(encoding="utf-8"))["errors"]
    assert [r["signature"] for r in rows] == ["slow-nolimit-gate"]
    assert "check_gate_stamp.sh step one" in rows[0]["detail"]
    assert remote_log(world) == ["commands", "init"]


def test_no_listed_steps_writes_the_stamp_directly(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    log = world.tmp / "steps.log"
    repo = _repo(world, monkeypatch, _tool(log, listing=""))
    assert run.visit(repo, NOW) == status.PUSHED
    assert log.read_text(encoding="utf-8").splitlines() == ["write"]


def test_a_failing_listing_is_red_with_its_stderr(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    tool = _tool(world.tmp / "steps.log").replace(
        "full) printf", "full) echo 'no hooks file' >&2; exit 3; printf"
    )
    assert run.visit(_repo(world, monkeypatch, tool), NOW) == status.RED
    assert _signatures() == ["nolimit-gate-steps"]


def test_commands_skip_the_tools_chatter_and_quote_nothing_odd() -> None:
    assert stamp.commands(["ci-venv", "warning: x y", "ci-pytest"]) == [
        f"bash {stamp.TOOL} step ci-venv",
        f"bash {stamp.TOOL} step ci-pytest",
    ]
    assert stamp.commands([]) == [stamp.WRITE]
