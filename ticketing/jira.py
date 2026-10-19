import os
from pathlib import Path

import requests
from agents import function_tool

JIRA = "https://opentrons.atlassian.net"
EPIC_KEY = "RQA-6052"
SANDBOX = Path(__file__).resolve().parent.parent / "sandbox"
# (connect, read) seconds. The soak loop awaits the Jira agent, so a hung request stalls the robot.
TIMEOUT = (10, 120)


def _auth():
    return (os.environ["JIRA_EMAIL"], os.environ["JIRA_API_TOKEN"])


@function_tool
def create_jira_issue(summary: str, description: str) -> str:
    """Create a Jira Bug under epic RQA-6052. Returns the issue key and browse URL."""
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
