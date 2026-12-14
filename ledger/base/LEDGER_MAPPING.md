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
| 6. Multiprocessing test | `ledger/base/test_ledger_multiprocessing.py` | Four-process SQLite stress, mandatory in the mapping gate |
| 7. Multiprocessing verifier | `ledger/base/verify_ledger_multiprocessing.py` | Independent read-only integrity verification invoked by the stress test |

Run from repository root: `python ledger/base/sync_ledger_mapping.py`.

The numbered table is the executable path inventory. The gate must read this table, reject missing/duplicate/invalid rows or absent files, execute the mapped base tests, real CLI, independent verifier and multiprocessing test, and report the mapping SHA-256. This is a base implementation gate, not proof of all 50 acceptance scenarios.

**Merge rule:** only merge after CI success on the PR head; after merge, verify the new `main` commit's CI run. PR success is not proof that the post-merge main run succeeded.

**Scope limitations:** current smoke uses an empty database and does not prove populated-transfer invariants, multiprocessing, storage/restore, device/SD, payments or Golden Smart Dump. Storage implementation and its own workflow are proposed in separate PR #54, not part of this mapping gate until merged and independently verified. No real-money operations.

**Status:** source paths verified in the integration branch; post-merge CI and end-to-end integrity are pending. Do not mark completed until observed workflow success.

## Multiprocessing layer
- Test script: `ledger/base/test_ledger_multiprocessing.py`
- CI execution: `.github/workflows/ledger-cross-platform.yml`, step `Multiprocessing SQLite integrity stress`
- Current test: 4 processes; 16 concurrent account creations; 16 concurrent unfunded transfers must all be rejected; independent verifier and zero event/entry assertion.
- Not yet covered: funded concurrent transfer contention and exactly-once successful settlement. Do not claim that full financial concurrency is proven.

## Execution queue — ordered, no duplicate scripts
1. **ACTIVE — multiprocessing:** `ledger/base/test_ledger_multiprocessing.py` through `.github/workflows/ledger-cross-platform.yml`; verify Linux/Windows/macOS runs, repair failures, then extend with funded simultaneous transfers and idempotency under contention.
2. **NEXT — PR #55 CI gate:** `ledger/base/sync_ledger_mapping.py`, `ledger/base/integrate_ledger_platforms.py`, `.github/workflows/ledger-mapping-sync.yml`; merge only after successful PR checks; verify CI again on the actual main SHA.
3. **STORAGE PR CI PASSED — PR #54:** existing `ledger/base/ledger_storage.py`, `test_ledger_storage.py`, `verify_ledger_storage.py`; corruption error contract repaired, local storage tests and PR storage workflow passed. Merged into main at `d21c74e25d0e8e8884edfbe71687fbe1b49b1b81`; [storage CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49342685604) and [Node CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49342685554) passed. Integration with PR #55 remains pending.
4. **PENDING — native platforms:** Android/Termux and iOS device/build validation, with Windows checks in existing matrix. macOS CI is not an iOS test.
5. **BLOCKED — Golden Smart Dump:** only after verified storage restore and integrity on main.

Every queue item must record its exact path, PR, commit SHA, workflow run and pass/fail outcome before marked complete.

## Automated integrity CI
- Workflow: `.github/workflows/ledger-cross-platform.yml`
- Triggers implemented on PR #55 at `f1577e4467becac4fa1dd11491d06d06d265ac74`: manual, relevant PR/main changes, daily 02:17 UTC. Actual matrix results and activation on main remain pending.
- Platform matrix: Linux, Windows, macOS; runs `ledger/base/integrate_ledger_platforms.py` and `ledger/base/test_ledger_multiprocessing.py`.
- Integration entrypoint invokes `ledger/base/sync_ledger_mapping.py`, which runs unit tests, real CLI, independent verifier and SQLite integrity check.
- A failed command fails its job; only mark main verified after checking all matrix jobs and their exact commit SHA.
- Scheduling activates only after the workflow reaches the default branch. Desktop checks cannot prove Android or iOS runtime integrity.

## Canonical acceptance inventory and evidence (2026-12-14)

This path mapping is the active SQLite implementation queue, not a replacement for the original 50 acceptance scenarios. Retain their stable IDs and link each scenario to real code, its test, independent verifier, SHA-256/evidence, environment and exact CI revision. Unbound or unverified scenarios remain incomplete.

- Original acceptance specification: [issue #26](https://github.com/Lubnysash1980/cybra-node/issues/26); [50-scenario QA mapping](https://github.com/Lubnysash1980/cybra-node/blob/codex/ledger-coverage/qa/ledger_coverage.py). Categories: Mapping (8), INIT/Auto INIT (10), Ledger core (8), Escrow (8), Bank sandbox (6), QR (5), Smart Dump (5). Legacy bank sandbox checks are not real settlement or physical cold-storage evidence; see [cold-storage correction #52](https://github.com/Lubnysash1980/cybra-node/pull/52).
- Integration requirements: [Ledger V1 mapping](https://github.com/Lubnysash1980/cybra-node/blob/codex/sync-reconcile-synthetic-20261210/qa/ledger_v1_mapping.json). Synthetic results are not production or device evidence.
- [PR #55](https://github.com/Lubnysash1980/cybra-node/pull/55), audited head `04b8ed7ef0fcfe335fb3add8131ace231d26423f`: [mapping CI passed](https://github.com/Lubnysash1980/cybra-node/actions/runs/49334400314), [Node CI passed](https://github.com/Lubnysash1980/cybra-node/actions/runs/49334406701). Cross-platform matrix and actual main CI not verified. These results apply only to that revision.
- [PR #54](https://github.com/Lubnysash1980/cybra-node/pull/54), audited head `71c85970aafa80cd35d7318b37b5b25e2ad93252`: [base/storage CI failed](https://github.com/Lubnysash1980/cybra-node/actions/runs/49276063958). Diagnose before merge; storage recovery and Golden Smart Dump remain blocked.
- Completion: current full acceptance coverage is unmeasured. No 100% claim, automatic restore, live payments or physical device readiness is authorized by this audit.

## Storage repair evidence — 2026-12-14
- [PR #54](https://github.com/Lubnysash1980/cybra-node/pull/54), fix commit [5e24902f24c98d574fb21d40e9ef93105317eeb6](https://github.com/Lubnysash1980/cybra-node/commit/5e24902f24c98d574fb21d40e9ef93105317eeb6): real restore script normalizes SQLite corruption to ValueError, checks foreign keys and closes the validation connection. Existing negative test unchanged.
- Local independent Linux execution: 5/5 storage tests passed on copies with Git blob SHA matching all three repository files: snapshot/restore and SHA-256, corruption rejection, no overwrite, WAL committed records, invalid paths.
- [Ledger Python Base and Storage CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49341733893): success on fix revision. [Node CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49341734094) was in progress at evidence capture. Neither PR merge nor main CI is established by this result.
- Physical media, cross-platform checks, trusted Golden Smart Dump and production recovery remain unverified.
