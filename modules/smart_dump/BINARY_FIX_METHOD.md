# CYBRAFIX Binary Smart Dump — operational method notice

This document accompanies the MIT LICENSE in this directory. It describes
the project's required development and verification workflow; it does **not**
change, replace, or add legal conditions to the MIT License.

## Required verification method for CYBRA and Ledger

1. Record a reproducible failure and immutable, trusted baseline.
2. Verify manifest and SHA-256 before attempting a sandbox restore.
3. Restore into isolated staging; preserve the source and original artifacts.
4. Verify the staged candidate against the trusted baseline.
5. Repeat synchronization using stable event IDs; reject duplicates and conflicts.
6. Run unit, module, integration, rollback and regression tests in CI against
   the exact commit SHA. Keep run URLs and failure evidence.
7. On any failure, block application, diagnose, stage a new candidate and
   repeat verification. Never label an untested change as fixed.
8. Require independent review and the existing approval / 3% evolution gates
   before any separate, authorized application.

## Implementation references

- `binary_fix_recovery.py`: fail-closed synthetic recovery verification.
- `test_binary_fix_recovery.py`: integrity, failed tests, duplicate sync and
  non-mutation regression tests.
- `.github/workflows/smart-dump.yml`: CI gate.
- Mapping: `Lubnysash1980/cybra-node` issue #17; original Smart Dump PR #18; merged integration PR #30.

The current verifier **does not** autonomously patch software, atomically
replace live state, execute shell commands, handle credentials, move assets,
or deploy to production. Passing isolated CI does not prove live recovery.

## License

The accompanying source code is distributed under the MIT License in
`LICENSE`. This notice is engineering documentation, not a license amendment.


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

Companion mapping: [ledger/base/LEDGER_MAPPING.md](https://github.com/Lubnysash1980/cybra-node/blob/main/ledger/base/LEDGER_MAPPING.md).
