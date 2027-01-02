"""The server keeps the Dart relay worker running; the Python one serves only without it."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import TYPE_CHECKING, Any, cast

import pytest
from todoimpl.relay import program, worker
from todoimpl.relay.status import NOTIFY, STATUS, STUCK
from todoimpl.runner import dartside

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from todoimpl.http.app import AppServer
    from todoimpl.http.routes import Router


class Server:
    server_address = ("127.0.0.1", 4321)

    def __init__(self, router: Router) -> None:
        self.router = router


class Scene:
    """A program of bash, and a Python worker that only says that it serves."""

    def __init__(self, router: Router, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.path, self.heard = tmp_path / "relay_worker", tmp_path / "heard"
        self.token, self.log = router.token, list[str]()
        monkeypatch.setattr(dartside, "program", lambda *_names: self.path if self.path.exists() else None)
        monkeypatch.setattr(program, "LOOK_S", 0.02)
        monkeypatch.setattr(worker, "run_forever", self.serve)
        wiring = worker.Wiring(router, "b7", tmp_path)
        server = cast("AppServer", Server(router))
        self.relay = program.RelayProgram(
            server, "b7", tmp_path, lambda: program.PythonRelay(wiring), retry=0.05
        )

    async def serve(self, _wiring: worker.Wiring) -> None:
        self.log.append("serves")
        try:
            await asyncio.sleep(60)
        finally:
            self.log.append("over")

    def build(self, body: str) -> None:
        new = self.path.with_suffix(".new")
        new.write_text(f'#!/bin/bash\nread -r line; echo "$line" >> {self.heard}\n{body}\n')
        new.chmod(0o755)
        new.replace(self.path)


@pytest.fixture
def scene(router: Router, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Scene]:
    found = Scene(router, tmp_path, monkeypatch)
    yield found
    found.relay.stop()
    for banner in (STATUS, NOTIFY, STUCK):
        banner.ok()


def _until(check: Callable[[], Any]) -> None:
    deadline = time.monotonic() + 10
    while not check():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_the_program_hears_which_server_and_sets_the_banners(scene: Scene) -> None:
    STUCK.fail("of an earlier run")
    scene.build(
        """echo '{"status": "relay", "cause": "no key"}'; echo '{"status": "notify", "cause": "x"}'
        echo '{"status": "notify", "cause": null}'; cat"""
    )
    scene.relay.start()
    _until(lambda: STATUS.cause == "no key")
    _until(lambda: NOTIFY.cause is None)
    assert STUCK.cause is None
    said = json.loads(scene.heard.read_text())
    assert (said["port"], said["token"], said["build"]) == (4321, scene.token, "b7")
    assert said["version"]
    assert scene.log == []


def test_python_serves_until_the_program_is_there_and_is_over_before_it(scene: Scene) -> None:
    scene.relay.start()
    _until(lambda: scene.log == ["serves"])
    scene.build("cat")
    _until(scene.heard.exists)
    assert scene.log == ["serves", "over"]


def test_a_program_that_does_not_listen_gives_way_to_python(scene: Scene) -> None:
    scene.build("exit 1")
    scene.relay.start()
    _until(lambda: scene.log == ["serves"])


def test_it_is_off_without_the_switch(
    router: Router, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = threading.Event()
    monkeypatch.setattr(program.RelayProgram, "start", lambda _self: started.set())
    server = cast("AppServer", Server(router))
    assert program.start(server, build="b", root=tmp_path, env={}) is None
    assert not started.is_set()
    assert program.start(server, build="b", root=tmp_path, env={"TODOIMPL_RELAY": "1"}) is not None
    assert started.is_set()
