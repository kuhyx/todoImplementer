"""The board's first picture inside the page: in the app's order, under 14 KB, never in the page's way."""

import gzip
import random
import re
import runpy
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from httpfakes import INDEX, Live, call
from todoimpl.http import still, stillart
from todoimpl.http.pack import tagged
from todoimpl.http.reply import Reply, json_reply

FIRST_FLIGHT = 14 * 1024  # what a server sends before it waits for the browser's first answer
COLUMNS = [{"id": key, "label": key} for key in ("backlog", "running", "needs_you", "done")]


def card(ident: str, column: str = "running", **more: Any) -> dict[str, Any]:
    return {"id": ident, "title": ident, "column": column, "status": "working", "updated": 1, **more}


def session(ident: str, column: str = "running", **more: Any) -> dict[str, Any]:
    return {"id": ident, "title": ident, "column": column, "updated": 1, **more}


def board(*tasks: dict[str, Any], sessions: tuple[dict[str, Any], ...] = ()) -> dict[str, Any]:
    return {"columns": COLUMNS, "tasks": list(tasks), "sessions": list(sessions)}


def titles(page: str) -> list[str]:
    return re.findall(r"<a[^>]*>([^<]*)</a>", page)


def opened(live: Live, headers: dict[str, str] | None = None) -> Iterator[Any]:
    """Load the page until the first board is built: a load never waits for it."""
    for _ in range(200):
        yield call(live.port, "GET", "/", headers=headers)
        time.sleep(0.01)


def test_the_page_carries_the_board_and_a_sub_page_does_not(live: Live) -> None:
    page = next(p for r in opened(live) if 'id="still"' in (p := r.body.decode()))
    assert page.index("<body>") < page.index('id="still"') < page.index("hi</body>")
    assert "Demo task" in titles(page)
    assert f'name="todoimpl-csrf" content="{live.token}"' in page
    (live.dist / "plain.html").write_text(INDEX, encoding="utf-8")
    for path in ("/usage", "/plain.html"):
        assert 'id="still"' not in call(live.port, "GET", path).body.decode()


def test_a_page_without_a_board_opens_as_before(live: Live) -> None:
    live.backend.failure = RuntimeError("no board")
    for _ in range(3):
        reply = call(live.port, "GET", "/")
        assert (reply.status, 'id="still"' in reply.body.decode()) == (200, False)


def test_the_fullest_board_is_under_14_kb_with_its_headers(live: Live) -> None:
    letters = random.Random(1)  # noqa: S311 - titles that pack badly
    long = ["".join(chr(letters.randrange(0x4E00, 0x9FFF)) for _ in range(300)) for _ in range(400)]
    live.backend.board_data = board(
        *(card(f"{i:08x}-0", COLUMNS[i % 4]["id"], title=t) for i, t in enumerate(long))
    )
    for coding in ("zstd", "gzip"):
        takes = {"Accept-Encoding": coding}
        reply = next(r for r in opened(live, takes) if len(r.body) > 5000)
        assert reply.headers["content-encoding"] == coding
        head = sum(len(k) + len(v) + 4 for k, v in reply.headers.items())
        assert len(reply.body) + head < FIRST_FLIGHT


def test_the_real_page_fits_with_the_fullest_picture_and_counts_its_steps() -> None:
    root = Path(__file__).parents[2]
    slim = runpy.run_path(str(root / "scripts" / "release_page.py"))["slim"]  # as the page goes out
    page = slim((root / "app" / "web" / "index.html").read_text(encoding="utf-8"))
    assert stillart.BUDGET + len(gzip.compress(page.encode(), 4)) + 500 < FIRST_FLIGHT  # 500: the headers
    assert "<body>" in page  # where the picture goes: the loader after it stands over it
    loader = page.split('id="load" role', 1)[1].split("</script>", 1)[0]
    files = ("/flutter_bootstrap.js", "/main.dart.js", "/canvaskit.wasm", "/api/board")
    assert [loader.index(f"['{file}'") for file in files] == sorted(
        loader.index(f"['{file}'") for file in files
    )
    assert "location.pathname === '/sessions' ? ['/api/sessions'" in loader  # that page reads its own list first
    assert "read(location.pathname === '/sessions' ? '/api/sessions' : '/api/board')" in page
    for script in (loader, stillart.SCRIPT):  # a frame the app holds back draws nothing: the picture stays
        assert "await window.todoimplHeld" in script.split("flutter-first-frame", 1)[1][:120]
    assert "animation" not in stillart.STYLE  # the picture has no loader of its own beside it
    assert '<meta name="viewport"' in page  # without it a phone draws the picture at a third of its size


def test_tiles_stand_in_the_apps_order() -> None:
    page = still.draw(
        board(
            card("low", priority="low", updated=9),
            card("old", priority="high", updated=1),
            card("new", priority="high", updated=2),
            card("asks", priority="low", needs={"category": "questions", "effort": 1}),
            sessions=(session("talk", updated=5),),
        )
    )
    assert titles(page) == ["asks", "new", "old", "talk", "low"]


def test_the_backlog_shows_sessions_first_then_kuhys_cards() -> None:
    page = still.draw(
        board(
            card("board", "backlog", lane="board", priority="high"),
            card("mine", "backlog", lane="kuhy", priority="high"),
            card("urgent", "backlog", lane="app", priority="urgent"),
            sessions=(session("talk", "backlog"),),
        )
    )
    assert titles(page) == ["talk", "urgent", "mine", "board"]


@pytest.mark.parametrize(
    ("columns", "shown"),
    [(("running", "needs_you"), "needs_you"), (("done", "running"), "running"), ((), "backlog")],
)
def test_a_narrow_page_opens_at_the_apps_column(columns: tuple[str, ...], shown: str) -> None:
    page = still.draw(board(*(card(c, c) for c in columns)))
    on = [m == "on" for m in re.findall(r'<ul class="([^"]*)"', page)]
    assert [c["id"] for c, is_on in zip(COLUMNS, on, strict=True) if is_on] == [shown]


def test_a_tile_says_what_its_card_is() -> None:
    parts = [{"id": "a-1"}, {"id": "a-2"}, {"id": "b"}, {"id": "c", "state": "done"}]
    task = card("t1", status="needs_you", repo="x/demo", umbrella={"done": 1, "total": 3}, parts=parts)
    page = still.draw(board(task, sessions=(session("s1", kind="working", device="phone x", project="p"),)))
    talk, tile = re.findall(r"<li.*?</li>", page)
    assert tile == (
        '<li class="w"><a href="#task=t1">t1</a><i>demo</i><p><svg><use href="#g-n"/></svg>1/3'
        '<svg><use href="#g-q"/></svg>2<svg class="e"><use href="#g-t"/></svg></p></li>'
    )
    assert talk == (
        '<li class="a"><a>s1</a><i>p</i><p><svg><use href="#g-r"/></svg>'
        '<svg class="e"><use href="#g-p"/></svg></p></li>'
    )


def test_a_title_is_text_and_never_markup() -> None:
    page = still.draw(board(card('"><script>x</script>')))
    assert "<script>x" not in page
    assert "&lt;script&gt;x" in page


def test_a_board_is_drawn_once_and_a_broken_one_never_breaks_the_page() -> None:
    now: list[Reply | None] = [None]
    picture = still.Still(lambda: now[0], still.draw)
    assert picture() == ""
    now[0] = Reply(500, b"no")
    assert picture() == ""
    now[0] = tagged(json_reply(board(card("one"))))
    first = picture()
    assert titles(first) == ["one"]
    assert picture() is first
    now[0] = tagged(json_reply({"columns": COLUMNS, "tasks": "?"}))
    assert picture() == ""
    assert still.draw({}) == ""


def test_every_glyph_a_tile_names_is_in_the_page() -> None:
    page = still.draw(board(card("a"), sessions=(session("b", device="laptop"),)))
    assert set(re.findall(r'href="#g-(\w)"', page)) <= set(re.findall(r'<symbol id="g-(\w)"', page))
    used = {*still.COLUMN_GLYPH.values(), *still.STATUS_GLYPH.values(), *stillart.DEVICE_GLYPH.values()}
    assert used <= set(stillart.GLYPHS)
