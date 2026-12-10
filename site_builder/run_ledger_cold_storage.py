"""Runnable offline counterparts to every test in test_ledger_cold_storage.py.

Runs only in a newly created temporary directory. Never probes or writes actual
SD/USB hardware; those require a separate explicitly chosen test directory.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from site_builder.ledger_cold_storage import store, verify, restore

SCENARIOS = (
    "test_store_and_verify_each_target",
    "test_restore_from_verified_backup",
    "test_corrupted_backup_refused",
    "test_no_overwrite",
    "test_no_path_traversal",
    "test_symlink_source_refused",
)

def execute(scenario, root):
    root = Path(root)
    source = root / "source.bin"
    source.write_bytes(b"CYBRA offline runtime verification")
    device, sd, usb = (root / n for n in ("device", "sd", "usb"))
    for directory in (device, sd, usb):
        directory.mkdir()
    if scenario == SCENARIOS[0]:
        for directory in (device, sd, usb):
            proof = store(source, directory, "sample.bin")
            assert verify(directory / "sample.bin", proof["sha256"])["status"] == "VERIFIED"
    elif scenario == SCENARIOS[1]:
        proof = store(source, sd, "backup.bin")
        result = restore(sd / "backup.bin", usb, "restored.bin", proof["sha256"])
        assert result["sha256"] == proof["sha256"]
        assert (usb / "restored.bin").read_bytes() == source.read_bytes()
    elif scenario == SCENARIOS[2]:
        proof = store(source, sd, "backup.bin")
        (sd / "backup.bin").write_bytes(b"corrupted")
        assert verify(sd / "backup.bin", proof["sha256"])["status"] == "FAIL"
        try:
            restore(sd / "backup.bin", usb, "restored.bin", proof["sha256"])
        except ValueError:
            assert not (usb / "restored.bin").exists()
        else:
            raise AssertionError("corrupted backup accepted")
    elif scenario == SCENARIOS[3]:
        store(source, device, "sample.bin")
        try:
            store(source, device, "sample.bin")
        except FileExistsError:
            assert (device / "sample.bin").read_bytes() == source.read_bytes()
        else:
            raise AssertionError("overwrite accepted")
    elif scenario == SCENARIOS[4]:
        try:
            store(source, device, "../escape.bin")
        except ValueError:
            assert not (root / "escape.bin").exists()
        else:
            raise AssertionError("traversal accepted")
    elif scenario == SCENARIOS[5]:
        link = root / "source-link.bin"
        link.symlink_to(source)
        try:
            store(link, device, "sample.bin")
        except ValueError:
            assert not (device / "sample.bin").exists()
        else:
            raise AssertionError("symlink source accepted")
    else:
        raise ValueError("unknown scenario")
    return {"scenario": scenario, "status": "PASS", "mode": "isolated-local-runtime"}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=SCENARIOS)
    parser.add_argument("--evidence", help="optional output JSON file; must not already exist")
    args = parser.parse_args()
    results = []
    with tempfile.TemporaryDirectory(prefix="cybra-cold-") as tmp:
        for scenario in (args.scenario,) if args.scenario else SCENARIOS:
            results.append(_run(scenario, Path(tmp) / scenario))
    report = {"timestamp_utc": datetime.now(timezone.utc).isoformat(), "hardware_verified": False,
              "results": results, "status": "PASS" if all(x["status"] == "PASS" for x in results) else "FAIL"}
    if args.evidence:
        out = Path(args.evidence)
        with out.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)
    print(json.dumps(report, ensure_ascii=False))
    if report["status"] != "PASS":
        raise SystemExit(1)

def _run(scenario, parent):
    parent.mkdir()
    try:
        return execute(scenario, parent)
    except Exception as exc:
        return {"scenario": scenario, "status": "FAIL", "error": type(exc).__name__ + ": " + str(exc)}

if __name__ == "__main__":
    main()
