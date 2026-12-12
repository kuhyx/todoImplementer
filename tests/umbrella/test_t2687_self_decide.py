"""An unattended child takes its own reversible asks, and a retried child gets back its plan (T2687, 4447348f-0).

Live (2026-12-12): the tutor child's round failed on `git worktree` before its `plan.md` was written; Retry
ran it with no criteria, and every live check ended `D:` with C2 open and the ask "Accept typing the E2E
passphrase by hand after a reinstall? | *approve | change | risk=reversible" that no one ever sees.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from runnerfakes import Env
from tierfakes import Free
from todoimpl.board import state as store
from todoimpl.runner import selfdecide
from todoimpl.runner.scheduler import Scheduler
from todoimpl.umbrella import rounds, scope
from umbrellarig import CARD, LIVE, NOTE, at_rest, boot, manager

KEY = "umbr0001-1"
ASK = "choice c2: Accept typing the E2E passphrase by hand after a reinstall? | *approve | change | risk=reversible"
RISKY = "choice c2: Store the password beside the backup? | *approve | change | risk=reversible"


def _open(ask: str) -> dict[str, Any]:
    text = f"- [ ] C1: waits on kuhy's decision\n\nA choice is open.\n```ask\n{ask}\n```\n\nD: C1 waits on kuhy"
    return {"_fake": "result", "text": text}


FIXED = {"_fake": "result", "text": "C1: done - nothing to change\n\nD: done"}


def _run(world: Env, sched: Scheduler, stage: str) -> Any:
    try:
        sched.start(CARD)
        return at_rest(world, sched, stage)
    finally:
        sched.close()


def test_t2687_a_child_takes_the_recommended_answer_of_its_reversible_ask(world: Env, free: Free) -> None:
    sched, _ = boot(world, 1)
    world.script(NOTE, *manager("CHILD kuhyx/alpha: clean"))
    for events in ([_open(ASK)], [FIXED], LIVE):
        world.script(KEY, *events)
    st = _run(world, sched, "shipped")
    assert st.error is None
    fix = [str(c["prompt"]) for c in world.calls() if "Fix stage" in str(c["prompt"])]
    assert len(fix) == 1
    assert "took the recommended option" in fix[0]
    assert "c2 (Accept typing the E2E passphrase" in fix[0]
    assert "): approve" in fix[0]
    child = store.load(world.root / CARD / "children" / KEY)
    assert child is not None
    assert child.extra[selfdecide.KEY] == {"c2": "approve"}


def test_t2687_a_risky_ask_is_never_taken() -> None:
    assert selfdecide.answers(f"```ask\n{RISKY}\n```") == []
    assert selfdecide.answers(f"```ask\n{ASK}\n```") == [
        ("c2", "Accept typing the E2E passphrase by hand after a reinstall?", "approve")
    ]


def test_t2687_only_an_unattended_run_takes_an_answer_and_only_once() -> None:
    reply = f"```ask\n{ASK}\n```\n\nD: waits"
    said: list[str] = []
    kuhys = store.RunState(task_id="abcd1234-0", stage="live_check")
    kuhys.extra["last_reply"] = reply
    d = SimpleNamespace(state=kuhys, activity=said.append)
    assert selfdecide.take(d) is None  # type: ignore[arg-type]
    child = store.RunState(task_id="abcd1234-1", stage="live_check")
    child.extra.update(last_reply=reply, umbrella_round=1)
    d = SimpleNamespace(state=child, activity=said.append)
    assert selfdecide.take(d) == "implement"  # type: ignore[arg-type]
    assert selfdecide.take(d) is None  # type: ignore[arg-type]
    assert len(child.extra["notes"]) == 1
    assert len(said) == 1


def test_t2687_a_retried_child_with_no_plan_gets_its_files_back(tmp_path: Path) -> None:
    kid = SimpleNamespace(
        cid="u-1", repo="kuhyx/tutor", title="tutor", text="To do here: C2", done_check="", key="tutor"
    )
    u = SimpleNamespace(run_dir=tmp_path, d=SimpleNamespace(ctx=SimpleNamespace(root=tmp_path)))
    assert rounds.files_back(u, kid) is True  # type: ignore[arg-type]
    cdir = tmp_path / "children" / "u-1"
    assert scope.CRITERION in (cdir / "plan.md").read_text()
    assert "To do here: C2" in (cdir / "task.md").read_text()
    (cdir / "plan.md").write_text("mine\n")
    assert rounds.files_back(u, kid) is False  # type: ignore[arg-type]
    assert (cdir / "plan.md").read_text() == "mine\n"
