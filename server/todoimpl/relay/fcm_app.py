"""Fetch the Firebase ids the Android app needs to receive pings, for the APK build.

`python -m todoimpl.relay.fcm_app` asks the Firebase Management API with the service-account key of `fcm.py`
and writes ~/.config/todoImplementer/fcm-app.json (0600): the project, the sender and, by package, the app id
and API key. `app/android/app/build.gradle.kts` puts the ones of the package it builds into the APK; without the
file the APK gets no notifications. The repo never holds the ids. Run it again when a package is registered.
"""

from __future__ import annotations

import base64
import json
import sys
import time
from pathlib import Path
from typing import Any, Final

import httpx

from . import fcm

SCOPE: Final = "https://www.googleapis.com/auth/firebase.readonly"
API: Final = "https://firebase.googleapis.com/v1beta1"


def app_path() -> Path:
    """Return where the APK build looks for the ids."""
    return fcm.key_path().with_name("fcm-app.json")


def ids(google_services: dict[str, Any]) -> dict[str, Any]:
    """Return what the build needs of a google-services.json, which lists every Android app of the project."""
    project = google_services["project_info"]
    return {
        "project_id": project["project_id"],
        "sender_id": project["project_number"],
        "apps": {
            client["client_info"]["android_client_info"]["package_name"]: {
                "app_id": client["client_info"]["mobilesdk_app_id"],
                "api_key": client["api_key"][0]["current_key"],
            }
            for client in google_services["client"]
        },
    }


def _json(response: httpx.Response) -> dict[str, Any]:
    if response.status_code != httpx.codes.OK:
        msg = f"{response.request.url.host} said {response.status_code}: {response.text[:200]}"
        raise fcm.FcmError(msg)
    body: dict[str, Any] = response.json()
    return body


def fetch(http: httpx.Client, account: fcm.Account) -> dict[str, Any]:
    """Read the ids from Firebase."""
    form = {"grant_type": fcm.GRANT, "assertion": account.assertion(int(time.time()), SCOPE)}
    access = _json(http.post(account.token_uri, data=form))["access_token"]
    head = {"Authorization": f"Bearer {access}"}
    listed = _json(http.get(f"{API}/projects/{account.project}/androidApps", headers=head))
    apps = listed.get("apps")
    if not apps:
        msg = f"no Android app in Firebase project {account.project}: scripts/register_firebase_android.sh"
        raise fcm.FcmError(msg)
    config = _json(http.get(f"{API}/{apps[0]['name']}/config", headers=head))
    return ids(json.loads(base64.b64decode(config["configFileContents"])))


def main(transport: httpx.BaseTransport | None = None) -> int:
    """Write the file; 0 when it is there."""
    try:
        with httpx.Client(transport=transport, timeout=fcm.TIMEOUT_S) as http:
            found = fetch(http, fcm.Account.load(fcm.key_path()))
    except (fcm.FcmError, httpx.HTTPError) as err:
        sys.stderr.write(f"FAIL {err}\n")
        return 1
    path = app_path()
    path.touch(mode=0o600)
    path.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"ok {path} ({len(found['apps'])} packages)\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
