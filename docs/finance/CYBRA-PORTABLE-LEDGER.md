# CYBRA portable Ledger (software, not external hardware wallet)

The Ledger database is installed and managed as owner-controlled portable
encrypted data. Device, SD, USB, cloud-sync mount and file-pool mount are
explicit storage target labels, not custody providers. No wallet seed/private
key, signing, blockchain transaction, bank posting, automatic recovery or
payment authorization is performed. The existing financial flow remains off.

## Install and verify

Use the already cold-tested owner-side exact PR86 checkout as the base verifier
(ed5fa241bd9a68bf7740f3943dd7c3839d39d255, tree
b946e6206aa7fe4415a5d55b90614feb34a19566). The portable command checks HEAD,
tree and unchanged tracked source before import. No packages or source
downloaded by it. Use Python 3 and cryptography from the existing isolated
Termux venv. The passphrase prompt requires an interactive terminal; never
put it in a shell command, file, chat or cloud. Recoverability depends on
remembering it; this is a data-recovery passphrase, not a wallet seed. Biometric
Android Keystore binding is not implemented.

Example, standalone copy downloaded by owner:
```sh
"$HOME/cybra-cold-start-20261223/venv/bin/python" "$HOME/storage/downloads/CYBRA-LEDGER-PORTABLE.py" init --target device --root "$HOME" --name cybra-ledger-device
```
Creates a fresh empty canonical SQLite journal, encrypts AES-256-GCM with
fresh salt/nonce and scrypt 2^15/8/1. It stores only the encrypted data and
READY metadata in the chosen new package directory. The separate local
work directory is owner-private 0700. Keep the reported SHA-256 checkpoint
separately from all media; it is not a password. A later restore needs both
the exact external checkpoint and password. The file contains **no wallet
keys and no funds**.

Commands: init (empty), seal (explicit existing local schema-verified SQLite
snapshot), verify, replicate (authenticated encrypted-byte copy), restore
(decrypted copy in a new private local directory, never over a live database).
Select existing canonical root with --root, target label with --target, and
new safe --name. verify/replicate/restore require --package plus --sha256.

SD/USB: Android storage permission or actual mounted path must be chosen by
owner. If not accessible from Termux, use the system file picker to move the
**whole encrypted package** (including READY.json); copy back and verify if
needed. Cloud and Pool: only a currently mounted owner-authorized directory
is supported; no network connector, upload, synchronization or financial
custody is claimed. No automatic discovery writes to any filesystem.

## Recovery and safety

SQLite backup on explicitly selected source, independent base verifier,
strict exact base/extended schema, scrypt/AES-GCM authenticated decryption,
external SHA checkpoint, fresh exclusive package creation, fsync each file
and readback, READY only after encrypted bytes. No overwrite. Incomplete
directories remain non-usable and must be reviewed manually. FAT/exFAT-friendly
exclusive file creation (no reliance on hardlinks). Crash durability of the
underlying directory or remote sync is not guaranteed. Restore is to a new
private copy only; do not activate or replace live financial state.

Local regression: 8/8 targeted tests, including five target-label directories,
byte-exact encrypted replication, wrong password, tamper, missing READY,
no overwrite, schema rejection, symlink/traversal, missing mount and existing
nonfinancial account. Tests used byte-verified two base files; not full
exact repository QA, actual mounted device/storage, cloud, Pool or biometric
verification. Current PR86 Android complete synthetic cold-start evidence
stays unchanged. Test actual media explicitly, then independent review.
