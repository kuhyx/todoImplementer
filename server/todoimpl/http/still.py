"""The board's first picture as plain HTML inside the page: seen before the app is there (DOCS-page-load.md).

kuhy (2026-12-24): "can you make [...] the page itself [...] follow 14 KB rule". A server sends some 14 KB before it
waits for the browser's first answer, so the page and this picture stay under that, packed; the app is 2.6 MB. It
draws the tiles the app draws first, in the app's order, colors and places (`board_view.dart`, `card_tile.dart`,
`fit_grid.dart`), and leaves with the app's first frame. It only shows statuses the server made; a tap on a card
opens that card once the app runs.
"""

from __future__ import annotations

import gzip
import html
import logging
from typing import TYPE_CHECKING, Any, Final

from todoimpl import fastjson

from .pack import tag_of
from .reply import Reply
from .stillart import GLYPHS, SCRIPT, STYLE

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

_log = logging.getLogger(__name__)
# Bytes, packed. The page's own 3.5 KB (what counts and starts the download) and the headers come on top, under
# 14 KB together.
BUDGET: Final = 10_000
TILES: Final = (32, 24, 16, 12, 8, 4)  # per column: the most that fits the budget
OK: Final = 200

COLUMN_GLYPH: Final = {"backlog": "b", "running": "r", "needs_you": "h", "finished": "f", "done": "c"}
STATUS_GLYPH: Final = {
    **dict.fromkeys(("working", "shipping", "queued", "waiting_phone_update"), "r"),
    **dict.fromkeys(("needs_you", "paused_limit"), "n"),
    **dict.fromkeys(("backlog", "yours", "unsent"), "o"),
    "finished": "f",
}
STATUS_TONE: Final = {  # the class that colors a tile; none is the muted one
    **dict.fromkeys(("needs_you", "waiting_phone_update"), "w"),
    **dict.fromkeys(("working", "shipping", "queued"), "a"),
    "paused_limit": "d",
    "finished": "g",
}
KIND: Final = {"working": ("r", "a"), "needs": ("n", "w")}  # a session's glyph and tone
DEVICE_GLYPH: Final = {"laptop": "l", "phone": "p"}
PRIORITY: Final = {"urgent": 0, "high": 1, "medium": 2, "normal": 2, "low": 3}
LANE: Final = {"kuhy": 0, "board": 1, "app": 2}


class Still:
    """The picture of the newest board there is, drawn once per board."""

    def __init__(self, glance: Callable[[], Reply | None]) -> None:
        """`glance` gives the kept board answer and never waits for one."""
        self._glance = glance
        self._drawn: tuple[str | None, str] = (None, "")

    def __call__(self) -> str:
        """Return the markup for the page's body, "" while no board is known."""
        reply = self._glance()
        if reply is None or reply.status != OK:
            return ""
        tag = tag_of(reply)
        if tag is None or self._drawn[0] != tag:
            try:
                page = draw(fastjson.loads(reply.body))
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
    page = ""
    for most in TILES:
        page = _page(columns, most)
        if len(gzip.compress(page.encode(), 4)) <= BUDGET:
            return page
    return ""


def _page(columns: list[tuple[dict[str, Any], list[dict[str, Any]]]], most: int) -> str:
    full = [column["id"] for column, tiles in columns if tiles]
    shown = "needs_you" if "needs_you" in full else next(iter(full), "backlog")  # `activeColumn`
    symbols = "".join(
        f'<symbol id="g-{k}" viewBox="0 0 240 240"><path d="{d}"/></symbol>' for k, d in GLYPHS.items()
    )
    heads, lists = "", ""
    for column, tiles in columns:
        key = column["id"]
        tone = ("w " if key == "needs_you" else "") + ("on" if key == shown else "")
        count = f"<b>{len(tiles)}</b>" if tiles else ""
        label = html.escape(str(column.get("label") or key))
        heads += f'<h2 class="{tone}" aria-label="{label}">{_glyph(COLUMN_GLYPH.get(key, "k"))}{count}</h2>'
        on = "on" if key == shown else ""
        lists += f'<ul class="{on}" data-n="{len(tiles)}">{"".join(map(_tile, tiles[:most]))}</ul>'
    return (
        f'<style>{STYLE}</style><main id="still"><svg style="display:none">{symbols}</svg>'
        f"<header><p>{_glyph('s')}</p>{_glyph('u')}{_glyph('y')}{_glyph('a')}</header>"
        f"<div>{heads}</div><div>{lists}</div>"
        f"<nav>{''.join(f'<span>{_glyph(k)}</span>' for k in 'kti')}</nav></main><script>{SCRIPT}</script>"
    )


def _glyph(name: str) -> str:
    return f'<svg><use href="#g-{name}"/></svg>'


def _tiles(board: Mapping[str, Any], column: str) -> list[dict[str, Any]]:
    """Return a column's cards and sessions in the order the app opens with (`sortTiles`, `backlogOrder`)."""
    cards = sorted((c for c in board.get("tasks") or () if c.get("column") == column), key=_card_key)
    sessions = [x for x in board.get("sessions") or () if x.get("column") == column]
    if column == "backlog":
        cards.sort(key=lambda c: (_priority(c), LANE.get(c.get("lane") or "kuhy", 0)))
        return [*sorted(sessions, key=_session_key), *cards]
    keyed = [(_card_key(c), c) for c in cards] + [(_session_key(x), x) for x in sessions]
    return [tile for _, tile in sorted(keyed, key=lambda pair: pair[0])]


def _priority(card: Mapping[str, Any]) -> int:
    return PRIORITY.get(card.get("priority") or "", 4)


def _last(tile: Mapping[str, Any]) -> tuple[int, str, str]:
    return -int(tile.get("updated") or 0), str(tile.get("title") or "").lower(), str(tile["id"])


def _card_key(card: Mapping[str, Any]) -> tuple[Any, ...]:
    needs = card.get("needs") or {}
    asks = 0 if needs.get("category") == "questions" else 1
    return asks, int(needs.get("effort") or 0), _priority(card), *_last(card)


def _session_key(session: Mapping[str, Any]) -> tuple[Any, ...]:
    return 1, 0, PRIORITY["medium"], *_last(session)


def _tile(tile: Mapping[str, Any]) -> str:
    """Return one tile; only a card has a status."""
    ident = str(tile["id"])
    title = html.escape(str(tile.get("title") or ident[:8])[:160])
    if "status" not in tile:
        glyph, tone = KIND.get(tile.get("kind") or "", ("c", ""))
        device = tile.get("device")
        where = DEVICE_GLYPH.get(str(device).split(" ")[0], "m") if device else "t"
        return _box(tone, f"<a>{title}</a>", str(tile.get("project") or ""), _glyph(glyph), where)
    status = str(tile["status"])
    marks = _glyph(STATUS_GLYPH.get(status, "c"))
    if family := tile.get("umbrella"):
        marks += f"{int(family.get('done') or 0)}/{int(family.get('total') or 0)}"
    parts = tile.get("parts") or ()
    notes = {str(p["id"]).split("-")[0] for p in parts if p.get("state") not in {"held", "done"}}
    if len(notes) > 1:
        marks += f"{_glyph('q')}{len(notes)}"
    link = f'<a href="#task={html.escape(ident)}">{title}</a>'
    repo = str(tile.get("repo") or "").split("/")[-1]
    return _box(STATUS_TONE.get(status, ""), link, repo, marks, "t")


def _box(tone: str, title: str, where: str, marks: str, terminal: str) -> str:
    kind = f' class="{tone}"' if tone else ""
    place = f"<i>{html.escape(where)}</i>" if where else ""
    return f"<li{kind}>{title}{place}<p>{marks}{_glyph(terminal)}</p></li>"
