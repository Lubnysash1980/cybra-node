"""Read-only CYBRA Node MCP server. No credentials or arbitrary URLs."""
import os
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
import json
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

REPO = "Lubnysash1980/cybra-node"
BASE = "https://api.github.com/repos/" + REPO
MAX_BYTES = 2_000_000
mcp = FastMCP("CYBRA Git", host="127.0.0.1", port=8765,
              stateless_http=True, json_response=True)
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                       idempotentHint=True, openWorldHint=True)

def get_json(path):
    # Only the fixed paths below may be fetched. Never use a GitHub token.
    if path not in ("", "/commits?per_page=10", "/actions/runs?per_page=10"):
        raise ValueError("Unsupported GitHub endpoint")
    request = Request(BASE + path, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "CYBRA-Git-MCP",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urlopen(request, timeout=10) as response:
            data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError("GitHub response too large")
            return json.loads(data)
    except (HTTPError, URLError, TimeoutError) as exc:
        raise RuntimeError("Public GitHub API unavailable or rate limited") from exc

@mcp.tool(annotations=READ)
def node_status() -> dict:
    """Get public CYBRA Node repository metadata."""
    d = get_json("")
    if d.get("private") is not False:
        raise RuntimeError("Only public repositories are supported")
    return {k: d.get(k) for k in ("full_name", "html_url", "default_branch", "archived", "pushed_at", "open_issues_count")}

@mcp.tool(annotations=READ)
def recent_commits() -> list[dict]:
    """Get ten recent public commit identifiers and links; omit author and email."""
    return [{"sha": c["sha"], "url": c.get("html_url")} for c in get_json("/commits?per_page=10")[:10]]

@mcp.tool(annotations=READ)
def workflow_status() -> list[dict]:
    """Get ten recent public GitHub Actions runs, without logs or artifacts."""
    d = get_json("/actions/runs?per_page=10")
    keys = ("id", "name", "status", "conclusion", "head_branch", "head_sha", "html_url", "updated_at")
    return [{k: run.get(k) for k in keys} for run in d.get("workflow_runs", [])[:10]]

if __name__ == "__main__":
    mcp.run(transport="stdio" if os.environ.get("CYBRA_MCP_TRANSPORT") == "stdio" else "streamable-http")
