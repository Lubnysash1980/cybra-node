# Portable Ledger transfer between Android devices with no Git clone

The standalone helper bundles only the two exact PR86 base source files
ledger_db.py and verify_ledger_db.py (source SHA-256 checked before use).
It requires Python and cryptography; no network, no Git clone, no credential
transmission, wallet keys, payments, or storage service connection.
It preserves the first portable Ledger format and SHA checkpoint.

Export-zip contains exactly ledger.cybra (ciphertext) and READY.json.
The destination ZIP is exclusive, readback confirms archive SHA. No password
is needed for export and no password travels with the ZIP. Move the ZIP to
another owner-authorized device, SD/USB or private cloud via the OS.
Import-zip requires exact external checkpoint and an interactive local
recovery passphrase. It bounds uncompressed ZIP sizes, permits exactly the
two fixed paths and ZIP_STORED only; no arbitrary extraction. Authenticated
decryption/SQLite verification takes place in a new private work directory.
Only encrypted bytes and the new READY marker go to the explicitly chosen
destination. No overwrites. Restore by the same separate restore command.

Five targeted local tests: cross-device import/restore, two encrypted files,
wrong password/hash, injected path rejection, no overwrite. Fixtures not
physical media, production, full Ledger QA or money. Existing PR87 source and
its owner-reported internal device receipt remain evidence only for that
exact source. Actual SD/USB/cloud/file pool must be demonstrated separately.
