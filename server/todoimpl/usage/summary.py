"""GET /api/usage: per-task cost, plan windows and limit state (contracts/usage.schema.json)."""

from __future__ import annotations

import time
from datetime import datetime
from typing import TYPE_CHECKING, Any

from todoimpl.credits import route
from todoimpl.runner.oneshot import spend as oneshot_spend
from todoimpl.sessions import devices
from todoimpl.usage import forecast, history, hold, oauth
from todoimpl.usage.autonomy import autonomy_summary
from todoimpl.usage.cost import session_costs
from todoimpl.usage.events import iter_events, keep, per_file, restore, stream_files
from todoimpl.usage.limits import limit_state

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

WINDOWS = ("five_hour", "seven_day")
PROBE_FRESH = 900.0  # a plan probe younger than this beats whatever the streams last said


def _window(raw: object) -> dict[str, Any] | None:
    """Contract window from a unifiedWindows entry (or top-level info); None when incomplete."""
    if not isinstance(raw, dict):
        return None
    used, resets, status = raw.get("utilization"), raw.get("resetsAt"), raw.get("status")
    if not (isinstance(used, int | float) and isinstance(resets, int | float) and isinstance(status, str)):
        return None
    return {"utilization": float(used), "resets_at": float(resets), "status": status}


def _fold_rate_limits(streams: list[Path]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Latest known value per window and for overage, newest stream (by mtime) first.

    Events omit parts of the picture, so each window keeps its own latest valid value; once each has one, the
    older streams have nothing to add and are not looked at.
    """
    windows: dict[str, Any] = dict.fromkeys(WINDOWS)
    status: str | None = None
    using: bool | None = None
    for stream in sorted(streams, key=lambda p: (p.stat().st_mtime, p.name), reverse=True):
        file_windows, file_status, file_using = per_file("rate", stream, _file_rate_limits)
        for key in WINDOWS:
            windows[key] = windows[key] or file_windows[key]
        status = file_status if status is None else status
        using = file_using if using is None else using
        if all(windows.values()) and status is not None and using is not None:
            break
    return windows, {"status": "unknown" if status is None else status, "using": bool(using)}


def _file_rate_limits(stream: Path) -> tuple[dict[str, Any], str | None, bool | None]:
    """Return what one stream last said: latest valid value per window, overage status and overage use."""
    windows: dict[str, Any] = dict.fromkeys(WINDOWS)
    status: str | None = None
    using: bool | None = None
    for event in iter_events(stream, b'"rate_limit_info"'):
        info = event.get("rate_limit_info")
        if event.get("type") != "rate_limit_event" or not isinstance(info, dict):
            continue
        unified = info.get("unifiedWindows")
        for key in WINDOWS:
            raw = unified.get(key) if isinstance(unified, dict) else None
            if raw is None and info.get("rateLimitType") == key:
                raw = info
            windows[key] = _window(raw) or windows[key]
        if isinstance(info.get("overageStatus"), str):
            status = info["overageStatus"]
        if isinstance(info.get("isUsingOverage"), bool):
            using = info["isUsingOverage"]
    return windows, status, using


def _live_windows(root: Path, folded: dict[str, Any], now: float) -> dict[str, Any]:
    """Return the plan's own report when fresh, else the streams' windows that have not yet reset."""
    probe = oauth.load(root)
    if probe is not None and 0 <= now - probe.at <= PROBE_FRESH:
        return {
            key: {
                "utilization": win.utilization,
                "resets_at": win.resets_at,
                "status": "rejected" if win.utilization >= 1 else "allowed",
            }
            if (win := getattr(probe, key))
            else None
            for key in WINDOWS
        }
    return {key: w if w is not None and w["resets_at"] > now else None for key, w in folded.items()}


def _forecast(root: Path, week: dict[str, Any] | None, now: float) -> dict[str, Any] | None:
    """Return where the weekly window goes until its reset (`usage/forecast.py`)."""
    if week is None:
        return None
    busy = sum(state == "busy" for state in devices.running().values())
    return forecast.forecast(history.load(root), week["resets_at"], now, busy, history.typical_busy(root))


def usage_summary(
    root: Path, now: float | None = None, titles: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """Everything the usage strip and the autonomy tab need.

    Result events carry no timestamp, so a session's cost counts as "today" when
    its newest stream file was last written today (local time). `titles` maps item id to the note
    title (the run dir does not store it); unknown ids show the id.
    """
    now = time.time() if now is None else now
    restore(root)
    today = datetime.fromtimestamp(now).astimezone().date()
    per_task: list[dict[str, Any]] = []
    all_streams: list[Path] = []
    today_usd = 0.0
    for run_dir in sorted(root.glob("*/")):
        streams = stream_files(run_dir)
        if not streams:
            continue
        all_streams += streams
        costs = session_costs(streams)
        today_usd += sum(c for c, m in costs if datetime.fromtimestamp(m).astimezone().date() == today)
        per_task.append(
            {
                "id": run_dir.name,
                "title": (titles or {}).get(run_dir.name, run_dir.name),
                "cost_usd": sum(c for c, _ in costs),
            }
        )
    per_task.sort(key=lambda t: (-t["cost_usd"], t["id"]))
    midnight = datetime.combine(today, datetime.min.time()).astimezone().timestamp()
    oneshot = oneshot_spend(root, 0.0)  # Haiku one-shots (merge classifier, lesson drafts) belong to no task
    today_usd += oneshot_spend(root, midnight)
    folded, overage = _fold_rate_limits(all_streams)
    keep(root)
    windows = _live_windows(root, folded, now)
    limit = limit_state(root)
    active = limit.active(now)
    return {
        "generated_at": now,
        **windows,
        "week_history": history.this_week(root, windows["seven_day"]),
        "week_forecast": _forecast(root, windows["seven_day"], now),
        "autonomy": autonomy_summary(root),
        "overage": overage,
        "limit": {
            "active": active,
            "until": limit.until if active else None,
            "credits": route.view(root, now),
            "weekly_hold": hold.level(root, now),
            "weekly_used": hold.used(root, now),
            "weekly_allowance": hold.allowance(root, now),
        },
        "cost": {
            "today_usd": today_usd,
            "total_usd": sum(t["cost_usd"] for t in per_task) + oneshot,
            "per_task": per_task,
            **({"oneshot_usd": oneshot} if oneshot else {}),
        },
    }
