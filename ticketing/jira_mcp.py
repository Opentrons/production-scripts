from agents.mcp import MCPServerStreamableHttp

atlassian = MCPServerStreamableHttp(
    name="atlassian",
    params={
        "url": "https://mcp.atlassian.com/v1/mcp",
        "headers": {
            "Authorization": f"Bearer {os.getenv('ATLASSIAN_MCP_TOKEN')}",
        },
    },
    cache_tools_list=True,
)

await atlassian.connect()