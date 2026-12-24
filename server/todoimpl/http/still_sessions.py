"""The sessions page's first picture (`still.py`): what the app draws there first, before the app is there.

kuhy (2026-12-24), over a white `/sessions` page that had loaded for 12 s: "download minimal data needed to function
and then download everything else on the go". It draws the search row, the status chips and the open sessions as
`sessions_toolbar.dart`, `session_tile.dart` and `session_glyphs.dart` do; a tap on a session opens it once the app
runs.
"""

from __future__ import annotations

import html
from collections import Counter
from typing import TYPE_CHECKING, Any, Final

from .stillart import DEVICE_GLYPH, box, fitted, frame, glyph

if TYPE_CHECKING:
    from collections.abc import Mapping

STATUS: Final = {  # icon and tone, in the order of the chips; no tone is the muted one
    "needs_action": ("n", "d"),
    "question": ("d", "d"),
    "untagged": ("v", "w"),
    "running": ("r", "a"),
    "done": ("c", ""),
    "continuing": ("g", ""),
    "abandoned": ("x", ""),
}
MARK: Final = {"manual": "z", "tag": "A", "open": "o"}


def draw(listing: Mapping[str, Any]) -> str:
    """Return the sessions the page opens with, the ones not done in the server's order, as markup."""
    every = listing["sessions"]
    counts = Counter(session["status"] for session in every)
    shown = [session for session in every if not session["done"]]
    chips = "".join(
        f"<span><b><i>{glyph(sign, tone)}{counts[status]}</i></b></span>"
        for status, (sign, tone) in STATUS.items()
    )
    top = (
        f"<header><p>{glyph('s')}</p>{glyph('S')}{glyph('u', 'm')}<small>{len(shown)}/{len(every)}</small>"
        f'{glyph("N", "m")}</header><div class="q">{chips}</div>'
    )

    def page(most: int) -> str:
        tiles = "".join(map(_tile, shown[:most]))
        return frame("t", 0.55, f'{top}<div><ul class="on" data-n="{len(shown)}">{tiles}</ul></div>', "s")

    return fitted(page)


def _tile(session: Mapping[str, Any]) -> str:
    ident = str(session["id"])
    title = html.escape(str(session.get("title") or ident.split("-", maxsplit=1)[0])[:160])
    arrow = glyph("j", "m") if session.get("continues") else ""
    sign, tone = STATUS[session["status"]]
    marks = glyph(sign) + glyph(MARK[session["mark"]])
    turn = (session.get("turn") or {}).get("state")
    if session["status"] != "running" and (session.get("stop_ok") or turn == "running"):
        marks += glyph("r", "a")
    if session.get("waiting"):
        marks += glyph("w", "w")
    if turn == "failed":
        marks += glyph("E", "d")
    right = ""
    if device := session.get("device"):
        right = glyph(DEVICE_GLYPH.get(str(device).split(" ")[0], "m"), "e")
    if at := session.get("last_ts"):
        right += f'<time{"" if right else ' class="e"'} datetime="{html.escape(str(at))}"></time>'
    link = f'<a href="#session={html.escape(ident)}">{arrow}<span>{title}</span></a>'
    return box(tone, link, str(session.get("project") or ""), marks + right)
