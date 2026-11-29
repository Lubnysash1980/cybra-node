# CYBRA taxi worker repair — 2026-11-29

Branch: `fix/cybra-taxi-worker-20261129`  
Base: `main`  
Scope: isolated source repair. The default branch and live Termux runtime were not changed.

## Changes committed

- `bin/cybra_taxi_events.py`
  - Uses configurable `CYBRA_HOME`, queue name, retry limit and idle interval.
  - Claims queue entries into a processing list atomically with Redis `LMOVE`; falls back to `RPOPLPUSH` for older Redis.
  - Recovers unacknowledged processing entries after restart.
  - Validates event object, supported event type and data object; malformed/unsupported events go to an invalid list.
  - Assigns an ID to legacy events that do not contain one, and validates explicit IDs.
  - Resolves module entrypoints only when exactly one matching `main.sh` exists; duplicate module directories fail closed.
  - Tracks attempts, retries with a bounded delay, and moves exhausted events to a dead-letter list.
  - Persists event result and completion marker before acknowledging the processing entry.
  - Records structured stderr/stdout excerpts for handler failures.
- `tests/test_cybra_taxi_events.py`
  - Covers event ID/schema defaults, unknown event rejection, malformed data rejection, argument mapping and ambiguous module resolution.
- `ecosystem.config.js`
  - Uses `CYBRA_HOME` when set; otherwise resolves `$HOME/CYBRA`.

## Delivery and safety limits

- Semantics are **at-least-once**, not exactly-once. A handler may run again if the process crashes after its side effect but before the completion marker is stored. Taxi handlers must be made idempotent before production rollout.
- Invalid and dead-letter queues require operator monitoring and a documented replay procedure.
- The worker still calls existing module handlers; this patch does not turn taxi payment, wallet, fare, nearest-driver or routing placeholders into production-ready functionality.
- No Redis data was read or changed. No PM2 process was restarted. No wallet signing, payment, payout or contract transaction was performed.
- Python unit tests and Termux/Redis integration tests have **not** been executed in this GitHub-only pass. Do not label this runtime-verified.

## Validation still required before deployment

1. Run `python -m unittest discover -s tests -p 'test_cybra_taxi_events.py'`.
2. Run Python compile check: `python -m py_compile bin/cybra_taxi_events.py`.
3. Test on isolated Redis: queue claim, restart recovery, invalid event quarantine, retry exhaustion, duplicate event and Redis <6.2 fallback.
4. Verify every EVENT_MAP module has exactly one intended handler and that each handler accepts the argument contract emitted here.
5. Compare with phone-side Git status and PM2 snapshot; back up Redis taxi keys before any rollout.
