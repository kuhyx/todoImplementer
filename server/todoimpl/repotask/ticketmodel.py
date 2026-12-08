"""Error tickets run on a fixed model: Sonnet (kuhy, 2026-12-08, T2687).

kuhy: automatic tasks "should ALWAYS be done by CLAUDE SONNET", whatever their repo (private, public, another
owner's), kind or difficulty, but "it should not override my conscious choice": his pick in the model picker
(`model_pin`) still wins. Before: Haiku (T2641, T2647), Sonnet for slow waits (T2663), Opus on another owner's
repo (T2659), the free models for no-limit reds (T2623). kuhy's own task on another owner's repo still runs Opus.

A run whose open parts are all tickets records `state.extra.ticket_model`; every turn then runs it on every
route (credits too), like a pin but below kuhy's own pick (`model_pin`) and never shown as his. A kuhy part
still open runs the default model. The automatic note (`Tier: sonnet`) and any repo-less note of only
tickets run on Sonnet.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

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

HAIKU: Final = "claude-haiku-5-5"
SONNET: Final = "claude-sonnet-5-5"  # every automatic ticket (T2687, kuhy 2026-12-08)
MODEL: Final = SONNET  # every automatic ticket (T2687; Haiku from T2647 to T2687, Sonnet from T2582 to T2647)
KEY: Final = "ticket_model"
SLOW: Final = "perf.slow"  # exactly: perf.slowstep, perf.heavybuild and perf.stall keep their routes


def slow_wait(text: str) -> bool:
    """Say whether a ticket text holds an app's slow wait: an `Error: perf.slow: ...` line (T2663)."""
    return any((m := ERROR_LINE.match(line)) and m.group(1) == SLOW for line in text.splitlines())


def _texts(parts: Iterable[Part], body: str) -> list[str]:
    found = [part.body for part in parts if part.actionable]
    return found or [body]


def choose(repo: str | None, parts: Iterable[Part], body: str) -> str | None:
    """Return the model tickets of `repo` run on, None for the default (a kuhy part, no ticket).

    T2687 (kuhy, 2026-12-08): every automatic ticket runs on Sonnet, whatever its repo (private, public,
    another owner's) or kind. Only kuhy's own pick in the model picker wins over it (`model_pin`).
    """
    parts = list(parts)
    if not repo:
        if note.tier(body) in note.CLAUDE_TIERS:  # the automatic note (and an older private one): Sonnet
            return SONNET
        return SONNET if lane.first(parts, body) != lane.KUHY else None
    texts = _texts(parts, body)
    if all(signatures(text) for text in texts):
        return SONNET
    return foreign.OPUS if foreign.foreign(repo) else None  # kuhy's own task on another owner's repo (T2659)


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
    """Record (or drop) the ticket model before a turn: an automatic ticket always on Sonnet (T2687)."""
    model = for_item(item, run_dir)
    if model is None and (haikurescue.rescued(st) or haikurescue.escalated(st)):
        model = SONNET  # an old free or Haiku child: Sonnet from now on (T2687)
    if model is not None:
        st.extra[KEY] = model
    else:
        st.extra.pop(KEY, None)


def of(st: RunState) -> str | None:
    """Return the ticket model a run recorded, None when it has none."""
    value = st.extra.get(KEY)
    return value if isinstance(value, str) and value else None
