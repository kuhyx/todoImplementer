"""One check run per run dir: a restarted server stops the checks its predecessor left running (T1889)."""

import subprocess
from pathlib import Path

from todoimpl.runner import checks_guard


def _alive(pid: int) -> bool:
    state = checks_guard.proc_stat(pid)
    return state is not None and state[0] != "Z"


def _leader(*argv: str) -> subprocess.Popen[bytes]:
    return subprocess.Popen(argv, start_new_session=True)


def test_forget_keeps_a_newer_runs_record_and_remember_skips_a_gone_pid(tmp_path: Path) -> None:
    (tmp_path / checks_guard.RECORD).write_text("999999999 5\n", encoding="utf-8")
    checks_guard.forget(tmp_path, 123)
    assert (tmp_path / checks_guard.RECORD).exists()
    checks_guard.forget(tmp_path, 999999999)
    assert not (tmp_path / checks_guard.RECORD).exists()
    checks_guard.forget(tmp_path, 1)  # no record: nothing to do
    checks_guard.remember(tmp_path, 999999999)
    assert not (tmp_path / checks_guard.RECORD).exists()
    assert checks_guard.proc_stat(999999999) is None
