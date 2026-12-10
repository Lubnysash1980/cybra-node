"""Fail-closed status model for CYBRA Hub build releases.

This module never initiates a publication or financial operation.
"""
import html
import json
from pathlib import Path

VALID = {"passed", "failed", "pending", "unavailable"}

def summarize(build, sync, integrity, publish):
    statuses = {"build": build, "sync": sync, "integrity": integrity, "publish": publish}
    if any(v not in VALID for v in statuses.values()):
        raise ValueError("unknown status")
    return {
        "checks": statuses,
        "release_allowed": all(statuses[k] == "passed" for k in ("build", "sync", "integrity")),
        "published": publish == "passed",
    }

def from_file(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("status must be object")
    return summarize(*(data.get(k, "unavailable") for k in ("build", "sync", "integrity", "publish")))

def render_status(status):
    if not isinstance(status, dict) or not isinstance(status.get("checks"), dict):
        raise ValueError("invalid status")
    rows = []
    for key in ("build", "sync", "integrity", "publish"):
        value = status["checks"].get(key)
        if value not in VALID:
            raise ValueError("invalid check")
        rows.append("<tr><th>" + html.escape(key) + "</th><td>" + html.escape(value) + "</td></tr>")
    return ('<section aria-label="CYBRA Hub release status"><h2>CYBRA Hub — Release status</h2>'
            '<table>' + ''.join(rows) + '</table><p>Release allowed: '
            + ("yes" if status.get("release_allowed") else "no")
            + '</p><p>Published (verified): ' + ("yes" if status.get("published") else "no") + '</p></section>')
