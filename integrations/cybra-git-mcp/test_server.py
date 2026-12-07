import unittest
from unittest.mock import patch
import asyncio
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import server

class PublicTools(unittest.TestCase):
    @patch("server.get_json")
    def test_node(self, get):
        get.return_value = {"private": False, "full_name": server.REPO, "secret": "omit"}
        result = server.node_status()
        self.assertEqual(result["full_name"], server.REPO)
        self.assertNotIn("secret", result)
        get.assert_called_once_with("")
    @patch("server.get_json", return_value={"private": True})
    def test_private_rejected(self, get):
        with self.assertRaises(RuntimeError):
            server.node_status()
    @patch("server.get_json")
    def test_commits(self, get):
        get.return_value = [{"sha": "abc", "html_url": "https://github.com/example", "email": "omit"}] * 12
        self.assertEqual(len(server.recent_commits()), 10)
        self.assertNotIn("email", server.recent_commits()[0])
        get.assert_called_with("/commits?per_page=10")
    @patch("server.get_json")
    def test_runs(self, get):
        get.return_value = {"workflow_runs": [{"id": 1, "status": "completed", "conclusion": "failure", "logs": "omit"}]}
        row = server.workflow_status()[0]
        self.assertEqual(row["conclusion"], "failure")
        self.assertNotIn("logs", row)
    def test_endpoint_allowlist(self):
        with self.assertRaises(ValueError):
            server.get_json("https://example.invalid")
    def test_mcp_discovery(self):
        async def check():
            params = StdioServerParameters(command=sys.executable,
                args=[str(Path(__file__).with_name("server.py"))],
                env={"CYBRA_MCP_TRANSPORT": "stdio"})
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = (await session.list_tools()).tools
                    self.assertEqual({t.name for t in tools}, {"node_status", "recent_commits", "workflow_status"})
                    self.assertTrue(all(t.annotations.readOnlyHint for t in tools))
        asyncio.run(asyncio.wait_for(check(), timeout=20))

if __name__ == "__main__":
    unittest.main()
