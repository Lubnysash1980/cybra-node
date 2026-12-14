# CYBRA Ledger — source-of-truth path mapping (2026-12-14)

Repository: `Lubnysash1980/cybra-node`
Target branch: `main`
Integration branch: `feat/ledger-mapping-ci-sync-20261214`

| Layer | Repository-relative path | Role |
|---|---|---|
| 1. Tests | `ledger/base/test_ledger_db.py` | Unit regression checks |
| 2. Real | `ledger/base/ledger_db.py` | SQLite ledger CLI and accounting |
| 3. Independent verification | `ledger/base/verify_ledger_db.py` | Read-only database verifier |
| 4. Integrity + synchronization | `ledger/base/sync_ledger_mapping.py` | Runs test, real CLI, verifier, SQLite integrity and SHA-256 |
| 5. CI for PR and main | `.github/workflows/ledger-mapping-sync.yml` | Invokes layer 4 on PR and push to main |

Run from repository root: `python ledger/base/sync_ledger_mapping.py`.

**Merge rule:** only merge after CI success on the PR head; after merge, verify the new `main` commit's CI run. PR success is not proof that the post-merge main run succeeded.

**Scope limitations:** current smoke uses an empty database and does not prove populated-transfer invariants, multiprocessing, storage/restore, device/SD, payments or Golden Smart Dump. Storage implementation and its own workflow are proposed in separate PR #54, not part of this mapping gate until merged and independently verified. No real-money operations.

**Status:** source paths verified in the integration branch; post-merge CI and end-to-end integrity are pending. Do not mark completed until observed workflow success.

## Multiprocessing layer
- Test script: `ledger/base/test_ledger_multiprocessing.py`
- CI execution: `.github/workflows/ledger-cross-platform.yml`, step `Multiprocessing SQLite integrity stress`
- Current test: 4 processes; 16 concurrent account creations; 16 concurrent unfunded transfers must all be rejected; independent verifier and zero event/entry assertion.
- Not yet covered: funded concurrent transfer contention and exactly-once successful settlement. Do not claim that full financial concurrency is proven.
