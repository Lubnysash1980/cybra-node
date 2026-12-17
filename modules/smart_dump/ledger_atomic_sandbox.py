"""Atomic sandbox restore of synthetic Ledger snapshots.

Never touches live Ledger, PM2, credentials, or network. Caller provides a
trusted SHA-256 independently of the snapshot. Destination must not exist.
"""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile

from .binary_fix_recovery import verify_recovery
from ledger.base.atomic_publish import publish_noreplace


def restore_sandbox(snapshot, destination, trusted_sha256, regression_results, sync_ids):
    snapshot = Path(snapshot)
    destination = Path(destination)
    if snapshot.is_symlink() or not snapshot.is_file():
        raise ValueError("snapshot must be a regular file")
    if destination.is_symlink() or destination.exists():
        raise ValueError("destination already exists")
    if not destination.parent.is_dir():
        raise ValueError("destination parent missing")
    if destination.parent.is_symlink():
        raise ValueError("destination parent is a symlink")
    if not isinstance(trusted_sha256, str):
        raise ValueError("trusted digest required")

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".cybra-restore-",
                                         delete=False) as temp:
            temp_path = Path(temp.name)
            with snapshot.open("rb") as source:
                shutil.copyfileobj(source, temp)
            temp.flush()
            os.fsync(temp.fileno())
        report = verify_recovery(snapshot, temp_path, trusted_sha256,
                                 regression_results, sync_ids)
        # Refuse to publish if source changed during verification.
        if hashlib.sha256(snapshot.read_bytes()).hexdigest() != trusted_sha256:
            raise ValueError("snapshot changed during verification")
        # Atomic no-clobber publication on the same filesystem.
        publish_noreplace(temp_path, destination)
        # Verify the published inode before acknowledging the recovery.
        try:
            published_digest = hashlib.sha256(destination.read_bytes()).hexdigest()
        except OSError:
            destination.unlink(missing_ok=True)
            raise
        if published_digest != trusted_sha256:
            destination.unlink(missing_ok=True)
            raise ValueError("published snapshot integrity mismatch")
        return report
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
