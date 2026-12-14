#!/usr/bin/env python3
"""Fail-closed verification of configured repair executables on an isolated fixture."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

def command(variable, *args):
    executable = os.environ.get(variable)
    if not executable or not Path(executable).is_file():
        raise RuntimeError(f"Missing configured executable: {variable}")
    return subprocess.run([executable, *map(str, args)], check=True,
                          capture_output=True, text=True, timeout=60)

def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        target = root / "ledger.fixture"
        original = os.urandom(128)
        target.write_bytes(original)
        digest = hashlib.sha256(original).hexdigest()
        dump = root / "snapshot.bin"
        command("CYBRA_FIX_BINARY", "backup", target, dump)
        if not dump.is_file() or not dump.stat().st_size:
            raise RuntimeError("Backup missing")
        target.write_bytes(b"corrupted")
        diagnosis = json.loads(command("CYBRA_NEURO", "diagnose", target, digest).stdout)
        if diagnosis.get("status") != "corrupt":
            raise RuntimeError("NEURO did not detect corruption")
        command("CYBRA_FIX_BINARY", "restore", dump, target)
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise RuntimeError("Independent recovery verification failed")
        diagnosis = json.loads(command("CYBRA_NEURO", "diagnose", target, digest).stdout)
        if diagnosis.get("status") != "verified":
            raise RuntimeError("NEURO did not verify restored state")
        print(json.dumps({"status": "verified", "scope": "isolated fixture recovery"}))

if __name__ == "__main__":
    main()
