"""flutter_bundle.py: a coverage run of a package compiles one program."""

from __future__ import annotations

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


@pytest.mark.parametrize("text", ["@Tags(['slow'])\nlibrary;\n", "@TestOn('linux')\nlibrary;\n", "matchesGoldenFile('a.png');\n", None])
def test_a_file_a_bundle_would_change_keeps_the_plain_coveragerun(package: Path, text: str | None) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    put_files(package, 3)
    if text is None:  # a second config, for some of the files only
        (package / "test/flutter_test_config.dart").write_text("")
        (package / "test/ui/flutter_test_config.dart").write_text("")
        (package / "test/other_test.dart").write_text("void main() {}\n")
    else:
        (package / "test/other_test.dart").write_text(text)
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
def test_a_big_coverage_run_adds_up_the_counts_of_its_parts(package: Path, asked: list[str]) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    put_files(package, 2 * flutter_parts.FILES_PER_PART)
    done, runs = run(package, "flutter", "test", "--coverage", *asked)
    assert done.returncode == 0
    assert len(runs) == 2
    called = "".join((package / f).read_text() for r in runs for f in r["files"])
    for n in range(2 * flutter_parts.FILES_PER_PART):
        assert called.count(f"group('test/ui/a{n:03}_test.dart'") == 1
    written = (package / ("out/x.info" if asked else "coverage/lcov.info")).read_text()
    assert "SF:lib/all.dart\nDA:3,4\nDA:12,0\nLF:2\nLH:1\nend_of_record\n" in written
    assert written.count("SF:lib/own") == 2
    assert written.count("SF:lib/all.dart") == 1


def test_a_branch_coverage_run_stays_one_program(package: Path) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: one-bundle-coverage\n")
    put_files(package, 2 * flutter_parts.FILES_PER_PART)
    _, runs = run(package, "flutter", "test", "--coverage", "--branch-coverage")
    assert len(runs) == 1
    assert len(runs[0]["files"]) == 1


def test_coverage_parts_keep_each_file_its_own_program(package: Path) -> None:
    (package / "dart_test.yaml").write_text("# buildlock: coverage-parts\n")
    put_files(package, 2 * flutter_parts.FILES_PER_PART)
    done, runs = run(package, "flutter", "test", "--coverage")
    assert done.returncode == 0
    assert "--experimental-faster-testing" not in runs[0]["argv"]
    assert sorted(f for r in runs for f in r["files"]) == [f"test/ui/a{n:03}_test.dart" for n in range(80)]
    assert len(runs) == 2
    assert "SF:lib/all.dart\nDA:3,4\n" in (package / "coverage/lcov.info").read_text()
    _, runs = run(package, "flutter", "test", "--coverage", "test/ui/a000_test.dart")
    assert [r["files"] for r in runs] == [["test/ui/a000_test.dart"]]
