"""What the relay worker says with a request: `Prefer: built` and `X-Todoimpl-Via: phone`."""

import json
from typing import Any

import pytest
from httpfakes import Live, call
from todoimpl.http.reply import json_reply
from todoimpl.sessions.phonestore import VIA


def test_built_is_never_the_board_of_the_last_server(live: Live) -> None:
    kept = live.server.router.kept["/api/board"]
    kept._reply = json_reply({"of": "the last server"})  # as `_stored` leaves it
    first = call(live.port, "GET", "/api/board", headers={"Prefer": "built"})
    assert "tasks" in json.loads(first.body)
    again = {"Prefer": "built", "If-None-Match": first.headers["etag"]}
    assert call(live.port, "GET", "/api/board", headers=again).status == 304
    assert call(live.port, "GET", "/api/none", headers={"Prefer": "built"}).status == 404


@pytest.mark.parametrize(
    ("said", "host", "via"),
    [("phone", None, "phone"), ("tv", None, "web"), (None, None, "web"), ("phone", "x.example", None)],
)
def test_only_this_pc_may_ask_for_the_phone(
    live: Live, monkeypatch: pytest.MonkeyPatch, said: str | None, host: str | None, via: str | None
) -> None:
    seen: list[str] = []

    def post(*_args: Any) -> Any:
        seen.append(VIA.get())
        return json_reply({"ok": True})

    monkeypatch.setattr(live.server.router, "post", post)
    headers = {"X-Todoimpl-Via": said} if said else {}
    call(live.port, "POST", "/api/task/a/start", {}, headers=headers | ({"Host": host} if host else {}))
    assert seen == ([via] if via else [])
    assert VIA.get() == "web"
