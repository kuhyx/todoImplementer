"""A step runs without a display when the PC's X server takes connections but never answers."""

from __future__ import annotations

import socket
import threading

import pytest
from runnerfakes import Env
from todoimpl.nolimit import deskless, steps

SHOW = 'echo "[$DISPLAY]"'


@pytest.fixture
def server(
    world: Env, monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> socket.socket:
    """Listen as display :7."""
    folder = tmp_path_factory.mktemp("x")
    monkeypatch.setattr(deskless, "SOCKETS", folder)
    monkeypatch.setattr(deskless, "ANSWER", 0.2)
    monkeypatch.setenv("DISPLAY", ":7")
    listening = socket.socket(socket.AF_UNIX)
    listening.bind(str(folder / "X7"))
    listening.listen()
    return listening


def test_76985112_a_step_gets_no_display_that_hangs(world: Env, server: socket.socket) -> None:
    # live 2027-01-01: Xorg hung in the graphics driver, and every mpv and Chromium test was cut at 60 s
    with server:
        assert steps.run("gate", SHOW, world.tmp).tail == "[]"
        assert steps.step_env({"DISPLAY": ":9"})["DISPLAY"] == ":9"  # a caller's display still wins


def test_5a02dfad_a_step_starts_its_xvfb_without_glx_while_the_desktop_hangs(
    world: Env, server: socket.socket, monkeypatch: pytest.MonkeyPatch
) -> None:
    # live 2027-01-01: pytest-xvfb's own server opened the hung graphics card, and no pytest step got to a test
    monkeypatch.setattr(deskless, "XVFB", "echo")
    with server:
        for _ in range(2):  # the second step finds the file there
            assert steps.run("gate", "Xvfb :5 -screen 0", world.tmp).tail == ":5 -screen 0 -extension GLX"


def test_a_display_that_answers_stays(world: Env, server: socket.socket) -> None:
    def refuse() -> None:
        client, _ = server.accept()
        with client:
            client.recv(12)
            client.sendall(b"\0")  # a login is missing: also an answer

    answering = threading.Thread(target=refuse)
    answering.start()
    with server:
        assert steps.run("gate", SHOW, world.tmp).tail == "[:7]"
        answering.join()


@pytest.mark.parametrize("display", ["", ":8", "far:0"])
def test_no_server_here_is_no_hang(server: socket.socket, display: str) -> None:
    with server:
        assert not deskless.hangs(display)
