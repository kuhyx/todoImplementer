"""chain.previous: the session a card's session continues after a handoff (kuhy, 2026-12-15, 1a0b134a-0)."""

from __future__ import annotations

from pathlib import Path

import sessfix as fx
from todoimpl.sessions import chain

PARENT = "99999999-2222-4333-8444-555555555555"


def test_a_cont_auto_title_names_the_session_it_continues(sysroot: Path) -> None:
    projects = fx.projects_dir(sysroot)
    fx.write(projects, [*fx.session("ok"), fx.custom_title(f"cont-auto-{PARENT}")], project_dir="-home-tester--cache-todoImplementer-1a0b134a-0")
    assert chain.previous(fx.SID, projects) == PARENT


def test_any_other_title_or_no_transcript_continues_none(sysroot: Path) -> None:
    projects = fx.projects_dir(sysroot)
    assert chain.previous(fx.SID, projects) is None
    fx.write(projects, [*fx.session("ok"), fx.custom_title("cs2 crosshair")])
    assert chain.previous(fx.SID, projects) is None
