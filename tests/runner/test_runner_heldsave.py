"""A restart of the board keeps what it measured of a held build (1ce63233)."""

from __future__ import annotations

from pathlib import Path

from heavybuild_pc import Pc, errors, lines, pc
from todoimpl.runner import contention, heldsave, holdceiling

__all__ = ["pc"]


def test_1ce63233_a_build_slowed_by_other_work_is_not_its_repos_fault_after_a_restart(pc: Pc, tmp_path: Path) -> None:
    pc.waits = contention.Waits(Path("/sys/fs/cgroup/a.scope"), 0.0, 0, 0.0, 0.0, 0.0)
    pc.build(1, "flutter build apk", 80, 0.5, restart=50)
    (record,) = errors()
    assert record["signature"] == "pc-overloaded"
    (line,) = lines(tmp_path)
    assert (line["verdict"], line["wall_s"], line["alone_s"], line["unknown_s"]) == ("overload", 80, 40, 0)


def test_1ce63233_a_slow_build_is_filed_once_beside_a_restart(pc: Pc, tmp_path: Path) -> None:
    pc.build(1, "flutter build apk", 120, 0.9, restart=90)
    (record,) = errors()
    assert (record["app"], record["count"]) == ("demo", 1)
    (line,) = lines(tmp_path)
    assert (line["verdict"], line["wall_s"]) == ("slow", 120)


def test_1ce63233_a_build_that_ended_during_the_restart_counts_and_the_next_one_starts_at_zero(
    pc: Pc, tmp_path: Path
) -> None:
    pc.build(1, "flutter build apk", 70, 0.9, restart=68)  # no look after the restart but the one that finds it gone
    (line,) = lines(tmp_path)
    assert (line["verdict"], line["wall_s"]) == ("slow", 68)
    pc.ceiling = holdceiling.Ceiling(object())
    pc.build(1, "flutter build apk", 40, 0.9)  # the same number and pid
    assert len(lines(tmp_path)) == 1


def test_1ce63233_a_file_that_does_not_read_is_no_build(tmp_path: Path) -> None:
    for text in ("", "{}", '[{"ticket": {}}, 3, {"ticket": {"seq": 1}, "meter": {}, "more": {}}]'):
        (tmp_path / heldsave.FILE).write_text(text)
        assert heldsave.load(tmp_path) == []
