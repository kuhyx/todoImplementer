"""Short titles: one per text, kept, never the bare repo name, the repo first on a split request (1de3f57c-0)."""

from __future__ import annotations

import json
from types import SimpleNamespace

from todoimpl.board import short
from todoimpl.http import still
from todoimpl.service.shorttitles import STORE, ShortTitles, TitleError, parse, stopgap

LONG = "Every single app that creates any kind of tasks user must do should ensure that every single one is short"


def answering(*titles):
    calls = []

    def ask(prompt):
        calls.append(prompt)
        return json.dumps({str(n): t for n, t in enumerate(titles, 1)})

    return ask, calls


def test_a_long_text_gets_whole_words_at_once_and_the_kept_title_later(tmp_path):
    ask, calls = answering("Cap task steps at 15 minutes")
    titles = ShortTitles(tmp_path, ask=ask)
    assert titles.of(LONG) == "Every single app that creates any kind…"
    assert titles.tick() == 1
    assert titles.of(LONG) == "Cap task steps at 15 minutes"
    assert ShortTitles(tmp_path, ask=ask).of(LONG) == "Cap task steps at 15 minutes"  # after a restart
    assert titles.tick() == 0
    assert len(calls) == 1


def test_a_request_split_over_repos_has_the_repo_first(tmp_path):
    ask, _ = answering("Cap task steps at 15 minutes")
    titles = ShortTitles(tmp_path, ask=ask)
    for repo in ("kuhyx/a-app", "kuhyx/b-app"):
        titles.of(LONG, "", repo)
    titles.tick()
    assert titles.of(LONG, "", "kuhyx/a-app") == "a-app: Cap task steps at 15 minutes"
    assert titles.of(LONG, "", "kuhyx/b-app") == "b-app: Cap task steps at 15 minutes"
    assert titles.of("Fix the login page", "", "kuhyx/a-app") == "Fix the login page"


def test_a_kept_title_gets_shorter_once_the_repo_goes_in_front(tmp_path):
    answers = ["Fit all main screens on one phone screen", "Fit main screens on one phone"]
    titles = ShortTitles(tmp_path, ask=lambda _prompt: json.dumps({"1": answers.pop(0)}))
    titles.of(LONG, "", "kuhyx/a-app")
    titles.tick()
    assert titles.of(LONG, "", "kuhyx/a-app") == "Fit all main screens on one phone screen"
    titles.of(LONG, "", "kuhyx/b-app")
    titles.tick()
    assert titles.of(LONG, "", "kuhyx/b-app") == "b-app: Fit main screens on one phone"


def test_a_poor_title_is_named_by_its_body_and_stays_so_when_done(tmp_path):
    ask, calls = answering("Fix the export of large files")
    titles = ShortTitles(tmp_path, ask=ask)
    titles.of("What", "Export breaks on large files", "kuhyx/a")
    titles.tick()
    assert "Export breaks" in calls[0]
    assert titles.of("What", "Export breaks on large files", "kuhyx/a") == "Fix the export of large files"
    assert titles.of("What", "", "kuhyx/a") == "Fix the export of large files"  # a Done card has no body


def test_a_failed_call_is_not_repeated_at_once(tmp_path):
    now, calls = [0.0], []

    def ask(prompt):
        calls.append(prompt)
        raise TitleError("limit")

    titles = ShortTitles(tmp_path, ask=ask, clock=lambda: now[0])
    titles.of(LONG)
    titles.tick()
    titles.tick()
    assert len(calls) == 1
    now[0] = 601.0
    titles.tick()
    assert len(calls) == 2
    assert not (tmp_path / STORE).exists()


def test_a_failed_call_rests_every_text(tmp_path):
    calls = []

    def ask(prompt):
        calls.append(prompt)
        raise TitleError("limit")

    titles = ShortTitles(tmp_path, ask=ask, clock=lambda: 0.0)
    for n in range(30):  # more than one call holds
        titles.of(f"{LONG} number {n}")
    titles.tick()
    titles.tick()
    assert len(calls) == 1


def test_an_answer_left_out_is_asked_again_ever_later(tmp_path):
    now, calls = [0.0], []

    def ask(prompt):
        calls.append(prompt)
        return "{}"

    titles = ShortTitles(tmp_path, ask=ask, clock=lambda: now[0])
    titles.of(LONG)
    for moment in (0.0, 59.0, 60.0, 179.0, 180.0):
        now[0] = moment
        titles.tick()
    assert len(calls) == 3


def test_a_note_that_is_one_picture_shows_no_file_name(tmp_path):
    ask, calls = answering()
    titles = ShortTitles(tmp_path, ask=ask)
    assert titles.of("6c6a422b-6a1d-4bd0-b29e-6d82c2ee828d.jpg") == "Picture without text"
    titles.tick()
    assert calls == []


def test_parse_drops_a_title_that_is_too_long():
    assert parse('ok {"1": "Fix it.", "2": "a b c d e f g h i", "3": "a b c d e f g h"}', [8, 8, 7]) == {1: "Fix it"}


def test_the_stopgap_never_cuts_a_word():
    assert stopgap("Board is slow, make it fast on the old phone") == "Board is slow"


def test_a_repo_card_is_named_after_the_task_it_is_on():
    task = SimpleNamespace(body="", repo="kuhyx/a", parts=())
    parts = [
        {"id": "1", "title": "First", "state": "built"},
        {"id": "2", "title": "Second", "state": "todo"},
        {"id": "3", "title": "Third", "state": "working"},
    ]
    assert short.of_card(task, "a", parts, lambda title, _body, _repo: title) == "Third +1 more"
    assert short.of_card(task, "Fix it +3 more", None, lambda t, _b, _r: t.upper()) == "FIX IT +3 more"


def test_a_session_without_a_title_of_its_own_gets_a_short_one(tmp_path):
    rows = [{"id": "a", "title": "Fix the login page"}, {"id": "b", "title": LONG}]
    named = ShortTitles(tmp_path, ask=answering()[0]).named(rows)
    assert "short" not in named[0]
    assert named[1] == {**rows[1], "short": "Every single app that creates any kind…"}


def test_the_still_shows_the_short_title_and_the_repo_once():
    card = {"id": "aaaaaaaa-0", "title": LONG, "short": "a-app: Cap task steps", "repo": "kuhyx/a-app",
            "column": "done", "status": "done_manually"}  # fmt: skip
    tile = still._tile(card)
    assert "a-app: Cap task steps" in tile
    assert LONG not in tile
    assert still._line(card) == ""
    assert still._line({**card, "short": "Cap task steps"}) == "a-app"
