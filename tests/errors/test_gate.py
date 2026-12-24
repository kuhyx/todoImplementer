"""The start gate: weekly usage under 80 %, free credits, free gateway; fail closed."""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.errors.gate import Gate
from todoimpl.usage import hold, oauth

if TYPE_CHECKING:
    from pathlib import Path

NOW = 1_000_000.0


def probe(used: float | None, at: float = NOW) -> oauth.Probe:
    week = None if used is None else oauth.Window(used, NOW + 86400)
    return oauth.Probe(at, None, week)


def gate(tmp: Path, *, fetched: oauth.Probe | None = None, credit: bool = False) -> Gate:
    calls: list[float] = []

    def fetch(now: float) -> oauth.Probe | None:
        calls.append(now)
        return fetched

    made = Gate(fetch=fetch, credits=lambda _root, _now: credit)
    made.calls = calls  # type: ignore[attr-defined]
    return made


def calls(g: Gate) -> list[float]:
    return g.calls  # type: ignore[attr-defined, no-any-return]


def test_under_eighty_percent_this_week_opens_the_gate(tmp_path: Path) -> None:
    g = gate(tmp_path, fetched=probe(0.79))
    assert g.check(tmp_path, "kuhyx/kartka", NOW) == "weekly"
    assert calls(g) == [NOW]  # no stored probe: read it right now
    assert oauth.load(tmp_path) == probe(0.79)  # and keep it for the board


def test_eighty_percent_or_more_keeps_it_shut(tmp_path: Path) -> None:
    assert gate(tmp_path, fetched=probe(0.80)).check(tmp_path, "kuhyx/kartka", NOW) is None
    assert gate(tmp_path, fetched=probe(1.0)).check(tmp_path, "kuhyx/kartka", NOW) is None


def test_an_unknown_usage_fails_closed(tmp_path: Path) -> None:
    assert gate(tmp_path, fetched=None).check(tmp_path, "kuhyx/kartka", NOW) is None
    assert gate(tmp_path, fetched=probe(None)).check(tmp_path, "kuhyx/kartka", NOW) is None


def test_a_fresh_stored_probe_is_used_but_a_stale_one_is_read_again(tmp_path: Path) -> None:
    oauth.save(tmp_path, probe(0.1, at=NOW - 10))
    fresh = gate(tmp_path, fetched=probe(0.95))
    assert fresh.check(tmp_path, "kuhyx/kartka", NOW) == "weekly"
    assert calls(fresh) == []
    oauth.save(tmp_path, probe(0.1, at=NOW - 10_000))
    stale = gate(tmp_path, fetched=probe(0.95))
    assert stale.check(tmp_path, "kuhyx/kartka", NOW) is None
    assert calls(stale) == [NOW]


def test_free_credits_open_the_gate_over_the_weekly_limit(tmp_path: Path) -> None:
    assert gate(tmp_path, fetched=probe(0.9), credit=True).check(tmp_path, "kuhyx/kartka", NOW) == "credits"


def test_t2445_over_the_weekly_limit_without_credits_the_card_waits(tmp_path: Path) -> None:
    assert gate(tmp_path, fetched=probe(0.9)).check(tmp_path, "kuhyx/kartka", NOW) is None


def test_the_real_probes_answer_no_without_a_plan_login(tmp_path: Path) -> None:
    real = Gate()
    assert real.credits(tmp_path, NOW) is False  # the conftest turns the fallback off


def test_from_january_4_the_days_cap_keeps_the_gate_shut_but_for_credits(tmp_path: Path) -> None:
    """kuhy, 2026-12-24: "yes enforce it after january 4"; before, the holiday push may pass the day's cap."""
    start = hold.AUTO_FROM
    hold.observe(tmp_path, 0.5, start + 5.5 * hold.DAY, start)  # window day 2 allows 38 %
    before, after = start - 1.0, start + 1.0
    assert gate(tmp_path, fetched=probe(0.5, at=before)).check(tmp_path, "kuhyx/kartka", before) == "weekly"
    oauth.save(tmp_path, probe(0.5, at=after))
    assert gate(tmp_path).check(tmp_path, "kuhyx/kartka", after) is None
    assert gate(tmp_path, credit=True).check(tmp_path, "kuhyx/kartka", after) == "credits"
    lifts = hold.until(tmp_path, after)
    assert lifts is not None
    oauth.save(tmp_path, probe(0.5, at=lifts + 60.0))
    assert gate(tmp_path).check(tmp_path, "kuhyx/kartka", lifts + 60.0) == "weekly"  # day 3 allows 57 %
