"""`make fast` and a test directory as separate calls, each one pytest under 60 s (scripts/fast_affected.py, T2659).

A gate step that holds a build slot over 60 s is a perf.heavybuild error. The pick already runs as several pytests; these
steps let a session run them one per call: `chunks` counts, `chunk` runs one, `finish` stores the record once all ran.
"""

from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import deps_record
import fast_affected as fa

FAKE = (
    """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
listing = Path(os.environ["TODOIMPL_TEST_ONLY"]).read_text().split()
Path(os.environ["FAKE_LOG"]).open("a").write(json.dumps(listing) + "\\n")
out = Path(os.environ["%s"])
out.mkdir(parents=True, exist_ok=True)
(out / "worker-1.json").write_text(json.dumps({t: ["unit:" + t] for t in listing}))
sys.exit(int(os.environ.get("FAKE_RC", "0")))
"""
    % deps_record.DIR_VAR
)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A tree of 10 test files (4 kB each) in two directories, and a fake pytest launcher that logs its listing."""
    root = tmp_path / "repo"
    for d, count in (("tests/a", 6), ("tests/b", 4)):
        (root / d).mkdir(parents=True)
        for i in range(count):
            (root / d / f"test_{i}.py").write_text("#" * 4000)
    fake = tmp_path / "fakepytest"
    fake.write_text(FAKE)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "log.jsonl"))
    monkeypatch.setattr(fa, "_common", lambda _repo: tmp_path / "gitdir")
    (tmp_path / "gitdir").mkdir()
    return root


def _ran(tmp_path: Path) -> list[list[str]]:
    log = tmp_path / "log.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def test_t2659_dir_chunks_hold_every_file_once_and_never_pass_the_size_bound(repo: Path) -> None:
    chunks = fa.dir_chunks(repo, ["tests/a", "tests/b"])
    flat = [f for c in chunks for f in c]
    assert sorted(flat) == sorted(set(flat))
    assert len(flat) == 10
    assert len(chunks) > 1
    limit = fa.CHUNK_BYTES * 10 * 4000
    assert all(sum((repo / f).stat().st_size for f in c) <= max(limit, 4000) for c in chunks)
    assert chunks == fa.dir_chunks(
        repo, ["tests/b", "tests/a"]
    )  # the same split in every call, whatever the order named


def test_t2659_a_dir_chunk_runs_only_its_own_files(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    chunks = fa.dir_chunks(repo, ["tests/a"])
    assert fa.run_dir_chunk(repo, 2, ["tests/a"], [str(tmp_path / "fakepytest")]) == 0
    assert _ran(tmp_path) == [chunks[1]]
    assert f"2 of {len(chunks)} green" in capsys.readouterr().out


def test_t2659_a_dir_chunk_out_of_range_or_red_fails(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prefix = [str(tmp_path / "fakepytest")]
    assert fa.run_dir_chunk(repo, 99, ["tests/a"], prefix) == 2
    assert fa.run_dir_chunk(repo, 0, ["tests/a"], prefix) == 2
    monkeypatch.setenv("FAKE_RC", "1")
    assert fa.run_dir_chunk(repo, 1, ["tests/a"], prefix) == 1


def _pick(monkeypatch: pytest.MonkeyPatch, repo: Path) -> tuple[list[str], list[tuple[dict, list[str]]]]:
    files = sorted(str(p.relative_to(repo)) for p in repo.glob("tests/**/test_*.py"))
    kept: list[tuple[dict, list[str]]] = []
    monkeypatch.setattr(fa, "select", lambda _repo, _tree: (files, {"tests/old/test_z.py": {"u"}}))
    monkeypatch.setattr(fa, "_keep", lambda _repo, _tree, _rec, fresh, rerun: kept.append((fresh, rerun)))
    return files, kept


def test_t2659_the_pick_runs_as_calls_and_finish_stores_the_merged_record(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    files, kept = _pick(monkeypatch, repo)
    prefix = [str(tmp_path / "fakepytest")]
    assert fa.chunk_count(repo, "tree1") == 0
    count = int(capsys.readouterr().out.split()[0])
    assert count == len(fa._chunks(repo, files)) > 1
    assert fa.finish(repo, "tree1") == 1  # nothing ran yet
    for n in range(1, count):
        assert fa.run_chunk(repo, "tree1", n, prefix) == 0
    assert fa.finish(repo, "tree1") == 1  # one chunk is missing
    assert "not run green yet: %d" % count in capsys.readouterr().err
    assert kept == []
    assert fa.run_chunk(repo, "tree1", count, prefix) == 0
    assert fa.finish(repo, "tree1") == 0
    fresh, rerun = kept[0]
    assert sorted(rerun) == files
    assert fresh == {f: {"unit:" + f} for f in files}
    assert sorted(f for run in _ran(tmp_path) for f in run) == files  # every file ran once, in count pytests
    assert not (tmp_path / "gitdir" / "fast-chunks" / "tree1").exists()  # the state is gone after finish


def test_t2659_a_red_chunk_leaves_no_state_so_finish_refuses(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, kept = _pick(monkeypatch, repo)
    prefix = [str(tmp_path / "fakepytest")]
    monkeypatch.setenv("FAKE_RC", "1")
    assert fa.run_chunk(repo, "tree2", 1, prefix) == 1
    monkeypatch.setenv("FAKE_RC", "0")
    assert fa.finish(repo, "tree2") == 1
    assert kept == []


def test_t2659_a_whole_suite_pick_names_the_shards(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(fa, "select", lambda _repo, _tree: "the Makefile changed")
    assert fa.chunk_count(repo, "t") == fa.NEED_FULL
    assert "make test-shard" in capsys.readouterr().out
    assert fa.run_chunk(repo, "t", 1, [str(tmp_path / "fakepytest")]) == fa.NEED_FULL
    assert fa.finish(repo, "t") == fa.NEED_FULL
    assert _ran(tmp_path) == []


def test_t2659_a_pick_with_no_test_has_zero_chunks(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(fa, "select", lambda _repo, _tree: ([], {}))
    kept: list[object] = []
    monkeypatch.setattr(fa, "_keep", lambda *a: kept.append(a))
    assert fa.chunk_count(repo, "t") == 0
    assert capsys.readouterr().out.strip() == "0"
    assert fa.finish(repo, "t") == 0
    assert len(kept) == 1


def test_t2659_the_commands_reach_the_steps(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(repo)
    assert fa.main(["dirs", "count", "tests/a", "tests/b"]) == 0
    assert int(capsys.readouterr().out) == len(fa.dir_chunks(repo, ["tests/a", "tests/b"]))
    assert fa.main(["dirs", "1", "tests/a", "--", str(tmp_path / "fakepytest")]) == 0
    assert len(_ran(tmp_path)) == 1
