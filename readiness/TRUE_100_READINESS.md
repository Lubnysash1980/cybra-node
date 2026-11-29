# CYBRA TRUE_100 — completion scope and evidence register

This is the authoritative inventory of the known project goals gathered from the repository and prior explicit requests. It is deliberately broader than the current NEURO/Parliament PR. The live item count and current percentage are generated from `readiness/true100_manifest.json`; do not hard-code them in project logic.

## Rule

A feature is **not complete** because a file exists, a menu item is visible, or a script exits zero. Every required item needs its acceptance criteria, dated evidence, and a traceable commit. A required item without evidence keeps TRUE_100 false.

The machine-readable source is `readiness/true100_manifest.json`. Run:

```bash
python3 modules/module_500_neuro/readiness.py
```

The report is written to `readiness/true100_report.json`. The calculator never promotes statuses; only a separate evidence review may change an item to `verified`.

## Completion order

1. **P0 foundation:** integrity, Parliament controls, NEURO guardrails, executor, controllers, Task Engine, task/commit mapping, recovery queue, progress checkpoints.
2. **P0 EVO safety:** trusted immutable baseline, 3% semantics, Golden Dump restore drill, allowlisted restart, post-restart verification.
3. **P0 runtime:** PM2/Termux, backups, logs, complete test suite and device acceptance.
4. **P0/P1 product scope:** 50 real menu functions and subpoints; contract catalogue reconciliation (163 historical entries and a 500-entry target, without inventing contracts); web panel; AI Studio/chat; OpenID.
5. **P2 integrations:** read-only wallet/chain diagnostics and other explicitly requested external integrations.

## Known scope carried forward

- User requirement: 50 menu points must be real working functions with result verification; preserve existing modules rather than replacing them.
- Historical inventory: 163 legacy contract/menu entries; 14 Solidity files + 5 automation modules = 182 catalogue records. These are reconciliation targets, not proof that all entries are implemented.
- User requested expanding the contract creation catalogue toward 500 entries. Only source-backed templates, factories, controllers or docs may be counted; deployed contracts require on-chain evidence.
- NEURO, Parliament, IT department, seven-level EVO, Task Engine, controllers, executor, Structure Integrity Engine №23, Parliament Control Engine №24, NEURO Control Engine №25 and Evolution Governor №26 are all in scope.
- Also in scope: task-to-commit provenance; failed/stale/blocked task recovery; subpoint expansion; +3% candidate improvement and -3% regression rollback; Golden Dump; restart and post-check; PM2/Termux; web panel; AI Studio/chat/discussions/library/media workflows; GitHub OAuth OpenID; read-only BNB Chain/PancakeSwap V2/V3 diagnostics.

## Current verified evidence at inventory creation

- PR #5 CI run `46193664671` for commit `33e1a55ed2723d6bd60fdb3e04c3264201473851`: compile, automation-checks and Foundry test jobs all completed successfully.
- Seven-level controller CI check passed.
- Parliament IT audit previously reported 17/17 in the earlier audit workflow; it must be re-run against the current final integration branch before marking the entire Parliament workstream verified.
- NEURO cycle coordinator and task/commit mapper exist, but the full Termux cycle has not been executed.
- The 3% gate is fail-closed because a trusted baseline has not been verified.
- Termux/PM2 device acceptance has not been performed.

## Important distinction

TRUE_100 is a readiness snapshot, not a promise that a live system can never fail. Continuous operation must continuously recompute readiness and move below 100% whenever a required health check, dependency, test, or runtime condition fails. Auto-evolution must stop on an unapproved change, missing baseline, failed test, or failed rollback check.
