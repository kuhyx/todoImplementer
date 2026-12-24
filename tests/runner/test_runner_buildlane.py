"""The small lane: a package install or a lint takes no build slot, and still checks the memory (2026-12-24)."""

from __future__ import annotations

import fcntl
import json
import os
import shlex
import subprocess
import time
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any

import pytest
from runnerfakes import executable
from todoimpl.runner import buildlock, buildqueue, flutter_parts

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def base(monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(buildlock.SLOTS_VAR, "3")
    root = buildlock.root()
    (root / buildqueue.QUEUE).mkdir(parents=True, exist_ok=True)
    return root


@pytest.fixture
def env(base: Path, tmp_path: Path) -> dict[str, str]:
    if "/gatecap.slice/" in Path("/proc/self/cgroup").read_text():
        pytest.skip("a capped git hook skips the queue")  # CI and a plain run do these
    shims = buildlock.ensure(base)
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    for tool in ("pnpm", "npm", "flutter", "dart", "fvm", "uv"):
        executable(fakebin / tool, "#!/bin/bash\nexit 0\n")
    path = f"{shims}:{fakebin}:{os.environ['PATH']}"
    return {**os.environ, "PATH": path, buildlock.CARD_VAR: "card-b", buildlock.CAP_VAR: "0"}


@pytest.fixture
def full(base: Path) -> Iterator[None]:
    """Three live builds that started long ago: every build slot is taken."""
    held: list[IO[Any]] = []
    for seq in (1, 2, 3):
        path = base / buildqueue.QUEUE / f"{seq:012d}"
        path.write_text(f"{os.getpid()} held card-{seq} (cmake) since 2026-01-01 10:00:00\n")
        held.append(path.open("a"))
        fcntl.flock(held[-1], fcntl.LOCK_EX)
    yield
    for fh in held:
        fh.close()


def _pin(room: int) -> None:
    Path(os.environ[flutter_parts.ROOM_VAR]).write_text(f"{room}\n")


@pytest.mark.parametrize(
    "argv",
    [
        ("pnpm", "install"),
        ("npm", "ci"),
        ("pnpm", "--dir", "web", "run", "lint"),
        ("npm", "run", "lint:css"),
        ("pnpm", "exec", "eslint", "src"),
        ("pnpm", "exec", "wrangler", "d1", "migrations", "apply", "DB", "--local", "--persist-to", "/tmp/d1"),
        ("flutter", "gen-l10n"),
        ("fvm", "flutter", "gen-l10n"),
        ("dart", "run", "coverage:format_coverage", "--lcov", "--in=coverage"),
        ("uv", "run", "-q", "--script", "/src/utils/site_app/smoke.py", "http://127.0.0.1:1/"),
        ("dart", "compile", "kernel", "mcp/todo_mcp.dart", "-o", "build/todo_mcp.dill"),
    ],
)
@pytest.mark.usefixtures("full")
def test_a_small_job_runs_while_every_build_slot_is_taken(env: dict[str, str], argv: tuple[str, ...]) -> None:
    _pin(8000)
    subprocess.run(argv, env=env, check=True, timeout=10)


@pytest.mark.usefixtures("full")
def test_a_small_job_waits_for_memory_beside_a_build(base: Path, env: dict[str, str]) -> None:
    _pin(1000)
    with subprocess.Popen(["pnpm", "install"], env=env, stderr=subprocess.PIPE, text=True) as job:
        time.sleep(1.5)
        assert job.poll() is None
        assert (
            "small "
            in subprocess.run(
                [base / "buildlock.sh", "--queue"], env=env, capture_output=True, text=True, check=True
            ).stdout
        )
        _pin(8000)
        assert job.wait(timeout=10) == 0


@pytest.mark.parametrize(
    "argv",
    [
        ("pnpm", "test"),  # no package.json here
        ("flutter", "test"),
        ("pnpm", "exec", "wrangler", "d1", "migrations", "apply", "DB", "--remote"),
        ("pnpm", "exec", "wrangler", "d1", "migrations", "apply", "DB"),
        ("pnpm", "exec", "wrangler", "deploy"),
        ("dart", "run", "tool/coverage.dart"),
        ("dart", "compile", "exe", "mcp/todo_mcp.dart", "-o", "x"),
        ("uv", "run", "--script", "tool/shots.py"),
        ("uv", "run", "python", "smoke.py"),
    ],
)
@pytest.mark.usefixtures("full")
def test_any_other_script_still_waits_for_a_build_slot(env: dict[str, str], argv: tuple[str, ...]) -> None:
    _pin(8000)
    with pytest.raises(subprocess.TimeoutExpired):
        subprocess.run(argv, env=env, timeout=1.5, check=False, stderr=subprocess.DEVNULL)


@pytest.fixture
def tools(tmp_path: Path) -> Path:
    """A repo with Dart scripts: two that only touch files, and some that do more."""
    app = tmp_path / "suite" / "app"
    app.mkdir(parents=True)
    tool = app.parent / "tool"
    tool.mkdir()
    plain = "import 'dart:io';\n"
    files = {
        "part.dart": plain,
        "one_test.dart": plain + "import 'part.dart';\nvoid main() {\n  print(\"import 'package:x/x.dart';\");\n}\n",
        "build.dart": plain + "void main() => Process.runSync('flutter', ['build', 'apk']);\n",
        "pack.dart": plain + "import 'package:image/image.dart';\n",
        "far.dart": plain + "import 'build.dart';\n",
        "deep.dart": plain + "import 'one_test.dart';\n",
        "gone.dart": plain + "import 'nowhere.dart';\n",
    }
    for name, text in files.items():
        (tool / name).write_text(text)
    return app


@pytest.mark.parametrize("line", ["dart ../tool/one_test.dart ''", "dart run ../tool/part.dart", "fvm dart ../tool/part.dart"])
@pytest.mark.usefixtures("full")
def test_a_dart_script_that_only_touches_files_runs_at_once(env: dict[str, str], tools: Path, line: str) -> None:
    _pin(8000)
    subprocess.run(shlex.split(line), cwd=tools, env=env, check=True, timeout=10)


@pytest.mark.parametrize("name", ["build", "pack", "far", "deep", "gone"])
@pytest.mark.usefixtures("full")
def test_a_dart_script_that_does_more_waits_for_a_build_slot(env: dict[str, str], tools: Path, name: str) -> None:
    _pin(8000)
    with pytest.raises(subprocess.TimeoutExpired):
        subprocess.run(
            ["dart", f"../tool/{name}.dart"], cwd=tools, env=env, timeout=1.5, check=False, stderr=subprocess.DEVNULL
        )


@pytest.fixture
def app(tmp_path: Path) -> Path:
    """A Flutter app with two test files and one device test."""
    repo = tmp_path / "app"
    for name in ("test/a_test.dart", "test/b_test.dart", "integration_test/c_test.dart", "build/one_test/0.dart"):
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text("")
    return repo


@pytest.mark.parametrize(
    "line",
    [
        "flutter test test/a_test.dart",
        "fvm flutter test --no-pub --coverage --reporter=failures-only test/a_test.dart",
        "flutter test -j 4 -r compact --timeout 60s test/a_test.dart --plain-name sliders",
        "flutter test test/a_test.dart?name=x",
    ],
)
@pytest.mark.usefixtures("full")
def test_a_flutter_test_of_one_file_takes_no_build_slot(env: dict[str, str], app: Path, line: str) -> None:
    _pin(8000)
    subprocess.run(line.split(), env=env, cwd=app, check=True, timeout=10)


@pytest.mark.parametrize(
    "line",
    [
        "flutter test --coverage",
        "flutter test test",
        "flutter test test/a_test.dart test/b_test.dart",
        "flutter test test/missing_test.dart",
        "flutter test integration_test/c_test.dart",
        "flutter test build/one_test/0.dart",
        "flutter test --platform chrome test/a_test.dart",
    ],
)
@pytest.mark.usefixtures("full")
def test_any_other_flutter_test_still_waits_for_a_build_slot(env: dict[str, str], app: Path, line: str) -> None:
    _pin(8000)
    with pytest.raises(subprocess.TimeoutExpired):
        subprocess.run(line.split(), env=env, cwd=app, timeout=1.5, check=False, stderr=subprocess.DEVNULL)


@pytest.mark.usefixtures("full")
def test_a_test_name_with_spaces_is_read_as_one_value(env: dict[str, str], app: Path) -> None:
    _pin(8000)
    argv = ["flutter", "test", "--timeout=60s", "test/a_test.dart", "--plain-name", "Piosenki fits the screen"]
    subprocess.run(argv, env=env, cwd=app, check=True, timeout=10)


@pytest.fixture
def named(tmp_path: Path) -> Path:
    """A repo that names two small uv jobs."""
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "pyproject.toml").write_text("[project]\n# buildlock: small coach.ideas\n# buildlock: small pytest\n")
    return repo


@pytest.mark.parametrize(
    "line",
    [
        "uv run --frozen python -m coach.ideas list",
        "uv run python -m coach.ideas next peeks",
        "uv run pytest -q tests/test_a.py",
        "uv run --frozen python -m pytest tests/test_a.py::test_b tests/test_c.py",
    ],
)
@pytest.mark.usefixtures("full")
def test_a_uv_job_its_repo_names_small_takes_no_build_slot(env: dict[str, str], named: Path, line: str) -> None:
    _pin(8000)
    subprocess.run(line.split(), env=env, cwd=named, check=True, timeout=10)


@pytest.mark.parametrize(
    "line",
    [
        "uv run --frozen python -m coach.gui",
        "uv run python -m coachXideas list",
        "uv run pytest -q",
        "uv run pytest tests",
        "uv run pytest tests tests/test_a.py",
        "uv run --with torch pytest tests/test_a.py",
        "uv build",
    ],
)
@pytest.mark.usefixtures("full")
def test_any_other_uv_job_still_waits_for_a_build_slot(env: dict[str, str], named: Path, line: str) -> None:
    _pin(8000)
    with pytest.raises(subprocess.TimeoutExpired):
        subprocess.run(line.split(), env=env, cwd=named, timeout=1.5, check=False, stderr=subprocess.DEVNULL)


@pytest.mark.usefixtures("full")
def test_a_uv_job_waits_when_its_repo_names_nothing(env: dict[str, str], tmp_path: Path) -> None:
    _pin(8000)
    with pytest.raises(subprocess.TimeoutExpired):
        subprocess.run(
            ["uv", "run", "python", "-m", "coach.ideas"], env=env, cwd=tmp_path, timeout=1.5, check=False,
            stderr=subprocess.DEVNULL,
        )


SCRIPTS = {
    "test": "vitest run",
    "build": "tsc --noEmit && NODE_ENV=production vite build",
    "verify": "pnpm run lint && pnpm test && pnpm --dir sub run check",
    "lint": "eslint . || echo failed; prettier --check src",
    "rust": "cargo build",
    "e2e": "playwright test",
    "nested": "pnpm run rust",
    "hooked": "tsc",
    "prehooked": "cargo build",
    "piped": "tsc | tee out",
    "node": "node x.mjs",
    "loop": "pnpm run loop",
    "browsed": "vitest run --browser",
}


@pytest.fixture
def web(tmp_path: Path) -> Path:
    """Make a web app with light and heavy scripts, and a light one in sub/."""
    repo = tmp_path / "webrepo"
    (repo / "sub").mkdir(parents=True)
    (repo / "package.json").write_text(json.dumps({"name": "x", "scripts": SCRIPTS}, indent=2))
    (repo / "sub" / "package.json").write_text('{"scripts":{"check":"astro check && astro build"}}')
    return repo


@pytest.mark.parametrize(
    "line",
    [
        "pnpm test",
        "npm test",
        "npm run build",
        "pnpm run verify",
        "pnpm verify",
        "pnpm --dir sub run check",
        "npm --prefix=sub run check",
        "pnpm exec astro check",
        "pnpm --dir sub exec vitest run --shard=1/4",
        "npm exec tsc",
    ],
)
@pytest.mark.usefixtures("full")
def test_a_light_web_job_takes_no_build_slot(env: dict[str, str], web: Path, line: str) -> None:
    _pin(8000)
    subprocess.run(line.split(), env=env, cwd=web, check=True, timeout=10)


@pytest.mark.parametrize(
    "line",
    [
        "pnpm run rust",
        "pnpm run e2e",
        "pnpm run nested",
        "pnpm run hooked",
        "pnpm run piped",
        "pnpm run node",
        "pnpm run loop",
        "pnpm run browsed",
        "pnpm run missing",
        "pnpm --filter x test",
        "pnpm -r test",
        "npm run test -w x",
        "npm verify",
        "pnpm exec playwright test",
        "pnpm --dir nowhere test",
    ],
)
@pytest.mark.usefixtures("full")
def test_any_other_web_job_still_waits_for_a_build_slot(env: dict[str, str], web: Path, line: str) -> None:
    _pin(8000)
    with pytest.raises(subprocess.TimeoutExpired):
        subprocess.run(line.split(), env=env, cwd=web, timeout=1.5, check=False, stderr=subprocess.DEVNULL)


@pytest.mark.parametrize(
    ("argv", "widths"),
    [
        (("pnpm", "test"), (None, "4")),
        (("npm", "ci"), ("2", "2")),
        (("pnpm", "exec", "vitest", "--maxWorkers=8"), (None, "")),
        (("flutter", "gen-l10n"), (None, "")),
    ],
)
def test_a_web_job_gets_a_vitest_width(
    env: dict[str, str], tmp_path: Path, web: Path, argv: tuple[str, ...], widths: tuple[str | None, str]
) -> None:
    named, width = widths
    _pin(8000)
    out = tmp_path / "width"
    executable(tmp_path / "fakebin" / argv[0], f'#!/bin/bash\necho "${{VITEST_MAX_WORKERS:-}}" >{out}\n')
    env = {key: value for key, value in env.items() if key != "VITEST_MAX_WORKERS"}
    if named:
        env["VITEST_MAX_WORKERS"] = named
    subprocess.run(argv, env=env, cwd=web, check=True, timeout=10)
    assert out.read_text().strip() == width
