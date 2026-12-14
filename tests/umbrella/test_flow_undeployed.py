"""An umbrella card tells children that need kuhy from children that are pushed but not deployed (T1967)."""

from __future__ import annotations

from pathlib import Path

from todoimpl.board import state as store
from todoimpl.umbrella import bounce
from todoimpl.umbrella import sched as sched_
from todoimpl.umbrella.store import child_dir


def test_t1967_the_summary_lists_the_two_kinds_apart() -> None:
    need = [("kuhyx/a", "lib/ui/tile.dart still shows Text"), ("kuhyx/b", "")]
    held = [
        ("kuhyx/c", "kuhyx/c declares no deploy: command in CLAUDE.md"),
        ("kuhyx/d", "deploy failed (exit 2): boom"),
    ]
    assert bounce.summary(9, need, []) == (
        "2 of 9 children need you: kuhyx/a (lib/ui/tile.dart still shows Text) [Retry]; kuhyx/b [Retry]"
    )
    assert bounce.summary(9, need, held) == (
        "2 of 9 children need you: kuhyx/a (lib/ui/tile.dart still shows Text) [Retry]; kuhyx/b [Retry]. "
        "2 pushed, not deployed: kuhyx/c (declares no deploy: command in CLAUDE.md) [Retry]; "
        "kuhyx/d (deploy failed (exit 2): boom) [Retry]"
    )
    assert bounce.summary(9, [], held) == (
        "2 of 9 children pushed, not deployed: kuhyx/c (declares no deploy: command in CLAUDE.md) [Retry]; "
        "kuhyx/d (deploy failed (exit 2): boom) [Retry]"
    )


def test_t1967_what_a_pushed_child_waits_for_drops_the_deploy_prefix() -> None:
    st = store.RunState(
        task_id="x-1", stage="failed", error="pushed, not deployed: deploy failed (exit 2): boom"
    )
    assert bounce.undeployed(st) is True
    assert bounce.needs(st) == "deploy failed (exit 2): boom"
    assert bounce.undeployed(None) is False
    assert bounce.undeployed(store.RunState(task_id="x-1", stage="failed", error="other")) is False


def test_t2397_a_note_skips_a_child_that_never_started(tmp_path: Path) -> None:
    started = store.RunState(task_id="u-1", stage="failed")
    store.save(child_dir(tmp_path, "u-1"), started)
    sched_.forward(tmp_path, ["u-1", "u-2"], ["fix it"])  # u-2 has no state yet: nothing to hand on
    child = store.load(child_dir(tmp_path, "u-1"))
    assert child is not None
    assert child.extra["notes"] == ["fix it"]
    assert store.load(child_dir(tmp_path, "u-2")) is None


def test_t2648_each_child_names_what_kuhy_does() -> None:
    held = [
        ("kuhyx/p", "deploy failed (exit 30): deploy_owner: phone 23181JEGR08034 unreachable"),
        ("kuhyx/q", "deploy failed (exit 1): deploy: phone 23181JEGR08034 absent — fast fail"),
        ("kuhyx/r", "deploy failed (exit 1): sickdays changed: bump its tag"),
    ]
    text = bounce.summary(9, [], held)
    assert text.count("[connect the phone]") == 2
    assert text.endswith("bump its tag) [Retry]")
