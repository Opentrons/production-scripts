import os
from pathlib import Path

import requests
from agents import function_tool

JIRA = "https://opentrons.atlassian.net"
EPIC_KEY = "RQA-6052"
SANDBOX = Path(__file__).resolve().parent.parent / "sandbox"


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
        file_path = Path(path)
        if not file_path.is_absolute():
            file_path = root / path
        with open(file_path, "rb") as f:
            r = requests.post(
                f"{JIRA}/rest/api/3/issue/{issue_key}/attachments",
                auth=_auth(),
                headers={"X-Atlassian-Token": "no-check"},
                files={"file": (file_path.name, f)},
            )
        return "ok" if r.ok else f"{r.status_code} {r.text}"

    return attach_jira_file


attach_jira_file = attach_jira_file_in(SANDBOX)
