from pathlib import Path

import pytest
from todoimpl.runner import retry


def test_t1204_backoff_is_1_2_5_10_then_every_30_minutes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(retry, "BACKOFF", retry.DEFAULT_BACKOFF)
    monkeypatch.setattr(retry, "LONG_WAIT", retry.DEFAULT_LONG_WAIT)
    assert [retry.delay(n) for n in range(7)] == [60, 120, 300, 600, 1800, 1800, 1800]


@pytest.mark.parametrize(
    ("text", "transient"),
    [
        ("getaddrinfo EAI_AGAIN", True),
        ("read ECONNRESET", True),
        ("API Error: 529 overloaded_error", True),
        ("request failed with status 503", True),
        ("Connection error.", True),
        ("Traceback: KeyError 'x' at line 512", False),
        ("", False),
    ],
)
def test_t1205_classification(text: str, *, transient: bool) -> None:
    assert retry.is_transient(text) is transient


def test_t1206_stderr_tail_reads_the_newest_log(tmp_path: Path) -> None:
    assert retry.stderr_tail(tmp_path, "implement") == ""
    (tmp_path / "implement-1.stderr.log").write_text("old\n", encoding="utf-8")
    (tmp_path / "implement-2.stderr.log").write_text("a" * 900 + "new\n", encoding="utf-8")
    assert retry.stderr_tail(tmp_path, "implement").endswith("new")
    assert len(retry.stderr_tail(tmp_path, "implement")) <= retry.TAIL_READ
