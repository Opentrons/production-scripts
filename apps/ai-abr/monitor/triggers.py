"""Which run events deserve a saved clip."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from monitor.settings import ERROR_STATUSES, ClipSettings


@dataclass
class RunState:
    """What this watcher has already reported for the run it is following."""

    run_id: str
    reported_error_ids: set[str] = field(default_factory=set)
    recovery_reported: bool = False
    failed_reported: bool = False
    in_recovery: bool = False
    last_clip_ts: float | None = None
    finished: bool = False


def seed_state(run: dict[str, Any], *, startup: bool) -> RunState:
    """On the first poll, remember errors already on the robot so they do not save an empty clip."""
    status = str(run.get("status") or "")
    existing = {error.get("id") for error in run.get("errors") or [] if error.get("id")}
    return RunState(
        run_id=str(run.get("id") or ""),
        reported_error_ids=existing if startup else set(),
        recovery_reported=status in ERROR_STATUSES if startup else False,
        in_recovery=status in ERROR_STATUSES,
        failed_reported=status == "failed" if startup else False,
    )


def _detail(error: dict[str, Any]) -> str | None:
    """The human-readable text on a robot command error."""
    detail = error.get("detail") or error.get("errorType")
    return str(detail) if detail else None


def next_trigger(
    run: dict[str, Any], state: RunState, settings: ClipSettings, now: float
) -> tuple[str, str | None] | None:
    """The next clip-worthy event, or None when this poll should stay quiet."""
    if state.finished:
        return None
    if state.last_clip_ts is not None and now - state.last_clip_ts < settings.cooldown_seconds:
        return None
    status = str(run.get("status") or "")
    errors = [error for error in (run.get("errors") or []) if isinstance(error, dict)]
    fresh = [error for error in errors if error.get("id") not in state.reported_error_ids]
    if settings.on_command_error and fresh:
        return "command_error", _detail(fresh[0])
    if settings.on_error_recovery and status in ERROR_STATUSES and not state.recovery_reported:
        return "error_recovery", None
    if settings.on_failed and status == "failed" and not state.failed_reported:
        return "run_failed", _detail(errors[0]) if errors else None
    return None
