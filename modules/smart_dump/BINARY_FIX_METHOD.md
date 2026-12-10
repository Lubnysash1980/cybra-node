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
