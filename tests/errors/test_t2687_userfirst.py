"""T2687: kuhy's own tasks go first; the automatic note waits (kuhy, 2026-12-08).

"they should ALWAYS be done AFTER user created tasks are done"; a manual task on the same repo is "DONE FIRST,
and then committed, pushed and deployed and finished BEFORE ANY AUTOMATIC TASK gets done"; and "if it needs me
it should not block it": a task of his in Needs you holds nothing back.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.board.state import RunState, run_dir, save
from todoimpl.errors import userfirst
from todoimpl.runner.files import write_json
from todoimpl.service.cards import CardTask, card_tasks
from todoimpl.todo_mcp.model import Task

if TYPE_CHECKING:
    from pathlib import Path

TICKET = "Fix kartka: crash\n\nError: crash: boom\nError-Signature: kartka:02b0d43d9f"
NOW = 1_000_000.0


def _card(id8: str, body: str, repo: str | None = "kuhyx/alpha", status: str = "todo") -> CardTask:
    (card,) = card_tasks(Task(id8, "a note", body, repo, status, "medium", None))
    return card


def _run(root: Path, card: CardTask, stage: str, **kw: object) -> None:
    save(run_dir(root, card.id), RunState(task_id=card.id, stage=stage, **kw))  # type: ignore[arg-type]


def test_t2687_an_open_kuhy_task_holds_its_repo_back(tmp_path: Path) -> None:
    mine = _card("aaaa0001", "Add a dark mode.\ndone: it is dark")
    got = userfirst.state(tmp_path, [mine, _card("bbbb0002", TICKET, "kuhyx/kartka")])
    assert (got["busy"], got["repos"]) == (False, ["kuhyx/alpha"])  # a ticket card is not kuhy's


def test_t2687_a_working_kuhy_run_holds_every_automatic_child_back(tmp_path: Path) -> None:
    mine = _card("aaaa0001", "Add a dark mode.")
    _run(tmp_path, mine, "implement")
    assert userfirst.state(tmp_path, [mine])["busy"] is True
    _run(tmp_path, mine, "paused_limit")  # queued for the plan: still his turn first
    assert userfirst.state(tmp_path, [mine])["busy"] is True


def test_t2687_a_kuhy_task_in_needs_you_blocks_nothing(tmp_path: Path) -> None:
    mine = _card("aaaa0001", "Add a dark mode.")
    for stage, kw in (
        ("failed", {}),
        ("spec_wait", {}),
        ("implement", {"error": "boom"}),
        ("plan", {"last_tag": "Q"}),
    ):
        _run(tmp_path, mine, stage, **kw)
        got = userfirst.state(tmp_path, [mine])
        assert (got["busy"], got["repos"]) == (False, []), stage


def test_t2687_a_closed_kuhy_task_blocks_nothing(tmp_path: Path) -> None:
    done = _card("aaaa0001", "Add a dark mode.", status="done")
    assert userfirst.state(tmp_path, [done])["repos"] == []


def test_t2687_a_kuhy_umbrella_holds_its_open_childrens_repos(tmp_path: Path) -> None:
    body = "\n".join([
        "Umbrella: per-repo",
        "- [ ] kuhyx/alpha (aaaa1111)",
        "- [x] kuhyx/beta (bbbb2222)",
        "- [ ] kuhyx/kartka (cccc3333)",
        "## kuhyx/alpha (aaaa1111)\nAdd a dark mode.",
        "## kuhyx/beta (bbbb2222)\nAdd a light mode.",
        "## kuhyx/kartka (cccc3333)\n" + TICKET,
    ])  # fmt: skip
    umbrella = _card("dddd4444", body, None)
    got = userfirst.state(tmp_path, [umbrella])
    assert (got["busy"], got["repos"]) == (False, ["kuhyx/alpha"])
    _run(tmp_path, umbrella, "implement")
    kid = run_dir(tmp_path, umbrella.id) / "children" / "dddd4444-1"
    save(kid, RunState(task_id="dddd4444-1", stage="failed"))
    assert userfirst.state(tmp_path, [umbrella])["busy"] is False  # no child of it works
    save(kid, RunState(task_id="dddd4444-1", stage="implement"))
    assert userfirst.state(tmp_path, [umbrella])["busy"] is True


def test_t2687_blocked_reads_the_file_the_loop_writes(tmp_path: Path) -> None:
    assert userfirst.blocked(tmp_path, "kuhyx/alpha", NOW) is None  # nobody wrote it yet: nothing waits
    write_json(tmp_path / userfirst.FILE, {"busy": False, "repos": ["kuhyx/alpha"], "at": NOW})
    assert "kuhyx/alpha goes first" in (userfirst.blocked(tmp_path, "kuhyx/alpha", NOW) or "")
    assert userfirst.blocked(tmp_path, "kuhyx/beta", NOW) is None
    write_json(tmp_path / userfirst.FILE, {"busy": True, "repos": [], "at": NOW})
    assert "run first" in (userfirst.blocked(tmp_path, "kuhyx/beta", NOW) or "")
    assert userfirst.blocked(tmp_path, "kuhyx/beta", NOW + userfirst.STALE + 1) is None  # the loop stopped


def test_t2687_write_puts_the_state_in_the_run_root(tmp_path: Path) -> None:
    userfirst.write(tmp_path, [_card("aaaa0001", "Add a dark mode.")])
    assert userfirst.blocked(tmp_path, "kuhyx/alpha") is not None
