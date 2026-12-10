"""Offline, read-only CYBRA release manifest dashboard."""
import argparse
import html
import json
from pathlib import Path

def render(manifest):
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be object")
    revision = manifest.get("revision", "unknown")
    files = manifest.get("files", {})
    if not isinstance(revision, str) or not isinstance(files, dict):
        raise ValueError("invalid manifest")
    rows = []
    for name, digest in sorted(files.items()):
        if not isinstance(name, str) or not isinstance(digest, str):
            raise ValueError("invalid file entry")
        rows.append("<tr><td>" + html.escape(name) + "</td><td><code>" + html.escape(digest) + "</code></td></tr>")
    return ('<!doctype html><html lang="uk"><meta charset="utf-8"><title>CYBRA Site Builder</title>'
            '<style>body{font:16px system-ui;max-width:960px;margin:3rem auto;padding:1rem}'
            'td,th{padding:.6rem;border-bottom:1px solid #ddd;text-align:left}'
            'table{width:100%;border-collapse:collapse;overflow-wrap:anywhere}</style>'
            '<h1>CYBRA Site Builder</h1><p>Лише перегляд: публікацію та перекази вимкнено.</p>'
            '<h2>Git revision</h2><code>' + html.escape(revision) + '</code>'
            '<h2>Маніфест збірки</h2><table><tr><th>Файл</th><th>SHA-256</th></tr>'
            + ''.join(rows) + '</table></html>')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    page = render(json.loads(args.manifest.read_text(encoding="utf-8")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(page, encoding="utf-8")

if __name__ == "__main__":
    main()
