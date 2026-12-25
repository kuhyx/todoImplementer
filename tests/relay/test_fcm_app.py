"""The Firebase ids of the Android app land where its build looks for them (c7a42fa0-0)."""

from __future__ import annotations

import base64
import json
import stat
from pathlib import Path

import httpx
import pytest

from todoimpl.relay import fcm, fcm_app

from test_fcm import INFO, write_key

SERVICES = {
    "project_info": {"project_id": "proj", "project_number": "42"},
    "client": [
        {
            "client_info": {
                "mobilesdk_app_id": f"1:42:android:{n}",
                "android_client_info": {"package_name": package},
            },
            "api_key": [{"current_key": f"key{n}"}],
        }
        for n, package in enumerate(("com.kuhy.todo_implementer", "com.kuhy.slot1"))
    ],
}


def firebase(request: httpx.Request) -> httpx.Response:
    if str(request.url) == INFO["token_uri"]:
        return httpx.Response(200, json={"access_token": "at"})
    assert request.headers["Authorization"] == "Bearer at"
    if request.url.path.endswith("/androidApps"):
        return httpx.Response(200, json={"apps": [{"name": "projects/proj/androidApps/a"}]})
    assert request.url.path.endswith("/projects/proj/androidApps/a/config")
    return httpx.Response(200, json={"configFileContents": base64.b64encode(json.dumps(SERVICES).encode()).decode()})


@pytest.fixture
def _key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    key = write_key(tmp_path)
    monkeypatch.setattr(fcm, "key_path", lambda: key)


@pytest.mark.usefixtures("_key")
def test_the_ids_of_every_package_are_written_for_kuhy_only(capsys: pytest.CaptureFixture[str]) -> None:
    assert fcm_app.main(httpx.MockTransport(firebase)) == 0
    path = fcm_app.app_path()
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "project_id": "proj",
        "sender_id": "42",
        "apps": {
            "com.kuhy.todo_implementer": {"app_id": "1:42:android:0", "api_key": "key0"},
            "com.kuhy.slot1": {"app_id": "1:42:android:1", "api_key": "key1"},
        },
    }
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert "2 packages" in capsys.readouterr().out


@pytest.mark.usefixtures("_key")
def test_a_refusal_is_named_and_writes_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    refused = httpx.MockTransport(lambda _: httpx.Response(403, text="no permission"))
    assert fcm_app.main(refused) == 1
    assert "403: no permission" in capsys.readouterr().err
    assert not fcm_app.app_path().exists()
