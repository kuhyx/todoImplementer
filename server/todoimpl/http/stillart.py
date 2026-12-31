"""What the still pictures (`still.py`, `still_sessions.py`) are drawn with.

The app's colors and measures (its icons: `stillglyphs.py`), the script that places its tiles,
and the markup the pages share.
"""

from __future__ import annotations

import gzip
import html
import re
from typing import TYPE_CHECKING, Final

from .stillglyphs import GLYPHS

if TYPE_CHECKING:
    from collections.abc import Callable

# Bytes, packed. The page's own 3.5 KB (what counts and starts the download) and the headers come on top, under
# 14 KB together.
BUDGET: Final = 10_000
TILES: Final = (32, 24, 16, 12, 8, 4, 2)  # per list: the most that fits the budget
PAGES: Final = "ktiB"  # the bottom bar: board, sessions, usage, notes
DEVICE_GLYPH: Final = {"laptop": "l", "phone": "p"}

# Light and dark as `design_system` has them; `--r` is the search field, 40 px under a mouse and 48 px under a finger.
STYLE: Final = """
body{margin:0}
#still{--b:#f6f4f3;--k:#fcfbfb;--f:#fcfbfb;--e:#e0dad7;--t:#211d1b;--m:#70625b;--p:#333;--r:40px;--q:30px;--l:10px;
position:fixed;inset:0;box-sizing:border-box;padding:0 8px 80px;display:flex;flex-direction:column;
font:500 14px/20px Roboto,sans-serif;letter-spacing:.25px;background:var(--b);color:var(--t);overflow:hidden;
user-select:none}
@media(prefers-color-scheme:dark){#still{--b:#211d1b;--k:#2b2624;--f:#38312e;--e:#463e3a;--t:#eceae9;--m:#aaa09a;--p:#fff}}
@media(pointer:coarse){#still{--r:48px;--q:48px;--l:14px}}
#still svg{width:24px;height:24px;fill:currentColor;flex:none}
#still .m{color:var(--m)}
#still header,#still h2{height:48px;margin:0;display:flex;align-items:center;flex:none}
#still header p{flex:1;height:var(--r);margin:0;box-sizing:border-box;padding-left:var(--l);display:flex;
align-items:center;background:var(--f);border:1px solid var(--e);border-radius:8px;color:var(--m)}
#still header p svg{width:18px;height:18px}
#still header>svg{margin:0 12px;color:var(--p)}#still header>.m{color:var(--m)}
#still header>i{flex:none;width:24px;margin:0 12px}
@media(min-width:900px){#still:not(.s) header{margin-right:50%}#still:not(.s) header>i{display:none}}
#still small{font:12px/17px Roboto,sans-serif;color:var(--m)}
#still div{display:flex}#still div:last-of-type{flex:1;min-height:0}
#still h2{flex:1;position:relative;justify-content:center;color:var(--m)}
#still h2 b{position:absolute;left:50%;top:8px;min-width:8px;text-align:center;color:var(--t);
font:600 12px/16px Roboto,sans-serif;background:var(--e);border-radius:8px;padding:0 4px}
#still h2.w b{background:#e2585f;color:#211d1b}
@media(max-width:899.9px){#still h2.on{background:#b8862e;border-radius:8px;color:#211d1b}}
#still .q{height:var(--q);margin:4px 0;align-items:center}
#still .q span{flex:1;min-width:0;display:flex;justify-content:center;padding:0 2px}
#still .q b{box-sizing:border-box;height:min(34px,var(--q));max-width:100%;overflow:hidden;padding:0 8px;display:flex;
align-items:center;border:1px solid var(--e);border-radius:8px;background:var(--k);font-weight:500}
#still .q i{flex:none;display:flex;gap:4px;font-style:normal}
#still .q svg{width:16px;height:16px;margin:2px 0;color:var(--c,var(--m))}
#still ul{flex:1 1 0;min-width:0;margin:0;padding:0 16px;display:grid;gap:8px;list-style:none;align-content:start;
overflow:hidden}
@media(min-width:900px){#still .z{flex:none;width:40px;padding:0}#still h2.z{flex-direction:column}
#still h2.z svg{width:16px;height:16px}#still h2.z:after{content:'0';font:12px/17px Roboto,sans-serif}}
#still li{border-radius:12px;background:var(--k);padding:8px;min-width:0;overflow:hidden;box-sizing:border-box;
display:flex;flex-direction:column}
#still .a{--c:#b8862e}#still .w{--c:#e0a63c}#still .d{--c:#e2585f}#still .g{--c:#8a9a3c}
#still a{flex:1;min-height:0;overflow:hidden;overflow-wrap:anywhere;color:inherit;text-decoration:none;display:flex}
#still li i,#still li p{font:12px/17px Roboto,sans-serif;color:var(--m);white-space:nowrap;overflow:hidden;
text-overflow:ellipsis;flex:none}
#still li p{margin:4px 0 0;display:flex;gap:4px}
#still li svg{width:16px;height:16px}#still li p svg:first-child,#still li p [class]{color:var(--c,var(--m))}
#still li p .e{margin-left:auto;color:var(--m)}#still li p span{display:flex;gap:4px}
#still li p .e svg{color:inherit}
#still:not(.s) li i{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;white-space:normal}
#still nav{position:absolute;inset:auto 0 0;height:80px;display:flex;color:var(--m)}
#still nav span{flex:1;display:flex}
#still nav svg{box-sizing:content-box;padding:4px 20px;margin:24px auto;border-radius:16px}
#still nav .on svg{background:#b8862e;color:#211d1b}
""".replace("\n", "")

# Places the tiles as `FitGrid` does: as many rows as fit at `data-m` of a tile's width, stretched to fill the page;
# a tile alone in its row is at least `kLoneTile` high (`board_grid.dart`).
# Shrinks a chip's long count as its `FittedBox` does, and writes the idle times as `ageLabel` does: the picture
# is drawn once per answer, so only the browser knows how late it is. A link to a card or session shows that one
# first, never the list. The engine says "first frame" also for one the app holds back, so `todoimplHeld`
# (`page_env_web.dart`) ends when the app has really drawn.
SCRIPT: Final = """
(()=>{const s=document.getElementById('still'),w=innerWidth,wide=w>=900&&!s.className;
if(location.hash.length>1)return s.remove();
addEventListener('flutter-first-frame',async()=>{await window.todoimplHeld;s.remove()},{once:true});
if(!wide)s.querySelectorAll('ul:not(.on)').forEach(u=>u.remove());
for(const t of s.querySelectorAll('time')){const a=Math.max(0,(Date.now()-Date.parse(t.dateTime))/6e4|0);
t.textContent=a<60?a+'m':a<1440?(a/60|0)+'h':(a/1440|0)+'d'}
for(const i of s.querySelectorAll('.q i')){const z=(i.parentNode.clientWidth-16)/i.offsetWidth;if(z<1)i.style.zoom=z}
for(const u of s.querySelectorAll('ul')){
const n=wide?Math.min(8,Math.max(1,Math.floor(u.clientWidth/180))):w<600?2:4,
m=n<2?108:s.dataset.m*(u.clientWidth-32-8*(n-1))/n,rows=h=>Math.max(1,Math.floor((h+8)/(m+8)));
let h=u.clientHeight,r=rows(h);
if(+u.dataset.n>r*n)r=rows(h-=20);
u.style.gridTemplate=`repeat(${r},${Math.max(m,(h+8)/r-8)}px)/repeat(${n},minmax(0,1fr))`;
while(u.children.length>r*n)u.lastChild.remove()}})()
""".replace("\n", "")


def fitted(render: Callable[[int], str]) -> str:
    """Return `render(most)` for the most tiles a list that stay within `BUDGET`, "" when none do."""
    for most in TILES:
        page = render(most)
        if len(gzip.compress(page.encode(), 4)) <= BUDGET:
            return page
    return ""


def frame(lit: str, square: float, body: str, kind: str = "") -> str:
    """Return the whole picture: `body` over the bottom bar with the page `lit`, and only the icons it names.

    `square` is the least height of a tile as a part of its width (`FitGrid.minSquare`).
    """
    bar = "".join(f"<span{' class="on"' if k == lit else ''}>{glyph(k)}</span>" for k in PAGES)
    body += f"<nav>{bar}</nav>"
    used = set(re.findall(r'href="#g-(\w)"', body))
    symbols = "".join(
        f'<symbol id="g-{k}" viewBox="0 0 240 240"><path d="{d}"/></symbol>'
        for k, d in GLYPHS.items()
        if k in used
    )
    named = f' class="{kind}"' if kind else ""
    return (
        f'<style>{STYLE}</style><main id="still"{named} data-m="{square}">'
        f'<svg style="display:none">{symbols}</svg>{body}</main><script>{SCRIPT}</script>'
    )


def glyph(name: str, tone: str = "") -> str:
    """Return one icon; `tone` is the class that colors it."""
    return f'<svg{f' class="{tone}"' if tone else ""}><use href="#g-{name}"/></svg>'


def box(tone: str, title: str, where: str, marks: str) -> str:
    """Return one tile: `title` is markup, `where` the repo or project, `marks` its bottom row."""
    kind = f' class="{tone}"' if tone else ""
    place = f"<i>{html.escape(where)}</i>" if where else ""
    return f"<li{kind}>{title}{place}<p>{marks}</p></li>"
