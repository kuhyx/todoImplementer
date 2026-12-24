"""The sessions page's first picture: the open sessions as the app shows them, under 14 KB, on that page only."""

import json
import random
import re
import time
from typing import Any

import pytest
from contract_lib import CONTRACTS
from httpfakes import Live, call
from todoimpl.http import still_sessions, stillart
from todoimpl.sessions import api

FIRST_FLIGHT = 14 * 1024  # what a server sends before it waits for the browser's first answer


def session(ident: str, status: str = "running", **more: Any) -> dict[str, Any]:
    done = status in {"done", "continuing", "abandoned"}
    mark = "tag" if done else "open"
    return {
        "id": ident,
        "title": ident,
        "project": "demo",
        "status": status,
        "done": done,
        "mark": mark,
        **more,
    }


def draw(*sessions: dict[str, Any]) -> str:
    return still_sessions.draw({"sessions": list(sessions)})


def titles(page: str) -> list[str]:
    return re.findall(r"<span>([^<]*)</span></a>", page)


def tile(page: str) -> str:
    (one,) = re.findall(r"<li.*?</li>", page)
    return one


def use(name: str, tone: str = "") -> str:
    return stillart.glyph(name, tone)


def test_the_sessions_page_carries_the_open_sessions(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    letters = random.Random(1)  # noqa: S311 - titles that pack badly
    long = ("".join(chr(letters.randrange(0x4E00, 0x9FFF)) for _ in range(300)) for _ in range(400))
    many = [session(f"{i:08x}-0", title=t) for i, t in enumerate(long)]
    monkeypatch.setattr(api, "listing", lambda _runner: {"sessions": many})
    takes = {"Accept-Encoding": "gzip"}
    for _ in range(200):
        reply = call(live.port, "GET", "/sessions", headers=takes)
        if len(reply.body) > 5000:
            break
        time.sleep(0.01)  # a load never waits for the first list
    head = sum(len(k) + len(v) + 4 for k, v in reply.headers.items())
    assert 5000 < len(reply.body) + head < FIRST_FLIGHT
    assert 'id="still"' not in call(live.port, "GET", "/usage").body.decode()


def test_it_shows_what_is_not_done_in_the_servers_order_and_counts_all() -> None:
    page = draw(session("b"), session("x", "done"), session("a", "question"), session("y", "done"))
    assert titles(page) == ["b", "a"]
    assert "<small>2/4</small>" in page
    assert re.findall(r"</svg>(\d+)</i></b>", page) == ["0", "1", "0", "1", "2", "0", "0"]
    assert 'data-n="2"' in page


def test_the_sessions_tab_is_lit() -> None:
    assert f'<span class="on">{use("t")}</span>' in draw()


def test_a_tile_says_what_its_session_is() -> None:
    at = "2026-12-24T10:00:00Z"
    page = draw(
        session("s1", "question", device="laptop kuhy", last_ts=at, continues={"id": "s0"}, waiting=True)
    )
    assert tile(page) == (
        f'<li class="d"><a href="#session=s1">{use("j", "m")}<span>s1</span></a><i>demo</i>'
        f'<p>{use("d")}{use("o")}{use("w", "w")}{use("l", "e")}<time datetime="{at}"></time></p></li>'
    )


def test_an_age_without_a_device_still_stands_at_the_right() -> None:
    assert '<time class="e" datetime="now">' in tile(draw(session("s", last_ts="now")))


@pytest.mark.parametrize(
    ("more", "seen"),
    [
        ({"status": "untagged", "stop_ok": True}, use("r", "a")),
        ({"status": "untagged", "turn": {"state": "running"}}, use("r", "a")),
        ({"status": "untagged", "turn": {"state": "failed"}}, use("E", "d")),
    ],
)
def test_a_tile_shows_its_turn(more: dict[str, Any], seen: str) -> None:
    assert seen in tile(draw(session("s", **more)))
    assert use("r", "a") not in tile(draw(session("s", stop_ok=True)))  # its status says it already


def test_a_title_is_text_and_an_empty_one_is_the_ids_start() -> None:
    page = draw(session('"><script>x</script>'), session("abcd-1", title=""))
    assert "<script>x" not in page
    assert titles(page) == ["&quot;&gt;&lt;script&gt;x&lt;/script&gt;", "abcd"]


def test_every_status_mark_and_icon_of_the_contract_is_drawn() -> None:
    defs = json.loads((CONTRACTS / "sessions.schema.json").read_text(encoding="utf-8"))["$defs"]
    assert set(defs["status"]["enum"]) == set(still_sessions.STATUS)
    marks = defs["session"]["properties"]["mark"]["enum"]
    assert set(marks) == set(still_sessions.MARK)
    page = draw(*(session(m, mark=m) for m in marks))
    assert set(re.findall(r'href="#g-(\w)"', page)) == set(re.findall(r'<symbol id="g-(\w)"', page))
