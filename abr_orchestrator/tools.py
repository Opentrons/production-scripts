"""Registry tools. Role is a context var checked inside each mutating call."""

from __future__ import annotations

import contextvars
import json
from pathlib import Path

from agents import function_tool

import abr_runner
from abr_orchestrator import adapters
from abr_runner.runner import _ip, _state

_ROLES = ("manager", "developer", "operator", "admin")
_role: contextvars.ContextVar[str] = contextvars.ContextVar("abr_role", default="manager")
_MORE = "\n\u2026 more available"


def set_role(role: str) -> None:
    if role not in _ROLES:
        raise ValueError(role)
    _role.set(role)


def _allow(*roles: str) -> None:
    if _role.get() not in roles:
        raise PermissionError(_role.get())


def _clip(value):
    if isinstance(value, str):
        return value[:1500] + _MORE if len(value) > 1500 else value
    if isinstance(value, list):
        return [_clip(item) for item in value[:20]]
    if isinstance(value, dict):
        return {key: _clip(item) for key, item in value.items()}
    return value


def _json(value) -> str:
    return json.dumps(_clip(value), separators=(",", ":"))


def _robot(run_id: str) -> str:
    return _ip(abr_runner.get_run(_state(), run_id)["tags"]) or ""


def list_scripts() -> str:
    """List registered scripts."""
    return _json(abr_runner.list_scripts(_state()))


def start_run(script_id: str, reason: str, params_json: str = "{}") -> str:
    """Enqueue a script. Does not execute it."""
    _allow("developer", "operator", "admin")
    run_id = abr_runner.enqueue(
        _state(),
        script_id,
        json.loads(params_json or "{}"),
        requested_by=_role.get(),
        reason=reason,
    )
    return _json({"run_id": run_id})


def cancel_run(run_id: str, reason: str) -> str:
    """Cancel a queued or running run."""
    _allow("operator", "admin")
    abr_runner.request_cancel(_state(), run_id, requested_by=f"{_role.get()}: {reason}")
    return _json({"run_id": run_id, "status": abr_runner.get_run(_state(), run_id)["status"]})


def get_run(run_id: str) -> str:
    """Fetch one run."""
    return _json(abr_runner.get_run(_state(), run_id))


def query_runs(script_id: str = "", status: str = "", since: str = "") -> str:
    """Query runs."""
    return _json(abr_runner.query_runs(_state(), script_id, status, since))


def compare_runs(run_ids: str) -> str:
    """Compare metrics for comma-separated run ids."""
    ids = [part.strip() for part in run_ids.split(",") if part.strip()]
    return _json(abr_runner.get_metrics(_state(), ids[:20]))


def metric_trend(script_id: str, metric: str, since: str) -> str:
    """Daily average of one metric."""
    return _json(abr_runner.metric_trend(_state(), script_id, metric, since))


def find_similar_failures(run_id: str = "", error_signature: str = "") -> str:
    """Find runs with the same error signature."""
    sig = error_signature
    if not sig and run_id:
        sig = abr_runner.get_run(_state(), run_id).get("error_signature") or ""
    rows = abr_runner.find_by_error_signature(_state(), sig) if sig else []
    return _json(rows)


def read_summary(run_id: str) -> str:
    """Read summary_path when that file exists."""
    path = abr_runner.get_run(_state(), run_id).get("summary_path")
    text = Path(path).read_text() if path and Path(path).is_file() else None
    return _json({"summary": text})


def summarize(run_id: str, audience: str = "") -> str:
    """Run the summary agent."""
    del audience  # ponytail: summary agent has no audience; persona skills reshape later
    text = adapters.run_summary(_robot(run_id))
    if not isinstance(text, str) or not text.strip():
        text = None
    return _json({"summary": text})


def file_ticket(run_id: str, notes: str = "") -> str:
    """File a Jira ticket for a run."""
    _allow("developer", "operator", "admin")
    text = adapters.run_jira(_robot(run_id), notes)
    if not isinstance(text, str) or not text.strip():
        text = None
    return _json({"ticket": text})


def list_schedules() -> str:
    """List schedules."""
    return _json(abr_runner.list_schedules(_state()))


_HIDDEN = {
    "manager": {"start_run", "cancel_run", "file_ticket"},
    "developer": {"cancel_run"},
}
_ALL = [
    function_tool(list_scripts),
    function_tool(start_run),
    function_tool(cancel_run, needs_approval=True),
    function_tool(get_run),
    function_tool(query_runs),
    function_tool(compare_runs),
    function_tool(metric_trend),
    function_tool(find_similar_failures),
    function_tool(read_summary),
    function_tool(summarize),
    function_tool(file_ticket, needs_approval=True),
    function_tool(list_schedules),
]


def tools_for(role: str) -> list:
    if role not in _ROLES:
        raise ValueError(role)
    hidden = _HIDDEN.get(role, ())
    return [tool for tool in _ALL if tool.name not in hidden]
