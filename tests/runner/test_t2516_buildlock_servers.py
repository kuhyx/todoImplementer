"""Dev servers and emulators never hold the build lock; a holder with no card is named by its repo (T2516)."""

from __future__ import annotations

import fcntl
import os
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock, buildqueue, holdceiling

if TYPE_CHECKING:
    from collections.abc import Iterator

# gate_cap.sh's slice: the wrapper runs a build there at once and without the lock (in_gate); CI runs these
under_lock = pytest.mark.skipif(
    "/gatecap.slice/" in Path("/proc/self/cgroup").read_text(), reason="a capped git hook skips the queue"
)
JAR = "/home/u/.cache/firebase/emulators/cloud-firestore-emulator-v1.19.7.jar"


@pytest.fixture
def fakebin(tmp_path: Path) -> Path:
    """Fake tools that print their words and whether they got the lock."""
    found = tmp_path / "fakebin"
    found.mkdir()
    for tool in ("pnpm", "npm", "vite", "java", "cargo", "dart", "fvm", "uv"):
        held = "${TODOIMPL_BUILD_LOCK_HELD:-0}"
        executable(found / tool, f'#!/bin/bash\necho "{tool}${{*:+ $*}} held={held}"\n')
    return found


@pytest.fixture
def busy(fakebin: Path) -> Iterator[dict[str, str]]:
    """Another build holds the one slot for the whole test."""
    base = buildlock.root()
    buildlock.ensure(base)
    (base / buildlock.HOLDER).write_text("card-x (godot --import) since 12:00")
    with (base / buildlock.LOCK).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield {**os.environ, "PATH": f"{fakebin}:{os.environ['PATH']}", buildlock.CARD_VAR: "card-s"}


def _wrap(argv: list[str], env: dict[str, str], timeout: float, cwd: Path | None = None) -> str:
    wrapper = str(buildlock.root() / buildlock.WRAPPER)
    done = subprocess.run(
        [wrapper, *argv], env=env, capture_output=True, text=True, timeout=timeout, check=False, cwd=cwd
    )
    assert done.returncode == 0, done.stderr
    assert "waiting" not in done.stderr
    return done.stdout


@pytest.mark.parametrize(
    "argv",
    [
        ["pnpm", "exec", "astro", "dev"],
        ["pnpm", "astro", "dev", "--port", "4321"],
        ["pnpm", "exec", "vite"],
        ["pnpm", "exec", "vite", "--host"],
        ["npm", "exec", "--", "astro", "dev"],
        ["pnpm", "dlx", "wrangler", "dev"],
        ["vite"],
        ["vite", "--port", "5173"],
        ["java", "-Duser.language=en", "-jar", JAR, "--host", "127.0.0.1"],
        ["java", "-jar", "/x/firebase-database-emulator-v4.11.2.jar"],
        ["pnpm", "exec", "firebase", "emulators:start"],
        ["pnpm", "php:serve"],  # teatr-pw's PHP server held a slot for over 60 s (770ecf48)
        ["pnpm", "run", "php:serve"],
        ["pnpm", "--silent", "php:serve"],
        ["npm", "run", "test:watch"],
        ["fvm", "flutter", "attach", "-d", "emulator-5570"],  # it held a slot for 350 s (d2c43923)
    ],
)
def test_t2516_dev_servers_and_emulators_skip_a_busy_build_lock(
    busy: dict[str, str], argv: list[str]
) -> None:
    assert _wrap(argv, busy, 3) == f"{' '.join(argv)} held=0\n"


def _dart(folder: Path) -> tuple[str, str]:
    """Write a Dart server (google-calendar-client's demo) and a script that only calls one.

    The script starts a process, so it is a build: one that only touches files does not wait (a9fa50a4).
    """
    folder.mkdir(exist_ok=True)
    server, script = folder / "demo.dart", folder / "gen.dart"
    server.write_text("main() async {\n  final s = await HttpServer.bind(\n    'localhost', 8099);\n}\n")
    script.write_text("main() => Process.run('curl', ['http://localhost:8099/']);\n")
    return str(server), str(script)


def test_29615ef4_a_dart_server_skips_a_busy_build_lock(busy: dict[str, str], tmp_path: Path) -> None:
    server, _ = _dart(tmp_path / "tool")
    assert _wrap(["dart", "run", server, "8100"], busy, 3) == f"dart run {server} 8100 held=0\n"
    assert _wrap(["dart", server], busy, 3) == f"dart {server} held=0\n"
    assert _wrap(["fvm", "dart", "run", server], busy, 3) == f"fvm dart run {server} held=0\n"


SPAWN = "  final p = await Process.start('build/mailsim', const []);\n"


def test_393f9685_a_dart_file_that_waits_for_ctrl_c_skips_a_busy_build_lock(
    busy: dict[str, str], tmp_path: Path
) -> None:
    """mail-client's demo: the servers are a child process, the file itself only waits until it is stopped."""
    demo = tmp_path / "demo.dart"
    demo.write_text(f"main() async {{\n{SPAWN}  await ProcessSignal.sigint.watch().first;\n  p.kill();\n}}\n")
    for argv in (["dart", "run", str(demo)], ["dart", str(demo)], ["fvm", "dart", "run", str(demo)]):
        assert _wrap(argv, busy, 3) == f"{' '.join(argv)} held=0\n"


@under_lock
@pytest.mark.parametrize("cleanup", ["listen((_) => p.kill())", "first.then((_) => p.kill())"])
def test_393f9685_a_dart_build_that_only_cleans_up_on_ctrl_c_still_waits(
    busy: dict[str, str], tmp_path: Path, cleanup: str
) -> None:
    script = tmp_path / "gen.dart"
    script.write_text(f"main() async {{\n{SPAWN}  ProcessSignal.sigint.watch().{cleanup};\n  await p.exitCode;\n}}\n")
    test_t2516_builds_still_wait_for_the_lock(busy, ["dart", "run", str(script)])


POLL = "    await Future<void>.delayed(const Duration(seconds: 1));\n"


@pytest.mark.parametrize(
    "body",
    [
        f"  for (var i = 0; i < 240 && !done(); i++) {{\n{POLL}  }}\n",
        "  Future<void> wait(int s) => Future<void>.delayed(Duration(seconds: s));\n  await wait(100);\n",
        "  sleep(\n    const Duration(minutes: 1),\n  );\n",
    ],
)
def test_828c60c7_a_dart_script_that_waits_by_the_clock_skips_a_busy_build_lock(
    busy: dict[str, str], tmp_path: Path, body: str
) -> None:
    """pacman-yay-gui's live checks held a slot for 60 to 117 s at 2 s of CPU: a real session did the work."""
    script = tmp_path / "live_tmp.dart"
    script.write_text(f"import 'e2e.dart';\nmain() async {{\n{body}  await d.tap('Run again');\n}}\n")
    for argv in (["dart", "run", str(script), ":97"], ["dart", str(script)], ["fvm", "dart", "run", str(script)]):
        assert _wrap(argv, busy, 3) == f"{' '.join(argv)} held=0\n"


@under_lock
@pytest.mark.parametrize(
    ("name", "body"),
    [
        ("gen.dart", f"  await Process.run('gcc', ['a.c']);\n{POLL}"),  # it starts the work it waits for
        ("gen.dart", "  await Future<void>.delayed(const Duration(milliseconds: 50));\n  Process.runSync('a', []);\n"),
        ("live_test.dart", f"  test('a', () async {{\n{POLL}  }});\n"),
    ],
)
def test_828c60c7_a_dart_build_that_also_waits_still_takes_a_slot(
    busy: dict[str, str], tmp_path: Path, name: str, body: str
) -> None:
    script = tmp_path / name
    script.write_text(f"import 'package:test/test.dart';\nmain() async {{\n{body}}}\n")
    test_t2516_builds_still_wait_for_the_lock(busy, ["dart", "run", str(script)])


@under_lock
@pytest.mark.parametrize("words", [["run"], ["compile", "exe"], ["run", "build_runner", "build"]])
def test_29615ef4_other_dart_runs_still_wait(busy: dict[str, str], tmp_path: Path, words: list[str]) -> None:
    server, script = _dart(tmp_path / "tool")
    argv = ["dart", *words, script if words == ["run"] else server]
    test_t2516_builds_still_wait_for_the_lock(busy, argv)
    test_t2516_builds_still_wait_for_the_lock(busy, ["fvm", *argv])


def _python(folder: Path, last: str) -> str:
    """Write a Python file of a card's own (todoImplementer's /tmp/look65/mock.py) that ends with `last`."""
    file = folder / "mock.py"
    file.write_text(f"import threading\nserver = make()\n{last}\n")
    return str(file)


@pytest.mark.parametrize("last", ["server.serve_forever()", "if ready:\n    uvicorn.run(app, port=8099)"])
def test_43745dca_a_python_server_skips_a_busy_build_lock(
    busy: dict[str, str], tmp_path: Path, last: str
) -> None:
    """A picture of the board was taken from a server file: `uv run python` held a slot for 139 s at 0 s of CPU."""
    file = _python(tmp_path, last)
    for argv in (
        ["uv", "run", "--frozen", "python", file],
        ["uv", "run", "--with", "uvicorn", "python3", "-u", file, "--port", "8099"],
        ["uv", "run", "--script", file],
        ["uv", "run", file],
    ):
        assert _wrap(argv, busy, 3) == f"{' '.join(argv)} held=0\n"


@pytest.mark.parametrize(
    "words",
    [
        ["python", "-m", "http.server", "8099"],
        ["-m", "http.server"],
        ["uvicorn", "app:app"],
        ["python", "-W", "error", "-m", "uvicorn", "app:app"],
    ],
)
def test_43745dca_a_python_server_module_skips_a_busy_build_lock(busy: dict[str, str], words: list[str]) -> None:
    argv = ["uv", "run", "--frozen", *words]
    assert _wrap(argv, busy, 3) == f"{' '.join(argv)} held=0\n"


@under_lock
@pytest.mark.parametrize(
    "last",
    [
        "threading.Thread(target=server.serve_forever, daemon=True).start()\ndrive_chromium()",
        "render()  # not server.serve_forever()",
    ],
)
def test_43745dca_a_python_job_that_only_uses_a_server_still_waits(
    busy: dict[str, str], tmp_path: Path, last: str
) -> None:
    file = _python(tmp_path, last)
    test_t2516_builds_still_wait_for_the_lock(busy, ["uv", "run", "--frozen", "python", file])


@under_lock
def test_43745dca_a_job_that_is_handed_a_server_file_still_waits(busy: dict[str, str], tmp_path: Path) -> None:
    file = _python(tmp_path, "server.serve_forever()")
    for words in (["python", "gen.py", file], ["python", "-c", "x"], ["python"], []):
        test_t2516_builds_still_wait_for_the_lock(busy, ["uv", "run", "--frozen", *words])
    tests = ["uv", "run", "--frozen", "python", "-m", "pytest", file]  # one test file takes the small lane's lock
    assert _wrap(tests, busy, 10) == f"{' '.join(tests)} held=1\n"


@under_lock
@pytest.mark.parametrize(
    "argv",
    [
        ["pnpm", "exec", "vite", "build"],
        ["pnpm", "dlx", "astro", "build"],
        ["pnpm", "astro", "check"],
        ["vite", "build"],
        ["java", "-jar", "/x/bundletool.jar", "build-apks"],
        ["java", "-cp", "emulator.jar", "Main"],
        ["pnpm", "exec", "firebase", "emulators:exec", "pnpm test"],
        ["pnpm", "add", "serve"],
        ["pnpm", "php:check"],
        ["pnpm", "build:dev"],
        ["cargo", "build", "--profile", "dev"],
        ["pnpm", "run", "build"],
    ],
)
def test_t2516_builds_still_wait_for_the_lock(busy: dict[str, str], argv: list[str]) -> None:
    """The first stderr line is the wait line: no timeout to sit out (a build that ran would exit)."""
    wrapper = str(buildlock.root() / buildlock.WRAPPER)
    with subprocess.Popen([wrapper, *argv], env=busy, stderr=subprocess.PIPE, text=True) as proc:
        assert proc.stderr is not None
        try:
            assert proc.stderr.readline().startswith("waiting for build lock held by card-x (godot")
        finally:
            proc.kill()


def _holder_seen(fakebin: Path, cwd: Path) -> str:
    """Run a fake build with no card from `cwd`; return the holder line it saw while it held the lock."""
    base = buildlock.root()
    buildlock.ensure(base)
    executable(fakebin / "cargo", f'#!/bin/bash\ncat "{base / buildlock.HOLDER}"\n')
    cwd.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k != buildlock.CARD_VAR}
    env.update(PATH=f"{fakebin}:{os.environ['PATH']}", PWD=str(cwd))
    return _wrap(["cargo", "build"], env, 10, cwd)


@under_lock
def test_t2516_a_holder_with_no_card_is_named_by_its_repo(fakebin: Path, tmp_path: Path) -> None:
    repo = tmp_path / "src" / "signal-bot"
    (repo / ".git").mkdir(parents=True)
    assert _holder_seen(fakebin, repo / "server" / "x").startswith("signal-bot (cargo build) since ")
    wt = repo / ".claude" / "worktrees" / "agent-1"
    (wt / ".git").parent.mkdir(parents=True)
    (wt / ".git").write_text("gitdir: elsewhere\n")
    assert _holder_seen(fakebin, wt / "lib").startswith("signal-bot (cargo build) ")


@under_lock
def test_t2516_a_holder_with_no_card_in_a_board_worktree_is_named_by_its_card(
    fakebin: Path, tmp_path: Path
) -> None:
    base = buildlock.root()
    assert _holder_seen(fakebin, base / "abcd1234-0" / "wt" / "web").startswith("abcd1234-0 (cargo build) ")
    child = base / "abcd1234-0" / "children" / "abcd1234-3" / "wt"
    assert _holder_seen(fakebin, child).startswith("abcd1234-3 (cargo build) ")
    assert _holder_seen(fakebin, base).startswith("? (cargo build) ")
    assert _holder_seen(fakebin, tmp_path / "nowhere").startswith("? (cargo build) ")


def test_t2516_a_card_less_ticket_of_an_older_wrapper_is_still_named_by_its_run_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An older wrapper writes `?`: the hold ceiling still reads its cwd (the new one names the card)."""
    base = buildlock.root()
    proc = tmp_path / "proc" / "42"
    proc.mkdir(parents=True)
    (proc / "cwd").symlink_to(base / "c2-0" / "wt")
    monkeypatch.setattr(holdceiling, "PROC", tmp_path / "proc")
    assert holdceiling._card(buildqueue.Ticket(1, 42, "held", "?", "cmake", "t"), base) == "c2-0"
