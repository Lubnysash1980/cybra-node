"""Local-only CYBRA Ledger: append-only journal with hash-chain verification.

No private keys, wallet seeds, or blockchain transactions are stored or performed.
"""
import hashlib
import json
import os
from pathlib import Path
from datetime import datetime, timezone

def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))

def _hash(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()

def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate journal field")
        if key.lower() in {"private_key", "seed", "secret_recovery_phrase", "password"}:
            raise ValueError("Sensitive credentials must not be stored in ledger")
        result[key] = value
    return result


def _check_keys(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise ValueError("Journal object keys must be strings")
            _check_keys(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            _check_keys(child)


class Ledger:
    def __init__(self, path):
        self.path = Path(path)

    def verify(self):
        try:
            handle = self.path.open("r", encoding="utf-8")
        except FileNotFoundError:
            return []
        with handle:
            if os.name == "posix":
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_SH)
            return self._read(handle)

    @staticmethod
    def _read(handle):
        previous = "0" * 64
        entries = []
        for number, line in enumerate(handle, 1):
            if not line.endswith("\n"):
                raise ValueError(f"Unterminated journal record at line {number}")
            if not line.strip():
                raise ValueError(f"Empty journal record at line {number}")
            record = json.loads(line, object_pairs_hook=_strict_object)
            if not isinstance(record, dict) or set(record) != {"id", "timestamp", "kind", "data", "previous", "hash"}:
                raise ValueError(f"Invalid journal schema at line {number}")
            if type(record["id"]) is not int or record["id"] != number or record["previous"] != previous:
                raise ValueError(f"Broken ledger sequence at line {number}")
            expected = _hash({key: value for key, value in record.items() if key != "hash"})
            if record["hash"] != expected:
                raise ValueError(f"Ledger integrity failure at line {number}")
            previous = record["hash"]
            entries.append(record)
        return entries

    def append(self, kind, data):
        if not isinstance(kind, str) or not kind or not isinstance(data, dict):
            raise ValueError("kind must be non-empty and data must be an object")
        # Validate and detach caller-owned data before touching the journal.
        _check_keys(data)
        data = json.loads(_canonical(data), object_pairs_hook=_strict_object)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            import fcntl
            with os.fdopen(fd, "r+", encoding="utf-8") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX)
                existing = self._read(handle)
                record = {
                    "id": len(existing) + 1,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "kind": kind,
                    "data": data,
                    "previous": existing[-1]["hash"] if existing else "0" * 64,
                }
                record["hash"] = _hash(record)
                handle.seek(0, os.SEEK_END)
                handle.write(_canonical(record) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
                return record
        except BaseException:
            raise
