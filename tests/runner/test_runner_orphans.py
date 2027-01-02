import subprocess
from pathlib import Path

from todoimpl.runner import orphans


def _turn(cwd: Path) -> subprocess.Popen[bytes]:
    return subprocess.Popen(["sleep", "60"], cwd=cwd, start_new_session=True)


def test_reap_without_a_record_kills_nothing(tmp_path: Path) -> None:
    other = _turn(tmp_path)  # cwd inside the run, but never recorded
    try:
        assert orphans.reap(tmp_path) is None
        assert other.poll() is None
    finally:
        other.kill()


def test_a_broken_record_is_ignored(tmp_path: Path) -> None:
    (tmp_path / orphans.RECORD).write_text("not json", encoding="utf-8")
    assert orphans.reap(tmp_path) is None
    assert not (tmp_path / orphans.RECORD).exists()
