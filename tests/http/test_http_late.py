"""The port opens before the backend is wired: files and the kept board at once, the rest waits for it."""

import json
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from httpfakes import FakeBackend, call
from todoimpl.http.app import AppServer, make_server
from todoimpl.http.auth import kept_token
from todoimpl.http.late import Late


@pytest.fixture
def gate() -> threading.Event:
    return threading.Event()


@pytest.fixture
def server(tmp_path: Path, gate: threading.Event) -> Iterator[AppServer]:
    (tmp_path / "index.html").write_text("<head></head>", encoding="utf-8")
    (tmp_path / "board.json").write_text(json.dumps({"build": "old", "tasks": ["kept"]}), encoding="utf-8")

    def load() -> FakeBackend:
        gate.wait(10)
        return FakeBackend()

    late = Late(load)
    made = make_server(late, port=0, dist=tmp_path, build="new", store=tmp_path)
    late.start(made.shutdown)
    thread = threading.Thread(target=made.serve_forever)
    thread.start()
    yield made
    gate.set()
    made.shutdown()
    thread.join(5)
    made.server_close()


def test_the_page_and_the_kept_board_do_not_wait_for_the_backend(
    server: AppServer, gate: threading.Event
) -> None:
    port = server.server_address[1]
    assert call(port, "GET", "/").status == 200
    assert call(port, "GET", "/api/board").json() == {"build": "new", "tasks": ["kept"]}
    assert not gate.is_set()


def test_the_version_is_said_once_the_backend_runs(server: AppServer, gate: threading.Event) -> None:
    said: list[str] = []
    ask = threading.Thread(
        target=lambda: said.append(call(server.server_address[1], "GET", "/version").json()["build"])
    )
    ask.start()
    ask.join(0.3)
    assert said == []
    gate.set()
    ask.join(5)
    assert said == ["new"]


def test_a_backend_that_fails_stops_the_server_and_refuses_who_waited() -> None:
    def boom() -> FakeBackend:
        raise OSError("disk full")

    stopped = threading.Event()
    late = Late(boom)
    late.start(stopped.set)
    assert stopped.wait(5)
    assert isinstance(late.failed, OSError)
    with pytest.raises(RuntimeError, match="did not start"):
        late.board()


def test_an_open_page_keeps_its_token_across_a_restart(tmp_path: Path) -> None:
    """Kuhy, 2026-12-23: a restart under an open page refused his long prompt with `bad token`."""

    def start() -> str:
        made = make_server(FakeBackend(), port=0, dist=tmp_path, store=tmp_path)
        made.server_close()
        return made.router.token

    first = start()
    assert start() == first
    kept = tmp_path / "csrf-token"
    assert kept.stat().st_mode & 0o777 == 0o600
    kept.write_text("short", encoding="ascii")
    assert start() not in {first, "short"}


def test_a_token_that_cannot_be_kept_still_serves(tmp_path: Path) -> None:
    assert len(kept_token(tmp_path / "gone" / "csrf-token")) >= 40
