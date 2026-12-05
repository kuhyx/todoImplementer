"""Error tickets run on a fixed model (kuhy, 2026-11-27, T2582; 2026-11-30, T2641; 2026-12-04, T2647).

- every automatic ticket on Haiku 5.5: a private repo's ("private tasks ... should be solved by haiku models")
  and, since T2647, a public repo's too (other apps' reports such as diet-guard's, the board's own stalls and
  builds; kuhy: "lowest priority should be done by haiku", "only automatic tickets"); a public repo's
  free-model work (no-limit reds, slow steps, heavy builds) takes the free route, so it gets no model here
- an app's slow wait (`Error: perf.slow: ...`, kartka's reader waits, leetcode-guard's `tk.mainloop`) on Sonnet
  5.5, private or public (kuhy, 2026-12-05, T2663: "perf.slow issues should be fixed with sonnet"); one such
  part open puts the whole run on Sonnet. A foreign repo still runs Opus (T2659), kuhy's pick still wins

A run whose open parts are all tickets records `state.extra.ticket_model`; every turn then runs it on every
route (credits too), like a pin but below kuhy's own pick (`model_pin`) and never shown as his. A kuhy part
or a token optimization still open runs the default model. A repo-less note (an umbrella) keeps the old rule:
Haiku when its open members are only other apps' reports; its children each run by their own repo.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from todoimpl.errors.marks import free_only, signatures
from todoimpl.errors.ticket import ERROR_LINE
from todoimpl.runner import foreign, freeok, haikurescue
from todoimpl.umbrella import note

from . import files, lane

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from todoimpl.board.state import RunState
    from todoimpl.todo_mcp.items import Item

    from .model import Part

HAIKU: Final = "claude-haiku-5-5"
MODEL: Final = HAIKU  # every automatic ticket (T2647; Sonnet from T2582 to T2647)
KEY: Final = "ticket_model"
SONNET: Final = "claude-sonnet-5-5"  # an app's slow wait (T2663)
SLOW: Final = "perf.slow"  # exactly: perf.slowstep, perf.heavybuild and perf.stall keep their routes


def slow_wait(text: str) -> bool:
    """Say whether a ticket text holds an app's slow wait: an `Error: perf.slow: ...` line (T2663)."""
    return any((m := ERROR_LINE.match(line)) and m.group(1) == SLOW for line in text.splitlines())


def _texts(parts: Iterable[Part], body: str) -> list[str]:
    found = [part.body for part in parts if part.actionable]
    return found or [body]


def choose(repo: str | None, parts: Iterable[Part], body: str) -> str | None:
    """Return the model tickets of `repo` run on, None for the default (a kuhy part, free work, no ticket)."""
    parts = list(parts)
    if foreign.foreign(repo):  # not kuhy's repo: Opus, automatic tickets too (T2659)
        return foreign.OPUS
    if not repo:
        if note.tier(body) == note.HAIKU_TIER:  # the private note: its children run on Haiku (T2641)
            return HAIKU
        return MODEL if lane.first(parts, body) == lane.APP else None
    texts = _texts(parts, body)
    if not all(signatures(text) for text in texts):
        return None
    if any(slow_wait(text) for text in texts):  # an app's slow wait: Sonnet, private or public (T2663)
        return SONNET
    if not freeok.public(repo):
        return HAIKU
    return None if all(free_only(text) for text in texts) else MODEL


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
    """Record (or drop) the ticket model before a turn; a free child the free models failed: Haiku (T2648)."""
    if foreign.foreign(item.repo or st.repo):  # not kuhy's repo: Opus whatever failed before (T2659)
        model: str | None = foreign.OPUS
    elif haikurescue.escalated(st):  # Haiku failed it twice: Sonnet runs it (T2651)
        model = haikurescue.SONNET
    else:
        model = HAIKU if haikurescue.rescued(st) else for_item(item, run_dir)
    if model is not None:
        st.extra[KEY] = model
    else:
        st.extra.pop(KEY, None)


def of(st: RunState) -> str | None:
    """Return the ticket model a run recorded, None when it has none."""
    value = st.extra.get(KEY)
    return value if isinstance(value, str) and value else None
