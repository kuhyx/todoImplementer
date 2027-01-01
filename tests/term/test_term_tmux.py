"""host and keys against a real tmux on a private socket: start, paste plus Enter, a dead pane, kill."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from todoimpl.runner import buildlock
from todoimpl.term import host, keys, shellpane

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="no tmux")


@pytest.fixture
def socket(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    home = tmp_path_factory.mktemp("home")
    (home / ".zshrc").write_text("", encoding="utf-8")  # no zsh-newuser-install menu in the test's HOME
    monkeypatch.setenv("HOME", str(home))
    name = f"ti-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(host, "SOCKET", name)
    monkeypatch.setattr(host, "ensure_server", lambda: None)  # the test's own server, not the user unit
    yield name
    host.run("kill-server")


def _until(cond: Callable[[], bool], timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while not cond():
        screen = host.run(
            "capture-pane", "-p", "-t", host.pane(host.sessions()[0] if host.sessions() else "x")
        ).stdout
        assert time.monotonic() < deadline, f"timed out; screen: {screen[-800:]}"
        time.sleep(0.05)


def test_send_pastes_the_text_and_presses_enter(socket: str, tmp_path: Path) -> None:
    out = tmp_path / "typed.txt"
    host.start("c-0", tmp_path, tmp_path, f"cat > {out}")
    _until(
        lambda: (
            host.run(
                "display-message", "-p", "-t", host.pane("c-0"), "#{pane_current_command}"
            ).stdout.strip()
            == "cat"
        )
    )
    assert host.sessions() == ["c-0"]
    keys.send("c-0", "it's plugged in; carry on")
    _until(lambda: out.is_file() and out.read_text(encoding="utf-8").endswith("\n"))
    assert out.read_text(encoding="utf-8") == "it's plugged in; carry on\n"
    host.start("c-0", tmp_path, tmp_path, "false")  # a live session is left alone
    assert host.alive("c-0")
    host.kill("c-0")
    _until(lambda: not host.exists("c-0"))


def test_f5c8036b_a_message_goes_out_from_a_pane_scrolled_back(socket: str, tmp_path: Path) -> None:
    """kuhy, 2027-01-01: "showed as send but when i opened the task it was gone": copy mode ate the Enter."""
    out = tmp_path / "typed.txt"
    host.start("c-5", tmp_path, tmp_path, f"cat > {out}")
    _until(
        lambda: (
            host.run("display-message", "-p", "-t", host.pane("c-5"), "#{pane_current_command}").stdout.strip()
            == "cat"
        )
    )
    host.run("copy-mode", "-t", host.pane("c-5"))
    assert host.run("display-message", "-p", "-t", host.pane("c-5"), "#{pane_in_mode}").stdout.strip() == "1"
    keys.send("c-5", "no, not yet")
    _until(lambda: out.read_text(encoding="utf-8") == "no, not yet\n")  # cat gets a line only with its Enter


def test_a_dead_pane_stays_and_start_respawns_it(socket: str, tmp_path: Path) -> None:
    host.start("c-1", tmp_path, tmp_path, "true")
    _until(lambda: host.exists("c-1") and not host.alive("c-1"))  # remain-on-exit: the session stays, dead
    mark = tmp_path / "again"
    host.start("c-1", tmp_path, tmp_path, f"touch {mark}; sleep 30")
    _until(mark.exists)
    assert host.alive("c-1")


def test_the_card_env_reaches_the_session(socket: str, tmp_path: Path) -> None:
    out = tmp_path / "env.txt"
    host.start(
        "c-2", tmp_path, tmp_path / "run", f'echo "$TODOIMPL_CARD $TODOIMPL_RUN_DIR" > {out}; sleep 30'
    )
    _until(lambda: out.is_file() and out.read_text(encoding="utf-8").strip() != "")
    assert out.read_text(encoding="utf-8").split() == ["c-2", str(tmp_path / "run")]


def test_a_card_terminal_builds_through_the_queue(socket: str, tmp_path: Path) -> None:
    """kuhy, 2026-12-23: a dozen open cards built at once, outside the queue, and swapped his PC to a crawl."""
    out = tmp_path / "env.txt"
    show = f'echo "$TODOIMPL_BUILD_CARD|$TODOIMPL_SLICE|$GRADLE_OPTS|$CLAUDE_ENV_FILE" > {out}'
    want = ["c-4", "todoimpl-c_4.slice", buildlock.TUNING["GRADLE_OPTS"]]

    def got() -> list[str]:
        return out.read_text(encoding="utf-8").strip().split("|") if out.is_file() else []

    host.start("c-4", tmp_path, tmp_path / "run", show)
    _until(lambda: got()[:3] == want and not host.alive("c-4"))
    env_file = got()[3]
    found = subprocess.run(
        ["bash", "-c", '. "$1"; command -v flutter', "_", env_file], capture_output=True, text=True, check=True
    )  # what claude sources before each Bash command
    assert found.stdout.strip() == str(buildlock.root() / buildlock.SHIM_DIR / "flutter")

    out.unlink()
    host.run("set-environment", "-u", "-t", "=ti-c-4", "TODOIMPL_BUILD_CARD")  # a session from before the fix
    host.start("c-4", tmp_path, tmp_path / "run", show)
    _until(lambda: got()[:3] == want)


def test_his_own_session_keeps_his_env(tmp_path: Path) -> None:
    argv = host.start_argv("s-1", tmp_path, None, "claude")
    assert [argv[i + 1] for i, arg in enumerate(argv) if arg == "-e"] == ["DISABLE_AUTO_UPDATE=true"]


def test_a5f05d17_no_session_waits_at_the_shells_update_question(socket: str, tmp_path: Path) -> None:
    """kuhy, 2026-12-25: "i cant do anyhitng about it": oh-my-zsh asked in a pane nobody sits at."""
    if shutil.which("zsh") is None:
        pytest.skip("no zsh")
    ask = '[[ "$DISABLE_AUTO_UPDATE" == true ]] || { printf "Would you like to update? [Y/n] "; read -r -k 1 a; }\n'
    (Path.home() / ".zshrc").write_text(ask, encoding="utf-8")
    for turn in ("first", "again"):  # a new session, then a dead pane's respawn
        mark = tmp_path / turn
        host.start("c-5", tmp_path, tmp_path, f"touch {mark}")
        _until(lambda mark=mark: mark.exists() and not host.alive("c-5"))


def test_a_model_pick_confirms_the_switch_dialog(socket: str, tmp_path: Path) -> None:
    out = tmp_path / "answers.txt"
    dialog = f'read a; echo "$a" > {out}; echo "{keys.CONFIRM}"; read b; echo "[$b]" >> {out}; sleep 30'
    host.start("c-3", tmp_path, tmp_path, dialog)
    _until(lambda: host.alive("c-3"))
    keys.model("c-3", "claude-haiku-5-5", wait=10)
    _until(lambda: out.is_file() and "[" in out.read_text(encoding="utf-8"))
    assert out.read_text(encoding="utf-8").splitlines() == ["/model claude-haiku-5-5", "[]"]


def test_21b9c44a_a_pane_a_bare_shell_reads_is_cleared(socket: str, tmp_path: Path) -> None:
    """kuhy, 2026-12-22: sends that "failed": the shell the takeover left ate the Enter of every paste."""
    if shutil.which("zsh") is None:
        pytest.skip("no zsh")
    host.start("c-3", tmp_path, tmp_path, "sleep 60")
    _until(lambda: host.alive("c-3"))
    assert not shellpane.held("c-3")  # `zsh -ic <claude>` is how the board starts one
    assert not shellpane.clear("c-3")
    assert host.alive("c-3")
    host.kill("c-3")
    host.start("c-3", tmp_path, tmp_path, "exec zsh -i")
    _until(lambda: shellpane.held("c-3"))
    tty = host.run("display-message", "-p", "-t", host.pane("c-3"), "#{pane_tty}").stdout.strip()
    with open(tty, "rb") as fd:  # noqa: PTH123 - the terminal, as the takeover's claude reads it
        beside = subprocess.Popen(["sleep", "60"], stdin=fd, start_new_session=True)  # noqa: S607
    threading.Thread(target=beside.wait, daemon=True).start()  # reaped, as the launcher's parent does
    assert shellpane.clear("c-3")
    assert beside.wait(5) != 0
    assert not host.exists("c-3")
