"""Demo address book: in-memory synthetic contacts only."""
import argparse
import json
import re

def search(records, query=""):
    if not isinstance(records, list) or len(records) > 100:
        raise ValueError("invalid records")
    if not isinstance(query, str) or len(query) > 100:
        raise ValueError("invalid query")
    result = []
    ids = set()
    for record in records:
        if not isinstance(record, dict) or set(record) != {"id", "label"}:
            raise ValueError("invalid contact fields")
        key, label = record["id"], record["label"]
        if not isinstance(key, str) or not re.fullmatch(r"demo-[0-9]{1,6}", key) or key in ids:
            raise ValueError("invalid or duplicate demo ID")
        if not isinstance(label, str) or not label.strip() or len(label) > 100:
            raise ValueError("invalid label")
        ids.add(key)
        if query.casefold() in label.casefold():
            result.append(dict(record))
    return result

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--query", default="")
    a = p.parse_args()
    print(json.dumps(search([{"id":"demo-1","label":"Example A"},{"id":"demo-2","label":"Example B"}], a.query)))

if __name__ == "__main__":
    main()
