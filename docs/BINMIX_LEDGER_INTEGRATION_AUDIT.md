# Binmix → Ledger / Stake Dump integration audit

Status: **reviewed, NOT integrated, NOT production-ready**.

## Existing source modules
- CYBRA/bin/cybra_binmix: daemon queue, 60-second snapshots, timestamped environment files, SHA-256 link of previous/current ULTRA values, 100 snapshot retention.
- CYBRA/modules/module_102_binmix_daemon/binmix.py: hashes five sources (system, users, chain, time, os.urandom), produces SHA-256 digest; documentation says freshness <1h but is_ok() does not validate timestamps.
- CYBRA/bin/cybra-binary-evolution.py: backup tar and restore controller; token authorization currently returns False; restore extracts to live CYBRA without independent archive signature and transaction rollback.
- cybra-node/modules/stakeawtodump/bin/{dump.sh,restore.sh}: wrappers to dump and restore dispatchers.

## Security and correctness blockers
1. Binmix hash chain is not a cryptographic signature and is not an independent trusted SHA-256 manifest for Ledger assets.
2. The daemon's 'push' operation can write Git history and must not be invoked by Ledger runtime without explicit authorization.
3. The mixer state must validate freshness, source availability, and digest schema; never treat missing inputs as secure entropy.
4. Snapshot files are not Ledger backups; require independent immutable manifest and verified data restore.
5. The binary evolution controller's archive extraction and rollback need isolated staging, verified manifest, atomic promotion, and a tested rollback.
6. Cron and PM2 must not trigger unsafe restore: cybra-node autorestore is fail-closed while safe implementation is pending.
7. Dump wrapper must propagate every nonzero exit code and must not print 'dump done' on failure.

## Proposed read-only integration contract
- Binmix supplies optional `snapshot_id`, `timestamp_utc`, `mix_sha256`, and `chain_link_sha256` for audit metadata only.
- Ledger independently verifies its own signed/trusted manifest, file SHA-256 inventory, journal chain, and recovery tests.
- Stake Dump invokes backup in isolated staging, validates exit statuses, and publishes only a verified snapshot.
- No automatic PM2 kill, Git push, funds movement, or production restore in scheduled tasks.

## Acceptance tests required
- Mixer stale/missing/corrupt state; deterministic input fixtures and digest validation.
- Daemon queue timeout, concurrent requests, PID lock, rotation, snapshot ordering and chain tampering.
- Dump command failure propagation; interrupted archive, symlink/traversal, oversized payload, wrong manifest.
- Ledger recovery in staging; power-loss simulation, PM2 restart failure, atomic rollback, idempotent replay.
- GitHub Actions Linux + Termux runtime; cron overlapping runs, lock acquisition, exit status and log rotation.
- Cross-repository version pinning, integration API documentation, no-secret logging.

Merge gate: **all relevant CI green plus real recovery evidence**. Do not promote Golden Smart Dump based on synthetic tests.
