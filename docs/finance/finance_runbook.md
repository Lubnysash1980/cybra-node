# Finance emergency runbook — G8 mock only
Scope: PR stacked after PR74. Both LIVE flags are false. All production gates remain open. Existing low-level Ledger CLI, PM2, HUB, Watchdog and Action Smart Dump are not modified. Only mock provider and risk entry points have the emergency guard; do not treat this as production-wide control.
## Kill switch
Path: ~/.local/state/cybra-finance/KILL_SWITCH, owner-private root 0700/file 0600. Environment FINANCE_KILL_SWITCH=1 (or any unrecognized non-off value) stops mutations. Missing file is off in mock only; invalid/unreadable file or directory is active. A corrupt state cannot be cleared through the normal command. Guard runs before risk/fraud and before mock mutation, checked again before POST. A switch cannot undo a request already dispatched; no atomic cancellation of in-flight operations is claimed.
Operator commands from a verified G8 checkout (owner-local sandbox only):
```sh
python -B ledger/base/finance_control.py kill-status
python -B ledger/base/finance_control.py kill-engage --operator owner --reason "incident review" --incident inc-001
python -B ledger/base/finance_control.py recovery-run
python -B ledger/base/finance_control.py dlq-list --operator owner --reason "incident review"
python -B ledger/base/finance_control.py recovery-review --plan /absolute/plan.json --sha PLAN_SHA256 --operator owner --reason "reviewed report"
python -B ledger/base/finance_control.py kill-clear --sha PLAN_SHA256 --operator owner --reason "reviewed incident" --incident inc-001
```
The incident marker is exclusive-created and fsynced before snapshot. Snapshot failure never reopens mutations. Optional --key-file points to a separately provisioned private 0600 random 32-byte key; no keys in Git, chat or logs. No dump key is created implicitly. The CLI expects pre-provisioned private sandbox files idem-sandbox.sqlite and risk-sandbox.sqlite under the finance state root; prior tests used disposable databases, not these persistent files. Do not copy live DBs to those names. If missing, engage still stops, reports snapshot failed, and recovery refuses missing data.
## Recovery
GET statement/status remain permitted during stop. The CLI makes an offline manual-review plan because no real provider is provisioned. Unit tests inject a mock provider to verify matching reference, amount, currency, invoice ID, status and timestamp. Run is read-only for financial state. Review binds plan checksum, incident and unresolved-state digest, audits operator/reason; it records review ONLY. It does not mark pending or uncertain invoices completed/failed, credit balances or authorize retries. Clear checks review and current unresolved-state digest and matching incident; environment stop may remain active. No automatic resume; unresolved entries remain blocked. Production authenticated resolution and independent settlement are open.
## Local encrypted Smart Dump
```sh
python -B ledger/base/finance_control.py dump-create --key-file /private/snapshot.key
python -B ledger/base/finance_control.py dump-verify --archive /private/archive.json --key-file /private/snapshot.key
python -B ledger/base/finance_control.py dump-restore --archive /private/archive.json --key-file /private/snapshot.key --dest /new/private/isolated-restore
```
SQLite backup API creates consistent snapshots per database, not a cross-DB atomic cut. Stop first; reconcile any preexisting in-flight writes. The two snapshots are idem and G7 risk/audit/event/DLQ, encrypted locally using AES-256-GCM, per-file SHA-256 and SQLite integrity/schema checks. Restore only to new directory; never replace running DBs. Existing Ledger/escrow snapshots are governed by Ledger mapping, not this archive. Existing Action Smart Dump explicitly excludes financial DBs; do not add these archives or keys to its remote GitHub allowlist. No cron installation or automatic recovery. A future production snapshot policy and cross-store cut must be reviewed independently.
## Delivery
G8 deliver_pending sends stable finance.* event IDs with three durable attempts, backoff, exact event-ID ACK and DLQ on failure. LocalInbox fsyncs an owner-private file before acknowledging and deduplicates matching events. It is a local receiver test, NOT the existing HUB's actual ingress or operator notification. Real receiver authentication, timeout, ACK semantics, dedupe and operator delivery must be established. The G7 mock emit function remains a fixture; don't use it for G8 delivery. Inspect DLQ with the CLI. No payment retry or provider calls from DLQ. No schedule/config changes. No claim of production on-call coverage.
## Incident rules
- Stop first for financial anomaly; then inspect state, create/verify dump, review read-only recovery report and DLQ.
- Escalate unmatched/duplicate transactions to authorized PSP support; contact and SLA to be established with merchant agreement. A missing row is not evidence of absence.
- Never edit/delete idempotency rows, manually release money or force retry based on time alone.
- If audit unavailable, stop remains effective; treat loss of audit as a separate incident.
- Issue #73 tracks real branch protection; do not substitute review comments for required checks. G8 draft follows PR74 and PR72; no merge, deployments or live activation.
## Tests
12 new G8 methods + 41 prior = 53 declared. Actual test report pending. G8 mock guard, proposal review, encrypted local snapshot and local ACK/DLQ are test scope; full operational/production readiness is not.
