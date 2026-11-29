# CYBRA taxi and mapping extension

Mapped: 2026-11-29  
Repository: Lubnysash1980/cybra-node  
Source baseline: `main` plus the recovery map in `feature/cybra-readonly-contract-catalog-20261128`.  
Target work branch: `feature/cybra-mapping-taxinode-20261129`.

This is a source-only map. It does not claim that the Termux runtime, Redis, PM2, external map provider, payments, drivers, or live rides were tested.

## 1. Taxi subsystem paths confirmed on main

- `ecosystem.config.js` declares `taxi-events` with entry `bin/cybra_taxi_events.py`.
- `bin/cybra_taxi_events.py` consumes Redis list `cybra:taxi:events`, appends results to `cybra:taxi:events:processed`, updates `cybra:taxi:events:stats`, writes `state/taxi/events.jsonl`, and sends notifications.
- `modules/module_200_book_ride/main.sh` is a Redis hash-based booking stub using `cybra:taxi:booking:data`.
- `modules/module_200_taxi_menu/main.sh` is a separate Redis hash-based menu stub using `cybra:taxi:taxi:data`.
- `modules/module_217_dispatch_nearest/main.sh` is currently a generic generated handler; it stores simple records in `cybra:taxi:dispatch:data`. Its `estimate/calc/score/forecast/optimize/dispatch` actions only print an AI placeholder. No nearest-driver distance calculation is implemented in this file.
- `modules/module_232_ai_route_optimize/main.sh` is currently a generic generated handler; its AI actions only print a placeholder. No routing engine is implemented in this file.

The main branch contains a taxi module family numbered 200–259, including booking, cancellation, status/history, pricing, driver registration/status, accept/complete ride, payouts, wallet, analytics, map, media, matching and ratings. The existence of a directory or menu item is not proof that its business behavior is implemented.

## 2. Event-worker risks found by source inspection

1. **Destructive queue read before validation:** worker uses Redis `RPOP`; a process crash after pop and before result persistence loses the event. Replace with reliable claim/ack semantics (e.g. Redis Streams consumer groups or processing list + atomic move) only after tests.
2. **Weak input validation:** malformed JSON is diverted, but valid JSON with wrong shape/type can reach dispatch; validate schema, event ID, event type, and data types before executing a module.
3. **Duplicate delivery/idempotency:** no durable deduplication by event ID is visible in this worker; retries can execute the same action more than once.
4. **Unsafe generic module lookup:** `find_module` chooses the first matching directory by glob order. Duplicate numeric module directories exist in this repository; dispatch should use an explicit allowlisted event-to-exact-path registry.
5. **Command argument semantics:** ride events pass only ride ID (or the event verb when missing); module handlers may interpret that as an action rather than an ID. Define and test an explicit event contract for every event.
6. **Redis failures are hidden:** helper `rd` returns an empty string on errors, so queue/metrics/notification failures can be indistinguishable from empty results.
7. **Hard-coded root:** worker sets root to `$HOME/CYBRA`, while other components may support configurable `CYBRA_HOME`. Align only after checking the Termux install path.
8. **Broad exception suppression:** notification and Redis errors are swallowed; emit structured error records and health counters.

## 3. Taxi implementation gaps to close

- One canonical ride state machine with allowed transitions and immutable event IDs.
- Separate rider, driver, vehicle, and operator identities and authorization checks.
- Driver availability/heartbeat and location freshness checks.
- Geospatial nearest-driver search with bounded radius, stale-location rejection and deterministic tie-breaking.
- Route distance/time from a configured routing provider; never treat straight-line distance as road distance.
- Fare estimate and final fare with versioned tariff, currency, rounding and surge rules.
- Payment integration as an isolated adapter; no wallet signing or automatic transfers in the event worker.
- Cancellation/refund/dispute rules and auditable receipts.
- Privacy retention rules for location and trip history.
- Tests for retries, duplicate events, malformed payloads, Redis outage, worker restart and concurrent dispatch.

## 4. Mapping corrections / known repository inconsistencies

- The recovery inventory maps four PM2 definitions in its historical source branch; `main/ecosystem.config.js` currently declares a larger set of processes. Treat them as different branch snapshots, not one live process table.
- The main ecosystem config uses `process.env.HOME + '/CYBRA'`, while the recovery node map describes `CYBRA_HOME || __dirname` in its mapped branch. Resolve this configuration drift before runtime changes.
- The recovery catalog reports 182/500 records: 163 legacy menu actions, 14 Solidity sources and 5 automation modules. These are different record classes, not 182 deployed contracts.
- The recovery map reports 146 menu inventory records, 145 dispatch cases, 140 ID overlaps, 23 legacy-only IDs and 6 current-only IDs. Reconcile IDs and exact handler paths before restoring missing menu entries.
- The mapping audit script in `scripts/cybra-map-audit.js` hard-codes expected counts and checks file existence. It is a consistency assertion, not a runtime or functional test.

## 5. Safe next sequence

1. Preserve the phone's current Git status, PM2 dump/jlist and Redis snapshot before any repair.
2. Run a read-only local inventory and compare it with this source map.
3. Repair event-worker reliability and schema validation in an isolated branch, with unit tests.
4. Replace taxi placeholders incrementally: booking state machine, driver heartbeat/location, nearest dispatch, route provider adapter, fare calculation.
5. Validate each module against Redis using an isolated test database, not production keys.
6. Only after explicit review, deploy selected changes to Termux. Never run automatic wallet signing, token approvals, payouts, or contract deployments as part of taxi startup.
