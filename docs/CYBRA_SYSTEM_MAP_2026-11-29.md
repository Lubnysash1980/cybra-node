# CYBRA system map — 2026-11-29

Base inspected: `feature/cybra-readonly-contract-catalog-20261128`
Working branch: `feature/cybra-mapping-taxinode-20261129`
Scope: repository-level inventory and static review only. No deployment, wallet signing, live transactions, or Termux runtime changes were performed.

## 1. Confirmed repository structure and status

| Area | Confirmed evidence | Current status |
|---|---|---|
| TUI / contract menu | `modules/module_19_contract_tui_menu/bin/cybra_menu.sh` | Source present; menu inventory reports 145 functional dispatch items |
| Read-only catalog UI | `catalog/index.html` | Present; loads `contracts.json` and `menu_inventory.json` |
| Menu inventory | `catalog/menu_inventory.json` | 146 displayed items, 145 functional items, 145 dispatch cases, no duplicate dispatch IDs |
| Contract catalog | `catalog/contracts.json` | 182 records: 163 proposed legacy menu actions, 14 Solidity sources, 5 automation modules needing validation |
| Menu Tester | `modules/module_408_menu_tester/tester.py` | Source present; static classifier, not an end-to-end runtime test |
| Task Engine | `modules/module_405_task_engine/engine.py` | Source present; detector → task → sandbox → test → apply → verify/rollback flow |
| NEURO | `modules/module_500_neuro/neuro.py` | Source present; guarded staged writer for existing module files |
| Solidity core | `src/*.sol` | 14 source entries in catalog; deployment is unverified for all 14 |

## 2. Catalog consistency issues

1. The menu inventory reports 145 functional items, while the contract catalog contains 163 `legacy-menu-action` records. Difference: 18. These datasets need reconciliation before the catalog is treated as a canonical menu map.
2. The 163 legacy actions are explicitly marked `proposed`; they are not 163 smart contracts.
3. The catalog target of 500 is a catalog-size goal, not evidence of 500 deployed contracts.
4. The UI's `sourceCount` counts both `solidity-source` and `automation-module` records. It is therefore a source/module count, not a deployed-contract count.
5. All 14 Solidity entries currently say `source-present-not-deployed`; each has `deployment.verified=false`, with no chain ID or address recorded.
6. Five automation records are `present-needs-validation`: Menu Doctor, Task Engine, Menu Tester, CYBRA NEURO, and Evolution Dashboard.

## 3. Contract review findings

- `CYBRALevelController`: authority is a single immutable address. Evidence changes reset TRUE100, snapshot, LIVE and mainnet-gate state. This is a centralized trust boundary and must be explicit in operations documentation.
- `CYBRAExoskeletonAIParliament`: `recordEvidence()` checks that the task exists, AI confirmation exists, and the new hash is non-zero, but it does not reject an already verified task. The evidence hash can therefore be changed after verification while the verified counters remain unchanged. Candidate fix: add `require(!task.verified, "TASK_ALREADY_VERIFIED")` before changing evidence; add regression tests for post-verification mutation.
- `THREAT_MODEL.md` already documents this evidence-mutation issue and several single-key trust assumptions. Keep the threat model synchronized with any eventual fix.
- The repository README reports 107 passing tests, but this inspection did not execute Foundry tests or independently verify a CI run.

## 4. Mapping and taxi status

- The current `menu_inventory.json` contains no menu item whose name or handler matches map, mapping, geo, taxi, route, driver, or ride.
- This proves the current menu inventory does not register mapping/taxi entries. It does not prove that no related source files exist elsewhere in the repository; a complete path-tree scan is still required.
- Mapping work must first establish a canonical map of modules, data ownership, APIs/events, runtime processes, and dependencies.
- Taxi should be a separate domain slice connected to mapping through location/route interfaces, not mixed into contract or wallet logic.
- No taxi module or mapping module is being claimed as implemented at this stage.

## 5. Tooling limitations discovered

- Menu Tester parses the main `case "$CHOICE" in` dispatcher and checks handler presence, simple stub markers, or selected shell syntax. It is not proof that each menu action works end-to-end.
- Task Engine's source describes sandbox testing and rollback; actual runtime success still needs to be demonstrated on the Termux node.
- NEURO's current path guard only accepts existing files under `modules/module_*/...`. It cannot create a new top-level mapping/taxi subsystem through that writer without a separately reviewed extension to its allowlist.

## 6. Ordered work plan

1. Reconcile menu inventory (145 functional) with legacy catalog actions (163).
2. Produce a complete repository path/module map and identify existing geo/map/taxi code without assuming absence from the menu list.
3. Add a mapping domain specification: coordinate model, provider abstraction, route/geocoding interfaces, caching, privacy boundaries, and offline/error behavior.
4. Add taxi domain map: rider, driver, trip, dispatch/matching, pricing, status lifecycle, safety, and event/API contracts.
5. Audit the 14 Solidity sources separately; keep source, compilation, tests, external audit, and deployment as distinct statuses.
6. Run read-only Termux diagnostics and module tests before changing PM2 or runtime services.
7. Apply fixes on this working branch only, with regression tests and a reviewable diff. Do not change `main` or perform on-chain actions as part of this mapping pass.

## 7. Immediate next evidence required

To complete the runtime half of the map, collect from Termux: repository root, current branch and commit, directory inventory, PM2 process list, health/manifest status, and test summaries. Redact all secrets, tokens, private keys, wallet seed phrases, personal data, and private URLs before sharing.
