"""`/api/tokens` answered by the Dart program `token_api` (packages/token_store) when it is built.

Without the program, on the Python side (`~/.config/todoimplementer/python_side`) or when the program fails, the
Python router answers. Both read the same store and give the same answer. The program is looked up on every
request: a deploy builds it behind the running server.
"""

from __future__ import annotations

import json
import logging
import subprocess
from http import HTTPStatus
from pathlib import Path
from typing import Any

import todoimpl
from todoimpl.tokens_api import paths, router

PROGRAM = ".local/lib/todoimplementer/token_store/bundle/bin/token_api"
SIDE = ".config/todoimplementer/python_side"
LIMIT_S = 60.0  # the slowest answer takes about a second
SERVER = Path(todoimpl.__file__).parent

log = logging.getLogger("todoimpl.http")


def _ask(program: Path, path: str, query: str) -> router.Response:
    done = subprocess.run(
        [str(program), "--server", str(SERVER), "--", path, query],
        capture_output=True,
        timeout=LIMIT_S,
        check=True,
    )
    found = json.loads(done.stdout)
    return HTTPStatus(found["status"]), found["body"]


def handle(path: str, query: str) -> tuple[HTTPStatus, dict[str, Any]]:
    """Answer one GET under `/api/tokens`."""
    program = paths.user_path(PROGRAM)
    if program.exists() and not paths.user_path(SIDE).exists():
        try:
            return _ask(program, path, query)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
            said = getattr(exc, "stderr", None) or b""
            log.warning(
                "token_api failed, Python answers: %s %s", exc, said[-500:].decode("utf-8", "replace")
            )
    return router.handle(path, query)
