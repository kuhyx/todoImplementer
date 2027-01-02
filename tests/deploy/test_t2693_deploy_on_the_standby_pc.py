"""The PC that does not run the board now builds and installs it and starts nothing (T2693).

On 2026-12-24 `./run.sh` on the laptop stood silent on a 140 MB download. Had it gone on, systemd would have
skipped the start (the failover gate is a condition, no error) and deploy.sh would have failed after 2 minutes
with "never answered /version". Now it says who runs the board, and run.sh opens the public page.
"""

from __future__ import annotations

import os
import pty
import subprocess
from typing import TYPE_CHECKING

import pytest
from deploy_testkit import DEPLOY, Env, Stubber
from test_deploy_run import FAST_WAIT, HEAD, RUN, SYSTEMCTL, URL, VERSION_OK, _opened

if TYPE_CHECKING:
    from pathlib import Path

DEPLOY_SH = DEPLOY.parent / "scripts" / "deploy.sh"
PUBLIC_URL = "https://agents.kuhy.duckdns.org/"


@pytest.fixture
def gated(box: tuple[Env, Stubber], tmp_path: Path) -> tuple[Env, Path]:
    """Return an Env whose board unit has the failover gate, and the marker file that opens the gate."""
    env, stub = box
    for tool in ("uv", "flutter", "dart", "claude", "xdg-open"):
        stub(tool)
    stub("systemctl", SYSTEMCTL)
    stub("journalctl")
    stub("curl", VERSION_OK)
    gate = env.home / ".config" / "systemd" / "user" / "todoimplementer.service.d" / "failover.conf"
    gate.parent.mkdir(parents=True)
    gate.write_text("[Unit]\nConditionPathExists=%t/failover/active\n")
    env.env["XDG_RUNTIME_DIR"] = str(tmp_path / "runtime")
    return env, tmp_path / "runtime" / "failover" / "active"


@pytest.mark.parametrize("args", [(), ("--restart",)])
def test_t2693_a_shut_gate_installs_and_starts_nothing(
    gated: tuple[Env, Path], args: tuple[str, ...]
) -> None:
    env, _ = gated
    done = env.run("bash", str(DEPLOY_SH), *args, **FAST_WAIT)
    assert done.returncode == 0, done.stderr
    assert "the other PC runs the board" in done.stdout
    assert "uv sync --frozen" in env.calls
    unit = env.home / ".config" / "systemd" / "user" / "todoimplementer.service"
    assert unit.read_text() == (DEPLOY / "todoimplementer.service").read_text()
    assert "daemon-reload" in env.calls
    for verb in (" enable ", " restart ", " start ", " stop ", "curl"):
        assert verb not in env.calls


def test_t2693_an_open_gate_deploys_as_ever(gated: tuple[Env, Path]) -> None:
    env, marker = gated
    marker.parent.mkdir(parents=True)
    marker.touch()
    done = env.run("bash", str(RUN), **FAST_WAIT)
    assert done.returncode == 0, done.stderr
    assert f"serving build {HEAD}" in done.stdout
    assert _opened(env).splitlines()[-1] == f"xdg-open {URL}"


def test_t2693_run_opens_the_public_page_and_says_how_to_pair(gated: tuple[Env, Path]) -> None:
    env, _ = gated
    done = env.run("bash", str(RUN), **FAST_WAIT)
    assert done.returncode == 0, done.stderr
    assert "the board runs on the other PC" in done.stdout
    assert "scripts/pair_link.sh" in done.stdout
    assert _opened(env).splitlines()[-1] == f"xdg-open {PUBLIC_URL}"


def test_t2693_a_failed_sdk_install_says_so(gated: tuple[Env, Path], box: tuple[Env, Stubber]) -> None:
    env, _ = gated
    box[1]("uv", 'case "$*" in "pip install"*) exit 1;; esac')
    done = env.run("bash", str(DEPLOY_SH), **FAST_WAIT)
    assert done.returncode == 1
    assert "uv pip install into" in done.stderr


def test_t2693_uv_shows_its_progress_in_a_terminal(gated: tuple[Env, Path]) -> None:
    env, _ = gated
    wait = {**FAST_WAIT, "TODOIMPL_SDK_VENV": str(env.home / "sdk-venv")}
    seen = env.run("bash", str(DEPLOY_SH), **wait)
    assert seen.returncode == 0, seen.stderr
    assert "uv pip install --quiet" in env.calls  # no terminal: a journal gets no progress bars
    env.log.write_text("")
    for stamp in env.home.rglob(".installed"):
        stamp.unlink()
    main, terminal = pty.openpty()
    try:
        done = subprocess.run(
            ["bash", str(DEPLOY_SH)],
            stdout=subprocess.DEVNULL,
            stderr=terminal,
            env={**env.env, **wait},
            timeout=40,
            check=False,
        )
    finally:
        os.close(terminal)
        os.close(main)
    assert done.returncode == 0
    assert "uv pip install --python" in env.calls
    assert "uv pip install --quiet" not in env.calls
