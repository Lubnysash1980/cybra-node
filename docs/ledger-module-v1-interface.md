# CYBRA Ledger V1 — proposed module contract

Status: design contract, implementation and release verification pending. Existing financial core is not modified.

## Integration boundary
Ledger owns balances, immutable journal, transaction identity, escrow state and reconciliation. Hub owns scheduling, CI, logs and deployment. Site consumes authenticated versioned API; it must not write balances directly. Bank adapters own external settlement confirmation. Use integer minor units, explicit currency (UAH/USD/EUR or separately identified token), idempotency keys and atomic journal writes. Reject unauthorized operations and mismatched currency or amount. Never treat a QR scan alone as settlement confirmation.

## Proposed interface
- `GET /v1/health`: readiness and version, no secrets.
- `GET /v1/balances/{accountId}`: authorized balance view.
- `POST /v1/transfers`: authenticated idempotent transfer request.
- `POST /v1/holds`, `POST /v1/holds/{id}/release`, `POST /v1/holds/{id}/refund`: validated escrow transitions.
- `GET /v1/transactions/{id}`: authorized transaction status.
- Snapshot and restore are privileged offline operations, not public endpoints.

These routes are proposed, not a claim that they exist. Maintain backward compatibility within V1; breaking changes require V2. Pin module Git commit or signed release tag; never track a mutable branch in production.

## Runtime
Local devices only; no VPS requirement. PM2 supervises the worker, nohup is the alternative supervisor, Cron may trigger a one-shot job every ten minutes or monitor the supervisor. Use one shared lock per job and do not run duplicate supervisors. ENV holds configuration references; secrets remain outside Git and public site assets. Hub invokes tests through an explicit allowlisted command; AutoFix operates on a separate branch and cannot deploy or merge without passing gates. Multi-device operation requires a single authoritative writer or proven consensus and fencing; no independent competing balance writers.

## Release gates
- Trace every mapping ID to executable tests and implementation, record actual run and commit SHA.
- Verify atomicity, replay/idempotency, authorization, escrow and bank reconciliation in isolated tests.
- Verify Board → Ledger → Smart Dump → restore using matching authorized snapshots, ID/order/hash integrity and recovery checks.
- Snapshot manifest includes schema version, commit SHA, journal checkpoint and SHA-256; authenticate manifests, encrypt sensitive backups, test restore on isolated copies. Do not promote Golden Smart Dump until validated.
- Verify PM2/nohup/Cron/ENV on actual local runtime; retain last 50 completed evidence records without secrets.
- Require review and successful release gates before V1 tagging, deployment or enabling real-money operations. HTTP 403 and real snapshot/Golden Smart Dump remain unresolved until evidence exists.
