"""`pre-commit` is no build-slot shim: its gate's nested tools lock one by one, so no hold runs past the cap (T2655)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from todoimpl.runner import buildlock

if TYPE_CHECKING:
    from pathlib import Path


def test_t2655_pre_commit_is_no_shim_and_a_stale_one_is_removed(tmp_path: Path) -> None:
    shims = tmp_path / buildlock.SHIM_DIR
    shims.mkdir()
    (shims / "pre-commit").write_text("#!/bin/bash\n")
    buildlock.ensure(tmp_path)
    assert "pre-commit" not in buildlock.TOOLS
    assert not (shims / "pre-commit").exists()


def test_t2655_the_gate_tools_stay_shims(tmp_path: Path) -> None:
    buildlock.ensure(tmp_path)
    shims = tmp_path / buildlock.SHIM_DIR
    for tool in ("uv", "pytest", "pnpm", "vitest"):
        assert tool in buildlock.TOOLS
        assert (shims / tool).exists()
