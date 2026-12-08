"""The done-log file: what survives a reload, what is dropped, and what never reaches the disk."""

import json
from pathlib import Path

from todoimpl.relay.donelog import KEEP_MS, KEPT, DoneLog

NOW = 1_800_000_000_000


def test_reload_keeps_young_rows_and_drops_old_and_broken_ones(tmp_path: Path) -> None:
    path = tmp_path / "done.jsonl"
    rows = [
        json.dumps({"rid": "young", "at": NOW - 1000, "result": {"ok": True}}),
        json.dumps({"rid": "old", "at": NOW - KEEP_MS - 1, "result": {"ok": True}}),
        "not json",
        json.dumps({"rid": "no result", "at": NOW}),
    ]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    log = DoneLog(path, now_ms=NOW)
    assert log.get("young") == {"ok": True}
    assert log.get("old") is None
    assert path.read_text(encoding="utf-8") == rows[0] + "\n"


def test_read_kinds_and_a_pathless_log_stay_in_memory(tmp_path: Path) -> None:
    path = tmp_path / "relay" / "done.jsonl"
    log = DoneLog(path)
    log.add("read", {"ok": True}, durable=False)
    assert log.get("read") == {"ok": True}
    assert not path.exists()
    memory = DoneLog(None)
    memory.add("write", {"ok": True}, durable=True)
    assert memory.get("write") == {"ok": True}
    log.add("write", {"ok": True}, durable=True)
    assert DoneLog(path).get("write") == {"ok": True}


def test_a_write_stays_for_thirty_days_and_past_the_read_cap(tmp_path: Path) -> None:
    path = tmp_path / "done.jsonl"
    day = 24 * 3600 * 1000
    rows = [
        json.dumps({"rid": "29d", "at": NOW - 29 * day, "result": {"ok": True}}),
        json.dumps({"rid": "31d", "at": NOW - 31 * day, "result": {"ok": True}}),
    ]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    log = DoneLog(path, now_ms=NOW)
    assert log.get("29d") == {"ok": True}
    assert log.get("31d") is None
    log.add("w", {"ok": True}, durable=True)
    for i in range(KEPT + 5):
        log.add(f"r{i}", {"ok": True}, durable=False)
    assert log.get("w") == {"ok": True}
    assert log.get("r0") is None
