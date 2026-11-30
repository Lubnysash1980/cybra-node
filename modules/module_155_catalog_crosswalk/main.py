"""Cross-check catalog IDs, queue IDs and menu mappings without changing them."""
from collections import Counter

def audit(catalog, queue, menu, module_paths):
    issues = []
    def index(rows, key, label):
        values = [r[key] for r in rows]
        if any(n > 1 for n in Counter(values).values()):
            issues.append("duplicate " + label)
        return {r[key]: r for r in rows}
    c = index(catalog, "id", "catalog ID")
    q = index(queue, "catalogId", "queue ID")
    m = index(menu, "id", "menu ID")
    if set(c) != set(q):
        issues.append("queue coverage mismatch")
    for key, item in c.items():
        mid = item.get("menuItemId")
        if mid is not None and (mid not in m or m[mid].get("handler") != item.get("handler")):
            issues.append("menu mismatch: " + key)
        source = item.get("source", "")
        if isinstance(source, str) and source.startswith("modules/") and " @ " not in source and source not in module_paths:
            issues.append("missing source: " + key)
    return {"ok": not issues, "issues": issues, "mode": "read_only"}
