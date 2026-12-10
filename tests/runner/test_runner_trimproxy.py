"""A board turn's API request loses the email notice, the environment block and the long Bash text on its way out."""

import http.client
import json
import threading
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from todoimpl.runner import trimproxy

IDENTITY = "You are a Claude agent, built on Anthropic's Claude Agent SDK."
MARK = {"type": "ephemeral", "ttl": "1h"}
EMAIL = (
    "<system-reminder>\nAs you answer the user's questions, you can use the following context:\n# userEmail\n"
    "The user's email address is a@b.c. Use it only to identify the user.\n\n"
    "Claude Code attached this context automatically.\n</system-reminder>\n"
)
ENV = "# Environment\nYou have been invoked in the following environment: \n - Platform: linux\n\nToday's date is X."


def request() -> dict[str, Any]:
    return {
        "model": "claude-sonnet-5-5",
        "system": [{"type": "text", "text": IDENTITY, "cache_control": MARK}],
        "tools": [
            {
                "name": "Bash",
                "description": "Executes a bash command and returns its output. " * 20,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "command": {"description": "The command to execute", "type": "string"},
                        "description": {"description": "Clear, concise description " * 30, "type": "string"},
                        "timeout": {"description": "Optional timeout in milliseconds", "type": "number"},
                    },
                    "required": ["command"],
                },
            },
            {"name": "mcp__peer__run_job", "description": "Run a job.", "input_schema": {"type": "object"}},
        ],
        "messages": [
            {
                "role": "user",
                "content": [{"type": "text", "text": EMAIL}, {"type": "text", "text": "Say hi."}],
            },
            {"role": "system", "content": [{"type": "text", "text": ENV, "cache_control": MARK}]},
        ],
    }


def test_the_email_and_environment_go_and_the_cache_marker_moves_back() -> None:
    out = trimproxy.trim(request())
    assert out["messages"] == [
        {"role": "user", "content": [{"type": "text", "text": "Say hi.", "cache_control": MARK}]}
    ]
    assert "a@b.c" not in json.dumps(out)


def test_the_identity_line_stays() -> None:
    out = trimproxy.trim(request())
    assert out["system"] == [{"type": "text", "text": IDENTITY, "cache_control": MARK}]  # else a 429


def test_the_bash_text_is_one_line_and_other_tools_stay() -> None:
    bash, job = trimproxy.trim(request())["tools"]
    assert bash["description"] == trimproxy.BASH_TEXT
    props = bash["input_schema"]["properties"]
    assert props["command"]["description"] == "The command"
    assert props["description"]["description"] == "What it does, in 5-10 words"
    assert props["timeout"] == {"type": "number"}
    assert bash["input_schema"]["required"] == ["command"]
    assert job == request()["tools"][1]


def test_other_context_sections_stay() -> None:
    req = request()
    text = EMAIL.replace("\n\nClaude Code attached", "\n# currentDate\nToday is X.\n\nClaude Code attached")
    req["messages"][0]["content"][0]["text"] = text
    kept = trimproxy.trim(req)["messages"][0]["content"][0]["text"]
    assert "# currentDate\nToday is X." in kept
    assert "userEmail" not in kept
    assert "a@b.c" not in kept


def test_a_kept_marker_is_not_overwritten() -> None:
    req = request()
    req["messages"][0]["content"][1]["cache_control"] = {"type": "ephemeral"}
    last = trimproxy.trim(req)["messages"][-1]["content"][-1]
    assert last["cache_control"] == {"type": "ephemeral"}


def test_the_input_is_not_changed() -> None:
    req = request()
    trimproxy.trim(req)
    assert req == request()


@pytest.mark.parametrize(
    ("path", "raw", "encoding"),
    [
        ("/v1/models", json.dumps(request()).encode(), None),
        ("/v1/messages", b"not json", None),
        ("/v1/messages", b"[1, 2]", None),
        ("/v1/messages", b"\x1f\x8b gzip", "gzip"),
    ],
)
def test_a_body_it_does_not_trim_goes_through_as_sent(path: str, raw: bytes, encoding: str | None) -> None:
    assert trimproxy._body(path, raw, encoding) == raw


@pytest.mark.parametrize("env", [{"ANTHROPIC_BASE_URL": "http://gateway"}, {"TODOIMPL_TRIM": "0"}])
def test_a_routed_or_switched_off_turn_gets_no_proxy(env: dict[str, str]) -> None:
    assert trimproxy.serve(env) == env


class Upstream(BaseHTTPRequestHandler):
    seen: list[tuple[str, dict[str, str], bytes]] = []  # noqa: RUF012 - one fake per test module

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["content-length"]))
        Upstream.seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for part in (b"event: a\n\n", b"event: b\n\n"):
            self.wfile.write(part)
            self.wfile.flush()

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


@pytest.fixture
def upstream(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    monkeypatch.setattr(
        trimproxy, "connect", lambda: http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    )
    Upstream.seen.clear()
    yield
    srv.shutdown()


@pytest.mark.usefixtures("upstream")
def test_the_proxy_sends_the_trimmed_body_on_and_streams_the_answer_back() -> None:
    env = trimproxy.serve({"PATH": "/bin"})
    base = env["ANTHROPIC_BASE_URL"]
    assert base.startswith("http://127.0.0.1:")
    req = urllib.request.Request(  # noqa: S310 - the local proxy
        f"{base}/v1/messages?beta=true",
        json.dumps(request()).encode(),
        {"content-type": "application/json", "authorization": "Bearer t"},
    )
    with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
        assert resp.status == 200
        assert resp.read() == b"event: a\n\nevent: b\n\n"
    path, headers, body = Upstream.seen[0]
    assert path == "/v1/messages?beta=true"
    assert headers["host"] == trimproxy.UPSTREAM
    assert headers["authorization"] == "Bearer t"
    assert json.loads(body) == trimproxy.trim(request())


def test_an_unreachable_upstream_answers_502(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trimproxy, "connect", lambda: http.client.HTTPConnection("127.0.0.1", 9, timeout=2))
    base = trimproxy.serve({})["ANTHROPIC_BASE_URL"]
    req = urllib.request.Request(f"{base}/v1/messages", b"{}", {"content-type": "application/json"})  # noqa: S310
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(req, timeout=5)  # noqa: S310
    assert err.value.code == 502
