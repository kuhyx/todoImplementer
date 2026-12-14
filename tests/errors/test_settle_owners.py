"""settle_owners: an app with several sources settles through the one with hooks (kartka's two sources)."""

from __future__ import annotations

from pathlib import Path

from todoimpl.errors.loop import settle_owners
from todoimpl.errors.sources import Source

HOOKED = Source("kartka", "kuhyx/kartka", "kartka", Path("/s.json"), ("run.sh", "resolve", "{signature}"), ("git",))
PLAIN = Source("kartka", "", "contract", Path("/k.json"), (), ())
OTHER = Source("tutor", "", "contract", Path("/t.json"), (), ())


def test_hooked_source_wins_in_either_order() -> None:
    assert settle_owners([HOOKED], [PLAIN])["kartka"] is HOOKED
    assert settle_owners([PLAIN], [HOOKED, OTHER])["kartka"] is HOOKED
    assert settle_owners([PLAIN, OTHER])["tutor"] is OTHER


def test_first_plain_source_kept_when_none_has_hooks() -> None:
    second = Source("kartka", "", "contract", Path("/k2.json"), (), ())
    assert settle_owners([PLAIN], [second])["kartka"] is PLAIN


def test_contract_file_resolves_through_app_errors(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    from todoimpl.errors import sources  # noqa: PLC0415

    monkeypatch.setattr(sources.shutil, "which", lambda name: f"/bin/{name}")
    kartka, tutor = sources._contract(tmp_path / "kartka.json"), sources._contract(tmp_path / "tutor.json")  # noqa: SLF001
    assert kartka.resolve == ("/bin/app-errors", "resolve", "kartka", "{signature}")
    assert kartka.build[-1] == "{commit}"
    assert tutor.build == ()
    monkeypatch.setattr(sources.shutil, "which", lambda _name: None)
    assert sources._contract(tmp_path / "tutor.json").resolve == ()  # noqa: SLF001
