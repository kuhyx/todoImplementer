
import pytest
from runnerfakes import Env
from todoimpl.runner import checks


def test_capped_defaults_to_the_home_script(world: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    assert checks.capped() == str(world.bin / "capped.sh")
    monkeypatch.delenv("TODOIMPL_CAPPED")
    assert checks.capped() == str(world.home / ".claude" / "scripts" / "capped.sh")


SENTENCE = "a calibration regression test exists under tests/ (proxy; the real done is the 5-seed run)."
