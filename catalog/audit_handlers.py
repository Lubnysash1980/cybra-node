#!/usr/bin/env python3
"""Static audit of CYBRA menu handler wiring; does not execute menu actions."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MENU = ROOT / "modules/module_19_contract_tui_menu/bin/cybra_menu.sh"
INVENTORY = ROOT / "catalog/menu_inventory.json"
CONTRACTS = ROOT / "catalog/contracts.json"
REPORT = ROOT / "catalog/handler_audit.json"


def git_blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def write_atomic(path: Path, content: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as stream:
        stream.write(content)
        stream.flush()
        import os
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def dispatch_blocks(source: str) -> dict[int, str]:
    start = source.find('case "$CHOICE" in')
    if start < 0:
        return {}
    stop = source.find("0|q|Q|exit|quit)", start)
    block = source[start:stop if stop >= 0 else len(source)]
    result: dict[int, str] = {}
    for line in block.splitlines():
        match = re.match(r"^\s*(\d+)\)\s*(.*?)\s*;;\s*$", line)
        if match:
            result[int(match.group(1))] = match.group(2)
    return result


def handler_path(handler: str) -> str | None:
    match = re.search(r'(?:(?:\$HOME/CYBRA)/)?((?:modules|bin|evolution_dashboard)/[^"\s]+)', handler)
    return match.group(1) if match else None


def verify_item(item: dict, source: str, blocks: dict[int, str]) -> dict:
    item_id = int(item["id"])
    handler = item.get("handler")
    case = blocks.get(item_id, "")
    if item_id == 0:
        status, evidence = "no_handler_expected", "exit item"
    elif not case:
        status, evidence = "missing_dispatch_case", "no case branch"
    elif not isinstance(handler, str) or not handler:
        status, evidence = "missing_handler", "handler field is empty"
    elif handler.startswith("action_"):
        defined = bool(re.search(
            rf"(?m)^\s*(?:function\s+)?{re.escape(handler)}\s*\(\)\s*\{{", source
        ))
        referenced = bool(re.search(rf"\b{re.escape(handler)}\b", case))
        if defined and referenced:
            status, evidence = "static_function_present", f"definition+dispatch:{handler}"
        elif not defined:
            status, evidence = "missing_function_definition", handler
        else:
            status, evidence = "missing_dispatch_reference", handler
    else:
        path = handler_path(handler)
        if not path:
            status, evidence = "unparsed_handler", handler
        elif path not in {str(p.relative_to(ROOT)) for p in ROOT.glob(path)}:
            status, evidence = "missing_script", path
        elif path not in case:
            status, evidence = "dispatch_path_mismatch", path
        else:
            status, evidence = "static_script_present", path
    return {"id": item_id, "handlerStatus": status, "handlerEvidence": evidence}


def sync_catalog() -> None:
    """Refresh handler evidence and legacy mappings from the actual menu source."""
    source_bytes = MENU.read_bytes()
    source = source_bytes.decode("utf-8")
    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    contracts = json.loads(CONTRACTS.read_text(encoding="utf-8"))
    blocks = dispatch_blocks(source)
    verified = [verify_item(item, source, blocks) for item in inventory["items"]]
    for item, evidence in zip(inventory["items"], verified):
        item["handlerStatus"] = evidence["handlerStatus"]
        item["handlerEvidence"] = evidence["handlerEvidence"]
    inventory.setdefault("source", {})["blobSha"] = git_blob_sha(source_bytes)

    menu_by_id = {int(item["id"]): item for item in inventory["items"]}
    for item in contracts["items"]:
        if item.get("type") != "legacy-menu-action":
            continue
        menu_item = menu_by_id.get(int(item["id"].split("-")[-1]))
        if menu_item:
            item["name"] = menu_item.get("name")
            item["handler"] = menu_item.get("handler")
            item["handlerStatus"] = menu_item.get("handlerStatus")
            item["menuItemId"] = int(menu_item["id"])
            present = item["handlerStatus"] in {"static_function_present", "static_script_present"}
            item["status"] = "static-handler-present" if present else "missing-handler"
        else:
            item["handler"] = None
            item["handlerStatus"] = "no_current_menu_entry"
            item["status"] = "catalog-only-no-menu-entry"

    summary = contracts.setdefault("summary", {})
    summary["totalEntries"] = len(contracts["items"])
    summary["legacyMenuActions"] = sum(x.get("type") == "legacy-menu-action" for x in contracts["items"])
    summary["soliditySources"] = sum(x.get("type") == "solidity-source" for x in contracts["items"])
    summary["automationModules"] = sum(x.get("type") == "automation-module" for x in contracts["items"])
    summary["deployedVerified"] = sum(bool(x.get("deployment", {}).get("verified")) for x in contracts["items"])
    summary["proposals"] = sum(x.get("type") == "proposal" for x in contracts["items"])

    write_atomic(INVENTORY, json.dumps(inventory, ensure_ascii=False, indent=2) + "\n")
    write_atomic(CONTRACTS, json.dumps(contracts, ensure_ascii=False, indent=2) + "\n")


def build_report() -> dict:
    source_bytes = MENU.read_bytes()
    source = source_bytes.decode("utf-8")
    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    contracts = json.loads(CONTRACTS.read_text(encoding="utf-8"))
    blocks = dispatch_blocks(source)
    items = [verify_item(item, source, blocks) for item in inventory["items"]]
    counts: dict[str, int] = {}
    for item in items:
        counts[item["handlerStatus"]] = counts.get(item["handlerStatus"], 0) + 1
    dispatch_items = [x for x in items if x["id"] != 0]
    static_present = sum(x["handlerStatus"] in {"static_function_present", "static_script_present"}
                         for x in dispatch_items)
    legacy = [x for x in contracts["items"] if x.get("type") == "legacy-menu-action"]
    menu_by_id = {int(x["id"]): x for x in inventory["items"]}
    legacy_summary = {"total": len(legacy), "mapped_to_menu": 0, "without_menu_entry": 0,
                      "static_handler_present": 0, "missing_handler": 0}
    for item in legacy:
        menu_item = menu_by_id.get(int(item["id"].split("-")[-1]))
        if menu_item:
            legacy_summary["mapped_to_menu"] += 1
            status = next(x["handlerStatus"] for x in items if x["id"] == int(menu_item["id"]))
            if status in {"static_function_present", "static_script_present"}:
                legacy_summary["static_handler_present"] += 1
            else:
                legacy_summary["missing_handler"] += 1
        else:
            legacy_summary["without_menu_entry"] += 1
    return {
        "schema": "cybra.menu-handler-audit.v1",
        "source": {"path": str(MENU.relative_to(ROOT)), "blobSha": git_blob_sha(source_bytes)},
        "summary": {
            "menu_items": len(items), "dispatch_cases": len(blocks),
            "dispatch_items": len(dispatch_items), "static_handler_present": static_present,
            "missing_or_unverified": len(dispatch_items) - static_present,
            "handler_status_counts": counts,
        },
        "legacy_catalog": legacy_summary,
        "items": items,
        "limitations": [
            "Static wiring only; no menu action was executed.",
            "A present function/script is not proof that its behavior works end-to-end.",
            "All dispatch targets are statically present; runtime behavior is not yet proven.",
            "The rollback module is a plan-only archive audit and does not restore files."
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.write:
        sync_catalog()
    report = build_report()
    if args.write:
        write_atomic(REPORT, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    if args.check:
        if report["summary"]["missing_or_unverified"] != 0:
            print("one or more menu dispatch targets are missing or unverified")
            return 1
        if report["legacy_catalog"]["missing_handler"] != 0:
            print("one or more mapped legacy menu records have missing handlers")
            return 1
        if not REPORT.is_file():
            print("handler audit report missing")
            return 1
        saved = json.loads(REPORT.read_text(encoding="utf-8"))
        if saved != report:
            print("handler audit report is stale")
            return 1
        inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
        contracts = json.loads(CONTRACTS.read_text(encoding="utf-8"))
        if inventory.get("source", {}).get("blobSha") != report["source"]["blobSha"]:
            print("menu inventory source SHA is stale")
            return 1
        inventory_by_id = {int(x["id"]): x for x in inventory["items"]}
        for evidence in report["items"]:
            item = inventory_by_id.get(int(evidence["id"]))
            if (not item or item.get("handlerStatus") != evidence["handlerStatus"]
                    or item.get("handlerEvidence") != evidence["handlerEvidence"]):
                print(f"menu inventory handler status is stale: {evidence['id']}")
                return 1
        menu_by_id = inventory_by_id
        for item in contracts["items"]:
            if item.get("type") != "legacy-menu-action":
                continue
            menu_item = menu_by_id.get(int(item["id"].split("-")[-1]))
            if menu_item:
                if (item.get("handler") != menu_item.get("handler")
                        or item.get("handlerStatus") != menu_item.get("handlerStatus")
                        or item.get("menuItemId") != int(menu_item["id"])
                        or item.get("name") != menu_item.get("name")):
                    print(f"legacy catalog mapping is stale: {item['id']}")
                    return 1
            elif (item.get("handler") is not None
                  or item.get("handlerStatus") != "no_current_menu_entry"
                  or item.get("status") != "catalog-only-no-menu-entry"):
                print(f"legacy catalog has an unverified handler: {item['id']}")
                return 1
    print(json.dumps(report["summary"], ensure_ascii=False))
    print(json.dumps(report["legacy_catalog"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
