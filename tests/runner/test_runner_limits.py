from pathlib import Path

from todoimpl.runner import limits
from todoimpl.usage.limits import limit_state


def test_limit_files_round_trip_with_the_usage_reader(tmp_path: Path) -> None:
    root = tmp_path / "root"
    assert limits.active_until(root, 0.0) is None
    limits.write_until(root, 500.0)
    assert limits.active_until(root, 100.0) == 500.0
    assert limits.active_until(root, 600.0) is None
    assert limit_state(root).until == 500.0
    limits.clear(root)
    assert limit_state(root).until is None
    limits.clear(root)
