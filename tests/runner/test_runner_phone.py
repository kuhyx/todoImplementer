import json
from pathlib import Path

import pytest
from phonefakes import READY, SERIAL, adb_calls, fake_adb
from runnerfakes import Env
from todoimpl.board.state import RunState
from todoimpl.runner import phone


def st(**extra: object) -> RunState:
    return RunState(task_id="abcd1234-0", stage="implement", extra=dict(extra))


def stage_ready(run_dir: Path) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "phone_ready.json").write_text(json.dumps(READY), encoding="utf-8")


def test_t1507_attached_serials_parse_only_ready_devices(world: Env) -> None:
    base = fake_adb(world, f"{SERIAL} device", "emulator-5554 device", "AAA unauthorized", "BBB offline")
    assert phone.attached_serials("adb") == {SERIAL, "emulator-5554"}
    assert adb_calls(base) == ["devices"]


def test_t1508_adb_trouble_means_no_phone(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    base = fake_adb(world, f"{SERIAL} device")
    (base / "hang").write_text("", encoding="utf-8")
    assert phone.attached_serials("adb", timeout=0.3) == set()
    assert phone.attached_serials("/no/such/adb") == set()
    monkeypatch.setenv("TODOIMPL_ADB", "/no/such/adb")
    assert phone.adb_command() == "/no/such/adb"
    monkeypatch.delenv("TODOIMPL_ADB")
    assert phone.adb_command() == "adb"


KARTKA = (
    "Nothing in this session could run on the phone.\n\nA: I ticked one part. The other twelve stay open "
    "because the Pixel isn't connected. `adb devices` is empty."
)
