"""What the still picture (`still.py`) is drawn with: the app's icons, its colors and measures, its tile places."""

from typing import Final

# The app's icons (Material Icons, Apache 2.0) on a 240 unit square, one letter each.
GLYPHS: Final = {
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
}

STYLE: Final = """
body{margin:0;background:#211d1b}
#still{--r:40px;position:fixed;inset:0;box-sizing:border-box;padding:var(--r) 8px 80px;display:flex;flex-direction:column;
font:500 14px/20px Roboto,sans-serif;letter-spacing:.25px;color:#eceae9;overflow:hidden;user-select:none}
@media(pointer:coarse){#still{--r:48px}}
#still svg{width:24px;height:24px;fill:currentColor;flex:none}
#still header,#still h2{height:var(--r);margin:0;display:flex;align-items:center;flex:none}
#still header p{flex:1;height:100%;margin:0;box-sizing:border-box;padding-left:10px;display:flex;align-items:center;
background:#38312e;border-radius:8px;color:#aaa09a}
#still header p svg{width:20px;height:20px}
#still header>svg{margin:0 calc(var(--r)/2 - 12px)}#still header>svg:last-child{color:#aaa09a}
#still div{display:flex}#still div:last-of-type{flex:1;min-height:0}
#still h2{flex:1;position:relative;justify-content:center;color:#aaa09a}
#still h2 b{position:absolute;left:50%;top:calc(var(--r)/2 - 15px);min-width:8px;text-align:center;color:#eceae9;
font:500 11px/16px Roboto,sans-serif;background:#38312e;border-radius:8px;padding:0 4px}
#still h2.w b{background:#e0a63c;color:#211d1b}
@media(max-width:1499.9px){#still h2.on{color:#b8862e}}
#still ul{flex:1 1 0;min-width:0;margin:0;padding:0 16px;display:grid;gap:8px;list-style:none;align-content:start;
overflow:hidden}
#still li{--c:#aaa09a;border:2px solid var(--c);border-radius:12px;background:#2b2624;padding:6px;min-width:0;
overflow:hidden;box-sizing:border-box;display:flex;flex-direction:column}
#still .a{--c:#b8862e}#still .w{--c:#e0a63c}#still .d{--c:#e2585f}#still .g{--c:#8a9a3c}
#still a{flex:1;min-height:0;overflow:hidden;overflow-wrap:break-word;color:inherit;text-decoration:none}
#still li i,#still li p{font:12px/17px Roboto,sans-serif;color:#aaa09a;white-space:nowrap;overflow:hidden;
text-overflow:ellipsis;flex:none}
#still li p{margin:4px 0 0;display:flex;gap:4px}
#still li svg{width:16px;height:16px}#still li svg:first-child{color:var(--c)}#still li svg:last-child{margin-left:auto}
#still nav{position:absolute;inset:auto 0 0;height:80px;display:flex;color:#aaa09a}
#still nav span{flex:1;display:flex}
#still nav svg{box-sizing:content-box;padding:4px 20px;margin:24px auto;border-radius:16px}
#still nav span:first-child svg{background:#463e3a;color:#b8862e}
#still:after{content:"";position:absolute;inset:0 auto auto 0;height:3px;width:30%;background:#b8862e;opacity:0;
animation:still 1.2s 1s infinite}
@keyframes still{0%{opacity:1;transform:translateX(-100%)}to{opacity:1;transform:translateX(433%)}}
""".replace("\n", "")

# Places the tiles as `FitGrid` does: as many rows as fit at 0.6 of a tile's width, stretched to fill the page.
# A link to a card or session shows that one first, never the board.
SCRIPT: Final = """
(()=>{const s=document.getElementById('still'),w=innerWidth,wide=w>=1500;
if(location.hash.length>1)return s.remove();
addEventListener('flutter-first-frame',()=>s.remove(),{once:true});
if(!wide)s.querySelectorAll('ul:not(.on)').forEach(u=>u.remove());
for(const u of s.querySelectorAll('ul')){
const n=wide?Math.min(4,Math.max(1,Math.floor(w/4/180))):w<600?2:4,
m=.6*(u.clientWidth-32-8*(n-1))/n,rows=h=>Math.max(1,Math.floor((h+8)/(m+8)));
let h=u.clientHeight,r=rows(h);
if(+u.dataset.n>r*n)r=rows(h-=20);
u.style.gridTemplate=`repeat(${r},${Math.max(m,(h+8)/r-8)}px)/repeat(${n},minmax(0,1fr))`;
while(u.children.length>r*n)u.lastChild.remove()}})()
""".replace("\n", "")
