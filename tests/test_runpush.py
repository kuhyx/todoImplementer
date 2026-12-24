"""A planned push: at least this model and effort from a set time until a cutoff or a share of the week."""

import json
import os
from pathlib import Path

import pytest
from todoimpl import modelpick, runoverride, runpush
from todoimpl.board.state import RunState
from todoimpl.runner import limitprobe
from todoimpl.usage import oauth

FABLE, OPUS = modelpick.models()[0].id, "claude-opus-5-6"
START, UNTIL = 1798794000.0, 1799020800.0  # the weekly reset of 2027-01-01 10:00 and the cutoff, 01-04 01:00 CET
RESET = START + 7 * 86400
OFF, ON = runoverride.OFF, runoverride.Override(OPUS, "xhigh", UNTIL)


def _settings(**values: object) -> None:
    root = Path(os.environ["CLAUDE_CONFIG_DIR"])
    root.mkdir(parents=True, exist_ok=True)
    (root / "settings.json").write_text(json.dumps(values), encoding="utf-8")


@pytest.fixture(autouse=True)
def _planned() -> None:
    _settings(model="opus", effortLevel="high")
    runpush.plan(START, UNTIL, "opus", "xhigh", 0.5)


def test_it_runs_between_its_times_only() -> None:
    assert [runoverride.read(t) for t in (START - 1, START, UNTIL - 1, UNTIL)] == [OFF, ON, ON, OFF]
    card = RunState(task_id="c1", stage="term", started_at=0.0, extra={modelpick.PIN: FABLE})
    assert runoverride.runs_on(card, START) == (FABLE, "xhigh")  # the card's own pick wins


def test_half_the_new_week_ends_it_and_the_old_week_does_not(tmp_path: Path) -> None:
    def probe(used: float, resets: float, now: float) -> None:
        found = oauth.Probe(now, None, oauth.Window(used, resets))
        limitprobe.LimitProbe(tmp_path, fetch=lambda _now: found, clock=lambda: now).tick()

    probe(0.6, START, START + 1)  # still the reading of the week before
    probe(0.49, RESET, START + 60)
    assert runoverride.read(START + 61) == ON
    probe(0.5, RESET, START + 120)
    assert runoverride.read(START + 121) == OFF
    probe(0.1, RESET, START + 180)
    assert runoverride.read(START + 181) == OFF  # over stays over


def test_at_least_keeps_what_his_settings_beat() -> None:
    _settings(model="fable[1m]", effortLevel="high")
    assert runoverride.read(START) == runoverride.Override(None, "xhigh", UNTIL)
    _settings(model="sonnet", effortLevel="max")
    assert runoverride.read(START) == runoverride.Override(OPUS, None, UNTIL)
    _settings(model="fable", effortLevel="max")
    assert runoverride.read(START) == OFF


def test_his_own_pick_goes_first_and_ends_a_running_push() -> None:
    runoverride.save(FABLE, "max", 1, START - 1800)  # before it starts: the push waits behind it
    assert runoverride.read(START) == runoverride.Override(FABLE, "max", START + 1800)
    assert runoverride.read(START + 1800) == ON
    runoverride.save("default", "default", None, START + 1900)
    assert runoverride.read(START + 1901) == OFF


@pytest.mark.parametrize("broken", [{"until": "soon"}, {"effort": "huge"}, {"model": 3}, {"goal": None}])
def test_a_broken_push_is_off(broken: dict[str, object]) -> None:
    path = Path(os.environ["TODOIMPL_SETTINGS"])
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({"run_push": {**data["run_push"], **broken}}), encoding="utf-8")
    assert runoverride.read(START) == OFF


def test_a_push_that_could_never_run_is_refused() -> None:
    for bad in ((UNTIL, START, "opus", "xhigh", 0.5), (START, UNTIL, "default", "xhigh", 0.5),
                (START, UNTIL, "opus", "huge", 0.5), (START, UNTIL, "opus", "xhigh", 50)):  # fmt: skip
        with pytest.raises(ValueError, match="from"):
            runpush.plan(*bad)
