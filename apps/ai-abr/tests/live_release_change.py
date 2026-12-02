"""python tests/live_release_change.py

Live check, not part of the offline suite. Put GITHUB_PERSONAL_ACCESS_TOKEN in
.env or the environment. Confirms the hosted GitHub MCP server exposes only the
read-only tools and can read an Opentrons/opentrons release and its commits.
"""

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OWNER = "Opentrons"
REPO = "opentrons"


def _text(result) -> str:
    return "".join(getattr(part, "text", "") or "" for part in result.content or [])


def _payload(result):
    if result.is_error:
        raise AssertionError(_text(result) or result)
    if result.structured_content:
        return result.structured_content
    return json.loads(_text(result))


async def _check():
    from agent.github_mcp import READ_ONLY_TOOLS, server

    repo = {"owner": OWNER, "repo": REPO}
    async with server() as mcp:
        names = sorted(tool.name for tool in await mcp.list_tools())
        assert names == sorted(READ_ONLY_TOOLS), names

        latest = _payload(await mcp.call_tool("get_latest_release", repo))
        tag = latest["tag_name"]
        assert tag and f"/{OWNER}/{REPO}/" in latest.get("html_url", "")

        by_tag = _payload(await mcp.call_tool("get_release_by_tag", {**repo, "tag": tag}))
        assert by_tag["tag_name"] == tag

        commits = _payload(await mcp.call_tool("list_commits", {**repo, "sha": tag, "perPage": 1}))
        assert isinstance(commits, list) and commits, commits
        sha = commits[0]["sha"]
        assert len(sha) >= 7

        commit = _payload(await mcp.call_tool("get_commit", {**repo, "sha": sha, "detail": "stats"}))
        assert commit["sha"] == sha
        assert commit.get("files") is not None or commit.get("stats") is not None
        print(f"ok: {tag} {sha[:12]} via {len(names)} read-only tools")


if __name__ == "__main__":
    asyncio.run(_check())
