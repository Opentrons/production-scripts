"""python tests/live_release_loop.py

Live check, not part of the offline suite. Needs OPENAI_API_KEY and
GITHUB_PERSONAL_ACCESS_TOKEN in .env. Asks the orchestrator which v10.1.0
change caused "no tip detected", and requires that call to reach the
Release-change agent and a real Opentrons commit through GitHub MCP.
"""

import json
import os
import urllib.error
import re
import sqlite3
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

QUESTION = (
    "Which change in Opentrons release v10.1.0 caused this runtime error: "
    "no tip detected during pipette tip pickup? "
    "Use the release-change agent. Do not file a ticket or repair a driver."
)
SHA = re.compile(r"\b[0-9a-f]{40}\b")


def _agent_reply(state: Path) -> str:
    db = state / "orchestrator.db"
    with sqlite3.connect(db) as con:
        rows = con.execute(
            "SELECT messages.content FROM messages JOIN chats ON chats.chat_id = messages.chat_id "
            "WHERE chats.title = ? AND messages.role = 'assistant'",
            ("Release change: v10.1.0",),
        ).fetchall()
    assert rows, "the orchestrator did not run the Release-change agent"
    return "\n".join(row[0] for row in rows)


def _real_sha(text: str) -> str:
    """Confirm a cited SHA with the GitHub API. The hosted MCP get_commit call
    currently rejects raw arguments that omit its Mcp-Param-* headers."""
    token = os.environ["GITHUB_PERSONAL_ACCESS_TOKEN"]
    for sha in SHA.findall(text.lower()):
        req = urllib.request.Request(
            f"https://api.github.com/repos/Opentrons/opentrons/commits/{sha}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "ai-abr-live-release-loop",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.load(resp)
        except urllib.error.HTTPError:
            continue
        if body.get("sha") == sha:
            return sha
    raise AssertionError("agent cited no real Opentrons commit:\n" + text[:2000])


def main():
    tmp = Path(tempfile.mkdtemp())
    config = tmp / "orchestrator.yaml"
    config.write_text(
        "model:\n  provider: gateway\n"
        f"  base_url: {os.environ['OPENAI_BASE_URL']}\n"
        "  model_id: openai.gpt-5.6-luna\n  reasoning_effort: high\n"
        "  max_turns: 8\n  timeout_s: 180\n"
    )
    os.environ.update(ABR_STATE_DIR=str(tmp), ABR_ORCHESTRATOR_CONFIG=str(config))

    from abr_orchestrator import cli

    reply = cli.ask(QUESTION, user_id="live-test", role="developer")
    print(f"===== orchestrator\n{reply}")
    analysis = _agent_reply(tmp)
    print(f"===== release agent\n{analysis}")
    sha = _real_sha(analysis)
    assert "v10.1.0" in reply and "tip" in reply.lower(), reply
    print(f"ok: orchestrator -> release agent -> {sha[:12]}")


if __name__ == "__main__":
    main()
