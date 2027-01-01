"""flutter_bundle.py: a coverage run of a package compiles one program."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from flutterfakes import package, put_files, run  # noqa: F401 - package is a fixture
from todoimpl.runner import flutter_parts


def test_a_coverage_run_compiles_one_file_that_calls_every_test_file(package: Path) -> None:
    put_files(package, 3)
    argv = ("flutter", "test", "--coverage", "--coverage-path", "coverage/x.info", "test/ui")
    _, plain = run(package, *argv)
    assert plain[0]["argv"][-1] == "test/ui"  # the package did not ask for it
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    (package / "coverage").mkdir()
    (package / "coverage/x.info").write_text("")  # an option's value, though the path exists
    _, runs = run(package, *argv)
    assert len(runs) == 1
    assert runs[0]["argv"][-4:-1] == ["--coverage", "--coverage-path", "coverage/x.info"]
    assert "--experimental-faster-testing" not in runs[0]["argv"]
    bundle = package / runs[0]["files"][0]
    text = bundle.read_text()
    for n in range(3):
        assert f"import '../../../test/ui/a{n:03}_test.dart' as t{n};" in text
        assert f"group('test/ui/a{n:03}_test.dart', t{n}.main);" in text
    assert (bundle.parent / "../../../test/ui/a000_test.dart").resolve().exists()


@pytest.mark.parametrize("text", ["@Tags(['slow'])\nlibrary;\n", "@TestOn('linux')\nlibrary;\n", "matchesGoldenFile('a.png');\n"])
@pytest.mark.parametrize("count", [3, 2 * flutter_parts.FILES_PER_PART])
def test_de806170_a_file_a_bundle_would_change_runs_on_its_own_beside_it(package: Path, text: str, count: int) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    put_files(package, count)
    (package / "test/other_test.dart").write_text(text)
    _, runs = run(package, "flutter", "test", "--coverage")
    assert len(runs) == 1, "one compiler for all"
    *generated, last = runs[0]["files"]
    assert last == "test/other_test.dart"
    assert len(generated) == (1 if count == 3 else 2)
    called = "".join((package / f).read_text() for f in generated)
    assert all(called.count(f"group('test/ui/a{n:03}_test.dart'") == 1 for n in range(count))
    assert "other_test" not in called


@pytest.mark.parametrize("count", [3, 2 * flutter_parts.FILES_PER_PART])
def test_de806170_files_of_another_config_get_a_bundle_of_their_own(package: Path, count: int) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    put_files(package, count)
    (package / "test/flutter_test_config.dart").write_text("")
    for folder, files in (("two", 2), ("one", 1)):
        (package / "test" / folder).mkdir()
        (package / f"test/{folder}/flutter_test_config.dart").write_text("")
        put_files(package, files, f"{folder}/b")
    _, runs = run(package, "flutter", "test", "--coverage")
    assert len(runs) == 1
    *generated, last = runs[0]["files"]
    assert last == "test/one/b000_test.dart", "nothing to share its program with"
    texts = [(package / f).read_text() for f in generated]
    assert "test/two/flutter_test_config.dart" in texts[-1]
    assert texts[-1].count("group('test/two/") == 2
    assert all("test/two/" not in text and "/test/flutter_test_config.dart" in text for text in texts[:-1])


def test_a_coverage_run_with_nothing_to_share_stays_plain(package: Path) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    put_files(package, 1)
    (package / "test/other_test.dart").write_text("@Tags(['slow'])\nlibrary;\n")
    _, runs = run(package, "flutter", "test", "--coverage")
    assert [r["argv"][-1] for r in runs] == ["--coverage"]


def test_a_bundle_runs_inside_the_config_its_files_share(package: Path) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    put_files(package, 3)
    (package / "test/ui/a000_test.dart").write_text("@TestOn('vm')\nlibrary;\n\nvoid main() {}\n")
    (package / "test/flutter_test_config.dart").write_text("")
    _, runs = run(package, "flutter", "test", "--coverage")
    text = (package / runs[0]["files"][0]).read_text()
    assert "import '../../../test/flutter_test_config.dart' as config;" in text
    assert "Future<void> main() => config.testExecutable(() {\n  group(" in text
    assert text.endswith("});\n")


def test_562f5735_a_file_without_a_widget_test_keeps_the_real_network_in_a_bundle(package: Path) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    put_files(package, 3)
    ui = package / "test/ui"
    (ui / "rig.dart").write_text("import 'package:flutter_test/flutter_test.dart';\nvoid all() => testWidgets('x', f);\n")
    (ui / "a000_test.dart").write_text("void main() { testWidgets('x', f); }\n")
    (ui / "a001_test.dart").write_text("import 'rig.dart';\nvoid main() => all();\n")
    _, runs = run(package, "flutter", "test", "--coverage")
    text = (package / runs[0]["files"][0]).read_text()
    assert "group('test/ui/a000_test.dart', t0.main);" in text
    assert "group('test/ui/a001_test.dart', t1.main);" in text, "its helper has the widget test"
    assert "ownNetwork('test/ui/a002_test.dart', t2.main);" in text
    assert text.startswith("import 'dart:io';")
    (package / "test/flutter_test_config.dart").write_text("TestWidgetsFlutterBinding.ensureInitialized();\n")
    _, runs = run(package, "flutter", "test", "--coverage")
    text = (package / runs[0]["files"][0]).read_text()
    assert "ownNetwork" not in text, "the config binds every file"


@pytest.mark.parametrize("asked", [[], ["--coverage-path", "out/x.info"], ["--coverage-path=out/x.info"]])
def test_a_big_coverage_run_is_one_run_of_a_generated_file_per_part(package: Path, asked: list[str]) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    (package / "out").mkdir()
    put_files(package, 2 * flutter_parts.FILES_PER_PART)
    done, runs = run(package, "flutter", "test", "--coverage", *asked)
    assert done.returncode == 0
    assert len(runs) == 1, "each run more is a compiler more"
    assert len(runs[0]["files"]) == 2
    assert runs[0]["argv"][:-2][-1] == "--concurrency=2"
    assert [w for w in runs[0]["argv"] if "out/x.info" in w] == asked[-1:], "flutter adds the parts up itself"
    called = "".join((package / f).read_text() for r in runs for f in r["files"])
    for n in range(2 * flutter_parts.FILES_PER_PART):
        assert called.count(f"group('test/ui/a{n:03}_test.dart'") == 1


@pytest.mark.parametrize(("room", "parts"), [(100_000, 4), (4_000, 3), (3_000, 2), (0, 2)])
def test_e9dfd767_the_parts_of_a_plain_run_share_one_compiler(package: Path, room: int, parts: int) -> None:
    Path(os.environ[flutter_parts.ROOM_VAR]).write_text(f"{room}\n")
    lines = "# buildlock: one-compile\n# buildlock: one-bundle-coverage\n# buildlock: files-per-part=5\n"
    (package / "dart_test.yaml").write_text(lines)
    put_files(package, 20)
    done, runs = run(package, "flutter", "test")
    assert done.returncode == 0
    assert len(runs) == 1
    assert "--experimental-faster-testing" not in runs[0]["argv"], "that mode has one tester"
    assert f"--concurrency={parts}" in runs[0]["argv"]
    assert len(runs[0]["files"]) == parts
    called = "".join((package / f).read_text() for f in runs[0]["files"])
    assert all(called.count(f"group('test/ui/a{n:03}_test.dart'") == 1 for n in range(20))
    assert f"({parts} parts side by side)" in done.stdout


@pytest.mark.parametrize("why", ["a name", "a golden", "a small suite"])
def test_a_plain_run_that_cannot_share_a_compiler_stays_in_the_faster_mode(package: Path, why: str) -> None:
    lines = "# buildlock: one-compile\n# buildlock: one-bundle-coverage\n# buildlock: files-per-part=5\n"
    (package / "dart_test.yaml").write_text(lines)
    put_files(package, 9 if why == "a small suite" else 10)
    if why == "a golden":
        (package / "test/ui/a003_test.dart").write_text("matchesGoldenFile\n")
    _, runs = run(package, "flutter", "test", *(["--plain-name=x"] if why == "a name" else []))
    assert len(runs) == (1 if why == "a small suite" else 2)
    assert all("--experimental-faster-testing" in r["argv"] for r in runs)
    assert not any("build/bundle" in f for r in runs for f in r["files"])


def test_a_branch_coverage_run_stays_one_program(package: Path) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    put_files(package, 2 * flutter_parts.FILES_PER_PART)
    _, runs = run(package, "flutter", "test", "--coverage", "--branch-coverage")
    assert len(runs) == 1
    assert len(runs[0]["files"]) == 1


@pytest.mark.parametrize("asked", [[], ["--coverage-path", "out/x.info"], ["--coverage-path=out/x.info"]])
def test_coverage_parts_keep_each_file_its_own_program(package: Path, asked: list[str]) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: coverage-parts\n")
    put_files(package, 2 * flutter_parts.FILES_PER_PART)
    done, runs = run(package, "flutter", "test", "--coverage", *asked)
    assert done.returncode == 0
    assert "--experimental-faster-testing" not in runs[0]["argv"]
    assert sorted(f for r in runs for f in r["files"]) == [f"test/ui/a{n:03}_test.dart" for n in range(80)]
    assert len(runs) == 2
    written = (package / ("out/x.info" if asked else "coverage/lcov.info")).read_text()
    assert "SF:lib/all.dart\nDA:3,4\nDA:12,0\nLF:2\nLH:1\nend_of_record\n" in written
    assert written.count("SF:lib/own") == 2
    assert written.count("SF:lib/all.dart") == 1
    _, runs = run(package, "flutter", "test", "--coverage", "test/ui/a000_test.dart")
    assert [r["files"] for r in runs] == [["test/ui/a000_test.dart"]]
