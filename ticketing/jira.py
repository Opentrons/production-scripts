import os
import re
from pathlib import Path

import requests
from agents import function_tool

JIRA = "https://opentrons.atlassian.net"
EPIC_KEY = "RQA-6052"
SANDBOX = Path(__file__).resolve().parent.parent / "sandbox"
# (connect, read) seconds. The soak loop awaits the Jira agent, so a hung request stalls the robot.
TIMEOUT = (10, 120)
_KEY = re.compile(r"^RQA-\d+$")
_ROBOT = re.compile(r"(?m)^[ \t>*-]*Robot:\s*(.+)$")


def _auth():
    return (os.environ["JIRA_EMAIL"], os.environ["JIRA_API_TOKEN"])


def _summary_jql(error: str) -> str:
    phrase = re.sub(r'[\[\]"\\]', " ", error or "")
    phrase = re.sub(r"\s+", " ", phrase).strip()[:80]
    if not phrase:
        return ""
    return (
        f'project = RQA AND issuetype = Bug AND parent = {EPIC_KEY} '
        f'AND summary ~ "{phrase}" ORDER BY updated DESC'
    )


def _format_matches(payload: dict) -> str:
    lines = []
    for issue in (payload.get("issues") or [])[:8]:
        fields = issue.get("fields") or {}
        status = (fields.get("status") or {}).get("name") or "unknown"
        summary = " ".join(str(fields.get("summary") or "").split())
        key = issue.get("key") or ""
        if key:
            lines.append(f"{key} | {status} | {summary}")
    return "\n".join(lines) if lines else "none"


def _robot_on_ticket(description: str) -> str:
    match = _ROBOT.search(description or "")
    return " ".join(match.group(1).split())[:80] if match else ""


def _seen_again_text(robot: str, description: str) -> str:
    name = " ".join(robot.split())[:80]
    existing = _robot_on_ticket(description)
    text = f"Seen again on robot {name}."
    if existing and existing.casefold() != name.casefold():
        text += f" Also seen on another robot ({existing})."
    return text


@function_tool
def search_similar_issues(error: str) -> str:
    """Find RQA Bugs under epic RQA-6052 whose summary contains this error kind or code.

    Pass the error kind or code only, not the robot and not command arguments.
    The same bug on a different robot still matches. Returns up to 8 lines of
    `KEY | status | summary`, or `none`.
    """
    jql = _summary_jql(error)
    if not jql:
        return "need an error kind or code"
    r = requests.post(
        f"{JIRA}/rest/api/3/search/jql",
        auth=_auth(),
        json={"jql": jql, "maxResults": 8, "fields": ["summary", "status"]},
        timeout=TIMEOUT,
    )
    if not r.ok:
        return f"{r.status_code} {r.text[:500]}"
    return _format_matches(r.json())


@function_tool
def comment_seen_again(issue_key: str, robot: str) -> str:
    """Comment that this same bug was seen again on `robot`. Do not create a ticket after this.

    Same bug on a different robot still uses this. The comment names the robot
    and, when the ticket names a different one, says it was also seen there.
    Returns the issue key and browse URL.
    """
    key = (issue_key or "").strip()
    if not _KEY.fullmatch(key):
        return "refused: issue key must look like RQA-123"
    name = " ".join((robot or "").split())[:80]
    if not name:
        return "need a robot name"
    got = requests.get(
        f"{JIRA}/rest/api/2/issue/{key}",
        auth=_auth(),
        params={"fields": "description"},
        timeout=TIMEOUT,
    )
    description = ""
    if got.ok:
        raw = (got.json().get("fields") or {}).get("description") or ""
        description = raw if isinstance(raw, str) else ""
    r = requests.post(
        f"{JIRA}/rest/api/2/issue/{key}/comment",
        auth=_auth(),
        json={"body": _seen_again_text(name, description)},
        timeout=TIMEOUT,
    )
    if not r.ok:
        return f"{r.status_code} {r.text}"
    return f"{key} {JIRA}/browse/{key}"


@function_tool
def create_jira_issue(summary: str, description: str) -> str:
    """Create a Jira Bug under epic RQA-6052 when search_similar_issues found no match. Returns the issue key and browse URL."""
    r = requests.post(
        f"{JIRA}/rest/api/2/issue",
        auth=_auth(),
        json={
            "fields": {
                "project": {"key": "RQA"},
                "summary": summary,
                "issuetype": {"name": "Bug"},
                "description": description,
                "parent": {"key": EPIC_KEY},
                "customfield_10014": EPIC_KEY,
            }
        },
        timeout=TIMEOUT,
    )
    if not r.ok:
        return f"{r.status_code} {r.text}"
    key = r.json()["key"]
    return f"{key} {JIRA}/browse/{key}"


def attach_jira_file_in(root: Path):
    """attach_jira_file bound to one agent's sandbox root, so parallel agents attach their own files."""

    @function_tool
    def attach_jira_file(issue_key: str, path: str) -> str:
        """Attach a sandbox file to a Jira issue. Path is relative to the sandbox root."""
        base = Path(root).resolve()
        file_path = (base / path).resolve()
        if not file_path.is_relative_to(base):
            return f"refused: {path} is outside the sandbox root"
        if not file_path.is_file():
            return f"not found: {path}"
        with open(file_path, "rb") as f:
            r = requests.post(
                f"{JIRA}/rest/api/3/issue/{issue_key}/attachments",
                auth=_auth(),
                headers={"X-Atlassian-Token": "no-check"},
                files={"file": (file_path.name, f)},
                timeout=TIMEOUT,
            )
        return "ok" if r.ok else f"{r.status_code} {r.text}"

    return attach_jira_file


attach_jira_file = attach_jira_file_in(SANDBOX)
