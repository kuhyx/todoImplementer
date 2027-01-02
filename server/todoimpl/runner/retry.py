"""Auto retry of a turn that died for a reason kuhy cannot fix: offline, API 5xx, overloaded, or a crash."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:

    from todoimpl.board.state import RunState

PAUSED = "paused_retry"
DEFAULT_BACKOFF = (60.0, 120.0, 300.0, 600.0)  # 1, 2, 5, 10 min, then the long wait: 30 min, forever
DEFAULT_LONG_WAIT = 1800.0
BACKOFF = DEFAULT_BACKOFF
LONG_WAIT = DEFAULT_LONG_WAIT
SHOWN = 120
# A free model's provider resting its key ("All credentials ... are cooling down (reset after 3s)", 429): it
# passes, so it waits on the ladder like a 5xx, bounded the same way, never spending the crash budget (T2628).
# A gateway member whose login expired answers 401 until the gateway's next health tick leaves it out of the
# combo: the gateway's fault, not the task's, so it waits the same way (T2629). So does a member the gateway
# rests for minutes, e.g. one whose model its provider took away (T2670).
FREE_BUSY = (
    r"free model error:[^\n]*(?:cooling down|too many requests|rate[- ]?limit|\b429\b"
    r"|temporarily unavailable|reset after \d+\s*[smh]"  # T2670: '404 ... does not exist. (reset after 2m)'
    r"|\b401\b|authentication (?:expired|token is invalid)|reconnect in the dashboard)"
)
TRANSIENT = re.compile(
    r"ENOTFOUND|EAI_AGAIN|ECONNRESET|ECONNREFUSED|ECONNABORTED|ETIMEDOUT|ENETUNREACH|EHOSTUNREACH|EPIPE"
    r"|getaddrinfo"
    r"|network"
    r"|offline"
    r"|socket hang up"
    r"|fetch failed"
    r"|(?:request|connection|socket|network)\s+timed out"
    r"|overloaded"
    r"|API Error:?\s+(?:5\d\d\b|connection|unable to connect|request timed out|overloaded)"
    r"|unable to connect"
    r"|connection (?:error|reset|refused|closed|lost)"
    r"|cannot reach MCP"
    r"|todo MCP not answering"
    r"|(?:status|http|error|code)\D{0,12}\b5\d\d\b"
    rf"|{FREE_BUSY}",
    re.IGNORECASE,
)


class RetryLaterError(Exception):
    """The turn failed in a way that may pass; args are (run the stage again at this epoch, why).

    `kind` says why the run rests, for the page's reason icon: network, gateway, killed, crash, todo, turn.
    """

    def __init__(self, until: float, why: str, kind: str = "turn") -> None:  # noqa: D107
        super().__init__(until, why)
        self.until, self.why, self.kind = until, why, kind


def is_transient(text: str) -> bool:
    """Return True when the failure text reads like network, DNS, 5xx or overload."""
    return TRANSIENT.search(text) is not None


def delay(attempt: int) -> float:
    """Seconds before retry number `attempt` (0-based): 1, 2, 5, 10 min, then every 30 min forever."""
    return BACKOFF[attempt] if attempt < len(BACKOFF) else LONG_WAIT


def later(st: RunState, now: float, reason: str, kind: str = "turn") -> RetryLaterError:
    """Count one more attempt and return the retry that waits the next backoff step."""
    attempts = int(st.extra.get("retries", 0))
    st.extra["retries"] = attempts + 1
    return RetryLaterError(now + delay(attempts), reason[:SHOWN], kind)


def pause(st: RunState, until: float, reason: str, kind: str = "turn") -> None:
    """Rest the run in paused_retry; state.json keeps the stage to rerun and when (the caller saves)."""
    if st.stage not in (PAUSED, "paused_limit"):
        st.extra["resume_stage"] = st.stage
    st.extra["retry_reason"] = reason
    st.extra["retry_kind"] = kind
    st.resume_at = until
    st.stage = PAUSED
