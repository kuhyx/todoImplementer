"""T2653: the board points TMPDIR at a disk dir, so its turns, jobs, gates and deploys never fill RAM /tmp."""

from __future__ import annotations

from pathlib import Path

from todoimpl.runner import claude, disktmp, gate


def test_t2653_tmpdir_goes_to_the_given_disk_dir(tmp_path: Path) -> None:
    env = {disktmp.VAR: str(tmp_path), "TMPDIR": "/tmp"}  # noqa: S108 - the RAM dir it replaces
    assert disktmp.apply(env) == str(tmp_path)
    assert env["TMPDIR"] == str(tmp_path)


def test_t2653_a_missing_dir_or_an_empty_override_keeps_tmpdir(tmp_path: Path) -> None:
    gone = {disktmp.VAR: str(tmp_path / "nope"), "TMPDIR": "/x"}
    assert disktmp.apply(gone) is None
    assert gone["TMPDIR"] == "/x"
    off = {disktmp.VAR: "", "TMPDIR": "/x"}
    assert disktmp.apply(off) is None
    assert off["TMPDIR"] == "/x"


def test_t2653_the_default_is_var_disktmp() -> None:
    assert Path("/var/disktmp") == disktmp.DISK


def test_t2653_gate_and_deploy_units_carry_tmpdir() -> None:
    assert "TMPDIR" in gate.UNIT_ENV


def test_t2653_a_turn_inherits_the_servers_tmpdir(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    assert claude.turn_env(tmp_path / "wt")["TMPDIR"] == str(tmp_path)


def test_t2653_sweep_removes_only_stale_flutter_leftovers(tmp_path: Path) -> None:
    import os  # noqa: PLC0415

    old = tmp_path / "flutter_tools.OLD"
    fresh = tmp_path / "flutter_tools.NEW"
    other = tmp_path / "mine"
    for d in (old, fresh, other):
        (d / "x").mkdir(parents=True)
    now = 1_000_000.0
    for d, at in ((old, now - disktmp.STALE - 1), (fresh, now - 60), (other, 0)):
        os.utime(d / "x", (at, at))
        os.utime(d, (at, at))
    assert disktmp.sweep(tmp_path, now) == 1
    assert not old.exists()
    assert fresh.exists()
    assert other.exists()
