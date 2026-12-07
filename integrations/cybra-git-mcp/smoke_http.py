"""Verify real MCP HTTP handshake and read-only tool discovery."""
import asyncio
import sys
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async def check(url):
    async with streamablehttp_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            expected = {"node_status", "recent_commits", "workflow_status"}
            assert {t.name for t in tools} == expected
            assert all(t.annotations and t.annotations.readOnlyHint is True for t in tools)
            print("CYBRA Git: HTTP handshake and three read-only tools OK")

if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(check(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765/mcp"), timeout=20))
