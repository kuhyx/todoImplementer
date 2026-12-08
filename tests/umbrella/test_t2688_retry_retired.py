"""Retry drops a failed child whose repo was retired since its round took it, and restarts the rest (T2688).

kuhy 2026-12-08, of umbrella 60efce36-0: "fix all warnings here and get this task done". Its child for
kuhyx/logo-review failed with "no origin/main or origin/master to branch from": the repo had gone into
kuhyx/archive and was deleted on GitHub after the round took the child. Only `claim` asked `archived`, so
every Retry put the child back to implement and it failed the same way. `resume` now asks first.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from todoimpl.board import state as store
from todoimpl.umbrella import store as ustore
from todoimpl.umbrella.run import Umbrella


def _fake(tmp_path: Path, retired: set[str], started: list[str]) -> SimpleNamespace:
    kids = {
        "u-1": SimpleNamespace(repo="kuhyx/logo-review", done=False),
        "u-2": SimpleNamespace(repo="kuhyx/sufler", done=False),
    }
    fake = SimpleNamespace(
        rec={"current": None},
        kids=kids,
        run_dir=tmp_path,
        d=SimpleNamespace(ctx=SimpleNamespace(now=lambda: 0.0, root=tmp_path)),
        pool=SimpleNamespace(start=lambda cid, _st: started.append(cid)),
    )
    fake._archived = lambda cid: kids[cid].repo in retired  # noqa: SLF001 - the method under test calls it
    fake._reset = lambda st: Umbrella._reset(fake, st)  # type: ignore[arg-type]  # noqa: SLF001
    for cid in kids:
        st = store.RunState(task_id=cid, stage="failed", error="boom", extra={"failed_stage": "implement"})
        store.save(ustore.child_dir(tmp_path, cid), st)
    return fake


def test_t2688_retry_skips_a_retired_childs_restart_and_restarts_the_other(tmp_path: Path) -> None:
    started: list[str] = []
    fake = _fake(tmp_path, {"kuhyx/logo-review"}, started)
    Umbrella.resume(fake, retry_failed=True)  # type: ignore[arg-type]
    assert started == ["u-2"]
    left = store.load(ustore.child_dir(tmp_path, "u-1"))
    assert left is not None
    assert left.stage == "failed"


def test_t2688_without_retry_a_failed_child_is_not_asked_about(tmp_path: Path) -> None:
    started: list[str] = []
    fake = _fake(tmp_path, set(), started)
    asked: list[str] = []
    fake._archived = lambda cid: asked.append(cid) or False  # noqa: SLF001
    Umbrella.resume(fake, retry_failed=False)  # type: ignore[arg-type]
    assert asked == []
    assert started == []
