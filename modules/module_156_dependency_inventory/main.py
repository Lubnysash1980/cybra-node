"""Check exact-version demo dependency declarations against supplied versions."""
import re

def audit(declarations, installed):
    if not isinstance(declarations, list) or len(declarations) > 100 or not isinstance(installed, dict):
        raise ValueError("invalid dependency inventory")
    entries = []
    names = set()
    for line in declarations:
        match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]*)==([A-Za-z0-9][A-Za-z0-9_.+-]*)", line)
        if not match:
            raise ValueError("only exact version declarations supported")
        name, expected = match.groups()
        name = re.sub(r"[-_.]+", "-", name).lower()
        if name in names:
            raise ValueError("duplicate dependency")
        names.add(name)
        actual = installed.get(name)
        entries.append({"name":name,"expected":expected,"actual":actual,
                        "status":"missing" if actual is None else "match" if actual == expected else "mismatch"})
    return {"ok":all(x["status"] == "match" for x in entries),"entries":entries,"installed_packages":False}
