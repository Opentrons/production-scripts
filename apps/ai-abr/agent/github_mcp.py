"""Official GitHub MCP connection for release-change investigations."""

from __future__ import annotations

import os

from agents.mcp import MCPServerStreamableHttp

from abr_runner.runner import _load_env

GITHUB_MCP_URL = "https://api.githubcopilot.com/mcp/"
READ_ONLY_TOOLS = [
    "get_commit",
    "get_file_contents",
    "get_latest_release",
    "get_release_by_tag",
    "get_tag",
    "list_commits",
    "list_releases",
    "list_tags",
    "search_code",
]


def server() -> MCPServerStreamableHttp:
    """Connect to GitHub's hosted MCP server without exposing the token to the agent sandbox."""
    _load_env()
    token = os.environ.get("GITHUB_PERSONAL_ACCESS_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_PERSONAL_ACCESS_TOKEN is not set")
    return MCPServerStreamableHttp(
        name="github",
        params={
            "url": GITHUB_MCP_URL,
            "headers": {"Authorization": f"Bearer {token}"},
            "timeout": 30,
        },
        cache_tools_list=True,
        max_retry_attempts=2,
        tool_filter={"allowed_tool_names": READ_ONLY_TOOLS},
    )
