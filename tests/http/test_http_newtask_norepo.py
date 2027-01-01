"""POST /api/new-task with no repo: a repo-less note triage routes; nothing is started (T2347)."""

from typing import Any

import pytest
from contract_lib import validate
from httpfakes import Live, call
from todoimpl.http.newtask import NewTask


class FakeLoose:
    def __init__(self, card: str) -> None:
        self.card = card
        self.calls: list[NewTask] = []

    def create(self, task: NewTask) -> tuple[str, str | None]:
        self.calls.append(task)
        return "abcd1234", (self.card if task.repo else None)


@pytest.fixture
def made(live: Live) -> FakeLoose:
    fake = FakeLoose(live.backend.task_id)
    live.backend.new_task_service = fake  # type: ignore[attr-defined]
    return fake


def post(live: Live, body: Any) -> Any:
    return call(live.port, "POST", "/api/new-task", body, live.post_headers())


def test_t2347_a_task_with_no_repo_is_a_loose_note_and_presses_nothing(live: Live, made: FakeLoose) -> None:
    body = {"title": "Make a habit app", "body": "streaks"}
    validate("requests", body, "new_task")
    r = post(live, body)
    assert r.status == 200, r.body
    validate("response", r.json())
    assert r.json() == {"ok": True, "note": "abcd1234", "started": False}
    assert made.calls == [NewTask("", "Make a habit app", "streaks", ())]
    assert live.backend.calls == []


class FakeMany(FakeLoose):
    def create(self, task: NewTask) -> tuple[str, str | None]:
        self.calls.append(task)
        return "abcd1234", self.card


def test_90e6bbdc_several_repos_are_one_task_that_starts_once(live: Live) -> None:
    fake = FakeMany(live.backend.task_id)
    live.backend.new_task_service = fake  # type: ignore[attr-defined]
    body = {"repos": ["kuhyx/a", "kuhyx/b"], "title": "Blue icons"}
    validate("requests", body, "new_task")
    r = post(live, body)
    assert r.status == 200, r.body
    validate("response", r.json())
    assert fake.calls == [NewTask("", "Blue icons", "", (), repos=("kuhyx/a", "kuhyx/b"))]
    assert [c[0] for c in live.backend.calls].count("start") == 1


def test_90e6bbdc_a_list_of_one_is_that_repo_and_a_bad_list_is_refused(live: Live) -> None:
    fake = FakeMany(live.backend.task_id)
    live.backend.new_task_service = fake  # type: ignore[attr-defined]
    assert post(live, {"repos": ["kuhyx/a"], "title": "x"}).status == 200
    assert fake.calls == [NewTask("kuhyx/a", "x", "", ())]
    for bad in ({"repos": ["a"]}, {"repos": ["k/a", "K/A"]}, {"repos": "k/a"}, {"repo": "k/a", "repos": ["k/b", "k/c"]}):
        assert post(live, {**bad, "title": "x"}).status == 400
