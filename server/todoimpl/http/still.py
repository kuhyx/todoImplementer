"""A page's first picture as plain HTML inside the page: seen before the app is there (DOCS-page-load.md).

kuhy (2026-12-24): "can you make [...] the page itself [...] follow 14 KB rule". A server sends some 14 KB before it
waits for the browser's first answer, so the page and this picture stay under that, packed; the app is 2.6 MB. It
draws the tiles the app draws first, in the app's order, colors and places (`board_view.dart`, `card_tile.dart`,
`fit_grid.dart`), and leaves with the app's first frame. It only shows statuses the server made; a tap on a card
opens that card once the app runs. `still_sessions.py` draws the sessions page.
"""

from __future__ import annotations

import html
import logging
import math
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final

from todoimpl import fastjson

from .pack import tag_of
from .reply import Reply
from .stillart import DEVICE_GLYPH, box, fitted, frame, glyph

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

_log = logging.getLogger(__name__)
OK: Final = 200

COLUMN_GLYPH: Final = {"backlog": "b", "running": "r", "needs_you": "h", "finished": "f", "done": "c"}
STATUS_GLYPH: Final = {
    **dict.fromkeys(("working", "shipping", "queued", "waiting_phone_update"), "r"),
    **dict.fromkeys(("needs_you", "paused_limit"), "n"),
    **dict.fromkeys(("backlog", "yours", "unsent"), "o"),
    "finished": "f",
    "done_manually": "D",
}
STATUS_TONE: Final = {  # the class that colors a tile; none is the muted one
    **dict.fromkeys(("needs_you", "waiting_phone_update"), "w"),
    **dict.fromkeys(("working", "shipping", "queued"), "a"),
    "paused_limit": "d",
    "finished": "g",
}
KIND: Final = {"working": ("r", "a"), "needs": ("n", "w"), "finished": ("c", "a")}  # a session's glyph and tone
DONE: Final = "<small class>Done</small>"  # beside the glyph of a session that says it is done: the app's Done button
PRIORITY: Final = {"urgent": 0, "high": 1, "medium": 2, "normal": 2, "low": 3}
MONTHS: Final = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()  # in no locale
LANE: Final = {"kuhy": 0, "board": 1, "app": 2}


class Still:
    """The picture of the newest answer there is, drawn once per answer."""

    def __init__(self, glance: Callable[[], Reply | None], draw: Callable[[Mapping[str, Any]], str]) -> None:
        """`glance` gives the kept answer and never waits for one; `draw` turns it into markup."""
        self._glance, self._draw = glance, draw
        self._drawn: tuple[str | None, str] = (None, "")

    def __call__(self) -> str:
        """Return the markup for the page's body, "" while no answer is known."""
        reply = self._glance()
        if reply is None or reply.status != OK:
            return ""
        tag = tag_of(reply)
        if tag is None or self._drawn[0] != tag:
            try:
                page = self._draw(fastjson.loads(reply.body))
            except Exception:  # an answer kept by an older build may differ; the page itself must still open
                _log.exception("the still picture was not drawn")
                page = ""
            self._drawn = (tag, page)
        return self._drawn[1]


def draw(board: Mapping[str, Any]) -> str:
    """Return the board as markup, with as many tiles a column as stay within `BUDGET`."""
    columns = [(column, _tiles(board, column["id"])) for column in board.get("columns") or ()]
    if not columns:
        return ""
    return fitted(lambda most: _page(columns, most))


def _page(columns: list[tuple[dict[str, Any], list[dict[str, Any]]]], most: int) -> str:
    full = [column["id"] for column, tiles in columns if tiles]
    shown = "needs_you" if "needs_you" in full else next(iter(full), "backlog")  # `activeColumn`
    heads, lists = "", ""
    for column, tiles in columns:
        key = column["id"]
        none = " z" if full and not tiles else ""  # a strip, once all lists stand side by side
        tone = ("w " if key == "needs_you" else "") + ("on" if key == shown else "") + none
        count = f"<b>{len(tiles)}</b>" if tiles else ""
        label = html.escape(str(column.get("label") or key))
        heads += f'<h2 class="{tone}" aria-label="{label}">{glyph(COLUMN_GLYPH.get(key, "k"))}{count}</h2>'
        on = ("on" if key == shown else "") + none
        lists += f'<ul class="{on}" data-n="{len(tiles)}">{"".join(map(_tile, tiles[:most]))}</ul>'
    bar = f"<header><i></i><p>{glyph('s')}</p>{glyph('u')}{glyph('y')}{glyph('a', 'm')}</header>"
    return frame("k", 0.6, f"{bar}<div>{heads}</div><div>{lists}</div>")


def _tiles(board: Mapping[str, Any], column: str) -> list[dict[str, Any]]:
    """Return a column's cards and sessions in the order the app opens with (`sortTiles`, `backlogOrder`)."""
    cards = sorted((c for c in board.get("tasks") or () if c.get("column") == column), key=_card_key)
    sessions = [x for x in board.get("sessions") or () if x.get("column") == column]
    if column == "backlog":
        cards.sort(key=lambda c: (_priority(c), LANE.get(c.get("lane") or "kuhy", 0)))
        return [*sorted(sessions, key=_session_key), *cards]
    if column == "done":  # last done first (`ViewState.sortOf`)
        return sorted([*cards, *sessions], key=_last)
    keyed = [(_card_key(c), c) for c in cards] + [(_session_key(x), x) for x in sessions]
    return [tile for _, tile in sorted(keyed, key=lambda pair: pair[0])]


def _priority(card: Mapping[str, Any]) -> int:
    return PRIORITY.get(card.get("priority") or "", 4)


def _last(tile: Mapping[str, Any]) -> tuple[int, str, str]:
    return -int(tile.get("updated") or 0), _name(tile).lower(), str(tile["id"])


def _place(tile: Mapping[str, Any]) -> float:
    """Return a running tile's place, by its start, the newest last; 0 in the other columns."""
    return float(tile.get("started") or math.inf) if tile.get("column") == "running" else 0.0


def _card_key(card: Mapping[str, Any]) -> tuple[Any, ...]:
    needs = card.get("needs") or {}
    asks = 0 if needs.get("category") == "questions" else 1
    return asks, int(needs.get("effort") or 0), _place(card), _priority(card), *_last(card)


def _session_key(session: Mapping[str, Any]) -> tuple[Any, ...]:
    return 1, 0, _place(session), PRIORITY["medium"], *_last(session)


def _name(tile: Mapping[str, Any]) -> str:
    """Return the tile's short title (`board/short.py`), else its title."""
    return str(tile.get("short") or tile.get("title") or "")[:160]


def _tile(tile: Mapping[str, Any]) -> str:
    """Return one tile; only a card has a status."""
    ident = str(tile["id"])
    title = html.escape(_name(tile) or ident[:8])
    if "status" not in tile:
        sign, tone = KIND.get(tile.get("kind") or "", ("c", ""))
        device = tile.get("device")
        where = DEVICE_GLYPH.get(str(device).split(" ")[0], "m") if device else "t"
        ends = _ends(tile, glyph(where))
        done = DONE if tile.get("kind") == "finished" else ""
        return box(tone, f"<a>{title}</a>", str(tile.get("project") or ""), glyph(sign) + done + ends)
    status = str(tile["status"])
    marks = glyph(STATUS_GLYPH.get(status, "c"))
    if family := tile.get("umbrella"):
        marks += f"{int(family.get('done') or 0)}/{int(family.get('total') or 0)}"
    parts = tile.get("parts") or ()
    notes = {str(p["id"]).split("-")[0] for p in parts if p.get("state") not in {"held", "done"}}
    if len(notes) > 1:
        marks += f"{glyph('q')}{len(notes)}"
    link = f'<a href="#task={html.escape(ident)}">{title}</a>'
    return box(STATUS_TONE.get(status, ""), link, _line(tile), marks + _ends(tile, glyph("t")))


def _line(card: Mapping[str, Any]) -> str:
    """Return the line under the title: the repo, or the task when the title is the repo's name (`cardLine`).

    A finished card says no status there: its glyph does. A finished note of many repos says its day.
    """
    repo = str(card.get("repo") or "").split("/")[-1]
    done = card.get("column") == "done"
    if not repo and done and card.get("umbrella") and card.get("updated"):
        return _day(int(card["updated"]))
    if many := card.get("repos"):  # one task over several (90e6bbdc-0)
        return ", ".join(str(r).split("/")[-1] for r in many)[:160]
    name = _name(card).lower()
    if name.startswith(f"{repo.lower()}:"):  # the title says it
        return ""
    if not repo or repo.lower() != name:
        return repo
    parts = card.get("parts") or ()
    now = [p for p in parts if p.get("state") == "working"]
    now += [p for p in parts if p.get("state") not in {"held", "done"}]
    part = next(iter(now), parts[-1] if parts else {})
    if done:
        return str(part.get("title") or "")[:160]
    return str(part.get("title") or card.get("current") or repo)[:160]


def _day(at: int) -> str:
    """Return the day as the app writes it (`dayOf`): 29 Dec, with the year when it is not this one."""
    then = time.localtime(at)
    day = f"{then.tm_mday} {MONTHS[then.tm_mon - 1]}"
    return day if then.tm_year == time.localtime().tm_year else f"{day} {then.tm_year}"


def _ends(tile: Mapping[str, Any], where: str) -> str:
    """Return the right end of the bottom row: how long ago the tile changed, and `where` it runs."""
    at = tile.get("updated")
    age = f'<time datetime="{datetime.fromtimestamp(int(at), UTC):%Y-%m-%dT%H:%M:%SZ}"></time>' if at else ""
    return f'<span class="e">{age}{where}</span>'
