"""Claude Code's permission prompt in a card's pane: read, answered from the board, never in a message's way (2ed6252f-0)."""

from __future__ import annotations

import json
import shutil
import textwrap
import time
import uuid
from typing import TYPE_CHECKING, Any

import pytest
from todoimpl.term import asking, host, status

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

COMMAND = 'for n in a b; do f=$(ls /tmp/p/$n/*.db); for d in ${(f)f}; do echo "$n $(basename $d)"; done; done'
REASON = "Claude Code can't be sure it read this command the way the shell will, so it can't rule out a dangerous removal."


def pane(command: str = COMMAND, *, width: int = 200, above: str = "● Reading the databases") -> str:
    """The pane of Claude Code 2.1.358 at its removal check, captured on 2026-12-24."""
    cut = textwrap.wrap(command, width - 4, break_on_hyphens=False)
    dots = "╌" * width
    return "\n".join([
        above, "", "─" * width, " Bash command", " Run shell command", "", dots, *(f" │ {ln}" for ln in cut), dots, "",
        *(f" │ {ln}" for ln in textwrap.wrap(REASON, width - 4)),
        " ⚠ Claude Code will automatically block this request in 1:58, to avoid holding up an unattended session", "",
        " Do you want to proceed?", " ❯ 1. Yes", "   2. No", "",
        " tab to amend · ctrl+x r to report unwanted prompt · esc to cancel", "", "",
    ])  # fmt: skip


def test_the_prompt_reads_as_its_command_its_reason_and_its_two_digits() -> None:
    ask = asking.read(pane())
    assert ask == asking.Asking(COMMAND, REASON, "1", "2")
    narrow = asking.read(pane(width=60))
    assert narrow is not None
    assert (narrow.id, narrow.reason) == (ask.id, REASON)
    other = asking.read(pane("rm -rf x"))
    assert other is not None
    assert other.id != ask.id


def test_b6f1e5cb_a_usual_prompt_reads_as_its_command_without_the_lines_around_it() -> None:
    """The pane of a claude in default mode, captured on 2026-12-29: nothing is quoted with a bar."""
    dots = "╌" * 160
    tail = " ❯ 1. Yes\n   2. Yes, and always allow access to /tmp/x/one from this project\n   3. No\n\n esc to cancel\n"
    bash = f"● Bash(rm)\n{'─' * 160}\n Bash command\n Delete the folder\n{dots}\n rm -rf \\\n   /tmp/x/one\n{dots}\n"
    ask = asking.read(f"{bash} Do you want to proceed?\n{tail}")
    assert ask == asking.Asking("rm -rf \\\n/tmp/x/one", "Delete the folder", "1", "3")
    warned = asking.read(f"{bash} It may wipe files\n Do you want to proceed?\n{tail}")
    assert warned is not None
    assert (warned.id, warned.reason) == (ask.id, "Delete the folder It may wipe files")
    edit = asking.read(f"{'─' * 160}\n Edit file\n a.py\n{dots}\n 1 -x\n{dots}\n Do you want to make this edit?\n{tail}")
    assert edit is not None
    assert (edit.command, edit.reason) == ("Edit file\na.py\n1 -x", "")


def test_a_command_with_its_own_bar_or_rule_is_never_cut_to_a_part_of_it() -> None:
    """Allow stands under these words: what they leave out would run unseen."""
    dots, rule = "╌" * 160, "─" * 160
    for own in ("│ a table", "─" * 40):
        ask = asking.read(
            f"{rule}\n Bash command\n Write a table\n{dots}\n rm -rf /tmp/x\n {own}\n echo done\n{dots}\n"
            " Do you want to proceed?\n ❯ 1. Yes\n   2. No\n"
        )
        assert ask is not None
        assert (ask.command, ask.reason) == (f"rm -rf /tmp/x\n{own}\necho done", "Write a table")


def test_a_prompt_taller_than_the_pane_says_its_start_is_missing() -> None:
    whole = pane(width=60)
    ask = asking.read(whole[whole.index("ls /tmp/p") :])
    assert ask is None or ask.command.startswith("…")
    ask = asking.read(whole.split("╌\n │ ", 1)[1].split("\n", 1)[1])
    assert ask is not None
    assert ask.command.startswith("…\n")


def test_words_about_a_prompt_further_up_are_none() -> None:
    assert asking.read("● It asked:\n Do you want to proceed?\n ❯ 1. Yes\n   2. No\n" + "more words\n" * 9) is None
    assert asking.read("") is None


def _at_a_prompt(tmp_path: Path) -> Path:
    run = tmp_path / "run"
    run.mkdir()
    path = tmp_path / "t.jsonl"
    path.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": "do it"}}) + "\n")
    note = {"type": "permission_prompt", "message": "Claude needs your permission", "at": time.time()}
    (run / status.FILE).write_text(json.dumps({"session_id": "s1", "transcript": str(path), "notification": note}))
    return run


def test_the_status_is_permission_only_while_the_pane_asks(tmp_path: Path) -> None:
    run = _at_a_prompt(tmp_path)

    def view(screen: str) -> dict[str, Any]:
        return status.read(run, alive=True, now=time.time(), screen=lambda: screen).as_dict()

    up = view(pane())
    ask = asking.read(pane())
    assert ask is not None
    assert (up["kind"], up["command"], up["ask"], up["text"]) == ("permission", COMMAND, ask.id, REASON)
    running = view("● Bash(for n in a b…)\n  Running…\n")  # allowed: nothing is written until it ends
    assert running["kind"] == "working"
    assert "ask" not in running
    unknown = view(" Pick one\n ❯ 1. Red\n   2. Blue\n Esc to cancel\n")
    assert (unknown["kind"], unknown["text"]) == ("permission", "Claude needs your permission")
    assert "ask" not in unknown


@pytest.fixture
def asks(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    """A pane that shows the prompt until one key is pressed, and writes that key down."""
    if shutil.which("tmux") is None:
        pytest.skip("no tmux")
    (tmp_path / ".zshrc").write_text("")  # no zsh-newuser-install menu in the test's HOME
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(host, "SOCKET", f"ti-test-{uuid.uuid4().hex[:8]}")
    monkeypatch.setattr(host, "ensure_server", lambda: None)
    (tmp_path / "screen.txt").write_text(pane(width=70))
    out = tmp_path / "key.txt"
    (tmp_path / "ask.sh").write_text(
        f"clear; cat {tmp_path}/screen.txt; read -rsn1 k; echo \"$k\" > {out}; clear; sleep 60\n"
    )
    host.start("c-0", tmp_path, tmp_path, f"bash {tmp_path}/ask.sh")
    deadline = time.monotonic() + 15
    while asking.read(host.screen("c-0")) is None:
        assert time.monotonic() < deadline, host.screen("c-0")
        time.sleep(0.05)
    yield out
    host.run("kill-server")


def test_allow_presses_yes_at_that_prompt_only(asks: Path) -> None:
    ask = asking.read(host.screen("c-0"))
    assert ask is not None
    with pytest.raises(RuntimeError, match="gone"):
        asking.answer("c-0", "another", allow=True)
    assert not asks.exists()
    asking.answer("c-0", ask.id, allow=True)
    assert asking.read(host.screen("c-0")) is None
    assert asks.read_text() == "1\n"
    with pytest.raises(RuntimeError, match="gone"):  # a second tap
        asking.answer("c-0", ask.id, allow=True)


def test_a_message_does_not_wait_behind_the_prompt(asks: Path) -> None:
    asking.dismiss("c-0")
    assert asks.read_text() == "2\n"
    asking.dismiss("c-0")  # none up: nothing pressed
