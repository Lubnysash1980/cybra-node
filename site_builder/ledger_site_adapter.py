"""Read-only Ledger status adapter for CYBRA Sites.

No file contents, credentials, payments or write operations are exposed.
The status is fail-closed until a Golden Smart Dump manifest verifies.
"""
import json
from pathlib import Path
from modules.smart_dump.ledger_golden_dump_runtime import verify

def ledger_site_status(root, manifest_path):
    """Return sanitized status for the CYBRA Sites Ledger panel."""
    try:
        manifest_path = Path(manifest_path)
        if manifest_path.is_symlink() or not manifest_path.is_file():
            raise ValueError("manifest unavailable")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        result = verify(root, manifest)
        return {
            "module": "ledger",
            "state": "local_integrity_verified",
            "files_verified": result["verified"],
            "physical_media_verified": False,
            "production_api_verified": False,
            "operations_enabled": False,
        }
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return {
            "module": "ledger",
            "state": "unavailable",
            "files_verified": 0,
            "physical_media_verified": False,
            "production_api_verified": False,
            "operations_enabled": False,
        }
