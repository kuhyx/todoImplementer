"""The self-resume note asks for an event wait, not a sleep loop (T2199)."""

from __future__ import annotations

from todoimpl.runner import resume


def test_t2199_the_self_resume_note_asks_for_an_event_wait_not_a_sleep_loop() -> None:
    assert "short sleeps" not in resume.RESUMED
    assert "`run_job`" in resume.RESUMED
    assert "never wait, sleep or poll" in resume.RESUMED
