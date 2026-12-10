"""Build a static CYBRA portal using actual read-only GitHub Actions API evidence.

The output is a verified site artifact, not an automatically deployed ChatGPT Site.
"""
import argparse
import hashlib
import html
import json
import os
from pathlib import Path

from site_builder.actions_collector import fetch_runs
from site_builder.builder import build
from site_builder.release import verify

def build_ci_site(output, *, revision, repo, token, fetcher=fetch_runs):
    if not token:
        raise ValueError("GitHub token required")
    runs = fetcher(repo, revision, token)
    if not isinstance(runs, list):
        raise ValueError("Invalid Actions evidence")
    allowed = {"success", "failure", "cancelled", "timed_out", "skipped", "action_required", "neutral"}
    rows = []
    for run in runs:
        if not isinstance(run, dict) or run.get("head_sha") != revision:
            raise ValueError("Actions evidence SHA mismatch")
        name, status, conclusion = run.get("name"), run.get("status"), run.get("conclusion")
        if not isinstance(name, str) or not name or len(name) > 160:
            raise ValueError("Invalid workflow name")
        if status not in ("queued", "in_progress", "completed"):
            raise ValueError("Invalid workflow status")
        if conclusion is not None and conclusion not in allowed:
            raise ValueError("Invalid workflow conclusion")
        if status != "completed" and conclusion is not None:
            raise ValueError("Inconsistent workflow result")
        rows.append((name, status, conclusion or "pending"))
    manifest = build(output, revision=revision, portal="private")
    page_path = Path(output) / "index.html"
    page = page_path.read_text(encoding="utf-8")
    marker = '<section id="ledger">'
    if page.count(marker) != 1:
        raise ValueError("Ledger section missing")
    items = "".join("<li>" + html.escape(name) + ": " +
                    html.escape(status) + " / " + html.escape(result) + "</li>"
                    for name, status, result in rows)
    evidence = ('<section aria-label="Ledger actual GitHub Actions runs">'
                '<h3>Ledger — реальні прогони GitHub Actions</h3>'
                '<p>Джерело: GitHub Actions API. Коміт: ' + html.escape(revision) + '</p>'
                '<p>Результати CI не підтверджують реальні банківські перекази чи LIVE API.</p>'
                '<ul>' + (items or '<li>Немає запусків для цього коміту</li>') + '</ul></section>')
    page = page.replace(marker, marker + evidence, 1)
    payload = page.encode("utf-8")
    page_path.write_bytes(payload)
    manifest["files"]["index.html"] = hashlib.sha256(payload).hexdigest()
    (Path(output) / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8")
    verify(output)
    return manifest

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--repo", required=True)
    args = parser.parse_args()
    print(json.dumps(build_ci_site(args.output, revision=args.revision,
                                   repo=args.repo, token=os.environ.get("GITHUB_TOKEN", ""))))
