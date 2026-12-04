"""A no-limit visit waits out a network blip on `git fetch` (under a second) and no other failure."""

from __future__ import annotations

from pathlib import Path

import pytest
from todoimpl.nolimit import worktree
from todoimpl.runner.worktree import GitError

DNS = (
    "git fetch failed in /src/demo: "
    "fatal: unable to access 'https://github.com/kuhyx/demo/': "
    "Could not resolve host: github.com"
)


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    slept: list[float] = []
    monkeypatch.setattr(worktree.time, "sleep", slept.append)
    return slept


def fetches(monkeypatch: pytest.MonkeyPatch, *outcomes: str | None) -> list[str]:
    """Make `git fetch` fail with each message in turn (None: succeed); return the calls made."""
    calls: list[str] = []
    queue = list(outcomes)

    def fake_git(cwd: Path, *args: str, **_: object) -> None:
        calls.append(" ".join(args))
        message = queue.pop(0)
        if message is not None:
            text = f"git fetch failed in {cwd}: {message}"
            raise GitError(text, "run_failed")

    monkeypatch.setattr(worktree, "git", fake_git)
    return calls


def test_a_dns_blip_is_waited_out_and_the_fetch_goes_through(
    monkeypatch: pytest.MonkeyPatch, waits: list[float]
) -> None:
    calls = fetches(monkeypatch, DNS, None)
    worktree.fetch(Path("/src/demo"))
    assert calls == ["fetch -q origin", "fetch -q origin"]
    assert waits == [0.25]


def test_a_blip_that_lasts_gives_up_after_three_tries_under_a_second(
    monkeypatch: pytest.MonkeyPatch, waits: list[float]
) -> None:
    calls = fetches(monkeypatch, DNS, DNS, DNS)
    with pytest.raises(GitError, match="Could not resolve host"):
        worktree.fetch(Path("/src/demo"))
    assert len(calls) == 3
    assert waits == [0.25, 0.5]
    assert sum(waits) < 1


@pytest.mark.parametrize(
    "message",
    [
        "fatal: Authentication failed for 'https://github.com/kuhyx/demo/'",
        "fatal: couldn't find remote ref main",
        "git fetch timed out after 60 s in /src/demo",
        "fatal: unable to access: Connection timed out after 60 s",
    ],
)
def test_anything_else_is_red_at_once(
    monkeypatch: pytest.MonkeyPatch, waits: list[float], message: str
) -> None:
    calls = fetches(monkeypatch, message)
    with pytest.raises(GitError):
        worktree.fetch(Path("/src/demo"))
    assert len(calls) == 1
    assert waits == []


def test_a_clean_fetch_does_not_wait(monkeypatch: pytest.MonkeyPatch, waits: list[float]) -> None:
    calls = fetches(monkeypatch, None)
    worktree.fetch(Path("/src/demo"))
    assert len(calls) == 1
    assert waits == []
