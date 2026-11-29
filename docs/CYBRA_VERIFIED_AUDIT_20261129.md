# CYBRA verified repository audit — 2026-11-29

Repository: Lubnysash1980/cybra-node  
Audit branch: feature/cybra-mapping-taxinode-20261129  
Audited commit before this report: 8b243c02a0aba552735c074a119dd81a6f912f10  
Default branch: main (188aa9eb7d9d4d1fb48e54d984659af554b49912)

This is a Git-source audit only. No Termux device, PM2 runtime, Redis instance, live taxi journey, external map provider, wallet, or deployed contract was accessed or changed.

## Verified findings

### Repository and mapping
- Recursive tree at the audit commit contains 2,380 entries and is not truncated.
- Existing mapping documents: docs/CYBRA_WORK_MAP.md, docs/CYBRA_TAXI_MAPPING.md, docs/CYBRA_CONTRACT_MAP.md, docs/CYBRA_CONTRACT_INVENTORY.json.
- The work map explicitly distinguishes repository evidence from live runtime evidence.
- Existing work map reports 84 module directories / 82 unique numeric IDs, duplicate numeric IDs 111 and 412, 51 modules with test-path entries, and menu reconciliation counts. These are repository inventory figures, not readiness claims.

### Contracts
- Inventory records 14 non-test Solidity source files and 12 Solidity test files.
- Catalog target 500 currently contains 182 records divided into 163 legacy menu actions, 14 Solidity sources, and 5 automation modules. These are not 182 smart contracts.
- The inventory reports zero independently confirmed deployments.
- Foundry configuration is recorded as solc 0.8.24, optimizer enabled, 200 runs, viaIR, Shanghai EVM. No compiler or test command was run in this audit.
- PancakeSwap V2 implementation was not identified by the documented path scan. A V3 read-only audit module is documented on a separate branch; it is not a pool manager and must not be represented as V3 trading/pool support.

### Taxi
- main/ecosystem.config.js declares taxi-events with bin/cybra_taxi_events.py.
- bin/cybra_taxi_events.py maps event types to numeric modules and discovers module entrypoints by glob. This is unsafe where duplicate numeric module directories exist; use a reviewed explicit allowlist of exact paths.
- The worker reads its queue using Redis RPOP. A crash after pop and before durable result persistence can lose an event. Introduce atomic claim/ack or Redis Streams only with isolated tests and migration plan.
- The worker accepts JSON objects without a complete per-event schema contract, has no visible durable event-ID deduplication, and suppresses some Redis/notification failures.
- modules/module_217_dispatch_nearest/main.sh stores generic records in a Redis hash. Its estimate/calc/score/forecast/optimize/dispatch/chat/resolve actions only echo a placeholder; no nearest-driver geospatial calculation is present in this file.
- modules/module_232_ai_route_optimize/main.sh similarly stores generic records and echoes a placeholder for route/AI actions; no road-routing provider integration is present in this file.
- These source facts mean taxi dispatch and routing are not verified as operational features.

### Runtime / PM2
- main/ecosystem.config.js builds CYBRA root as process.env.HOME + '/CYBRA'. This does not honor CYBRA_HOME in the shown source.
- The ecosystem file declares 21 PM2 app entries, including taxi-events. This is a source configuration count only, not a count of currently running processes.
- No PM2 command, restart, deletion, Redis write, or phone-side action was performed.

## Repair order (safe, incremental)

1. Capture local Termux evidence first: git status, branch and HEAD, PM2 jlist/dump backup, Redis ping and a scoped taxi-key backup. Do not clear or restart PM2.
2. Replace taxi worker's destructive RPOP flow with a tested claim/ack design. Preserve malformed events in a dead-letter stream/list; include event_id, schema_version, received_at, attempt_count and last_error.
3. Define strict JSON schemas for every EVENT_MAP event and reject invalid/missing IDs before dispatch.
4. Replace glob-based find_module with a static event-to-exact-path allowlist; fail closed on duplicate module IDs.
5. Add durable idempotency keyed by event_id and tests for retry, duplicate, crash, Redis outage and concurrent workers.
6. Implement nearest-driver search only after agreeing the coordinate source and freshness rules. Use Haversine only for a coarse radius filter; do not label straight-line distance as road distance.
7. Add a routing adapter behind a provider interface; do not hard-code provider credentials or claim route ETA until provider response is validated.
8. Keep fare, payment, wallet signing, payouts and contract deployment outside the event worker. Require explicit review and separate authorization.
9. Map all 14 Solidity sources to imports, inheritance, roles, external calls and test files; run pinned Foundry tests in CI before any contract modification.
10. Reconcile the 500-record catalog by record class and evidence. Do not pad the catalog or count menu items as contracts.

## Evidence labels
- source-present: tracked file exists.
- static-check-passed: parser/schema/static check actually ran and passed.
- tests-passed: named test suite actually ran and passed.
- runtime-verified: service was exercised in the target runtime.
- onchain-confirmed: chain ID, address, transaction hash and source/version association independently verified.

Do not upgrade a status without the corresponding evidence.
