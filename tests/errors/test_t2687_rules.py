"""T2687: automatic tickets are the lowest priority, go on the automatic note, and wait for kuhy's own tasks."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from todoimpl.errors import archive, route, userfirst
from todoimpl.repotask import lane, ticketmodel
from todoimpl.runner import foreign
from todoimpl.runner.files import write_json
from todoimpl.umbrella import note
from todoimpl.umbrella.run import Umbrella

if TYPE_CHECKING:
    from pathlib import Path

APP = "Fix kartka: crash\nError: crash: boom\nError-Signature: kartka:02b0d43d9f"
BOARD = "Fix alpha: red\nError: nolimit.red: red\nError-Signature: todoimplementer:nolimit-0a1b2c3d4e"
NOW = 1_000_000.0


def test_t2687_every_automatic_ticket_is_the_lowest_priority() -> None:
    assert lane.priority("high", APP) == lane.LOWEST
    assert lane.priority("high", BOARD) == lane.LOWEST  # the board's own too, since T2687
    assert lane.priority("high", "Add a dark mode.") == "high"  # kuhy's keeps his


def test_t2687_every_ticket_routes_to_the_automatic_note_but_an_archived_repo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(archive, "archived", lambda repo, **_kw: repo == "kuhyx/old")
    for repo in ("kuhyx/alpha", "kuhyx/private", "Sepci0/cleanup-plate"):
        assert route.of_text(repo, APP) == route.AUTO
        assert route.of_text(repo, BOARD) == route.AUTO
    assert route.of_text("kuhyx/old", APP) == route.ARCHIVED
    assert route.of_text("kuhyx/alpha", "Add a dark mode.") is None


def test_t2687_tickets_run_on_sonnet_another_owners_on_opus() -> None:
    for repo in ("kuhyx/alpha", "kuhyx/private"):
        assert ticketmodel.choose(repo, [], APP) == ticketmodel.SONNET
    assert ticketmodel.choose("Sepci0/cleanup-plate", [], APP) == foreign.OPUS  # same note, Opus (kuhy)
    assert ticketmodel.choose("kuhyx/alpha", [], "Add a dark mode.") is None  # kuhy's own: the default


def test_t2687_append_to_child_adds_lines_at_the_end_of_that_section() -> None:
    body = "Umbrella: per-repo\n- [ ] kuhyx/a (aaaa1111)\n- [ ] kuhyx/b (bbbb2222)\n## kuhyx/a (aaaa1111)\nA\n\n## kuhyx/b (bbbb2222)\nB\n"
    grown = note.append_to_child(body, 0, ["Error-Signature: a:x"])
    kids = note.children(grown)
    assert kids[0].text.rstrip().endswith("A\nError-Signature: a:x")
    assert kids[1].text.strip() == "B"
    assert note.append_to_child(body, 5, ["x"]) == body  # no such child: unchanged


def _umbrella(root: Path, tier: str) -> Umbrella:
    seen: list[str] = []
    d = SimpleNamespace(ctx=SimpleNamespace(root=root, now=lambda: NOW), activity=seen.append)
    kids = {"u-1": SimpleNamespace(repo="kuhyx/alpha"), "u-2": SimpleNamespace(repo="kuhyx/beta")}
    return SimpleNamespace(rec={"tier": tier}, d=d, kids=kids, seen=seen)  # type: ignore[return-value]


def test_t2687_the_automatic_note_waits_for_kuhys_repo_and_his_runs(tmp_path: Path) -> None:
    write_json(tmp_path / userfirst.FILE, {"busy": False, "repos": ["kuhyx/alpha"], "at": NOW})
    auto = _umbrella(tmp_path, note.SONNET_TIER)
    assert Umbrella._kuhy_first(auto, "u-1")  # type: ignore[arg-type]
    assert not Umbrella._kuhy_first(auto, "u-2")  # type: ignore[arg-type]
    assert auto.seen == ["kuhy's own task on kuhyx/alpha goes first: it ships before any automatic one"]  # type: ignore[attr-defined]
    write_json(tmp_path / userfirst.FILE, {"busy": True, "repos": [], "at": NOW})
    assert Umbrella._kuhy_first(auto, "u-2")  # type: ignore[arg-type]
    kuhys = _umbrella(tmp_path, "cheap")  # kuhy's own umbrella never waits on himself
    assert not Umbrella._kuhy_first(kuhys, "u-1")  # type: ignore[arg-type]
