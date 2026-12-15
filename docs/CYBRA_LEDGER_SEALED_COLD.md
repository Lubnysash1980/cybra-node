# CYBRA Ledger sealed cold snapshot — operator procedure

This is an extension to [the canonical Ledger mapping](../ledger/base/LEDGER_MAPPING.md).
The original 50 scenario IDs remain stable; the strict Ledger QA also runs
`qa/test_ledger_sealed_cold_snapshot.py`. Never equate ephemeral CI keys
or a downloaded Board order journal with live-money custody.

## AF-LEDGER-SEALED-COLD — encrypted signed-order Ledger cold copy (2026-12-15)

The canonical Ledger mapping remains **exactly 50 stable scenario IDs**.
This is an adjacent implementation and adversarial regression suite for
the storage/Smart Dump integrity dependency, **not** evidence of production
Golden Smart Dump or actual custody of money.

New real local utility `qa/ledger_sealed_cold_snapshot.py` implements:
- `keygen`: generates a 32-byte **AES-256-GCM** key using vetted
  `cryptography`, creating a brand-new mode-0600 local key file in an
  owner-controlled private directory. Key contents are **never printed,
  embedded in the backup, or committed to Git**. Keep separate verified
  copies of this key off the same storage device as the encrypted vault;
  loss of the key makes the backup unrecoverable.
- `backup`: independently re-verifies the signed account-scoped Board
  export under the **current operator-pinned Ed25519 public-key trust
  policy**, proves the actual Ledger journal and signature, packages
  exactly four files (`signed-board-export.json`,
  `transport.json`, `ledger/ledger.jsonl`,
  `ledger/manifest.json`) with per-file SHA-256, and encrypts with
  a fresh 96-bit random nonce and AES-256-GCM authenticated encryption.
  An incomplete/corrupt or oversized source is refused. A private
  temporary ciphertext file is fsynced and published without overwriting
  an existing archive via an atomic no-overwrite hard link where the
  filesystem supports it. The original sources are never changed.
- `restore`: requires an **independently recorded SHA-256 of the
  ciphertext archive**, the separate mode-0600 AES key, the current
  externally pinned Ed25519 trust policy, known account fingerprint and
  snapshot ID. It authenticates/decrypts before writing, checks every
  file against its internal SHA-256 and verifies the real source
  Ed25519 signature and every Ledger journal row again **before**
  publishing to a fresh local directory. It never replaces an
  existing live Ledger directory or updates balances.
- Hard limits: maximum 16 MiB signed Board bundle, 24 MiB journal,
  8 KiB each manifest, and 56 MiB encrypted archive. Personal ad titles
  appear only inside the encrypted archive and in the isolated **plaintext
  restored directory**; that directory must be protected, encrypted at
  rest when appropriate, and never uploaded to Git or a public issue.

Owner-controlled command examples (paths are illustrative, never use
production secrets in chat):

`python -m pip install -r qa/requirements-signed-export.txt`

`python -B qa/ledger_sealed_cold_snapshot.py keygen
  /private/off-repository/keys/new-vault-key.bin`

`python -B qa/ledger_sealed_cold_snapshot.py backup
  /private/verified-signed-ledger-snapshot
  /private/external-media/ledger-2026-12.cold
  /private/off-repository/keys/new-vault-key.bin
  /private/current-source-trust-policy.json
  INDEPENDENT_POLICY_SHA256 KNOWN_ACCOUNT_SHA256 SNAPSHOT_ID`

Independently record the returned `encrypted_archive_sha256` out of
band before trusting any copied vault. Then, without changing the
original Ledger:

`python -B qa/ledger_sealed_cold_snapshot.py restore
  /private/external-media/ledger-2026-12.cold
  /private/new-isolated-restore
  /private/off-repository/keys/new-vault-key.bin
  /private/current-source-trust-policy.json
  INDEPENDENT_POLICY_SHA256 KNOWN_ACCOUNT_SHA256 SNAPSHOT_ID
  --externally-pinned-archive-sha256 EXPECTED_CIPHERTEXT_SHA256`

Strict `qa/ledger_coverage.py` now runs the adjacent
`qa/test_ledger_sealed_cold_snapshot.py` suite: real 245-order
source-and-journal roundtrip with **ephemeral test keys**, wrong key
and AEAD tampering, wrong owner pin, trust-policy revocation, missing
or altered SHA, bad file permissions/symlinks/hardlinks, aborted output
publication, overwrite protection, zero-order restore and independent
CLI process tests.

**Release limitations:** CI uses temporary local folders and generated
keys; it has not mounted or read/written real USB/SD or verified the
operator's actual backup key. A Python process necessarily holds the
decrypted bytes and creates a temporary/private plaintext restore
directory during the owner-authorized action; secure wiping and physical
media encryption require platform controls. Atomic visible publication
is not an fsync durability or power-failure guarantee for arbitrary
external filesystems. A malicious host that controls both policy files
and their external pins still needs hardware-rooted protections.
This utility backs up the **nonfinancial Board order projection only**,
not SQL bank balances, fiat/crypto wallets, QR funding, escrow custody
or the production multi-component Golden Smart Dump. Do not mark the
Ledger as fully production-ready on passing local encrypted-copy tests.
