#!/usr/bin/env python3
"""Night-lockdown drill for the card sessions (DOCS-term.md): losing the GUI must not end a session.

On the board's own tmux server (todoimpl-tmux.service) it starts a throwaway session. Its shell
appends a line every 0.5 s (a stand-in for a growing transcript) and logs what is typed into it. A client
attaches from a throwaway `systemd-run --user --scope` unit, as a Terminator window would from the X session.
The drill stops that scope (what lightdm going away does to the GUI), then checks that:
- the attached client is gone,
- the session and its shell still run, and the stand-in transcript still grows,
- a board Send (term/keys.send) still goes in.
It kills its session on the way out. No real lockdown, no claude turn and no card is needed.

Run: `PYTHONPATH=server python3 scripts/term_lockdown_drill.py` (exit 0 = pass).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from todoimpl.term import host, keys


def _until(what: str, cond: object, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while not cond():  # type: ignore[operator]
        if time.monotonic() > deadline:
            msg = f"drill failed: timed out waiting for {what}"
            raise SystemExit(msg)
        time.sleep(0.2)


def _clients(card: str) -> list[str]:
    done = host.run("list-clients", "-t", f"={host.name(card)}", "-F", "#{client_pid}")
    return done.stdout.split()


def _bin(tool: str) -> str:
    path = shutil.which(tool)
    if path is None:
        msg = f"drill needs {tool}"
        raise SystemExit(msg)
    return path


def _stop(scope: str) -> None:
    subprocess.run([_bin("systemctl"), "--user", "stop", f"{scope}.scope"], check=False, capture_output=True)  # noqa: S603


def main() -> int:
    """Run the drill; print each check; exit non-zero on the first failure."""
    card = f"drill-{uuid.uuid4().hex[:6]}"
    scope = f"todoimpl-drill-gui-{uuid.uuid4().hex[:6]}"
    with tempfile.TemporaryDirectory(prefix="ti-drill-") as tmp:
        work = Path(tmp)
        beat, typed = work / "beat.log", work / "typed.log"
        ticker = f"(while :; do date +%s.%N >> {beat}; sleep 0.5; done) &"
        line = f'{ticker} while read -r l; do echo "$l" >> {typed}; done'
        host.ensure_server()
        host.start(card, work, work, line)
        client: subprocess.Popen[bytes] | None = None
        try:
            _until("the session", lambda: host.alive(card))
            attach = host.attach_command(card)
            # stdin stays open: at EOF `script` would type Ctrl-D into the pane, which no real terminal does.
            client = subprocess.Popen(  # noqa: S603 - fixed argv
                [_bin("systemd-run"), "--user", "--scope", "--quiet", f"--unit={scope}",
                 _bin("script"), "-qfc", attach, "/dev/null"],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )  # fmt: skip
            _until("the GUI client to attach", lambda: _clients(card) != [])
            print(f"ok: a client attached from {scope}.scope")
            _stop(scope)
            _until("the GUI client to go", lambda: _clients(card) == [])
            print("ok: stopping the GUI scope ended only the client")
            if not host.alive(card):
                print("FAIL: the session died with the GUI")
                return 1
            size = beat.stat().st_size
            _until("the stand-in transcript to grow", lambda: beat.stat().st_size > size, timeout=5)
            print("ok: the session runs on and its transcript grows")
            keys.send(card, "sent after the GUI went")
            _until("the Send", lambda: typed.is_file() and "sent after the GUI went" in typed.read_text())
            print("ok: a board Send still goes in")
        finally:
            host.kill(card)
            _stop(scope)
            if client is not None and client.stdin is not None:
                client.stdin.close()
    print("drill passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
