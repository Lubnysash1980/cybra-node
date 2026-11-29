# CYBRA work map

Start here: [`docs/CYBRA_RECOVERY_INDEX.md`](./CYBRA_RECOVERY_INDEX.md) — one-page recovery/mapping index.

Last reconciled: 2026-11-29
Repository: https://github.com/Lubnysash1980/cybra-node
Scope: repository work only. This document does not claim that Termux, PM2, a domain, or any live node was changed.

## Verified repository baseline

Source branch: `feature/cybra-readonly-contract-catalog-20261128`

- Catalog target: 500 records.
- Current catalog: 182 records.
  - 163 legacy TUI/menu actions (not smart contracts).
  - 14 Solidity source files (source presence is not deployment proof).
  - 5 automation modules awaiting validation.
- TUI audit: 146 displayed items, 145 dispatch cases, 0 duplicate dispatch IDs.
- Solidity test files: 12, tracked separately from deployable source.
- Confirmed on-chain deployments in the catalog audit: 0.
- Remaining catalog capacity: 318 records, to be added only when each item has a real source, purpose, and status.
- Existing static read-only UI: `catalog/index.html`, data: `catalog/contracts.json`, menu inventory: `catalog/menu_inventory.json`.

## Workstreams and current state

| Workstream | Repository evidence | State | Next completion gate |
|---|---|---|---|
| 500-item catalog | `catalog/contracts.json`, `catalog/README.md` | 182/500 inventoried | Reconcile real module/source tree; add only unique, source-backed records; never pad with invented contracts |
| Read-only catalog panel | `catalog/index.html` | Present | Validate JSON loading, counts, filters, mobile layout |
| TUI/menu handlers | `docs/CYBRA_MENU_RECONCILIATION.json`, `catalog/menu_inventory.json` | 140 IDs overlap; 23 legacy IDs absent from current menu; 6 current menu IDs are not in legacy catalog; 20 legacy handler paths absent from tree | Recover/relocate missing handlers and reconcile 5 menu-only entries without deleting or renumbering entries |
| Solidity contracts | 14 non-test Solidity sources | Source present; compilation/deployment not proven by this catalog | Run pinned compiler/tests; review access control, reentrancy, accounting; deployment requires independent chain/address/tx evidence |
| V2Pool / PancakeSwap | `docs/CYBRA_POOL_INTEGRATION_MAP.md`, `docs/CYBRA_CONTRACT_INVENTORY.json` | V2 not located in inspected branches; V3 read-only audit module found on separate diverged branch, not integrated | Search V2 history; review and selectively integrate the four V3 audit files without merging the 166-commit divergence |
| Token development | repository has token-related Solidity sources | Not equivalent to live token or liquidity | Verify chain ID, source, tests, token address, pool and transaction evidence independently |
| NEURO / 500 module | `modules/module_500_neuro/README.md` | Guarded patch workflow present; requires baseline and Parliament approval | Verify baseline, tests, proposal/apply gates; NEURO must not self-approve or deploy |
| GitHub OAuth | `feature/cybra-github-oauth-20261129:openid/server.js`, branch package scripts | Code present; live callback not verified | Add integration tests; verify cookie/state handling, proxy/base URL, GitHub callback and user persistence without exposing secrets |
| Node / PM2 | `docs/CYBRA_NODE_MAP.md`, `docs/CYBRA_NODE_INVENTORY.json`, `ecosystem.config.js` | 4 PM2 source entries and 8 control-plane components mapped; live Termux state unknown | Expand recursive file/dependency map; reconcile against a backed-up PM2 snapshot only; do not restart, stop, delete, or rewrite PM2 |
| Module recovery | `docs/CYBRA_MODULE_INVENTORY.json` | 84 module directories / 82 unique numeric IDs; duplicate IDs 111 and 412; 51 modules contain test-path entries | Map dependencies, actual test harnesses and source-backed readiness; reconcile duplicate IDs before renaming |
| Domain connection | No live DNS/TLS/HTTP verification in this repository audit | Unverified | Verify DNS, TLS, reverse proxy and health endpoint before claiming connected |

## Node mapping findings (2026-11-29)

- PM2 source definitions: `cybra-autonode`, `cybra-watchdog`, `cybra-orchestrator`, `cybra-executor`. These are Git definitions, not the phone's live process list.
- Mapped node/control-plane components: autonode, watchdog, orchestrator, executor, controllers, self-heal, SRC snapshot/recovery, snapshot cascade.
- Important overlap to resolve later: watchdog runs an orchestrator `run` cycle every default 900 seconds while the separate PM2 orchestrator daemon runs scheduler ticks every 600 seconds. No runtime change has been made.
- Watchdog invokes self-heal and SRC recovery; source code shows these can issue PM2 start/restart commands, create Git commits, restore files or invoke bootstrap. They are not passive read-only monitors.
- Autonode can rewrite its RPC config during endpoint recovery and uses `$HOME/CYBRA` paths even though the ecosystem supports `CYBRA_HOME`; configuration precedence remains a mapping item.
- Module 114/121 READMEs are generated placeholders; source paths were mapped separately.
- Detailed paths, function names, source blob SHAs, side effects and evidence limits are in `docs/CYBRA_NODE_INVENTORY.json`.

## Module and menu recovery findings (2026-11-29)

- The tracked tree contains 84 `modules/module_*` directories, all with README and at least one mapped entrypoint; this is file presence, not readiness.
- There are 82 unique numeric module IDs. IDs 111 and 412 are duplicated by two differently named module directories each.
- 51 module directories contain test-path entries; 4 contain Solidity source files. The inventory lists exact entrypoints, test paths, Solidity paths, state/snapshot presence and file counts.
- The 163 legacy catalog actions and 146 current menu inventory records overlap on 140 numeric IDs. There are 23 legacy-only IDs and 6 menu-only IDs (including exit item 0).
- Of the 23 legacy-only entries, 20 point to handler paths absent from the tracked tree and 3 have paths present but are not represented in the current menu inventory. This is a recovery queue, not proof that the functionality is permanently lost.
- New detailed records: `docs/CYBRA_MODULE_INVENTORY.json` and `docs/CYBRA_MENU_RECONCILIATION.json`.

## Contract mapping findings (2026-11-29)

- Structured source inventory: `docs/CYBRA_CONTRACT_INVENTORY.json`; human-readable map: `docs/CYBRA_CONTRACT_MAP.md`.
- Exact Solidity paths mapped: 10 files in `src/` and 4 in `modules/module_124_timelock`, `module_125_anchor`, `module_137_escrow`, and `module_147_reputation_v2`.
- Recursive tree scan found 12 Solidity test files (the existing catalog README count of 11 was corrected); no tests were executed in this mapping pass.
- V2Pool/V3Pool: no obvious PancakeSwap/V2/V3/pool/router/factory/quoter/position-manager paths found in the tracked tree path scan. Content-level search and historical branch reconciliation remain open; do not infer implementation or deployment.
- Token module path located: `modules/module_133_tokens/`; source/runtime/on-chain state still requires mapping.

## Pool integration branch finding (2026-11-29)

- `feature/pancakeswap-v3-readonly-audit` contains `modules/module_153_pancakeswap_v3_audit/` with README, read-only audit helper, launcher and four test cases.
- The module audits transaction/receipt and ERC-20/ERC-721 Transfer logs; it does not create or manage a pool and has no transaction-send path.
- Branch comparison: V3 branch is 8 commits ahead / 166 behind the primary catalog branch and contains 9 changed files. Do not merge the whole branch; only consider a four-file module transplant after separate review.
- No dedicated V2 factory/router/pair module has been located yet. See `docs/CYBRA_POOL_INTEGRATION_MAP.md`.

## Required evidence labels

- `source-present`: file exists in Git.
- `static-check-passed`: parser/linter/schema check passed.
- `tests-passed`: named test suite passed.
- `runtime-verified`: service was exercised in a real runtime.
- `onchain-confirmed`: chain ID + contract address + transaction hash independently verified.

Never upgrade a status without its corresponding evidence.

## Commit discipline

1. Work on a feature branch; do not silently merge to `main`.
2. One coherent change per commit.
3. Every commit updates this map when scope/status/counts change.
4. GitHub Actions runs on every branch push/PR; `scripts/cybra-map-audit.js` validates catalog and mapping inventories when present and publishes a per-commit report artifact.
5. Preserve local data, `.env`, PM2, logs, wallet files, and existing processes.
6. Never commit secrets, private keys, seed phrases, OAuth client secrets, or JWT secrets.

## Next ordered tasks

1. Validate catalog, node, module, menu and contract mapping inventories in CI.
2. Reconcile the 163 legacy actions against actual handler definitions and file existence.
3. Reconcile all 14 Solidity sources and 12 test files; run reproducible compiler/tests.
4. Inventory V2 and V3 pool implementations independently; test read-only RPC and ABI compatibility.
5. Review token contracts and liquidity configuration; no signing, transactions, or deployment in audit steps.
6. Add focused OAuth tests and verify runtime only after local secrets are configured.
7. Continue toward 500 only with evidence-backed records and updated counts.

## Audit limitation

This map records what was verified in GitHub files during this pass. It does not claim that every recent commit or every branch has been fully reconciled, and it does not claim that a node, PM2 process, domain, pool, or contract is live.


## Taxi mapping extension (2026-11-29)

- Detailed source-only map: `docs/CYBRA_TAXI_MAPPING.md`.
- Confirmed main-branch components: `ecosystem.config.js`, `bin/cybra_taxi_events.py`, booking/menu handlers and the 200–259 taxi module family.
- Critical implementation gaps: the event worker removes queue items with RPOP before durable acknowledgement; event IDs are not visibly deduplicated; module lookup can select ambiguous duplicate numeric directories; malformed event shapes are not schema-validated.
- Confirmed placeholder handlers: module 217's dispatch/optimization actions and module 232's route-optimization actions print placeholders rather than implementing nearest-driver or road-route algorithms.
- Main ecosystem config declares substantially more PM2 processes than the four-process recovery inventory, and uses a different root expression. These are branch/configuration differences; neither proves the phone's live process table.
- Taxi runtime, Redis connectivity, geolocation, routing provider, payments, and live dispatch remain unverified. Do not restart or modify production PM2 from this mapping result.


## Taxi implementation gate (2026-11-30)

- Added `docs/CYBRA_TAXI_IMPLEMENTATION_GATES.md` on this feature branch.
- Inspected the exact main-branch taxi worker, modules 217/232 and PM2 ecosystem source. Confirmed destructive `RPOP`, weak event-shape validation, glob-based module lookup, swallowed Redis errors, and placeholder dispatch/routing actions.
- The implementation-gates document specifies atomic claim/ack, at-least-once delivery with idempotent handlers, dead-lettering, event schema, exact-path allowlisting, nearest-driver acceptance tests and a route-provider contract.
- Important branch boundary: these taxi runtime source files are confirmed on `main` but are not present at the same paths on this mapping branch. No claim is made that their code has been repaired. Next step is a reviewed, isolated source transplant followed by tests; do not merge the divergent PancakeSwap V3 branch or touch live PM2.
- Evidence status remains: source-present only; no taxi patch tests or Termux runtime verification have been performed.
