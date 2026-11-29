# CYBRA taxi implementation gates

Date: 2026-11-30
Branch: `feature/cybra-mapping-taxinode-20261129`
Scope: source-backed implementation specification; no live runtime, Redis, PM2, maps provider, payments, wallet or chain actions.

## Confirmed source baseline

The main-branch sources inspected for this gate are:

- `bin/cybra_taxi_events.py` — Redis list worker; currently removes with `RPOP`, accepts any decoded JSON value, resolves modules by glob, and suppresses Redis errors.
- `modules/module_217_dispatch_nearest/main.sh` — storage/list/cancel stub; dispatch and estimate actions are placeholders.
- `modules/module_232_ai_route_optimize/main.sh` — storage/list/cancel stub; route optimization actions are placeholders.
- `ecosystem.config.js` — starts `taxi-events`; root is hard-coded as `$HOME/CYBRA`.

These sources were inspected on `main`. They are not present as tracked files on this mapping branch at the same paths, so this branch must not be described as having deployed or repaired them.

## Required event envelope

Every event must be a JSON object with:

- `schema_version`: integer, initially `1`.
- `id`: non-empty stable producer-generated event ID (maximum 128 characters).
- `type`: allowlisted event type.
- `occurred_at`: ISO-8601 timestamp with timezone.
- `source`: non-empty producer identifier.
- `data`: object whose required fields are validated per event type.

Reject non-object JSON, missing fields, unknown event types, invalid IDs, non-object data and invalid field types into a quarantine/dead-letter stream. Never dispatch malformed input.

## Reliability requirements for the worker

1. Claim work atomically into a processing list (e.g. `RPOPLPUSH` or Redis Streams consumer groups); do not destructively pop before durable processing.
2. Acknowledge/remove the claimed item only after the result and audit record have been persisted.
3. On restart, recover or requeue unacknowledged work. Keep a bounded retry count and dead-letter poison events.
4. Use the stable event ID for deduplication. Because taxi handlers can have external side effects, do not claim exactly-once execution unless each handler is idempotent; the achievable default is at-least-once delivery plus idempotent handler operations.
5. Replace glob-based module discovery with a reviewed event-to-exact-path allowlist. Reject paths outside the configured CYBRA root.
6. Check Redis command exit status and report failures; an empty response must not be treated as proof that a queue is empty.
7. Resolve root consistently as `CYBRA_HOME` first, then the documented Termux default. Do not change PM2 definitions as part of this source-only patch.
8. Do not let the event worker sign wallet transactions, move funds, issue token approvals, or deploy contracts.

## Dispatch module acceptance gates

### Module 217 — nearest-driver dispatch

- Define the driver record schema, availability state, coordinates, coordinate timestamp and service radius.
- Reject missing/out-of-range coordinates and stale driver locations.
- Calculate candidate distance using a documented geodesic formula and deterministic tie-breaking.
- Label the result as straight-line distance; never call it road distance or ETA.
- Require an explicit assignment transition with concurrency protection; do not silently assign the same driver to two active rides.
- Test no drivers, stale drivers, out-of-radius drivers, equal-distance ties, malformed coordinates and concurrent requests.

### Module 232 — route provider adapter

- Accept origin/destination coordinates and a configured provider adapter.
- Validate coordinates and provider response shape.
- Return provider distance, duration, provider ID, retrieval time and status.
- Distinguish provider road distance/ETA from local straight-line estimates.
- Add timeouts, bounded retries, rate-limit handling and a no-provider failure state.
- Never invent route distance or ETA when the provider is unavailable.

## Test gates before deployment

- Unit tests: event envelope validation, event-to-handler allowlist, event-ID deduplication, state transitions and argument encoding.
- Redis integration tests against an isolated database: worker crash after claim, crash after handler, duplicate event, Redis outage, retry exhaustion and restart recovery.
- Taxi module tests: stale location, radius boundary, concurrency, route-provider timeout and malformed provider response.
- Static checks: Python compile, shell syntax, JSON schema parse and mapping audit.
- Runtime deployment is a separate approval step after a backup of local files, PM2 state and Redis data. Do not restart or delete any existing process during the audit.

## Current status

- `source-present`: the three taxi source files and ecosystem entry were confirmed on `main`.
- `static-check-passed`: not yet established for a patch; no code patch was executed in this mapping pass.
- `tests-passed`: not established.
- `runtime-verified`: not established.
- `onchain-confirmed`: not applicable to taxi mapping; no chain action performed.

## Next implementation order

1. Bring the exact main-branch taxi worker and module files into an isolated integration branch without merging unrelated branch history.
2. Implement reliable claim/ack, validation, dead-lettering and explicit handler registry with unit tests.
3. Implement module 217 driver selection and safe assignment state transition.
4. Implement module 232 provider adapter and tests.
5. Re-run catalog, module and menu reconciliation; then request review before any Termux deployment.
