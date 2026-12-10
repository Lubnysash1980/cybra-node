"""Read-only authenticated GitHub Actions snapshot retrieval.

Never uses the API to dispatch, publish, or merge. The output is evidence,
not proof of site deployment or Golden Smart Dump integrity.
"""
import json
import urllib.request
from urllib.parse import quote

def fetch_runs(repo, sha, token, opener=None):
    if not isinstance(repo, str) or len(repo.split("/")) != 2 or not all(
        s.replace("-", "").replace("_", "").isalnum() for s in repo.split("/")
    ):
        raise ValueError("invalid repository")
    if not isinstance(sha, str) or len(sha) != 40 or any(c not in "0123456789abcdef" for c in sha.lower()):
        raise ValueError("invalid commit SHA")
    if not token:
        raise ValueError("GitHub token required")
    url = "https://api.github.com/repos/" + repo + "/actions/runs?head_sha=" + quote(sha) + "&per_page=100"
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "User-Agent": "cybra-hub-readonly-status",
    })
    opener = opener or urllib.request.urlopen
    with opener(request, timeout=15) as response:
        data = json.load(response)
    if not isinstance(data, dict) or not isinstance(data.get("workflow_runs"), list):
        raise ValueError("invalid GitHub API response")
    return [{k: r.get(k) for k in ("name", "head_sha", "event", "status", "conclusion")}
            for r in data["workflow_runs"] if isinstance(r, dict)]
