"""Error tickets run on a fixed model: Sonnet (kuhy, 2026-12-08, T2687).

kuhy: automatic tasks "should ALWAYS be done by CLAUDE sonnet()", whatever their repo (private, public), kind or
difficulty, but "it should not override my conscious choice": his pick in the model picker (`model_pin`) still
wins. A repo he does not own keeps Opus for everything, its tickets too (T2659; kuhy, 2026-12-08: "repos that I
don't own should still be in the same category but they should run on opus"): they sit on the automatic note
like any other ticket. Before: Haiku (T2641, T2647), Sonnet for slow waits (T2663), the free models for no-limit
reds (T2623).

A run whose open parts are all tickets records `state.extra.ticket_model`; every turn then runs it on every
route (credits too), like a pin but below kuhy's own pick (`model_pin`) and never shown as his. A kuhy part
still open runs the default model. The automatic note (`Tier: sonnet`) and any repo-less note of only
tickets run on Sonnet.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from todoimpl import modelfeed
from todoimpl.errors.marks import signatures
from todoimpl.errors.ticket import ERROR_LINE
from todoimpl.runner import foreign, haikurescue
from todoimpl.umbrella import note

from . import files, lane

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from todoimpl.board.state import RunState
    from todoimpl.todo_mcp.items import Item

    from .model import Part

KEY: Final = "ticket_model"
SLOW: Final = "perf.slow"  # exactly: perf.slowstep, perf.heavybuild and perf.stall keep their routes


def sonnet() -> str:
    """Return the model of every automatic ticket: the newest Sonnet (T2687, kuhy 2026-12-08; Haiku from T2647 to
    T2687, Sonnet from T2582 to T2647)."""
    return modelfeed.newest("sonnet")


def slow_wait(text: str) -> bool:
    """Say whether a ticket text holds an app's slow wait: an `Error: perf.slow: ...` line (T2663)."""
    return any((m := ERROR_LINE.match(line)) and m.group(1) == SLOW for line in text.splitlines())


def _texts(parts: Iterable[Part], body: str) -> list[str]:
    found = [part.body for part in parts if part.actionable]
    return found or [body]


def choose(repo: str | None, parts: Iterable[Part], body: str) -> str | None:
    """Return the model tickets of `repo` run on, None for the default (a kuhy part, no ticket).

    T2687 (kuhy, 2026-12-08): every automatic ticket runs on Sonnet, whatever its repo (private or public) or
    kind; a repo kuhy does not own runs on Opus, tickets too ("repos that I don't own should still be in the
    same category but they should run on opus", T2659). Only kuhy's own pick wins over it (`model_pin`).
    """
    parts = list(parts)
    if foreign.foreign(repo):  # not kuhy's repo: Opus, its automatic tickets too (T2659, kept by T2687)
        return foreign.opus()
    if not repo:
        if note.tier(body) in note.CLAUDE_TIERS:  # the automatic note (and an older private one): Sonnet
            return sonnet()
        return sonnet() if lane.first(parts, body) != lane.KUHY else None
    texts = _texts(parts, body)
    return sonnet() if all(signatures(text) for text in texts) else None


def for_item(item: Item, run_dir: Path | None = None) -> str | None:
    """Return the ticket model of the parts still owed (else all of them)."""
    owed = files.unticked(run_dir, item) if run_dir is not None and item.parts else []
    return choose(item.repo, owed or item.parts, item.body)


def for_card(card: object) -> str | None:
    """Return the model an unstarted card of only tickets runs on (the picker presses it)."""
    repo = getattr(card, "repo", None)
    return choose(
        repo if isinstance(repo, str) else None,
        getattr(card, "parts", ()) or (),
        str(getattr(card, "body", "")),
    )


def mark(st: RunState, item: Item, run_dir: Path | None) -> None:
    """Record (or drop) the ticket model before a turn: an automatic ticket on Sonnet, another owner's on Opus."""
    if foreign.foreign(item.repo or st.repo):  # not kuhy's repo: Opus whatever failed before (T2659)
        st.extra[KEY] = foreign.opus()
        return
    model = for_item(item, run_dir)
    if model is None and (haikurescue.rescued(st) or haikurescue.escalated(st)):
        model = sonnet()  # an old free or Haiku child: Sonnet from now on (T2687)
    if model is not None:
        st.extra[KEY] = model
    else:
        st.extra.pop(KEY, None)


def of(st: RunState) -> str | None:
    """Return the ticket model a run recorded, None when it has none."""
    value = st.extra.get(KEY)
    return modelfeed.upgrade(value) if isinstance(value, str) and value else None
