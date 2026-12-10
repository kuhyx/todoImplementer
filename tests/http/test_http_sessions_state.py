"""GET /api/sessions/state over HTTP: contract shape, the same open GET as the list, a failing probe is not a 500."""

import json
from pathlib import Path

import pytest
from contract_lib import validate
from httpfakes import Live, call
from todoimpl.sessions import api
from todoimpl.sessions.commands import CommandResult
from todoimpl.sessions.state import StateCache
from todoimpl.tokens_api import paths

SID = "11111111-2222-4333-8444-555555555555"
FULL = "abc1234" + "0" * 33
CWD = "/home/tester/src/demo"


def _record(kind: str, ts: str, content: object, **extra: object) -> dict[str, object]:
    base = {
        "cwd": CWD,
        "entrypoint": "cli",
        "isSidechain": False,
        "parentUuid": None,
        "type": kind,
        "timestamp": ts,
    }
    return base | {"message": {"role": kind, "content": content}} | extra


def _transcript() -> str:
    push = {"type": "tool_use", "id": "toolu_p", "name": "Bash", "input": {"command": "git push origin main"}}
    out = f"To github.com:kuhyx/demo.git\n   9999999..{FULL[:7]}  main -> main\n"
    bill = {
        "type": "tool_result",
        "tool_use_id": "toolu_b",
        "content": "Credit balance is too low",
        "is_error": True,
    }
    records = [
        _record("user", "2026-12-01T08:00:00.000Z", "push it"),
        _record("assistant", "2026-12-01T08:00:01.000Z", [push]),
        _record(
            "user",
            "2026-12-01T08:00:02.000Z",
            [{"type": "tool_result", "tool_use_id": "toolu_p", "content": out}],
        ),
        _record("user", "2026-12-01T08:00:03.000Z", [bill]),
        _record("assistant", "2026-12-01T08:00:04.000Z", [{"type": "text", "text": "R: waiting on CI"}]),
    ]
    return "\n".join(json.dumps(r, separators=(",", ":")) for r in records) + "\n"


class Box:
    """gh answers one completed failing run; git answers the full sha; systemctl is never needed."""

    def __init__(self, *, gh_up: bool = True) -> None:
        self.gh_up = gh_up
        self.calls: list[tuple[str, ...]] = []

    def run(self, argv: tuple[str, ...], timeout: float = 10.0) -> CommandResult:
        self.calls.append(argv)
        if argv[0] == "gh" and self.gh_up:
            runs = [
                {
                    "databaseId": 1,
                    "name": "ci",
                    "status": "completed",
                    "conclusion": "failure",
                    "url": "https://x/1",
                }
            ]
            return CommandResult(argv, 0, json.dumps(runs), "")
        if argv[0] == "git":
            return CommandResult(argv, 0, FULL + "\n", "")
        return CommandResult(argv, 1, "", "offline")


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(paths.ROOT_ENV, str(tmp_path))
    monkeypatch.setenv("HOME", "/home/tester")
    folder = tmp_path / "home/tester/.claude/projects/-home-tester-src-demo"
    folder.mkdir(parents=True)
    (folder / f"{SID}.jsonl").write_text(_transcript(), encoding="utf-8")
    monkeypatch.setattr(api, "SCANNER", api.Scanner())
    monkeypatch.setattr(api, "STATE", StateCache())
    return tmp_path


def test_state_is_the_contract_shape_with_ci_conclusion_and_error_text(live: Live, home: Path) -> None:
    live.server.router.sessions_runner = Box()
    r = call(live.port, "GET", "/api/sessions/state")
    assert r.status == 200
    validate("sessions", r.json(), "state")
    entry = r.json()["state"][SID]
    assert (entry["ci"][0]["sha"], entry["ci"][0]["state"]) == (FULL, "failure")
    assert entry["ci"][0]["runs"][0]["conclusion"] == "failure"
    assert (entry["errors"][0]["kind"], entry["errors"][0]["text"]) == (
        "billing",
        "Credit balance is too low",
    )
    assert r.headers["cache-control"] == "no-store"


def test_state_needs_no_token_like_the_list(live: Live, home: Path) -> None:
    live.server.router.sessions_runner = Box()
    assert (
        call(live.port, "GET", "/api/sessions/state", headers={"Origin": "https://evil.example"}).status
        == 200
    )


def test_gh_offline_is_unknown_not_a_500(live: Live, home: Path) -> None:
    live.server.router.sessions_runner = Box(gh_up=False)
    r = call(live.port, "GET", "/api/sessions/state")
    assert r.status == 200
    validate("sessions", r.json(), "state")
    assert r.json()["state"][SID]["ci"][0]["state"] == "unknown"
    assert call(live.port, "GET", "/api/sessions").status == 200
