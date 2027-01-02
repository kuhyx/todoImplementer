"""Three builds at a time across every board session and check (DOCS-turns-builds.md).

~25 sessions building at once froze kuhy's PC (2026-11-11), so one build ran at a time; heavy builds then
queued 4-6 deep, and kuhy picked three at once on 2026-11-21 (each card is capped at 10 GiB, the board at
18 GiB, T2405). The lock is `SLOTS` flock files, `<root>/build.lock` and `build.lock.<n>`, each with its
`<lock>.holder`, taken in arrival order through the ticket queue (buildqueue.py, T2164, T2419). Turns
get it through one-line shims in `<root>/shims` that run `<root>/buildlock.sh <tool>`; the server's own
checks take it in `held` before their timeout starts, so a queued check never times out while it waits.
A PATH prefix in the turn env does not reach claude's Bash tool (kuhy's zshrc puts ~/.local/bin first), so
the shim dir goes in through `CLAUDE_ENV_FILE`, which claude sources before every Bash command.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import shlex
import time
from pathlib import Path
from typing import IO, TYPE_CHECKING

from todoimpl import atomic
from todoimpl.board import state as store

from . import buildqueue, cardslice, dartside

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

ROOT_VAR = "TODOIMPL_BUILD_ROOT"  # tests point it at a temp dir; unset, the lock lives in the run root
HELD_VAR = "TODOIMPL_BUILD_LOCK_HELD"  # set under a held lock: nested tools run straight away
CARD_VAR = "TODOIMPL_BUILD_CARD"
LOCK = "build.lock"
HOLDER = "build.lock.holder"
SLOTS = 3  # kuhy, 2026-11-21: three builds at once (was one, 2026-11-11)
SLOTS_VAR = "TODOIMPL_BUILD_SLOTS"  # tests pin it; the wrapper reads it too
SLOTS_MARK = "@SLOTS@"
WRAPPER = "buildlock.sh"
WEB_LIB = "buildlock_web.sh"  # the room lib sources it: written before that one
DART_LIB = "buildlock_dart.sh"  # the same: the Dart jobs of the small lane
ROOM_LIB = "buildlock_room.sh"  # the queue lib sources it, so it is written before that one
TICKET_LIB = "buildlock_tickets.sh"  # sourced by the queue lib too
POOL_LIB = "buildlock_pool.sh"  # the same: the memory one session's builds share
GRADLE_LIB = "buildlock_gradle.sh"  # sourced by the wrapper, like the queue lib
SERVES_LIB = "buildlock_serves.sh"  # the same: which command needs a slot
RAM_LIB = "buildlock_ram.sh"  # the same: the temp folder of a `flutter test`
QUEUE_LIB = "buildlock_queue.sh"  # the wrapper sources it; written first: a new wrapper never sees an old one
# The wrapper runs a big one-compile test suite through the last one, which reads the others.
PARTS = (
    "flutter_bundle.py", "flutter_lcov.py", "flutter_view.py", "flutter_testers.py", "flutter_warm.py",
    "flutter_checked.py", "flutter_report.py", "flutter_pick.py", "flutter_parts.py",
)  # fmt: skip
SHIM_DIR = "shims"
ENV_DIR = "shims-env"
# Real build tools only (`fvm` runs its pinned flutter by path: unshimmed it dodged the lock, T2488).
# Never node, npx, uvx, git, python or claude: MCP servers and claude itself use them.
TOOLS = (
    "flutter", "dart", "gradle", "java", "pnpm", "npm", "yarn", "vite", "vitest", "cargo", "go", "cmake",
    "ninja", "godot", "pytest", "uv", "fvm",
)  # fmt: skip
# `pre-commit` is no shim (T2655): a hook run held its slot for the whole gate (`make fast` cold: 63-84 s).
# Its nested tools (`uv run pytest` chunks of the gate) lock one by one, each under the scope cap (T2415).
# `make` is no shim (T2415): a gate step like `make lint` did 0.04 s of work but queued minutes behind other
# cards' builds; each heavy tool its recipes run (uv, pnpm, cargo) locks itself. A plain make+gcc build runs
# unlocked. `uv run <linter>` skips the lock too: it only reads the tree. Shared with lanes.py.
LINTERS = frozenset(
    shlex.split(
        "ruff mypy pyright shellcheck shfmt black isort flake8 pylint bandit codespell yamllint actionlint"
        " markdownlint eslint prettier coverage"  # coverage combine/report only read data files (T2423)
    )
)
LINTERS_MARK = "@LINTERS@"
PARTS_MARK = "@PARTS@"
GRADLE_MARK = "@GRADLE@"
# Guard shims: `flock` on the build lock, its holder or its queue is refused (it would jump the queue, T2167).
GUARDS = ("flock",)
# Wait shims: a long `timeout` around a waiter and a following `tail` end after 40 s (T2591, waitshim.sh).
WAITS = ("timeout", "tail")
WAIT_SOURCE = "waitshim.sh"
# Search: a `find` or `grep` from a wide folder skips junk and shares a few places (d2c43923, search.py).
SEARCH, SEARCH_LIB, SEARCH_SHIM, SEARCH_MARK = "search.py", "search.sh", "find", "@SEARCH@"
# An SDK that a script puts in front of the shims still goes through the queue (86319f68-0).
SDK_LIB, SDK_MARK, SHIMS_MARK = "sdk.sh", "@SDK@", "@SHIMS@"
# Gradle's JVM: a build lives under a minute, too short for the full JIT to pay off. kartka's release APK took
# 475 s of CPU and 50 s with it, 180 s and 42 s with C1 and one GC thread (9b61aed5). C1 alone has a 48 MB
# code cache, which R8 overflows ("Out of space in CodeCache"). The heap starts at 2 GB: grown
# from 256 MB to 1.5 GB, with one GC thread, it stopped diet-guard's build 190 times, 7.3 of its 49 s. Now 68 times,
# 1.5 s, for 0.5-0.7 GB more RAM; the limit stays 3 GB (55e0bf5f).
GRADLE_JVM = (
    "-Xmx3g -Xms2g -Xmn1g -XX:MetaspaceSize=512m -XX:+UseParallelGC -XX:ParallelGCThreads=4"
    " -XX:TieredStopAtLevel=1 -XX:ReservedCodeCacheSize=256m"
)
# Build tuning for every turn: no Gradle daemon left behind, bounded workers and heap, four cargo jobs.
TUNING = {
    "GRADLE_OPTS": f'-Dorg.gradle.daemon=false -Dorg.gradle.workers.max=4 -Dorg.gradle.jvmargs="{GRADLE_JVM}"',
    "CARGO_BUILD_JOBS": "4",
    # ImageMagick may take all RAM by default: a sheet of 700 screenshots took 12 GB outside the queue and got
    # killed, twice (2026-12-24). More than this goes to files in TMPDIR. `montage -limit` comes too late.
    "MAGICK_MEMORY_LIMIT": "1GiB",
    "MAGICK_MAP_LIMIT": "4GiB",
}
# A card's build waits at most this many seconds per call for its turn (buildlock.sh CAP, stall-buildlock):
# then it exits 75, prints its place and who holds the slots; the same command run again keeps the place.
CAP_VAR = "TODOIMPL_BUILD_CAP"
WAIT_CAP = 40
WAITING = "waiting for build lock held by {held}; {ahead} ahead\n"


def root() -> Path:
    """Return the dir of the lock, the wrapper and the shims: `$TODOIMPL_BUILD_ROOT`, else the run root."""
    found = os.environ.get(ROOT_VAR)
    return Path(found) if found else store.run_root()


def _put(path: Path, text: str, mode: int) -> None:
    """Write `path` only when it differs: running turns exec these files while a new turn starts."""
    if _read(path) != text.strip():
        atomic.write_text(path, text, durable=False, mode=mode)


def _search(base: Path) -> str:
    """Return the command that runs a wide search, up to the name of its tool."""
    program = dartside.program("session_tools", "wide_search")
    words = ["/usr/bin/python3", "-S", "-s", base / SEARCH] if program is None else [program, base]
    return shlex.join(map(str, words))


def _parts(base: Path) -> str:
    """Return the command that runs a `flutter test` in parts, up to the words of that test."""
    program = dartside.program("session_tools", "flutter_run")
    words = ["/usr/bin/python3", "-IS", base / "flutter_parts.py"] if program is None else [program, "parts", base]
    return shlex.join(map(str, words))


def ensure(base: Path) -> Path:
    """Write the wrapper, its queue lib and one shim per tool under `base`; return the shim dir."""
    wrapper = base / WRAPPER
    tuned = shlex.quote(TUNING["GRADLE_OPTS"])
    for lib in (WEB_LIB, DART_LIB, ROOM_LIB, TICKET_LIB, POOL_LIB, QUEUE_LIB, GRADLE_LIB, SERVES_LIB, RAM_LIB):
        _put(base / lib, Path(__file__).with_name(lib).read_text(encoding="utf-8").replace(GRADLE_MARK, tuned), 0o644)
    for part in PARTS:
        _put(base / part, Path(__file__).with_name(part).read_text(encoding="utf-8"), 0o644)
    source = Path(__file__).with_name(WRAPPER).read_text(encoding="utf-8")
    source = source.replace(LINTERS_MARK, " ".join(sorted(LINTERS))).replace(SLOTS_MARK, str(SLOTS))
    source = source.replace(PARTS_MARK, _parts(base))
    _put(wrapper, source, 0o755)
    shims = base / SHIM_DIR
    keep = {*TOOLS, *GUARDS, *WAITS, cardslice.SHIM, SEARCH_SHIM}
    if shims.is_dir():  # a tool that left TOOLS (make, T2415) must stop locking in the running sessions too
        for stale in shims.iterdir():
            # a `.<name>.<pid>.<thread>.tmp` is another turn's write in flight (parallel children)
            if stale.name not in keep and not stale.name.startswith("."):
                stale.unlink(missing_ok=True)
    for tool in TOOLS:
        _put(shims / tool, f'#!/bin/bash\nexec {shlex.quote(str(wrapper))} {tool} "$@"\n', 0o755)
    for tool in GUARDS:
        _put(shims / tool, f'#!/bin/bash\nexec {shlex.quote(str(wrapper))} --{tool} "$@"\n', 0o755)
    # A session's board-slice job joins its card's slice (cardslice.py, T2401).
    shim = Path(__file__).with_name(cardslice.SHIM_SOURCE).read_text(encoding="utf-8")
    _put(shims / cardslice.SHIM, shim, 0o755)
    waits = Path(__file__).with_name(WAIT_SOURCE).read_text(encoding="utf-8")
    for tool in WAITS:
        _put(shims / tool, waits, 0o755)
    here, search = Path(__file__), _search(base)
    _put(base / SEARCH, here.with_name(SEARCH).read_text(encoding="utf-8"), 0o644)
    sdk = here.with_name(SDK_LIB).read_text(encoding="utf-8").replace(SHIMS_MARK, str(shims))
    _put(base / SDK_LIB, sdk, 0o644)
    functions = here.with_name(SEARCH_LIB).read_text(encoding="utf-8").replace(SEARCH_MARK, search)
    _put(base / SEARCH_LIB, functions.replace(SDK_MARK, str(base / SDK_LIB)), 0o644)
    # `timeout 50 find ~` and `xargs` go by PATH, past the functions. Only the start folders that can be wide
    # cost a start of the search: a script may call `find` a thousand times.
    may = '/|/home|/home/|/var|/var/|"$HOME"|"$HOME"/|"$HOME"/src|"$HOME"/src/|"$HOME"/.*|.'
    look = f'case "$a" in {may}) exec {search} find "$@";; -[HLP]) ;; -*) break;; esac'
    _put(shims / SEARCH_SHIM, f'#!/bin/sh\nfor a; do {look}; done\nexec /usr/bin/find "$@"\n', 0o755)
    return shims


def turn_env(card: str) -> dict[str, str]:
    """Return the env a turn adds: its env file (shims first on PATH), its card and the build tuning."""
    base = root()
    shims = shlex.quote(str(ensure(base)))
    env_file = base / ENV_DIR / f"{card}.sh"
    path = f'[[ "$PATH" == {shims}:* ]] || export PATH={shims}:"$PATH"\n'
    _put(env_file, f"{path}. {shlex.quote(str(base / SEARCH_LIB))}\n", 0o644)
    own = {cardslice.SLICE_VAR: cardslice.card_slice(card)}
    return {"CLAUDE_ENV_FILE": str(env_file), CARD_VAR: card, CAP_VAR: str(WAIT_CAP), **own, **TUNING}


def slots() -> int:
    """Return how many builds may run at once: `$TODOIMPL_BUILD_SLOTS`, else `SLOTS` (at least one)."""
    found = os.environ.get(SLOTS_VAR, "")
    return max(int(found), 1) if found.isdigit() else SLOTS


def slot_lock(base: Path, n: int) -> Path:
    """Return slot `n`'s lock file: `build.lock` for slot 0 (old wrappers take it), `build.lock.<n>` after."""
    return base / (LOCK if n == 0 else f"{LOCK}.{n}")


def holder_of(lock: Path) -> Path:
    """Return the holder file of a slot lock: `<lock>.holder`."""
    return lock.with_name(f"{lock.name}.holder")


def holders(base: Path) -> str:
    """Return who holds the slots, longest-held first, joined by ` + ` ("" when none)."""
    found = [_read(holder_of(slot_lock(base, n))) for n in range(slots())]
    return " + ".join(sorted((h for h in found if h), key=lambda h: h.rpartition(" since ")[2]))


def _take_slot(base: Path, wait: Callable[[int], None]) -> IO[str]:
    """Take a free slot's lock; when all are busy (an old wrapper, a hand-held lock) wait on slot 0."""
    while True:
        for n in range(slots()):
            fh = slot_lock(base, n).open("a", encoding="utf-8")
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                fh.close()
                continue
            return fh
        wait(0)
        fh = slot_lock(base, 0).open("a", encoding="utf-8")
        if buildqueue.lock_within(fh, None if slots() == 1 else buildqueue.RECHECK):
            return fh
        fh.close()


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _say(out: IO[str] | int, text: str) -> None:
    if not isinstance(out, int):
        out.write(text)
        out.flush()


@contextlib.contextmanager
def held(
    card: str, command: str, out: IO[str] | int, on_wait: Callable[[], None] | None = None
) -> Iterator[None]:
    """Hold the build lock in queue order; a wait is said once in `out` and calls `on_wait`; held: a no-op."""
    if os.environ.get(HELD_VAR) == "1":
        yield
        return
    base = root()
    base.mkdir(parents=True, exist_ok=True)
    said: list[int] = []

    def wait(ahead: int) -> None:
        if not said:
            said.append(ahead)
            _say(out, WAITING.format(held=holders(base) or "another build", ahead=ahead))
            if on_wait is not None:
                on_wait()

    with buildqueue.queued(base, card, command, wait, slots()) as mark, _take_slot(base, wait) as lock:
        holder = holder_of(Path(lock.name))
        since = time.strftime("%Y-%m-%d %H:%M:%S")
        atomic.write_text(holder, f"{card} ({command[:120]}) since {since}\n", durable=False)
        mark()
        try:
            yield
        finally:
            holder.write_text("", encoding="utf-8")
