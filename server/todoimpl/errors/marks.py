"""What marks a run, a card or a part as an app-error fix; no imports from the rest of the server."""

from __future__ import annotations

import functools
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from todoimpl.board.state import RunState
    from todoimpl.repotask.model import Part

KEY = "app_error"  # state.extra: set by the loop when it starts a card ({reason, keys, at})
PHONE = "phone_update"  # state.extra: {since, tries} while the pushed fix waits for the phone
# state.extra of an umbrella whose every open child waits only for the Pixel (T2687): it rests as "waiting for the
# phone" (column Running), not Needs you; the phone watcher restarts it when the Pixel attaches
PHONE_KIDS = "phone_children"
PHONE_TRIES = "phone_tries"  # state.extra: how many times the phone wait began (survives each restart)
SIGNATURE = re.compile(r"^[ \t]*Error-Signature:[ \t]*(\S+)[ \t]*$", re.MULTILINE)
TOKENOPT = "tokenopt"  # state.extra: set when the reset watch starts its card ({key, at}; DOCS-credits.md)
RESET_KEY = re.compile(r"^[ \t]*Reset-Key:[ \t]*(\S+)[ \t]*$", re.MULTILINE)  # its part's identity line
BOARD_APP = "todoimplementer"  # the board's own report (stalls, parse misses)
# Signatures the board files against any repo: slow gate steps, heavy builds, no-limit reds, stray edits
BOARD_SIGNATURE = re.compile(r"^(?:stall-|slow-|heavy-|nolimit-)|-stray$")
NOLIMIT_PREFIX = "nolimit-"  # a red step the no-limit runner found (kind `nolimit.red`, DOCS-nolimit.md)
# A no-limit step the runner cut at 60 s (`nolimit/tickets.slow`): its finding too, so it joins the one note.
# Left out, each old "Fix nolimit.red" umbrella kept one such child and never closed (T2630).
NOLIMIT_CUT = f"slow-{NOLIMIT_PREFIX}"
FREE_CHORES = ("slow-", "heavy-")  # a repo's slow gate steps and heavy builds: free work when public


def signatures(text: str) -> list[str]:
    """Return the `app:signature` keys of the `Error-Signature:` lines in a text (a fresh list each call)."""
    return list(_signatures(text))


@functools.lru_cache(maxsize=4096)
def _signatures(text: str) -> tuple[str, ...]:
    # Each /api/board asked this about 3500 times of the same note texts (a big umbrella note: ~1 ms each).
    return tuple(SIGNATURE.findall(text))


def nolimit_key(key: str) -> bool:
    """Say whether an errors-loop key is a no-limit finding: a red (`<app>:nolimit-...`) or a cut step."""
    return key.partition(":")[2].startswith((NOLIMIT_PREFIX, NOLIMIT_CUT))


def nolimit_only(text: str) -> bool:
    """Say whether a text holds tickets and every one of them is a no-limit red."""
    found = signatures(text)
    return bool(found) and all(nolimit_key(key) for key in found)


def free_key(key: str) -> bool:
    """Say whether a ticket is free-model work on a public repo: a no-limit finding, slow step or heavy build.

    kuhy, 2026-11-30 (T2641): a public repo's build chores (dufs-cloud's heavy flutter build) go on the one
    free card like its no-limit reds. The board's own (`todoimplementer:`) stalls, slow steps and builds and
    other apps' reports stay on Claude (Sonnet, `repotask/ticketmodel.py`).
    """
    app, _, sig = key.partition(":")
    return nolimit_key(key) or (app != BOARD_APP and sig.startswith(FREE_CHORES))


def free_only(text: str) -> bool:
    """Say whether a text holds tickets and every one of them is free-model work (`free_key`)."""
    found = signatures(text)
    return bool(found) and all(free_key(key) for key in found)


def free_ok(text: str) -> bool:
    """Say whether a text may go to the free models: no ticket at all (T2687; was T2445, T2623, T2641).

    kuhy keeps app-error fixes off free models (2026-11-21); the no-limit runner's red gates, coverage gaps
    and stale locks are the board's own chores on public repos, and he wants them on free models (2026-11-29),
    and a public repo's slow gate steps and heavy builds too (2026-11-30).
    """
    return not signatures(text)  # T2687: an automatic ticket ALWAYS runs on Claude Sonnet, never free


def is_error_run(st: RunState) -> bool:
    """Say whether the errors loop started this run."""
    return KEY in st.extra


def is_tokenopt_run(st: RunState) -> bool:
    """Say whether the reset watch started this run (token optimization after a usage reset)."""
    return TOKENOPT in st.extra


def unattended(st: RunState) -> bool:
    """Say whether nobody answers this run's questions: an umbrella child, an error or a tokenopt run."""
    return "umbrella_round" in st.extra or is_error_run(st) or is_tokenopt_run(st)


def own(text: str) -> bool:
    """Say whether a part is automatic: an error ticket or a token optimization (not written by kuhy)."""
    return bool(signatures(text)) or RESET_KEY.search(text) is not None


def board_key(key: str) -> bool:
    """Say whether an errors-loop key (`<app>:<signature>`) was filed by the board, not reported by an app."""
    app, _, sig = key.partition(":")
    return app == BOARD_APP or BOARD_SIGNATURE.search(sig) is not None


def app_ticket(text: str) -> bool:
    """Say whether a part is only other apps' error reports: lowest priority, idle-only starts, Sonnet."""
    found = signatures(text)
    return bool(found) and not any(board_key(key) for key in found)


def ships_itself(st: RunState, ticked: Sequence[Part], body: str) -> bool:
    """Say whether a green error or tokenopt run ships and deploys itself: every ticked part is the board's.

    A part of kuhy's own that the session also ticked keeps the run at the gate for his Ship click. A card
    that is one plain note (no parts) counts by its own text.
    """
    if not (is_error_run(st) or is_tokenopt_run(st)):
        return False
    return all(own(part.body) for part in ticked) if ticked else own(body)
