# CYBRA Taxi reliability implementation report

Date: 2026-11-30
Branch: `feature/cybra-taxi-reliability-20261130`
Base: `main`

## Implemented source

| File | Implementation | Evidence |
|---|---|---|
| `bin/cybra_taxi_events_v2.py` | Versioned event envelope validation, exact handler allowlist, Redis processing list, result-before-ack, duplicate marker, bounded retries and dead-letter queue | Source committed; Python compile and unit tests passed in GitHub Actions |
| `bin/cybra_taxi_dispatch.py` | Fresh/available driver selection, Haversine distance, deterministic tie-break, atomic Redis Lua assignment | Source committed; Redis integration pending |
| `bin/cybra_taxi_route.py` | HTTPS-only OSRM-compatible provider adapter; explicit unavailable response if unconfigured | Source committed; provider integration pending |
| `tests/test_taxi_reliability.py` | Unit tests for event validation, coordinate checks, nearest candidate, stale driver rejection and missing provider | Source committed; Python compile and unit tests passed in GitHub Actions |
| `.github/workflows/cybra-taxi-reliability.yml` | Python compile + unittest + shell syntax CI job | Workflow committed; GitHub Actions run 4 succeeded |

## Event contract

Only `ai.matched` is enabled in this worker version. Payload:
```json
{
  "schema_version": 1,
  "id": "producer-generated-unique-id",
  "type": "ai.matched",
  "source": "trusted-producer",
  "occurred_at": "2026-11-30T12:00:00Z",
  "data": {
    "ride_id": "ride-123",
    "rider_lat": 50.45,
    "rider_lon": 30.52
  }
}
```

Other event types are rejected until their handlers and state transitions are verified. Run exactly one worker instance. The worker is not wired into PM2 and does not replace the current production worker.

## Redis data contract

- Driver location hash: `cybra:taxi:drivers:locations`; field is driver ID; value is JSON with `lat`, `lon`, `available`, `updated_at`.
- Assignment hash: `cybra:taxi:ride:assignments`; field is ride ID; value is the assignment record.
- Queue: `cybra:taxi:events`; processing: `cybra:taxi:events:processing`; results: `cybra:taxi:events:processed`; dead letters: `cybra:taxi:events:dead`.
- Driver coordinates must be fresh (default 180 seconds). The dispatch result is straight-line distance, not road distance or ETA.

## Deployment safety

No PM2 config, existing taxi source, Redis data, wallet, payment, token or deployed contract was modified. Do not enable the new worker until CI passes and the queue/driver schemas are validated against a separate Redis database. Road routing remains unavailable until an HTTPS provider base URL is explicitly configured.

## CI evidence\n\n- GitHub Actions run: `46316818121` — completed successfully.\n- Python compile: passed.\n- Unit tests: passed (12 tests).\n- Shell syntax: passed.\n- This is CI evidence only; no Redis/Termux/live runtime test was run.\n\n## Remaining gates

1. Wait for GitHub Actions and fix any failing checks.
2. Add isolated Redis integration tests for atomic assignment, duplicate ride, changed driver snapshot, worker restart and retry exhaustion.
3. Confirm the real producer can emit the documented schema.
4. Review exact business semantics for the remaining ride/payment/wallet event types before adding them.
5. Only then prepare a separate, backed-up Termux deployment procedure.
