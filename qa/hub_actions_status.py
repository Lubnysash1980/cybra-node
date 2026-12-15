"""Read-only Ledger bridge to local Hub AutoStake evidence; never handles funds."""
import argparse
import hashlib
import json
import re
from pathlib import Path

BASE = {"actions.manifest", "actions.SHA256SUMS", "targets.json", "watchdog.sh", "sync.sh", "ecosystem.hub.config.cjs"}
PATCH = {"hub-stage.sh", "hub-activate.sh"}
SHA = re.compile(r"[0-9a-f]{40}")


def read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
        raise ValueError("unsafe evidence")
    return path.read_bytes()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def status(state, ledger_sha):
    result = {"scope": "local-offline-evidence", "production_ready": False,
              "golden_smart_dump": "NOT_PROMOTED", "ledger_commit": ledger_sha}
    try:
        if not SHA.fullmatch(ledger_sha):
            raise ValueError("invalid ledger SHA")
        if (state / "hub-activation.pending").exists() or (state / "hub-activation.pending").is_symlink():
            return dict(result, status="ACTIVATION_PENDING")
        root = state / "autostake"
        if root.is_symlink():
            raise ValueError("unsafe checkpoint root")
        candidates = sorted(root.glob("stake.*"), key=lambda p: p.lstat().st_mtime_ns, reverse=True)
        if not candidates:
            return dict(result, status="NOT_AVAILABLE")
        p = candidates[0]
        if p.is_symlink() or not p.is_dir():
            raise ValueError("unsafe checkpoint")
        names = {f.name for f in p.iterdir()} - {"SHA256SUMS"}
        if names not in (BASE, BASE | PATCH):
            raise ValueError("unexpected checkpoint layout")
        payload = {n: read(p / n) for n in names}
        sums = "".join(digest(payload[n]) + "  " + n + "\n" for n in sorted(names)).encode()
        if read(p / "SHA256SUMS") != sums or p.name != "stake." + digest(sums):
            raise ValueError("checkpoint checksum mismatch")
        targets = json.loads(payload["targets.json"])
        hub, ledger = targets["hub"], targets["ledger"]
        if not all(isinstance(t, list) and len(t) == 2 and isinstance(t[0], str) and Path(t[0]).is_absolute() and isinstance(t[1], str) and SHA.fullmatch(t[1]) for t in (hub, ledger)):
            raise ValueError("invalid checkpoint targets")
        if targets.get("source_only") is not True or targets.get("production_ready") is not False:
            raise ValueError("unsafe scope")
        lines = [line.split("=", 1) for line in payload["actions.manifest"].decode().splitlines()]
        m = dict(lines)
        if len(m) != len(lines):
            raise ValueError("duplicate manifest field")
        expected = {"commit": hub[1], "ledger_commit": ledger[1], "exit_code": "0", "hub_exit": "0", "ledger_exit": "0", "board_exit": "0", "ledger_status": "OFFLINE_PASS", "board_status": "LOCAL_GATE_PASS", "production_ready": "false", "board_published": "false", "golden_smart_dump": "NOT_PROMOTED"}
        if any(m.get(k) != v for k, v in expected.items()):
            raise ValueError("invalid Actions evidence")
        for name, target in (("board-target", hub), ("ledger-target", ledger)):
            if read(state / name).decode().splitlines() != target:
                return dict(result, status="STALE_CHECKPOINT")
        if ledger[1] != ledger_sha:
            return dict(result, status="LEDGER_SHA_MISMATCH")
        return dict(result, status="CHECKPOINT_PASS", hub_commit=hub[1],
                    checkpoint=p.name, patch_sources_present=PATCH <= names)
    except (OSError, ValueError, TypeError, KeyError):
        return dict(result, status="INVALID_EVIDENCE")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=Path.home() / ".local/state/cybra-hub")
    parser.add_argument("--ledger-commit", required=True)
    args = parser.parse_args()
    report = status(args.state, args.ledger_commit)
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(0 if report["status"] == "CHECKPOINT_PASS" else 2)
