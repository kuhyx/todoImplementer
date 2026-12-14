"""T2664: an umbrella whose every child is dropped closes; a failed archive ask is not held for 6 h.

Live, 2026-12-05: the board started at 11:43:48, the network at 11:43:51. The errors loop's archive
check got no answer from gh, cached "not archived" for its 6 h TTL and filed archived repos' no-limit
reds (rally, legatus, restaurant-rater, ...) on three new free notes (e350b057, 748ba152, 1d252b7e) past
the full a0aa663f. Each drive asked gh itself and dropped every child; each card then sat in Needs you:
"The umbrella lists no children".
"""

from __future__ import annotations

import pytest
from runnerfakes import Env, executable
from todoimpl.errors import archive
from todoimpl.umbrella import archived


def test_t2664_gh_without_an_answer_is_none_not_false(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    executable(world.bin / "gh", "#!/bin/sh\necho 'error connecting to api.github.com' >&2\nexit 1\n")
    assert archived.answer("kuhyx/a") is None
    assert archived.archived("kuhyx/a") is False
    executable(world.bin / "gh", "#!/bin/sh\necho false\n")
    assert archived.answer("kuhyx/a") is False
    monkeypatch.setattr(archived, "GH", str(world.bin / "missing-gh"))
    assert archived.answer("kuhyx/a") is None


def test_t2664_an_unanswered_ask_is_asked_again_after_retry_not_ttl() -> None:
    archive.forget()
    now, asked = [0.0], []
    answers: list[bool | None] = [None, True]

    def ask(repo: str) -> bool | None:
        asked.append(repo)
        return answers[len(asked) - 1]

    def a() -> bool:
        return archive.archived("kuhyx/rally", clock=lambda: now[0], listed=lambda: None, ask=ask)

    assert not a()  # no network at boot: reads live, a ticket is never lost
    now[0] = archive.RETRY / 2
    assert not a()
    assert len(asked) == 1  # held for a while, not asked per ticket
    now[0] = archive.RETRY + 1
    assert a()  # the network is up: archived, so its reds are no longer filed
    assert len(asked) == 2
    now[0] = archive.TTL / 2
    assert a()
    assert len(asked) == 2  # a real answer holds for the TTL
