"""What the still pictures (`still.py`, `still_sessions.py`) are drawn with.

The app's icons, its colors and measures, the script that places its tiles, and the markup the pages share.
"""

from __future__ import annotations

import gzip
import html
import re
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Callable

# Bytes, packed. The page's own 3.5 KB (what counts and starts the download) and the headers come on top, under
# 14 KB together.
BUDGET: Final = 10_000
TILES: Final = (32, 24, 16, 12, 8, 4, 2)  # per list: the most that fits the budget
PAGES: Final = "kti"  # the bottom bar: board, sessions, usage
DEVICE_GLYPH: Final = {"laptop": "l", "phone": "p"}

# The app's icons (Material Icons, Apache 2.0) on a 240 unit square, one letter each.
GLYPHS: Final = {
    "D": "M180 70 166 56 102 119 117 133 180 70ZM222 56 117 162 75 120 61 134 117 190 237 70 222 56ZM4 134 60 190 74 176 18 120 4 134Z",
    "b": "M190 30H50C39 30 30 39 30 50V190C30 201 39 210 50 210H190C201 210 210 201 210 190V50C210 39 201 30 190 30ZM190 190H50V160H86C92 172 106 180 120 180C135 180 148 172 155 160H190V190ZM190 140H140C140 151 131 160 120 160C109 160 100 151 100 140H50V50H190V140Z",
    "r": "M120 60V90L160 50L120 10V40C76 40 40 76 40 120C40 136 44 150 52 163L67 148C62 140 60 130 60 120C60 87 87 60 120 60ZM188 77 173 92C177 100 180 110 180 120C180 153 153 180 120 180V150L80 190L120 230V200C164 200 200 164 200 120C200 104 196 90 188 77Z",
    "h": "M185 80C183 80 181 80 180 81V45C180 31 169 20 155 20C153 20 151 20 150 21C148 9 137 0 125 0C114 0 106 7 102 16C99 16 98 15 95 15C81 15 70 26 70 40V46C68 45 67 45 65 45C51 45 40 56 40 70V155C40 202 78 240 125 240C172 240 210 202 210 155V105C210 91 199 80 185 80ZM190 155C190 191 161 220 125 220C89 220 60 191 60 155V70C60 67 62 65 65 65C68 65 70 67 70 70V120H90V40C90 37 92 35 95 35C98 35 100 37 100 40V110H120V25C120 22 122 20 125 20C128 20 130 22 130 25V110H150V45C150 42 152 40 155 40C158 40 160 42 160 45V134C142 142 130 159 130 180H150C150 164 164 150 180 150V105C180 102 182 100 185 100C188 100 190 102 190 105V155Z",
    "c": "M166 76 100 142 64 106 50 120 100 170 180 90 166 76ZM120 20C65 20 20 65 20 120C20 175 65 220 120 220C175 220 220 175 220 120C220 65 175 20 120 20ZM120 200C76 200 40 164 40 120C40 76 76 40 120 40C164 40 200 76 200 120C200 164 164 200 120 200Z",
    "f": "M124 60 128 80H180V140H146L142 120H70V60H124ZM140 40H50V210H70V140H126L130 160H200V60H144L140 40Z",
    "n": "M100 190C100 179 109 170 120 170C131 170 140 179 140 190C140 201 131 210 120 210C109 210 100 201 100 190ZM100 30H140V150H100V30Z",
    "o": "M120 20C65 20 20 65 20 120C20 175 65 220 120 220C175 220 220 175 220 120C220 65 175 20 120 20ZM120 200C76 200 40 164 40 120C40 76 76 40 120 40C164 40 200 76 200 120C200 164 164 200 120 200Z",
    "t": "M200 40H40C29 40 20 49 20 60V180C20 191 29 200 40 200H200C211 200 220 191 220 180V60C220 49 211 40 200 40ZM200 180H40V80H200V180ZM180 170H120V150H180V170ZM75 170 61 156 87 130 61 104 75 90 115 130 75 170Z",
    "l": "M200 180C211 180 220 171 220 160V60C220 49 211 40 200 40H40C29 40 20 49 20 60V160C20 171 29 180 40 180H0V200H240V180H200ZM40 60H200V160H40V60Z",
    "p": "M170 10 70 10C59 10 50 19 50 30V210C50 221 59 230 70 230H170C181 230 190 221 190 210V30C190 19 181 10 170 10ZM170 190H70V50H170V190Z",
    "m": "M200 180C211 180 220 171 220 160V60C220 49 211 40 200 40H40C29 40 20 49 20 60V160C20 171 29 180 40 180H0V200H240V180H200ZM40 60H200V160H40V60Z",
    "s": "M155 140H147L144 137C154 126 160 111 160 95C160 59 131 30 95 30C59 30 30 59 30 95C30 131 59 160 95 160C111 160 126 154 137 144L140 147V155L190 205L205 190L155 140ZM95 140C70 140 50 120 50 95C50 70 70 50 95 50C120 50 140 70 140 95C140 120 120 140 95 140Z",
    "k": "M70 70H90V170H70V70ZM110 70H130V120H110V70ZM150 70H170V150H150V70ZM190 30H50C39 30 30 39 30 50V190C30 201 39 210 50 210H190C201 210 210 201 210 190V50C210 39 201 30 190 30ZM190 190H50V50H190V190Z",
    "i": "M210 80C196 80 188 94 191 105L155 141C152 140 148 140 145 141L120 115C123 104 114 90 100 90C85 90 77 104 81 115L35 161C24 158 10 166 10 180C10 191 19 200 30 200C44 200 52 186 49 175L95 129C98 130 102 130 105 129L131 155C128 166 136 180 150 180C164 180 172 166 169 155L205 120C216 123 230 114 230 100C230 89 221 80 210 80ZM150 90 159 69 180 60 159 51 150 30 141 51 120 60 141 69 150 90ZM35 110 40 90 60 85 40 80 35 60 30 80 10 85 30 90 35 110Z",
    "u": "M100 180H140V160H100V180ZM30 60V80H210V60H30ZM60 130H180V110H60V130Z",
    "y": "M140 50H220V70H140V50ZM140 105H220V125H140V105ZM140 160H220V180H140V160ZM20 115C20 151 49 180 85 180H90V200L120 170L90 140V160H85C60 160 40 140 40 115C40 90 60 70 85 70H120V50H85C49 50 20 79 20 115Z",
    "a": "M220 52 106 166 63 124 78 110 106 138 206 38 220 52ZM120 200C76 200 40 164 40 120C40 76 76 40 120 40C136 40 150 44 163 52L177 38C161 27 141 20 120 20C65 20 20 65 20 120C20 175 65 220 120 220C137 220 154 216 168 208L153 193C143 197 132 200 120 200ZM190 150H160V170H190V200H210V170H240V150H210V120H190V150Z",
    "q": "M190 50V140H140V190H50V50H190ZM190 30H50C39 30 30 39 30 50V190C30 201 39 210 50 210H150L210 150V50C210 39 201 30 190 30ZM120 140H70V120H120V140ZM170 100H70V80H170V100Z",
    "d": "M111 128C119 114 133 106 142 94C151 81 146 57 120 57C103 57 95 70 91 81L66 69C73 48 92 30 120 30C143 30 159 41 168 54C175 66 179 87 168 103C156 121 144 126 138 138C136 142 135 145 135 160H106C106 152 105 140 111 128ZM140 200C140 211 131 220 120 220C109 220 100 211 100 200C100 189 109 180 120 180C131 180 140 189 140 200Z",
    "v": "M160 70 195 120 179 143 194 157 220 120 176 59C172 53 167 50 160 50H86L106 70H160ZM20 40 36 56C32 60 30 65 30 70V170C30 181 39 190 50 190H160C163 190 165 189 168 188L190 210L204 196L34 26L20 40ZM150 170H50V70L150 170Z",
    "g": "M184 106C165 90 142 80 115 80C68 80 29 110 15 152L39 160C50 128 80 105 115 105C135 105 152 112 166 124L130 160H220V70L184 106Z",
    "x": "M120 20C65 20 20 65 20 120C20 175 65 220 120 220C175 220 220 175 220 120C220 65 175 20 120 20ZM40 120C40 76 76 40 120 40C138 40 156 46 169 57L57 169C46 156 40 138 40 120ZM120 200C102 200 84 194 71 183L183 71C194 84 200 102 200 120C200 164 164 200 120 200Z",
    "j": "M190 150 130 210 116 196 152 160H40V40H60V140H152L116 104L130 90L190 150Z",
    "z": "M120 59C132 59 141 68 141 80C141 91 132 101 120 101C108 101 99 91 99 80C99 68 108 59 120 59ZM120 149C150 149 181 164 181 170V181H59V170C59 164 90 149 120 149ZM120 40C98 40 80 58 80 80C80 102 98 120 120 120C142 120 160 102 160 80C160 58 142 40 120 40ZM120 130C93 130 40 143 40 170V200H200V170C200 143 147 130 120 130Z",
    "A": "M214 114 126 26C122 22 117 20 112 20H40C29 20 20 29 20 40V112C20 117 22 122 26 126L114 214C122 222 135 222 142 214L214 142C222 135 222 122 214 114ZM128 200 40 112V40H112L200 128L128 200ZM50 65C50 57 57 50 65 50C73 50 80 57 80 65C80 73 73 80 65 80C57 80 50 73 50 65Z",
    "w": "M120 220C131 220 140 211 140 200H100C100 211 109 220 120 220ZM180 160V110C180 79 164 53 135 47V40C135 32 128 25 120 25C112 25 105 32 105 40V47C76 53 60 79 60 110V160L40 180V190H200V180L180 160ZM160 170H80V110C80 85 95 65 120 65C145 65 160 85 160 110V170ZM76 41 61 27C38 45 22 73 20 105H40C42 78 55 55 76 41ZM200 105H220C218 73 202 45 179 27L165 41C185 55 198 78 200 105Z",
    "E": "M110 150H130V170H110V150ZM110 70H130V130H110V70ZM120 20C65 20 20 65 20 120C20 175 65 220 120 220C175 220 220 175 220 120C220 65 175 20 120 20ZM120 200C76 200 40 164 40 120C40 76 76 40 120 40C164 40 200 76 200 120C200 164 164 200 120 200Z",
    "S": "M30 180H90V160H30V180ZM30 60V80H210V60H30ZM30 130H150V110H30V130Z",
    "N": "M220 40C220 29 211 20 200 20H40C29 20 20 29 20 40V160C20 171 29 180 40 180H180L220 220V40ZM200 172 188 160H40V40H200V172ZM130 50H110V90H70V110H110V150H130V110H170V90H130V50Z",
}

# Light and dark as `design_system` has them; `--r` is the search field, 40 px under a mouse and 48 px under a finger.
STYLE: Final = """
body{margin:0}
#still{--b:#f6f4f3;--k:#fcfbfb;--f:#fcfbfb;--e:#e0dad7;--t:#211d1b;--m:#70625b;--p:#333;--r:40px;--q:30px;--l:10px;
position:fixed;inset:0;box-sizing:border-box;padding:48px 8px 80px;display:flex;flex-direction:column;
font:500 14px/20px Roboto,sans-serif;letter-spacing:.25px;background:var(--b);color:var(--t);overflow:hidden;
user-select:none}
@media(prefers-color-scheme:dark){#still{--b:#211d1b;--k:#2b2624;--f:#38312e;--e:#463e3a;--t:#eceae9;--m:#aaa09a;--p:#fff}}
@media(pointer:coarse){#still{--r:48px;--q:48px;--l:14px}}
#still.s{padding-top:0}
#still svg{width:24px;height:24px;fill:currentColor;flex:none}
#still .m{color:var(--m)}
#still header,#still h2{height:48px;margin:0;display:flex;align-items:center;flex:none}
#still header p{flex:1;height:var(--r);margin:0;box-sizing:border-box;padding-left:var(--l);display:flex;
align-items:center;background:var(--f);border:1px solid var(--e);border-radius:8px;color:var(--m)}
#still header p svg{width:18px;height:18px}
#still header>svg{margin:0 12px;color:var(--p)}#still header>.m{color:var(--m)}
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
