"""How a card's credit REPL is started and how it hands its session to `claude` on the plan (`creditrepl.py`)."""

from __future__ import annotations

from pathlib import Path

from todoimpl.apikey.store import read_key
from todoimpl.credits import route

from . import host

MODULE = "todoimpl.term.creditrepl"


def line(*, python: Path, root: Path, card: str, run_dir: Path, prompt_file: Path | None = None,
         resume: str | None = None, text: str | None = None, pin: str | None = None,
         effort: str | None = None, system: Path | None = None) -> str:  # fmt: skip
    """Return the zsh line that runs the REPL in the card's session (no key on it: the REPL reads its file)."""
    import shlex  # noqa: PLC0415

    args = [str(python), "-m", MODULE, "--root", str(root), "--card", card, "--run-dir", str(run_dir)]
    if pin:
        args += ["--pin", pin]
    if effort:
        args += ["--effort", effort]
    if system is not None:
        args += ["--system-file", str(system)]
    if resume:
        args += ["--resume", resume]
    if text is not None:
        args += ["--text", text]
    elif prompt_file is not None:
        args += ["--prompt-file", str(prompt_file)]
    server = str(Path(__file__).resolve().parents[2])
    return f"PYTHONPATH={shlex.quote(server)} " + " ".join(shlex.quote(a) for a in args)


def may_start(root: Path, now: float) -> str | None:
    """Return why a new credit turn may not start now (None: it may): the route, the pace, the key."""
    if read_key() is None:
        return "no usable API key"
    if route.choose(root, now).route != route.CREDITS:
        return route.state_of(root, now)[1] if route.state_of(root, now)[0] != "ready" else route.CAPPED_TEXT
    return None


def plan_argv(*, resume: str | None, text: str | None, prompt_file: Path | None, pin: str | None,
              effort: str | None = None, system: Path | None = None) -> list[str]:  # fmt: skip
    """Return the argv that hands the session to his own `claude` on the plan (zsh -ic, as `term/host`)."""
    if resume:
        claude = host.claude_line(None, model=pin, resume=resume, text=text, effort=effort, system=system)
    else:
        claude = host.claude_line(prompt_file, model=pin, text=text, effort=effort, system=system)
    return ["zsh", "-ic", claude]
