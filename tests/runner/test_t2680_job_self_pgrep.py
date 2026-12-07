"""T2680: `run_job` refuses a command whose `pgrep -f`/`pkill -f` pattern matches its own command line.

Live (2026-12-07): d3142f69-0's live check started job `slot-build` as
`while pgrep -f "phone_deploy.sh.*--stage dart" >/dev/null; do sleep 5; done; ...`. The job runs as
`bash -lc <command>`, so pgrep always found the job's own shell; no dart build ran, and the high-priority card
read "job slot-build waiting" until kuhy asked why.
"""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from todoimpl.board import state as store
from todoimpl.board.state import RunState
from todoimpl.peer.limits import Refusal
from todoimpl.runner import jobs, launch

if TYPE_CHECKING:
    from pathlib import Path

LIVE = (
    "cd /run/d3142f69-0; export ADB_SERIAL=X; "
    'while pgrep -f "phone_deploy.sh.*--stage dart" >/dev/null; do sleep 5; done; tail -3 ps_dart.log; '
    "for s in kotlin assemble install; do "
    "~/.claude/scripts/phone_deploy.sh $PWD/app --release --slot --stage $s; done"
)


def test_t2680_the_live_command_is_refused_with_a_pattern_that_works() -> None:
    why = jobs.self_match(LIVE)
    assert why is not None
    assert why.startswith("`pgrep -f 'phone_deploy.sh.*--stage dart'` matches this job's own command line")
    assert "(e.g. '[p]hone_deploy.sh.*--stage dart')" in why
    assert jobs.self_match(LIVE.replace('"phone_deploy', '"[p]hone_deploy')) is None


@pytest.mark.parametrize(
    "command",
    [
        "pkill -f gradle-daemon; ./gradlew build",
        "until ! pgrep -af 'flutter build'; do sleep 1; done",
        "pgrep -u kuhy -f flutter && echo busy",
        "pgrep --full emulator",
        "/usr/bin/pgrep -fi FLUTTER || true",
    ],
)
def test_t2680_self_matching_forms_are_found(command: str) -> None:
    assert jobs.self_match(command) is not None


@pytest.mark.parametrize(
    "command",
    [
        "pgrep flutter; make build",  # no -f: the process name only, never the shell's arguments
        "pgrep -fx 'java -jar x.jar'",  # -x: the whole line must equal it
        "pgrep -f '[f]lutter build' || make",
        'pgrep -f "$PAT"',  # bash expands it; the literal `$PAT` is not what runs
        "while pgrep -f 'unclosed; do",  # bash would refuse it too
        "make -f Makefile test",  # another tool's -f
    ],
)
def test_t2680_other_commands_pass(command: str) -> None:
    assert jobs.self_match(command) is None


def test_t2680_the_bracket_form_really_does_not_find_itself() -> None:
    """The real pgrep agrees: the plain pattern finds this very shell, the bracket form does not."""

    def finds(pattern: str) -> bool:
        script = f"pgrep -f '{pattern}' >/dev/null && echo found; true"
        done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True)
        return done.stdout == "found\n"

    assert (finds("zz2680.*marker"), finds("[z]z2680.*marker")) == (True, False)


def test_t2680_start_refuses_before_anything_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = tmp_path / "abcd0002-0"
    (run / "wt").mkdir(parents=True)
    store.save(
        run, RunState(task_id="abcd0002-0", stage="implement", worktree=str(run / "wt"), repo="kuhyx/a")
    )
    started: list[str] = []
    monkeypatch.setattr(launch, "start_unit", lambda unit, *_: started.append(unit) or (None, ""))
    with pytest.raises(Refusal, match="matches this job's own command line"):
        jobs.start(tmp_path, "abcd0002-0", LIVE, "slot-build")
    assert started == []
    assert jobs.active(run) is None
