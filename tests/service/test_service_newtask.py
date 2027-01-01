"""New task from the board: images in the dufs folder, linked from the note, the card on the board at once."""

import re
from dataclasses import replace
from pathlib import Path

import pytest
from servicefakes import Rig
from todoimpl.board import retired
from todoimpl.http.backend import BackendError
from todoimpl.http.newtask import NewTask
from todoimpl.newtask import service as newtask_service
from todoimpl.newtask import uploads
from todoimpl.newtask.service import NewTaskService, _holds
from todoimpl.repotask.ids import repo_card_id
from todoimpl.service.cards import CardTask
from todoimpl.todo_mcp.items import Item
from todoimpl.todo_mcp.model import TodoError

JPEG = b"\xff\xd8\xff\xe0jpeg-bytes"
LINK = re.compile(r"!\[\]\(https://kuhy-cloud\.duckdns\.org/todo-images/([A-Za-z0-9_-]+)/([0-9]+\.jpg)\)")


@pytest.fixture
def images(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "todo-images"
    monkeypatch.setenv("TODOIMPL_IMAGES_ROOT", str(root))
    return root


def service(rig: Rig) -> NewTaskService:
    found = rig.backend.new_task_service
    assert isinstance(found, NewTaskService)
    return found


def test_a_new_repo_gets_a_note_with_linked_images_and_its_card_at_once(rig: Rig, images: Path) -> None:
    note, card = service(rig).create(
        NewTask("kuhyx/fresh", "Fix the header", "It wraps.", (JPEG, JPEG + b"2"))
    )
    assert card == repo_card_id("kuhyx/fresh")
    assert rig.backend.task(card) is not None  # the cache was refreshed before the answer
    (stored,) = [n for n in rig.fake.store.notes.values() if n.id.startswith(note)]
    links = LINK.findall(stored.text)
    assert [name for _, name in links] == ["1.jpg", "2.jpg"]
    (folder,) = {f for f, _ in links}
    assert (images / folder / "1.jpg").read_bytes() == JPEG
    assert (images / folder / "2.jpg").read_bytes() == JPEG + b"2"
    assert "It wraps." in stored.text


def test_each_task_gets_a_fresh_folder_and_no_images_means_no_folder(rig: Rig, images: Path) -> None:
    make = service(rig)
    make.create(NewTask("kuhyx/a", "one", "", (JPEG,)))
    make.create(NewTask("kuhyx/a", "two", "", (JPEG,)))
    make.create(NewTask("kuhyx/a", "three", "text only", ()))
    assert len(list(images.iterdir())) == 2


def test_a_second_part_joins_the_repo_card(rig: Rig, images: Path) -> None:
    first = rig.note(title="older part", repo="kuhyx/demo")
    _, card = service(rig).create(NewTask("kuhyx/demo", "newer part", "", ()))
    assert card == first
    detail = rig.backend.task(card)
    assert detail is not None
    assert "newer part" in detail["body"]


def test_a_manual_title_answers_the_one_repo_card(rig: Rig, images: Path) -> None:
    _, card = service(rig).create(NewTask("kuhyx/demo", "MANUAL WORK REQUIRED: plug it in", "", ()))
    assert card == repo_card_id("kuhyx/demo")  # T2114: no card of its own


def test_t2482_two_parts_may_share_a_title(rig: Rig, images: Path) -> None:
    make = service(rig)
    first = make.create(NewTask("kuhyx/demo", "[Image #1]", "the header", ()))
    second = make.create(NewTask("kuhyx/demo", "[Image #1]", "the footer", ()))
    assert first == second == (first[0], repo_card_id("kuhyx/demo"))  # one note, one repo card, two parts
    rig.backend.cache.refresh()
    card = rig.card(repo_card_id("kuhyx/demo"))
    assert [p["title"] for p in card["parts"]] == ["[Image #1]", "[Image #1]"]


def test_a_repo_with_done_work_that_github_lost_is_refused(rig: Rig, images: Path) -> None:
    rig.run(rig.note(repo="kuhyx/lost", status="done"), "shipped", repo="kuhyx/lost", extra={"repotask": True})
    rig.backend.cache.refresh()
    rig.backend.known_repos = lambda: ["kuhyx/demo"]
    with pytest.raises(BackendError, match="no longer a live repo"):
        service(rig).create(NewTask("kuhyx/lost", "Go", "", ()))
    assert service(rig).create(NewTask("kuhyx/brand-new", "Go", "", ()))[1]


def test_a_deleted_repo_is_refused_before_anything_is_written(
    rig: Rig, images: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(retired, "ask", lambda _archive: frozenset({"focus-guard"}))
    with pytest.raises(BackendError, match="pick another repo") as refused:
        service(rig).create(NewTask("kuhyx/focus-guard", "No unlock", "", (JPEG,)))
    assert refused.value.code == "bad_request"
    assert not rig.fake.store.notes
    assert not images.exists()


def test_the_todo_app_failing_is_upstream_unavailable(
    rig: Rig, images: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(*_a: object, **_k: object) -> None:
        raise TodoError("connection refused")

    monkeypatch.setattr(service(rig)._client, "add_task", down)
    with pytest.raises(BackendError) as caught:
        service(rig).create(NewTask("kuhyx/demo", "x", "", ()))
    assert caught.value.code == "upstream_unavailable"


def test_t2482_adopt_finds_its_own_part_by_the_key_alone(rig: Rig, images: Path) -> None:
    rig.note(title="Fix the header", repo="kuhyx/demo")
    make = service(rig)
    assert make.adopt(NewTask("kuhyx/demo", "Fix the header", "", ()), "session s") is None  # not its own
    note8, card = make.create(NewTask("kuhyx/demo", "Renamed by kuhy", "finish session s", ()))
    assert make.adopt(NewTask("kuhyx/demo", "Fix the header", "", ()), "session s") == (note8, card)


def test_a_done_card_never_holds_the_new_section() -> None:
    item = Item("abcd1234-full-id", 0, "Fix it", "", "kuhyx/demo", "done", None)
    done = CardTask("abcd1234-0", "Fix it", "", "kuhyx/demo", "done", "medium", None, item)
    assert not _holds(done, "abcd1234", "Fix it")
    assert _holds(replace(done, status="todo"), "abcd1234", "Fix it")


def test_a_card_missing_after_the_add_is_not_found(
    rig: Rig, images: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rig.backend.cache, "refresh_repo", lambda _repo: None)
    monkeypatch.setattr(newtask_service, "_PAUSE_S", 0.0)
    with pytest.raises(BackendError) as caught:
        service(rig).create(NewTask("kuhyx/brand-new", "x", "", ()))
    assert caught.value.code == "not_found"


def test_a_repo_read_that_misses_the_new_section_is_retried_until_the_card_shows(
    rig: Rig, images: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = rig.backend.cache.refresh_repo
    calls: list[int] = []

    def stale_twice(repo: str) -> object:
        calls.append(1)
        return rig.backend.cache.snapshot() if len(calls) < 3 else real(repo)

    monkeypatch.setattr(rig.backend.cache, "refresh_repo", stale_twice)
    monkeypatch.setattr(newtask_service, "_PAUSE_S", 0.0)
    _, card = service(rig).create(NewTask("kuhyx/brand-new", "x", "", ()))
    assert card == repo_card_id("kuhyx/brand-new")
    assert len(calls) == 3


def test_staged_files_are_moved_into_the_folder_and_linked_by_kind(rig: Rig, images: Path) -> None:
    def stage(data: bytes, name: str) -> str:
        left = [data, b""]
        return uploads.stage(lambda _n: left.pop(0), len(data), name, uploads.root()).id

    pdf, png = stage(b"%PDF-1", "spec.pdf"), stage(b"\x89PNG", "shot.png")
    note, _ = service(rig).create(NewTask("kuhyx/fresh", "Read it", "", (JPEG,), files=(pdf, png)))
    (stored,) = [n for n in rig.fake.store.notes.values() if n.id.startswith(note)]
    url = re.escape("https://kuhy-cloud.duckdns.org/todo-images/")
    assert re.search(rf"\[spec\.pdf\]\({url}[\w-]+/[\w-]+\.pdf\)", stored.text)
    assert re.search(rf"!\[\]\({url}[\w-]+/[\w-]+\.png\)", stored.text)
    (folder,) = images.iterdir()
    assert sorted(p.read_bytes() for p in folder.iterdir()) == sorted([JPEG, b"%PDF-1", b"\x89PNG"])


def test_an_unknown_staged_file_is_a_bad_request_and_writes_nothing(rig: Rig, images: Path) -> None:
    with pytest.raises(BackendError) as caught:
        service(rig).create(NewTask("kuhyx/fresh", "Read it", "", (), files=("0" * 32,)))
    assert caught.value.code == "bad_request"
    assert not images.exists()


def test_t2347_no_repo_goes_through_the_todo_cli_as_kuhy(
    rig: Rig, images: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MCP add_task needs a repo, so a repo-less task is the todo CLI's note; triage picks its repo."""
    log, shim = tmp_path / "args", tmp_path / "note"
    shim.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {log}\necho 0123abcd-0000-4000-8000-000000000000\n')
    shim.chmod(0o755)
    monkeypatch.setenv("TODOIMPL_TODO_NOTE", str(shim))
    note, card = service(rig).create(NewTask("", "Habit app", "streaks", (JPEG,)))
    assert (note, card) == ("0123abcd", None)
    args = log.read_text()
    assert args.startswith("--text\n# Habit app\n\nstreaks\n\n[Image #1]\n![](")
    assert args.endswith("--by\nkuhy\n")


def test_t2347_a_failing_todo_cli_is_upstream_unavailable(
    rig: Rig, images: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TODOIMPL_TODO_NOTE", str(tmp_path / "missing"))
    with pytest.raises(BackendError) as err:
        service(rig).create(NewTask("", "Habit app", "", ()))
    assert err.value.code == "upstream_unavailable"


def _cli(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The todo CLI's add, into the rig's own notes."""
    texts: list[str] = []

    def create(text: str, by: str = "claude") -> str:
        texts.append(text)
        title, _, body = text.removeprefix("# ").partition("\n\n")
        return rig.note(title, body, repo=None).partition("-")[0]

    monkeypatch.setattr(newtask_service, "create_umbrella", create)
    return texts


def test_90e6bbdc_several_repos_are_one_card_claude_can_start(
    rig: Rig, images: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    texts = _cli(rig, monkeypatch)
    rig.backend.cache.refresh()
    before = {c["id"] for c in rig.backend.board()["tasks"]}
    task = NewTask("", "Blue icons", "all blue\nDone: blue", (), repos=("kuhyx/a", "kuhyx/b"))
    note, card = service(rig).create(task)
    assert texts == ["# Blue icons\n\nRepos: kuhyx/a, kuhyx/b\n\nall blue\nDone: blue"]
    assert card == f"{note}-0"
    assert {c["id"] for c in rig.backend.board()["tasks"]} - before == {card}
    shown = rig.card(card)
    assert (shown["repo"], shown["repos"]) == (None, ["kuhyx/a", "kuhyx/b"])
    assert (shown["column"], shown["assignee"]) == ("backlog", "claude")  # not Yours
    rig.backend.start(card)
    assert [c[1] for c in rig.scheduler.calls if c[0] == "start"] == [card]  # no triage in between


def test_90e6bbdc_a_deleted_repo_is_left_out_and_one_left_is_a_plain_task(
    rig: Rig, images: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    texts = _cli(rig, monkeypatch)
    monkeypatch.setattr(newtask_service, "gone", lambda repo, *_a: "gone" if "dead" in repo else None)
    make = service(rig)
    make.create(NewTask("", "One", "", (), repos=("kuhyx/a", "kuhyx/dead", "kuhyx/b")))
    assert texts == ["# One\n\nRepos: kuhyx/a, kuhyx/b"]
    assert make.create(NewTask("", "Two", "", (), repos=("kuhyx/a", "kuhyx/dead")))[1] == repo_card_id("kuhyx/a")
    with pytest.raises(BackendError, match="gone"):
        make.create(NewTask("", "Three", "", (), repos=("kuhyx/dead", "kuhyx/dead2")))
    assert len(texts) == 1


def test_90e6bbdc_the_same_words_for_other_repos_are_no_repeat(
    rig: Rig, images: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    texts = _cli(rig, monkeypatch)
    make, text = service(rig), "a long enough text that a repeat of it is a twin"
    first = make.create(NewTask("", "Blue icons", text, (), repos=("kuhyx/a", "kuhyx/b")))
    assert make.create(NewTask("", "Blue icons", text, (), repos=("kuhyx/a", "kuhyx/b"))) == first
    assert make.create(NewTask("", "Blue icons", text, (), repos=("kuhyx/a", "kuhyx/c"))) != first
    assert len(texts) == 2
