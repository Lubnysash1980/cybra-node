# CYBRA recovery and mapping index

Last reconciled: 2026-11-29  
Primary branch: `feature/cybra-readonly-contract-catalog-20261128`  
Mode: **recovery mapping first**. This index does not authorize PM2 restarts, runtime repairs, deployments, wallet actions or chain transactions.

## Start here

1. [Central work map](./CYBRA_WORK_MAP.md) — overall state, evidence levels and ordered workstreams.
2. [Node map](./CYBRA_NODE_MAP.md) and [node inventory](./CYBRA_NODE_INVENTORY.json) — PM2 source definitions, daemons, control plane, dependencies and mutating side effects.
3. [Module inventory](./CYBRA_MODULE_INVENTORY.json) — all module directories and exact entrypoint/test/state/snapshot paths found in the primary branch.
4. [Contract map](./CYBRA_CONTRACT_MAP.md) and [contract inventory](./CYBRA_CONTRACT_INVENTORY.json) — Solidity source and test files, relationships and deployment evidence.
5. [Pool integration map](./CYBRA_POOL_INTEGRATION_MAP.md) — V2 search status and V3 read-only audit branch.
6. [Menu reconciliation](./CYBRA_MENU_RECONCILIATION.json) — old 163-entry catalog compared by numeric ID with the current menu inventory.
7. [500-record catalog](../catalog/README.md) and [catalog data](../catalog/contracts.json).

## Current mapped baseline

| Area | Evidence-backed result | What it does not prove |
|---|---:|---|
| Catalog target | 182 / 500 records | 182 deployed contracts |
| Legacy menu actions | 163 | that every action is currently wired |
| Solidity sources | 14 | successful compilation, audit or deployment |
| Solidity test files | 12 | that the tests were run in this mapping pass |
| Automation catalog entries | 5 | that the modules are operational |
| Module directories in primary branch | 84 | that 84 modules are ready |
| Unique numeric module IDs | 82 | that duplicate IDs are safe to rename automatically |
| Node PM2 definitions in Git | 4 | that the phone currently runs those exact processes |
| Node control-plane components mapped | 8 | live runtime health |
| Current menu ID overlap | 140 | that matching handlers all work |
| Legacy-only menu IDs | 23 | permanent loss of those features |
| Legacy handler paths absent from tree | 20 | that no renamed/moved implementation exists |
| Confirmed deployments in the catalog audit | 0 | absence of all deployments outside recorded evidence |

## Recovery blockers and reconciliation items

- **Node:** watchdog and separate orchestrator have overlapping cycle paths; self-heal and SRC are mutating controllers. Their source behavior is documented; runtime is untouched.
- **Module numbering:** numeric IDs 111 and 412 each appear in two differently named module directories.
- **Menu recovery:** 20 old handler paths are not present at their recorded paths; map renamed/moved candidates before restoring.
- **V2:** no dedicated V2 factory/router/pair implementation has been located in the inspected branches.
- **V3:** a read-only transaction/receipt audit module exists on `feature/pancakeswap-v3-readonly-audit`, but that branch is 8 commits ahead and 166 behind the primary branch. Do not merge it wholesale.
- **500 target:** 318 catalog records remain. Add only source-backed, unique records; do not manufacture contract entries to fill the number.

## Work order

1. Finish repository/branch mapping and recover the missing source paths.
2. Reconcile duplicate module IDs and the legacy/current menu IDs.
3. Map all node dependencies and local runtime state from a preserved snapshot; leave PM2 unchanged until then.
4. Map contract interfaces, imports, constructor roles, test associations and version relationships.
5. Locate V2 source/ABI/addresses and selectively integrate the V3 read-only audit module.
6. Expand the catalog only with real, deduplicated records and update this index after each mapping commit.
7. Only after the recovery map is complete, prepare a separate repair plan with backups and explicit runtime boundaries.

## Automation

- `scripts/cybra-map-audit.js` performs static validation of mapping JSON and count relationships.
- `.github/workflows/cybra-work-map-audit.yml` runs on pushes, pull requests and manual dispatch, then publishes a per-commit mapping artifact.
- The audit does not execute CYBRA modules or touch PM2, RPC endpoints, wallets or chain state.
