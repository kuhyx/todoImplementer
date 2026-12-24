"""Send into a session of another device: the board hands the prompt over ssh and that device types it.

kuhy (2026-12-24): "every session on every device should be promptable from todoimplementer". A device's sessions
are mirrored here (`devices.py`), but its claudes, terminals and folders are there, so the send runs there too:
`ssh <host>` starts this module in the device's own checkout of the board, one JSON object goes in on stdin
(`{id, text, images: [{ext, data_b64}]}`), and one `result` object comes back on stdout. The device runs
`termsession.send`, so its sessions follow the rules of this PC's own: a paste, a takeover of an idle terminal,
or a resume in tmux. What the device refuses is relayed as it said it.

The host is the device's own name (`laptop-kuchynet` is `kuchynet`), and only one that `~/.ssh/config` lists: a
device with no such host stays "go on there" (`devices.send_reason`). The command is fixed; kuhy's text travels
on stdin and never meets a shell.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from todoimpl.newtask import noteimages, uploads

from . import devices
from .result import MutationResult, to_payload

if TYPE_CHECKING:
    from .parse import Session

# Measured to the laptop on mobile data (2026-12-24): the key exchange took 8.4 s, a whole refusal 7 to 45 s.
CONNECT_S: Final = 25  # ssh counts the key exchange too; a closed lid is named after this long
ANSWER_S: Final = 120.0  # the login, the device's scan, a claude that takes 15 s to stop, tmux
BYTES_PER_S: Final = 500_000  # attachments go up at least this fast
COMMAND: Final = "cd ~/src/todoImplementer/server && exec ../.venv/bin/python -m todoimpl.sessions.remote"
AWAIT_S: Final = 600.0  # an answer that is not here by then is not waited for
ANSWERED: Final = re.compile(rb'"stop_reason":\s*"end_turn"')
SENT: Final[dict[str, tuple[float, int]]] = {}  # session id: when a prompt went, the size of its mirror before
LOCK = threading.Lock()  # two sends into one session, one after the other: the second is a paste

# The device's own tmux server for these sessions. Its `todoimpl-tmux.service` starts only while that PC runs the
# board (failover), and a server of ours on that socket would keep the unit from starting then.
AWAY_SOCKET: Final = "todoimpl-away"
AWAY_UNIT: Final = "todoimpl-tmux-away"
START_S: Final = 5.0


def _refused(why: str, session_id: str, stderr: str = "") -> MutationResult:
    return MutationResult(ok=False, refused=True, summary=why, stderr=stderr or why, session=session_id)


def _payload(session_id: str, text: str, pictures: tuple[noteimages.Picture, ...]) -> bytes:
    images = [
        {"ext": p.ext, "data_b64": base64.b64encode(p.source if isinstance(p.source, bytes) else p.source.read_bytes()).decode()}
        for p in pictures
    ]
    return json.dumps({"id": session_id, "text": text, "images": images}).encode()


def _answer(done: subprocess.CompletedProcess[bytes], device: str, session_id: str) -> MutationResult:
    """Return the device's result, or why it gave none."""
    stderr = done.stderr.decode(errors="replace").strip()[-500:]
    if done.returncode == 255:  # ssh's own failure: nothing ran there
        return _refused(f"your {device} does not answer: is it on and online?", session_id, stderr)
    try:
        said: Any = json.loads(done.stdout.splitlines()[-1])
        ok, refused, summary = bool(said["ok"]), bool(said["refused"]), str(said["summary"])
    except (IndexError, KeyError, TypeError, ValueError):
        return MutationResult(False, False, f"Your {device} could not take the prompt.", stderr=stderr, session=session_id)
    summary = summary.replace("on the PC", f"on your {device}")
    return MutationResult(ok, refused, summary, stderr=str(said.get("stderr") or ""), session=session_id)


def send(session: Session, text: str, images: tuple[noteimages.Ref, ...] = ()) -> MutationResult:
    """Send `text` into a session of another device. Raises noteimages.ImageError on a bad image."""
    device, host = devices.of(session.path), devices.ssh_host(session.path)
    if device is None or host is None:
        return _refused(devices.reason(session.path) or "it is on this PC", session.id)
    pictures = noteimages.resolve(images, uploads.root())
    body = _payload(session.id, text, pictures)
    argv = ["ssh", "-T", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={CONNECT_S}", host, COMMAND]
    limit = CONNECT_S + ANSWER_S + len(body) / BYTES_PER_S
    with LOCK:
        size = Path(session.path).stat().st_size
        try:
            done = subprocess.run(argv, input=body, capture_output=True, timeout=limit, check=False)  # noqa: S603 - fixed argv
        except subprocess.TimeoutExpired:
            why = f"Your {device} gave no answer in {limit:.0f} s: look at the session before you send again."
            return MutationResult(False, False, why, session=session.id)
        except OSError as exc:
            return MutationResult(False, False, "Could not start ssh.", stderr=str(exc), session=session.id)
    result = _answer(done, device, session.id)
    if result.ok:
        SENT[session.id] = (time.monotonic(), size)
        noteimages.release(pictures)
    return result


def awaited(session_id: str, mirror: Path) -> bool:
    """Whether a prompt went to another device and the answer is not in the mirror yet: an open sheet reads on."""
    sent = SENT.get(session_id)
    if sent is None:
        return False
    at, size = sent
    if time.monotonic() - at < AWAIT_S:
        with mirror.open("rb") as lines:
            lines.seek(size)
            if ANSWERED.search(lines.read()) is None:
                return True
    SENT.pop(session_id, None)
    return False


def _away_server() -> None:
    """Use the board's tmux server when it runs on this device, else one of our own; start that when needed."""
    from todoimpl.term import host

    active = subprocess.run(  # noqa: S603 - fixed argv
        ["systemctl", "--user", "is-active", "--quiet", host.UNIT],  # noqa: S607
        capture_output=True, timeout=host.TIMEOUT, check=False,
    )  # fmt: skip
    if active.returncode == 0:
        return
    host.SOCKET = AWAY_SOCKET
    if host.run("list-sessions").returncode == 0:
        return
    home = Path.home()
    conf = Path(__file__).resolve().parents[3] / "deploy" / "todoimpl-tmux.conf"
    done = subprocess.run(  # noqa: S603 - fixed argv; a unit, as a server in the ssh login would have its env
        [
            "systemd-run", "--user", "--quiet", "--collect", f"--unit={AWAY_UNIT}", "--slice=todoimpl.slice",
            "--property=OOMPolicy=continue", f"--working-directory={home}",
            f"--setenv=PATH={os.environ['PATH']}",
            "--property=UnsetEnvironment=DISPLAY WAYLAND_DISPLAY",
            "tmux", "-D", "-L", AWAY_SOCKET, "-f", str(conf),
        ],
        capture_output=True, text=True, timeout=host.TIMEOUT, check=False,
    )  # fmt: skip
    end = time.monotonic() + START_S
    while host.run("list-sessions").returncode != 0:
        if done.returncode != 0 or time.monotonic() > end:
            msg = f"its tmux server did not start: {done.stderr.strip()[:300]}"
            raise RuntimeError(msg)
        time.sleep(0.05)


def take(body: bytes) -> MutationResult:
    """Type the prompt the board sent into this device's session."""
    from . import phoneturn, termsession

    try:
        said: Any = json.loads(body)
        session_id, text = str(said["id"]), str(said["text"])
        pictures = [noteimages.Picture(str(i["ext"]), base64.b64decode(i["data_b64"])) for i in said["images"]]
    except (KeyError, TypeError, ValueError, binascii.Error) as exc:
        return MutationResult.failure("The device did not understand the board.", f"{type(exc).__name__}: {exc}")
    folder = phoneturn.run_dir_of(session_id) / "inbox"
    legend = noteimages.legend(noteimages.write(pictures, folder, f"{time.time_ns() // 1_000_000}-"))
    # As the board's unit has it: an ssh login's PATH lacks claude, and tmux gives a pane the PATH of who asks for it.
    os.environ["PATH"] = f"{Path.home()}/.local/bin:/usr/local/bin:/usr/bin"
    try:
        _away_server()
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        return MutationResult.failure("The device could not start its tmux server.", str(exc))
    os.environ["TODOIMPL_SSH_CONFIG"] = os.devnull  # the send ends here: a mirror of a session is not passed on again
    return termsession.send(session_id, f"{text}\n\n{legend}" if legend else text)


def main() -> int:
    """Read the board's request on stdin and print the result, the last line of stdout."""
    print(json.dumps(to_payload(take(sys.stdin.buffer.read()))), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
