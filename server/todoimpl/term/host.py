"""The tmux server the card sessions live in: `tmux -L todoimpl`, one session `ti-<card>` per card.

The server runs from the `todoimpl-tmux.service` user unit, so it outlives board restarts, deploys and the
night lockdown (the GUI going away only ends attached clients). The board starts, types, kills, says whether
the session's `claude` still runs, and reads the pane only of a session that never reached its first hook.
"""

from __future__ import annotations

import shlex
import subprocess
from typing import TYPE_CHECKING

from todoimpl import modelfeed
from todoimpl.runner import buildlock

from . import trust

if TYPE_CHECKING:
    from pathlib import Path

SOCKET = "todoimpl"
UNIT = "todoimpl-tmux.service"
PREFIX = "ti-"
PROMPT = "term-prompt.md"  # <run dir>/term-prompt.md: the first prompt, as kuhy would type it
WIDTH, HEIGHT = 200, 50  # the size while nobody is attached (`window-size latest` takes his when he is)
TIMEOUT = 15.0
# His oh-my-zsh asks "Would you like to update? [Y/n]" before the line runs, every 13 days, and nobody is at the
# pane (a5f05d17-0, 2026-12-25: "i cant do anyhitng about it"). His own terminals still ask him.
UNATTENDED = ("-e", "DISABLE_AUTO_UPDATE=true")


def name(card: str) -> str:
    """Return the tmux session name of a card."""
    return f"{PREFIX}{card}"


def pane(card: str) -> str:
    """Return the tmux target of the card's pane: `=` = this exact session, `:` = its current window."""
    return f"={name(card)}:"


def base() -> list[str]:
    """Return the tmux command on the board's own socket."""
    return ["tmux", "-L", SOCKET]


def run(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    """Run one tmux command on the board's socket; never raises on a non-zero exit."""
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        [*base(), *args], input=stdin, capture_output=True, text=True, timeout=TIMEOUT, check=False
    )


def ensure_server() -> None:
    """Start the tmux server's unit unless it runs; never from the board's process (its env, its cgroup)."""
    systemctl = ["systemctl", "--user"]
    active = subprocess.run(  # noqa: S603 - fixed argv
        [*systemctl, "is-active", "--quiet", UNIT], capture_output=True, timeout=TIMEOUT, check=False
    )
    if active.returncode != 0:
        subprocess.run([*systemctl, "start", UNIT], capture_output=True, timeout=TIMEOUT, check=False)  # noqa: S603


def claude_line(prompt_file: Path | None, *, model: str | None = None, resume: str | None = None,
                text: str | None = None, effort: str | None = None, system: Path | None = None) -> str:  # fmt: skip
    """Return the zsh line a session runs: kuhy's `claude` wrapper, as he would type it.

    `prompt_file` holds the first prompt (read by the shell, so no length limit); `resume` resumes a session
    with `text` as the next prompt; `effort` is kuhy's pick (`effortpick`), else his settings decide. `system`:
    the board's lines for the session (`term/driver.system`), added to the system prompt on every start and
    resume, so his transcript shows only what he wrote.
    """
    args = ["claude"]
    if model:
        args += ["--model", shlex.quote(modelfeed.cli(model))]
    if effort:
        args += ["--effort", shlex.quote(effort)]
    if system is not None:
        args += ["--append-system-prompt", f'"$(<{shlex.quote(str(system))})"']
    if resume:
        args += ["--resume", shlex.quote(resume)]
    if text is not None:
        args.append(shlex.quote(text))
    elif prompt_file is not None:
        args.append(f'"$(<{shlex.quote(str(prompt_file))})"')
    return " ".join(args)


def card_env(card: str, run_dir: Path | None) -> list[str]:
    """Return the tmux `-e` flags of a card's session: its card, its run dir and the env of a board turn.

    `buildlock.turn_env` sends its builds through the build queue, its side jobs into the card's slice and
    bounds Gradle. Without it (until 2026-12-23) every open card built at once and swapped the PC to a crawl.
    `run_dir` None: one of kuhy's own sessions the board hosts (`sessions/termsession.py`): no card env, so
    the status hook leaves it alone, as in his terminal.
    """
    if run_dir is None:
        return []
    env = {"TODOIMPL_CARD": card, "TODOIMPL_RUN_DIR": str(run_dir), **buildlock.turn_env(card)}
    return [arg for key, value in env.items() for arg in ("-e", f"{key}={value}")]


def start_argv(card: str, cwd: Path, run_dir: Path | None, line: str) -> list[str]:
    """Return the `new-session` argv that starts a card's session running `line` in an interactive zsh."""
    return [
        "new-session", "-d", "-s", name(card), "-x", str(WIDTH), "-y", str(HEIGHT), "-c", str(cwd),
        *UNATTENDED, *card_env(card, run_dir),
        f"zsh -ic {shlex.quote(line)}",
        ";", "set-option", "-w", "-t", pane(card), "remain-on-exit", "on",  # also without the unit's conf
    ]  # fmt: skip


def start(card: str, cwd: Path, run_dir: Path | None, line: str) -> None:
    """Start the card's session; a live one is left alone. Raises RuntimeError when tmux refuses.

    `cwd` is trusted for Claude Code first: its "trust this folder?" dialog would hold the session (`trust.py`).
    """
    ensure_server()
    if alive(card):
        return
    trust.ensure(cwd)
    if exists(card):  # a dead pane (claude ended): run the new line in it
        env = [*UNATTENDED, *card_env(card, run_dir)]  # again: a session older than a new variable does not have it
        done = run("respawn-pane", "-k", "-t", pane(card), "-c", str(cwd), *env, f"zsh -ic {shlex.quote(line)}")
    else:
        done = run(*start_argv(card, cwd, run_dir, line))
    if done.returncode != 0:
        msg = f"tmux could not start {name(card)}: {done.stderr.strip()[:300]}"
        raise RuntimeError(msg)


def screen(card: str) -> str:
    """Return what the card's pane shows now ("" when tmux cannot say)."""
    done = run("capture-pane", "-p", "-t", pane(card))
    return done.stdout if done.returncode == 0 else ""


def exists(card: str) -> bool:
    """Say whether the card has a tmux session (its pane may be dead)."""
    return run("has-session", "-t", f"={name(card)}").returncode == 0


def alive(card: str) -> bool:
    """Say whether the card's session runs: it exists and its pane has not exited."""
    done = run("display-message", "-p", "-t", pane(card), "#{pane_dead}")
    return done.returncode == 0 and done.stdout.strip() == "0"


def died(card: str) -> float | None:
    """Return when the pane's `claude` exited (epoch); None while it runs or when the card has no session."""
    done = run("display-message", "-p", "-t", pane(card), "#{pane_dead} #{pane_dead_time}")
    dead, _, at = done.stdout.strip().partition(" ")
    if done.returncode != 0 or dead != "1":
        return None
    return float(at) if at.isdigit() else 0.0


def sessions() -> list[str]:
    """Return the cards that have a session on the board's socket."""
    done = run("list-sessions", "-F", "#{session_name}")
    if done.returncode != 0:
        return []
    return [line.removeprefix(PREFIX) for line in done.stdout.split() if line.startswith(PREFIX)]


def kill(card: str) -> None:
    """End the card's session (and the `claude` in it)."""
    run("kill-session", "-t", f"={name(card)}")


def attach_command(card: str, *, ssh: str | None = None) -> str:
    """Return the shell command that opens the card's session in a terminal; `ssh` = over ssh to that host."""
    # Quoted: zsh expands an unquoted `=word` to the path of a command named `word` ("ti-x not found").
    inner = f"tmux -L {SOCKET} attach -t '={name(card)}'"
    return f"ssh -t {ssh} {shlex.quote(inner)}" if ssh else inner
