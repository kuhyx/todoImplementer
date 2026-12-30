"""A session's search through the whole disk skips what nobody looks for, and only a few run at once.

In two days the sessions ran about 240 searches from `/`, `~` or `~/src` (2026-12-30). Each went through every
cache, build output and worktree: one `find / -name` read 22 GB in 26 minutes, and the builds waited for the
disk. The shell of a session calls this instead (`buildlock.turn_env`, the shim `find`), for a search that
starts at a wide folder only. It

- goes to `GROUP`, which has the lowest weight and a limit of its own (`diskshare`);
- takes one of `SLOTS` places. After `WAIT` seconds it runs without one: in `find ~ | xargs grep -r x ~` each
  could wait for the other;
- skips the folders in `JUNK`, but none that the command asks for;
- says what it skipped. Many commands end in `2>/dev/null`, and an empty answer then reads as "there is no such
  file", so the note goes to the output of the whole command (`ERR`).

It then becomes the real program. It runs in the sessions' shells: standard library only.
"""

from __future__ import annotations

import fcntl
import os
import re
import stat
import sys
import time
from pathlib import Path

HOME = str(Path.home())
GROUP = "todoimpl-search"  # below the board's slice, beside `walks.GROUP`
FOLDER = f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/todoimpl.slice"
NESTED, ERR = "TODOIMPL_SEARCH", "TODOIMPL_ERR"
SLOTS, WAIT = 2, 40.0
WIDE = {"/", "/home", "/var", HOME, *(f"{HOME}/{name}" for name in ("src", ".cache", ".claude", ".local", ".local/share"))}
WIDE |= {f"{HOME}/.cache/todoImplementer", f"{HOME}/.claude/projects"}
JUNK = (
    *("node_modules", ".git", "build", ".dart_tool", ".gradle", ".cache", ".pub-cache", "__pycache__", ".venv"),
    *("site-packages", ".cargo", ".pyenv", ".pnpm-store", ".npm", ".m2", ".nuget"),
    "claude-scratch",  # ~/data/claude-scratch: old copies of repos, over 148,000 folders of the 200,000 below home
)
SYSTEM = ("/proc", "/sys", "/dev", "/run", "/var/lib/docker", "/var/cache")
BUILT = re.compile(r"\.(apk|aab|jar|so|wasm)\b")  # these are in `build`
SHALLOW = 3  # `-maxdepth` up to this is cheap
REAL = {"find": "/usr/bin/find", "grep": "/usr/bin/grep"}
VALUED = "efmABCdD"  # the short options of grep that take a value


def roots(tool: str, args: list[str]) -> list[str]:
    """Return the folders a command starts at; none for a `grep` that is not recursive."""
    if tool == "find":
        found = []
        for arg in args:
            if arg in {"-H", "-L", "-P"} and not found:
                continue
            if arg.startswith("-") or arg in {"(", "!", ")", ","}:
                break
            found.append(arg)
        return found
    plain, recursive, pattern, skip = [], False, False, False
    for at, arg in enumerate(args):
        if skip:
            skip = False
        elif arg == "--":
            plain += args[at + 1 :]
            break
        elif arg.startswith("--"):
            recursive |= arg in {"--recursive", "--dereference-recursive"}
            pattern |= arg.startswith(("--regexp", "--file"))
            skip = arg in {"--regexp", "--file", "--max-count", "--include", "--exclude", "--exclude-dir"}
        elif arg.startswith("-") and len(arg) > 1:
            head = re.match(rf"-([^{VALUED}]*)([{VALUED}]?)(.*)", arg, re.DOTALL)
            assert head is not None  # noqa: S101 - every part of the pattern may be empty
            recursive |= bool(re.search("[rR]", head[1]))
            pattern |= head[2] in {"e", "f"} and bool(head[2])
            skip = bool(head[2]) and not head[3]
        else:
            plain.append(arg)
    return (plain if pattern else plain[1:]) if recursive else []


def wide(tool: str, args: list[str]) -> bool:
    """Tell whether a command searches from a wide folder down."""
    if "-maxdepth" in args[:-1]:
        depth = args[args.index("-maxdepth") + 1]
        if depth.isdigit() and int(depth) <= SHALLOW:
            return False
    return any(os.path.abspath(root) in WIDE for root in roots(tool, args))  # noqa: PTH100 - no link is followed


def _asked(args: list[str], starts: list[str]) -> str:
    """Return the text of what a command asks for: all but its start folders and what it leaves out."""
    kept, left_out = [], False
    for at, arg in enumerate(args):
        before = args[at - 1] if at else ""
        if arg in {"-not", "!"}:
            left_out = True
        elif arg in starts or before == "--exclude-dir" or arg.startswith("--exclude-dir"):
            continue
        elif not arg.startswith("-") or arg.startswith("--"):
            if not left_out:
                kept.append(arg)
            left_out = False
    return "\n".join(kept)


def skipped(tool: str, args: list[str]) -> list[str]:
    """Return the names of the folders to skip."""
    starts = roots(tool, args)
    asked = _asked(args, starts)
    own = {Path(os.path.abspath(start)).name for start in starts}  # noqa: PTH100
    keep = {name for name in JUNK if name in own or re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", asked)}
    if BUILT.search(asked):
        keep.add("build")
    return [name for name in JUNK if name not in keep]


def plan(tool: str, args: list[str], names: list[str]) -> list[str]:
    """Return the arguments that skip the folders `names`."""
    if tool == "grep":
        return [*(f"--exclude-dir={name}" for name in names), *args]
    at = sum(1 for arg in args if arg in {"-H", "-L", "-P"})
    first = at + len(roots(tool, args))
    tests = [test for name in names for test in ("-o", "-name", name)]
    if "/" in args[:first]:
        tests += [test for path in SYSTEM for test in ("-o", "-path", path)]
    if not tests:
        return args
    options, rest = _options(args[first:])
    prune = ["-type", "d", "(", *tests[1:], ")", "-prune", "-o"]
    # Without an action of its own, `find` prints; beside `-prune -o` that has to be said.
    if any(arg in ACTIONS for arg in rest):
        return [*args[:first], *options, *prune, *(["(", *rest, ")"])]
    return [*args[:first], *options, *prune, *(["(", *rest, ")"] if rest else []), "-print"]


ACTIONS = {
    *("-print", "-print0", "-printf", "-fprint", "-fprint0", "-fprintf", "-ls", "-fls"),
    *("-exec", "-execdir", "-ok", "-okdir", "-delete", "-quit"),
}
GLOBAL = {"-maxdepth": 1, "-mindepth": 1, "-xdev": 0, "-mount": 0, "-regextype": 1, "-noleaf": 0}


def _options(args: list[str]) -> tuple[list[str], list[str]]:
    """Split off the options for the whole search, which `find` wants before its tests."""
    options, rest, at = [], [], 0
    while at < len(args):
        size = 1 + GLOBAL.get(args[at], 0)
        (options if args[at] in GLOBAL else rest).extend(args[at : at + size])
        at += size
    return options, rest


def prunable(args: list[str]) -> bool:
    """Tell whether folders may be left out: never of a command that deletes or goes depth first."""
    return not {"-delete", "-depth", "-d", "-prune"} & set(args)


def say(text: str) -> None:
    """Write a note where the session reads it, also when the command drops its errors."""
    line, target = f"board: {text}\n", os.environ.get(ERR, "")
    null = os.fstat(2)
    if stat.S_ISCHR(null.st_mode) and null.st_rdev == Path(os.devnull).stat().st_rdev and Path(target).is_file():
        with Path(target).open("a", encoding="utf-8") as out:
            out.write(line)
        return
    sys.stderr.write(line)
    sys.stderr.flush()


def place(base: Path, wait: float = WAIT) -> int | None:
    """Take one of the places and return its file, which the search keeps open; None after `wait` seconds."""
    end, told = time.monotonic() + wait, False
    while True:
        for n in range(SLOTS):
            lock = os.open(base / f"search.lock.{n}", os.O_RDWR | os.O_CREAT, 0o644)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(lock)
                continue
            os.set_inheritable(lock, True)  # noqa: FBT003
            return lock
        if time.monotonic() >= end:
            return None
        if not told:
            say(f"{SLOTS} wide searches run now; this one waits up to {wait:.0f} s. A smaller folder needs no place.")
            told = True
        time.sleep(0.2)


def _join() -> None:
    """Go to the group of the searches, if this process is in the board's slice."""
    try:
        if "/todoimpl.slice/" in Path("/proc/self/cgroup").read_text(encoding="utf-8"):
            (Path(FOLDER) / GROUP).mkdir(exist_ok=True)
            (Path(FOLDER) / GROUP / "cgroup.procs").write_text("0", encoding="utf-8")
    except OSError:  # no such group here: the search still runs
        return


def main(argv: list[str]) -> None:
    """Become the real program for `argv`: the tool and its arguments."""
    tool, args = argv[0], argv[1:]
    if NESTED not in os.environ and wide(tool, args):
        os.environ[NESTED] = "1"
        _join()
        place(Path(__file__).resolve().parent if (base := os.environ.get("TODOIMPL_BUILD_ROOT")) is None else Path(base))
        if (tool == "grep" or prunable(args)) and (names := skipped(tool, args)):
            say(f"this {tool} skips {', '.join(names)}. To search one, start at it or name it in the command.")
            args = plan(tool, args, names)
    os.execv(REAL[tool], [tool, *args])


if __name__ == "__main__":
    main(sys.argv[1:])
