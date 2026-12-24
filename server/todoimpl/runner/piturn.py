"""A board turn on the free models through pi, the free harness (kuhy, 2026-11-29, T2624).

`claude-free` (Claude Code pointed at OmniRoute) is gone (utils b2cade5); pi speaks OpenAI-style to OmniRoute,
and `freegate.harness` picks this script unless `$TODOIMPL_FREE_CLAUDE` (a test seam) names another binary.
The free route (`freeroute.py`) and the umbrella's `freeworker.py` still build their `claude` argv and run
this script in its place: `python piturn.py <claude args>`. It runs `pi --mode rpc` on OmniRoute's
`free-best` and speaks Claude Code's side of every contract the board reads, so streams, sessions, tags,
peer messages and `run_job` work unchanged:

- out: Claude `stream-json` lines (`pistream.py`); `--output-format text` (the umbrella's freeworker)
  prints only the final answer.
- in: the prompt after `-p`, or with `--input-format stream-json` (the peer FIFO, `peerpipe.py`) the first
  user line; every later line is steered into the running turn and replayed with its `uuid` once pi takes it.
- sessions: pi's own, in `<run dir>/pi-sessions` (the worktree's parent; a read-only one, as under the src
  wall, falls back to `~/.cache/todoimpl/pi/<hash of the worktree>`); `--resume <id>` reopens one, an
  unknown id ends with Claude's "No conversation found" so the board starts fresh (`session.LOST`).
- tools: pi's read, bash, edit and write, plus `run_job` and the Bash deny rules and cap (`pi/board.ts`).

Stdlib, `todoimpl.atomic` and two siblings only: it runs as a plain script under the src wall's bubblewrap.
Exit: 0 = a result, 1 = an error result, 2 = refused (not a public repo), 4 = no pi.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

if not __package__:  # run as a script (the free harness): the package root is two levels up
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from todoimpl import atomic
from todoimpl.runner.piargs import bash_rules, parse
from todoimpl.runner.pistream import MODEL, TOOLS, Turn, pump, read_stdin

PROVIDER = "omniroute"
GATEWAY = "http://127.0.0.1:20128"  # `$TODOIMPL_FREE_GATEWAY` overrides it, as for freegate.py
KEY_FILE = Path(".config") / "omniroute" / "api_key"
KEY_VAR = "TODOIMPL_PI_GATEWAY_KEY"  # models.json names the variable: the key itself never lands on disk
EXTENSION = Path(__file__).with_name("pi") / "board.ts"
SESSIONS = "pi-sessions"
AGENT = "pi-agent"
LOST = "No conversation found with session ID: {sid}"  # Claude's words: session.LOST knows them
CHECKER = "free-llm-check-dir"
STOP_GRACE = 3.0
# The 32K fit (T2631): OmniRoute caps `free-best` at its smallest member, and free models with a 32K input
# window are welcome in it. pi is told that window, compacts against it between prompts, and `pi/fit.ts`
# cuts every request to it inside a turn. ANSWER is kept for the reply (and its thinking).
WINDOW = 32_000  # the gateway floor (utils `_gw_combo.MIN_CONTEXT`): no member takes less
ANSWER = 8_192
COMPACTION = {"enabled": True, "reserveTokens": ANSWER, "keepRecentTokens": 8_000}
CONTEXT_CHARS = 6_000  # AGENTS.md / CLAUDE.md above this are named in the prompt, not loaded whole
REPEAT_MIN = 40  # a prompt line this long given once already is dropped (ten parts of one ticket text)
CONTEXT_NAMES = ("AGENTS.md", "AGENTS.MD", "CLAUDE.md", "CLAUDE.MD")
NO_PI, REFUSED = 4, 2


def find_pi() -> tuple[str, str] | None:
    """Return (node, pi's cli.js), None when pi is not installed.

    `$TODOIMPL_PI`, `pi` on PATH, else the newest nvm install: the server's PATH has no nvm.
    """
    found = [os.environ.get("TODOIMPL_PI") or shutil.which("pi")]
    nvm = Path.home() / ".nvm" / "versions" / "node"
    found += [str(p) for p in sorted(nvm.glob("*/bin/pi"), key=_version, reverse=True)]
    for pi in filter(None, found):
        cli = Path(pi).resolve()
        if not cli.is_file():
            continue
        node = Path(pi).parent / "node"
        runner = str(node) if os.access(node, os.X_OK) else shutil.which("node")
        if runner:
            return runner, str(cli)
    return None


def _version(path: Path) -> tuple[int, ...]:
    digits = re.findall(r"\d+", path.parts[-3])
    return tuple(int(d) for d in digits)


def _gateway() -> str:
    return (os.environ.get("TODOIMPL_FREE_GATEWAY") or GATEWAY).rstrip("/")


def state_dir(cwd: Path) -> Path:
    """Return where this turn keeps pi's config and sessions: the worktree's parent (run dir) if writable."""
    if os.access(cwd.parent, os.W_OK):
        return cwd.parent
    tag = hashlib.sha256(str(cwd.resolve()).encode()).hexdigest()[:16]
    return Path.home() / ".cache" / "todoimpl" / "pi" / tag


def agent_dir(run: Path) -> Path:
    """Write pi's config for this card: OmniRoute as an OpenAI-style provider, its model at no cost."""
    home = run / AGENT
    home.mkdir(parents=True, exist_ok=True)
    zero = {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0}
    provider = {
        "baseUrl": f"{_gateway()}/v1",
        "api": "openai-completions",
        "apiKey": KEY_VAR,
        "compat": {"supportsDeveloperRole": False, "supportsReasoningEffort": False},
        "models": [{"id": MODEL, "contextWindow": WINDOW, "maxTokens": ANSWER, "cost": zero}],
    }
    _write(home / "models.json", {"providers": {PROVIDER: provider}})
    _write(home / "settings.json", {"quietStartup": True, "compaction": COMPACTION})
    return home


def _write(path: Path, data: object) -> None:
    atomic.write_text(path, json.dumps(data, indent=1), durable=False)


def context_files(cwd: Path) -> list[Path]:
    """Return the AGENTS.md / CLAUDE.md pi would load for `cwd`: one per directory, the worktree up to /."""
    found = []
    for folder in (cwd, *cwd.parents):
        hit = next((folder / n for n in CONTEXT_NAMES if (folder / n).is_file()), None)
        if hit is not None:
            found.append(hit)
    return found


def lean(prompt: str, cwd: Path) -> tuple[str, bool]:
    """Return the prompt a free turn sends and whether pi may load the context files itself.

    A line of `REPEAT_MIN`+ characters said once already goes (a repo card repeats each ticket's boiler
    lines per part). Context files over `CONTEXT_CHARS` in all are not loaded into the system prompt:
    the prompt names them so the model reads the parts it needs.
    """
    seen: set[str] = set()
    kept = []
    for line in prompt.splitlines():
        key = line.strip()
        if len(key) >= REPEAT_MIN and key in seen:
            continue
        seen.add(key)
        kept.append(line)
    text = "\n".join(kept)
    files = context_files(cwd)
    sizes = [_size(f) for f in files]
    if sum(sizes) <= CONTEXT_CHARS:
        return text, True
    named = ", ".join(f"{f} ({n} chars)" for f, n in zip(files, sizes, strict=True))
    return (
        f"{text}\n\nRepo rules, not loaded to fit the free model's 32K window: {named}. Grep or read the parts you need.",
        False,
    )


def _size(path: Path) -> int:
    try:
        return len(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return 0


def session_file(sessions: Path, sid: str) -> Path | None:
    """Return the session file pi keeps for `sid` (its name ends with the id), None when there is none."""
    hits = sorted(sessions.glob(f"*{sid}*.jsonl")) if sid else []
    return hits[-1] if hits else None


def public(cwd: Path) -> bool:
    """Say whether the free models may see this directory (the public-repo check every free turn makes first)."""
    checker = shutil.which(CHECKER) or str(Path.home() / ".local" / "bin" / CHECKER)
    if not os.access(checker, os.X_OK):
        return True  # no checker here: the board's own check (freeok.public) already passed the repo
    try:
        return (
            subprocess.run(  # noqa: S603 - a fixed checker on this worktree, no shell
                [checker, str(cwd)], capture_output=True, timeout=30, check=False
            ).returncode
            == 0
        )
    except OSError, subprocess.TimeoutExpired:
        return False


def _key() -> str:
    try:
        return (Path.home() / KEY_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def pi_argv(
    pi: tuple[str, str], sessions: Path, resume: Path | None, *, peer: bool, context: bool = True
) -> list[str]:
    """Return pi's argv: RPC mode, the board's extension and tools only, none of kuhy's own pi setup."""
    tools = ",".join((*TOOLS, *(("run_job",) if peer else ())))
    argv = [*pi, "--mode", "rpc", "--provider", PROVIDER, "--model", MODEL, "--session-dir", str(sessions)]
    argv += ["--session", str(resume)] if resume else []
    argv += ["--no-extensions", "-e", str(EXTENSION), "--no-skills", "--no-prompt-templates", "--no-themes"]
    argv += [] if context else ["--no-context-files"]
    return [*argv, "--tools", tools]


def main(argv: list[str]) -> int:
    """Run one turn; see the module doc for the exit codes."""
    args, cwd = parse(argv), Path.cwd()
    turn = Turn(args, sys.stdout, cwd)
    run = state_dir(cwd)
    if (pi := find_pi()) is None:
        turn.fail("pi is not installed (npm i -g @mariozechner/pi-coding-agent)")
        return NO_PI
    if not public(cwd):
        turn.fail(f"refused: {cwd} is not a public repo; free providers log prompts")
        return REFUSED
    sessions = run / SESSIONS
    sessions.mkdir(parents=True, exist_ok=True)
    resume = None
    if args.resume and (resume := session_file(sessions, args.resume)) is None:
        turn.fail(LOST.format(sid=args.resume))
        return 1
    peer = args.mcp.get("peer") if isinstance(args.mcp.get("peer"), dict) else None
    env = {
        **os.environ,
        "PI_CODING_AGENT_DIR": str(agent_dir(run)),
        KEY_VAR: _key(),
        "PI_OFFLINE": "1",
        "PI_SKIP_VERSION_CHECK": "1",
        "PI_TELEMETRY": "0",
        "TODOIMPL_PI_DENY": json.dumps(bash_rules(args.deny)),
        "TODOIMPL_PI_BASH_CAP": str(args.bash_cap),
        "TODOIMPL_PI_WINDOW": str(WINDOW),
        "TODOIMPL_PI_ANSWER": str(ANSWER),
    }
    if peer:
        env["TODOIMPL_PI_PEER"] = json.dumps(peer)
    prompt, first = [args.prompt] if args.prompt is not None else [], threading.Event()
    if args.stdin_json and args.prompt is None:
        threading.Thread(target=read_stdin, args=(turn, first, prompt), daemon=True).start()
        first.wait()
    if not prompt or not prompt[0].strip():
        turn.fail("no prompt")
        return 1
    text, context = lean(prompt[0], cwd)
    try:
        turn.proc = subprocess.Popen(  # noqa: S603 - pi's own argv, no shell
            pi_argv(pi, sessions, resume, peer=peer is not None, context=context),
            cwd=cwd,
            env=env,
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=sys.stderr,
            bufsize=1,
        )
    except OSError as exc:
        turn.fail(f"pi did not start: {exc}")
        return NO_PI
    assert turn.proc.stdout is not None  # noqa: S101 - PIPE above
    threading.Thread(target=pump, args=(turn, turn.proc.stdout), daemon=True).start()
    turn.send({"id": "state", "type": "get_state"})
    turn.send({"id": "prompt", "type": "prompt", "message": text})
    turn.done.wait()
    if turn.result is None:  # pi died before agent_end
        code = turn.proc.poll()
        turn.fail(f"pi exited ({code}) before the turn ended")
    _stop(turn.proc)
    result = turn.result or {}
    if args.output != "stream-json":
        sys.stdout.write(str(result.get("result", "")) + "\n")
    return 1 if result.get("is_error") else 0


def _stop(proc: subprocess.Popen[str]) -> None:
    with contextlib.suppress(OSError, ValueError):
        if proc.stdin is not None:
            proc.stdin.close()
    end = time.monotonic() + STOP_GRACE
    while proc.poll() is None and time.monotonic() < end:
        time.sleep(0.05)
    if proc.poll() is None:
        proc.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=STOP_GRACE)
    if proc.poll() is None:
        proc.kill()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
