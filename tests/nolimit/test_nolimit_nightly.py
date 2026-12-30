"""The night run: every repo's full tests on this PC, tickets for red ones, no change to any repo."""

from __future__ import annotations

import json
import tempfile
import threading
from typing import TYPE_CHECKING

import pytest
from nolimitfakes import kuhy_repo, remote_log
from runnerfakes import sh
from todoimpl.errors.sources import state_base
from todoimpl.nolimit import nightly, steps, worktree
from todoimpl.runner import disktmp
from todoimpl.runner.gatehost import STEP_ENV

if TYPE_CHECKING:
    from pathlib import Path

    from runnerfakes import Env

NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def _no_setup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(nightly.fixes, "setup", lambda _wt: [])


def _records() -> list[dict[str, str]]:
    path = state_base() / "app-errors" / "nolimit.json"
    rows = json.loads(path.read_text(encoding="utf-8"))["errors"] if path.exists() else []
    return [r for r in rows if r.get("open", True)]


def _open() -> list[str]:
    return [r["signature"] for r in _records()]


def _night(world: Env, *names: str, at: float = NOW) -> dict[str, str]:
    return nightly.run(world.root, names, lambda: at)


def test_nightly_bullet_wins_over_gate_and_test(world: Env) -> None:
    kuhy_repo(world, nightly="true", gate="false", test="false")
    assert _night(world) == {"demo": nightly.GREEN}
    assert _open() == []


def test_a_night_step_asks_for_no_more_memory_than_a_gate_step() -> None:
    assert steps.step_env(nightly.CAPS)["CAP_MEM"] == STEP_ENV["CAP_MEM"]


def test_the_night_writes_its_temp_files_to_disk(
    world: Env, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # live 2026-12-25: /tmp is RAM, and the unit set no TMPDIR. One tutor test put 3.3 GB there: OOM-killed at 4 GiB
    monkeypatch.setattr(tempfile, "tempdir", None)
    monkeypatch.setenv("TMPDIR", "/tmp")
    monkeypatch.setenv(disktmp.VAR, str(tmp_path))
    kuhy_repo(world, test=f'[[ "$TMPDIR" == {tmp_path} ]]')
    monkeypatch.setattr(nightly, "run_root", lambda: world.root)
    assert nightly.main([]) == 0
    assert _open() == []


def test_each_repo_has_a_memory_pool_of_its_own(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    # live 2026-12-24: the repos side by side shared the 4 GiB of capped-nosession.slice, and cs2-coach was OOM-killed
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    kuhy_repo(world, test='[[ "$CLAUDE_CODE_SESSION_ID" == todoimpldemo ]]')
    assert _night(world) == {"demo": nightly.GREEN}


def test_a_red_repo_is_a_ticket_until_it_is_green(world: Env) -> None:
    repo = kuhy_repo(world, test="echo 'FAILED tests/test_a.py::test_b'; exit 1")
    assert _night(world) == {"demo": nightly.RED}
    assert len(_open()) == 1
    (repo / "CLAUDE.md").write_text("- test: `true`\n", encoding="utf-8")
    sh(repo, "git", "commit", "-qam", "fixed")
    sh(repo, "git", "push", "-q", "origin", "main")
    assert _night(world, at=NOW + 86400) == {"demo": nightly.GREEN}
    assert _open() == []


CAPPED = f"echo '{steps.CAP_SAID}60s. Rule (kuhy): ...'; exit 143"


def test_aa9ef870_the_ticket_names_a_test_that_failed_before_500_green_ones(world: Env) -> None:
    # live 2026-12-29: `make -k test web`: a shard went red, then the web tests filled the kept lines
    says = "echo 'ERROR tests/test_a.py::test_b - Failed: wrote under the real HOME'; seq -f '+%g: green' 1 500"
    kuhy_repo(world, test=f"{says}; exit 2")
    assert _night(world) == {"demo": nightly.RED}
    [record] = _records()
    assert "`" not in record["message"]  # the test, not the whole command
    assert "tests/test_a.py::test_b" in record["message"]
    assert "ERROR tests/test_a.py::test_b - Failed: wrote under the real HOME\n...\n" in record["detail"]
    assert record["detail"].endswith("+500: green")


def test_a_step_stopped_by_a_sessions_time_cap_files_nothing(world: Env) -> None:
    # live 2026-12-28: a session ran the night run for ksiegowosc and remont; both green suites became red tickets
    repo = kuhy_repo(world, test="true")
    assert _night(world) == {"demo": nightly.GREEN}
    before = (world.root / nightly.FILE).read_text(encoding="utf-8")
    (repo / "CLAUDE.md").write_text(f"- test: `{CAPPED}`\n", encoding="utf-8")
    sh(repo, "git", "commit", "-qam", "slow")
    sh(repo, "git", "push", "-q", "origin", "main")
    assert _night(world, at=NOW + 60) == {"demo": nightly.CUT}
    assert _open() == []
    assert (world.root / nightly.FILE).read_text(encoding="utf-8") == before


def test_a_cut_step_closes_no_ticket_and_hides_no_red_one(world: Env) -> None:
    repo = kuhy_repo(world, files={nightly.CONTRACT: "#!/bin/bash\nexit 1\n"}, test=CAPPED)
    assert _night(world) == {"demo": nightly.RED}
    assert _open() == ["nolimit-contract"]
    (repo / nightly.CONTRACT).write_text("#!/bin/bash\n", encoding="utf-8")
    sh(repo, "git", "commit", "-qam", "contract fixed")
    sh(repo, "git", "push", "-q", "origin", "main")
    assert _night(world, at=NOW + 60) == {"demo": nightly.CUT}
    assert _open() == ["nolimit-contract"]


def test_a_suite_past_the_nights_own_limit_is_still_a_ticket(
    world: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(nightly, "LIMIT", 1.0)
    kuhy_repo(world, test="sleep 30")
    assert _night(world) == {"demo": nightly.RED}
    assert _open() == ["nolimit-nightly"]


def test_a_green_commit_rests_for_a_week_unless_named(world: Env) -> None:
    kuhy_repo(world, test="true")
    assert _night(world) == {"demo": nightly.GREEN}
    assert _night(world, at=NOW + 86400) == {}
    assert _night(world, "demo", at=NOW + 86400) == {"demo": nightly.GREEN}
    assert _night(world, at=NOW + 9 * 86400) == {"demo": nightly.GREEN}


def test_what_the_tests_write_is_thrown_away(world: Env) -> None:
    kuhy_repo(world, test="echo x > new.txt; echo y >> CLAUDE.md")
    before = remote_log(world)
    assert _night(world) == {"demo": nightly.GREEN}
    assert not (worktree.home() / "demo" / "new.txt").exists()
    assert remote_log(world) == before


def test_a_website_also_gets_the_strict_agent_ready_check(world: Env) -> None:
    script = '#!/bin/bash\n[[ "$*" == "--strict --install" ]] && exit 1\n'
    kuhy_repo(world, files={nightly.AGENT_READY: script}, test="true")
    assert _night(world) == {"demo": nightly.RED}
    assert _open() == ["nolimit-agent-ready"]


def test_a_repo_with_the_contract_script_gets_the_repo_contract(world: Env) -> None:
    kuhy_repo(world, files={nightly.CONTRACT: "#!/bin/bash\nexit 1\n"}, test="true")
    assert _night(world) == {"demo": nightly.RED}
    assert _open() == ["nolimit-contract"]


def test_a_repo_without_the_contract_script_gets_the_look_check(world: Env) -> None:
    looks = nightly.src_root() / nightly.LOOKS
    looks.parent.mkdir(parents=True)
    looks.write_text("raise SystemExit('some-app: 1 looks of its own')", encoding="utf-8")
    kuhy_repo(world, test="true")
    assert _night(world) == {"demo": nightly.RED}
    assert _open() == ["nolimit-looks"]


def test_the_contract_script_already_holds_the_look_check(world: Env) -> None:
    looks = nightly.src_root() / nightly.LOOKS
    looks.parent.mkdir(parents=True)
    looks.write_text("raise SystemExit(1)", encoding="utf-8")
    kuhy_repo(world, files={nightly.CONTRACT: "#!/bin/bash\n"}, test="true")
    assert _night(world) == {"demo": nightly.GREEN}


def test_the_repo_tested_longest_ago_is_first_and_the_budget_ends_the_night(world: Env) -> None:
    kuhy_repo(world, "alpha", test="true")
    kuhy_repo(world, "beta", test="true")
    assert _night(world, "alpha") == {"alpha": nightly.GREEN}
    ticks = iter([NOW, NOW, NOW, NOW + nightly.BUDGET + 1, NOW + nightly.BUDGET + 1])
    assert nightly.run(world.root, (), lambda: next(ticks), 1) == {"beta": nightly.GREEN}


def test_repos_are_tested_side_by_side_and_none_is_lost(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    kuhy_repo(world, "alpha", test="true")
    kuhy_repo(world, "beta", test="true")
    both = threading.Barrier(2, timeout=20)  # passes only while both repos are being visited

    def meets(repo: nightly.repos.Repo, now: float, _tree: worktree.Tree) -> str:
        both.wait()
        nightly.tickets.red(repo, steps.failed("nightly", "make test", "boom"), now)
        return nightly.RED

    monkeypatch.setattr(nightly, "visit", meets)
    assert _night(world) == {"alpha": nightly.RED, "beta": nightly.RED}
    assert set(json.loads((world.root / nightly.FILE).read_text(encoding="utf-8"))) == {"alpha", "beta"}
    assert len(_open()) == 2


def test_one_broken_repo_does_not_end_the_night(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    kuhy_repo(world, "alpha", test="true")
    kuhy_repo(world, "beta", test="true")
    real = nightly.visit

    def broken(repo: nightly.repos.Repo, now: float, tree: worktree.Tree) -> str:
        if repo.name == "alpha":
            raise RuntimeError(repo.name)
        return real(repo, now, tree)

    monkeypatch.setattr(nightly, "visit", broken)
    assert _night(world) == {"beta": nightly.GREEN}


def test_a_visit_leaves_no_build_output_and_keeps_the_installs(world: Env) -> None:
    # live 2026-12-30: 95 worktrees held 36 GB, since the reset of each night counted as use
    makes = "mkdir -p build node_modules .venv && touch build/a.dill node_modules/b .venv/pyvenv.cfg"
    kuhy_repo(world, files={".gitignore": "build/\nnode_modules/\n.venv/\n"}, test=makes)
    tree = worktree.home() / "demo"
    assert _night(world) == {"demo": nightly.GREEN}
    assert not (tree / "build").exists()
    (tree / "build").mkdir()
    assert _night(world, at=NOW + 60) == {}  # the commit is green: no visit
    assert not (tree / "build").exists()
    assert (tree / "node_modules" / "b").exists()
    assert (tree / ".venv" / "pyvenv.cfg").exists()


def test_the_night_frees_the_resting_runs_and_a_named_repo_does_not(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    swept: list[list[str]] = []

    def sweep(argv: list[str]) -> int:
        swept.append(argv)
        print("removed x")
        raise OSError

    monkeypatch.setattr(nightly.sweep, "main", sweep)
    monkeypatch.setattr(nightly.disktmp, "apply", lambda: None)
    monkeypatch.setattr(nightly, "run_root", lambda: tmp_path)
    monkeypatch.setattr(nightly, "run", lambda _root, names: {"repos": list(names)})
    assert nightly.main(["app"]) == 0
    assert swept == []
    assert nightly.main([]) == 0
    assert swept == [["--apply", "--budget", str(nightly.SWEEP_BUDGET), "--root", str(tmp_path)]]
    assert capsys.readouterr().out.splitlines() == ['{"repos": ["app"]}', '{"repos": []}']
