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
- Funded local contention and exactly-once replay tests added at `86077378a89001354f36a3d13870677b8179e342`; [mapping CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49344043962) and [base/storage CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49344043998) passed on that revision. Cross-platform results and production settlement are not confirmed.

## Mandatory execution policy — parallel work without idle waiting

- Read the existing canonical 50-scenario inventory and this implementation mapping before choosing work. Preserve scenario IDs and do not replace functional requirements with storage-only checks.
- For a missing implementation, test, verifier, integration or dependency required by the mapping, first search existing modules and reuse them; if absent, implement it beside its related code, bind it to the existing scenario ID and verify it. Preserve dependency order within each scenario and use parallel execution only for independent tasks. Newly discovered required gaps are added to the same mapping with their evidence and status, not a duplicate inventory.
- For every scenario: add or repair the test, implement the real code beside it, run the independent verification script, record results and fix defects. Use multiprocessing for independent work and contention checks; never run conflicting writes to the same files or branch concurrently.
- While a CI run is queued or running, switch to another independent unresolved mapping item (INIT, core functions, escrow, QR/NFC, custody integration, device checks, recovery). Do not wait idly or repeatedly ask the owner for the next mapped task.
- Use separate branches or isolated workspaces for independent changes when necessary so the revision being tested remains identifiable. Record the exact commit, test run and verifier output; stale CI does not authorize a newer revision.
- After required tests and independent verification pass on the same head, integrate into main; execute the main-specific verification and regression checks on the actual merge SHA. Diagnose failures and repeat before marking that item complete. No Golden Smart Dump or live readiness claim before all mandatory gates pass.
- This is an execution policy, not proof of a running autonomous agent or all 50 acceptance scenarios being implemented.

## Mandatory Fix Binary Smart Dump / NEURO error-repair gate

For every failed mapped test, real script, independent verifier, multiprocessing check, integration or Main regression:

1. Record the original mapping scenario ID, failing command, exact commit SHA, workflow/run/job, sanitized error and reproducible evidence in the existing mapping/error journal.
2. Route the diagnosis and repair through the existing licensed **Fix Binary Smart Dump** module and its NEURO component. Locate and verify their actual source, license, version and callable interface before invocation; do not create a duplicate repair module or substitute a mock and report it as real execution.
3. Preserve a verified pre-repair snapshot; diagnose the cause, apply the smallest corrective patch on an isolated branch, and verify the binary dump manifest, SHA-256 and restore integrity. Never copy wallet keys, credentials or financial data into diagnostic artifacts.
4. Execute the original failing test, the real script, adjacent independent verification layers and multiprocessing checks again. Record before/after evidence and exact revision. If repair fails, preserve the failure, roll back the isolated patch safely and retry diagnosis; never weaken a test to force a pass.
5. Integrate into Main only after all required checks on the same head are green. Verify the actual Main revision with its verification scripts. Continue independent mapped tasks while CI is running.
6. A module invocation alone does not close a scenario. Missing/unavailable Fix Binary Smart Dump or NEURO integration must be recorded as a blocker, not a successful repair. Golden Smart Dump remains gated on full verified acceptance.

Status: mandatory policy added per owner instruction; the licensed module's concrete NEURO interface and automatic invocation from the Ledger pipeline are not yet verified.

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

## INIT implementation evidence — 2026-12-14

- Existing real script `ledger/base/ledger_db.py`: atomic versioned initialization and refusal of partial/incompatible schemas, commit `b7757acad8360fa01469f616b70403201232ea2c`.
- Adjacent tests `ledger/base/test_ledger_db.py`: first/repeat startup, concurrent startup, legacy schema, missing parent, partial state and unsupported version, commit `e3fab63f859cad110aa8521b0f711f0146921c30`.
- Independent `ledger/base/verify_ledger_db.py`: schema version and index checks, commit `54797cd50a37a3afd269d25770da007b296e4a6f`. Latest combined CI and merge into main are not yet confirmed. Remaining INIT recovery and interruption scenarios are not closed.

## Storage repair evidence — 2026-12-14
- [PR #54](https://github.com/Lubnysash1980/cybra-node/pull/54), fix commit [5e24902f24c98d574fb21d40e9ef93105317eeb6](https://github.com/Lubnysash1980/cybra-node/commit/5e24902f24c98d574fb21d40e9ef93105317eeb6): real restore script normalizes SQLite corruption to ValueError, checks foreign keys and closes the validation connection. Existing negative test unchanged.
- Local independent Linux execution: 5/5 storage tests passed on copies with Git blob SHA matching all three repository files: snapshot/restore and SHA-256, corruption rejection, no overwrite, WAL committed records, invalid paths.
- [Ledger Python Base and Storage CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49341733893): success on fix revision. [Node CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49341734094) was in progress at evidence capture. Neither PR merge nor main CI is established by this result.
- Physical media, cross-platform checks, trusted Golden Smart Dump and production recovery remain unverified.


## AutoFix reference case — PR #55 / Windows SQLite (2026-12-14)

Case ID: AF-PR55-WIN32 (operational example, not a new acceptance scenario).
Classification: human/assistant-directed repair with automated CI verification; reference workflow for future autonomous repair, NOT evidence of autonomous NEURO patching.

1. Detect: head `78c948c8ebdc15118f5db0e35ddc73ec21fd1c50`, [failed cross-platform run](https://github.com/Lubnysash1980/cybra-node/actions/runs/49403183941/job/152058266551), Windows command `python ledger/base/integrate_ledger_platforms.py`; WinError 32 on temporary ledger.sqlite3 cleanup. Linux/macOS passed.
2. Diagnose: SQLite connection context managers commit/rollback but do not close handles. Preserve failing revision and logs; no verified pre-repair binary snapshot or automatic rollback was demonstrated in this case.
3. Repair: [b7dbfb5](https://github.com/Lubnysash1980/cybra-node/commit/b7dbfb503bdab01207c33fa8eee8e17722065c3a) explicitly closes source, destination and verification connections using contextlib.closing; existing tests unchanged.
4. Verify exact repaired head: [cross-platform](https://github.com/Lubnysash1980/cybra-node/actions/runs/49403687682), [mapping and isolated AutoFix](https://github.com/Lubnysash1980/cybra-node/actions/runs/49403687883), [base/storage](https://github.com/Lubnysash1980/cybra-node/actions/runs/49403687655), [Node](https://github.com/Lubnysash1980/cybra-node/actions/runs/49403687569) — all four successful.
5. Integrate: [PR #55](https://github.com/Lubnysash1980/cybra-node/pull/55) merged at `31e0c2a175abeb9115e694ea3a1d7baee3f0192c`. Main CI must be checked independently; PR evidence alone does not close acceptance.
6. Reuse: `ledger/base/verify_autofix.py` invokes original NEURO classification and Binary Fix verification in an isolated fixture; `.github/workflows/ledger-mapping-sync.yml` executes it. For autonomous execution, require authorized real target scope, trusted pre-repair snapshot, actual NEURO patch/approval, original regression and independent verification, rollback on failure, same-head CI and Main verification. Continue independent mapped work during CI. Never claim autonomous repair or Golden Smart Dump from this example.

Main CI evidence at documentation capture: Ledger cross-platform integration: queued (run 49404410356); Node.js CI: success (run 49404410357); Ledger Python Base and Storage: success (run 49404410347); Ledger mapping sync and integrity: success (run 49404410345).

Companion mapping: [modules/smart_dump/BINARY_FIX_METHOD.md](https://github.com/Lubnysash1980/cybra-node/blob/main/modules/smart_dump/BINARY_FIX_METHOD.md).
