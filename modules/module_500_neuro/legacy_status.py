#!/usr/bin/env python3
"""Read-only source diagnostics. Never imports or executes the legacy modules."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCES = {
    160: "bin/fidic-engine.py",
    161: "bin/cybra-evo-safe.py",
    162: "bin/cybra-absolute-state.py",
    163: "bin/cybra-7levels-pm2.py",
}
def inspect(number, root=ROOT):
    relative = SOURCES[number]
    path = root / relative
    result = {"menu_id": number, "source": relative, "mode": "read_only",
              "runtime": "not_run", "production_changes": False}
    try:
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
            raise OSError("source unavailable or linked")
        if path.stat().st_size > 300000:
            raise OSError("source size limit")
        compile(path.read_bytes(), relative, "exec")
        result["syntax"] = "pass"
    except SyntaxError as exc:
        result.update(syntax="fail", line=exc.lineno, detail=exc.msg)
    except OSError:
        result["syntax"] = "unavailable"
    return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("number", type=int, choices=sorted(SOURCES))
    args = parser.parse_args()
    result = inspect(args.number)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["syntax"] == "pass" else 1

if __name__ == "__main__":
    raise SystemExit(main())
