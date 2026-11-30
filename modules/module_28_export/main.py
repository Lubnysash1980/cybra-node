"""Export explicitly supplied demo records to JSON or safe CSV."""
import argparse
import csv
import io
import json

def export(records, fmt="json"):
    if not isinstance(records, list) or len(records) > 1000:
        raise ValueError("invalid records")
    for r in records:
        if not isinstance(r, dict) or set(r) != {"id", "label"}:
            raise ValueError("invalid record fields")
        for v in r.values():
            if not isinstance(v, str) or not v.strip() or len(v) > 100 or v.lstrip().startswith(("=", "+", "-", "@")) or any(ord(c) < 32 for c in v):
                raise ValueError("invalid or formula-like field")
    if fmt == "json":
        return json.dumps(records, ensure_ascii=False)
    if fmt != "csv":
        raise ValueError("unsupported format")
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["id","label"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return buffer.getvalue()

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--format", choices=["json","csv"], default="json")
    print(export([{"id":"demo-1","label":"Example"}], p.parse_args().format))

if __name__ == "__main__":
    main()
