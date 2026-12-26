# StakeAutoDump · isolated QA / MAIN review lane

This module already declares MIT in its manifest and contains a complete MIT
license (Copyright (c) 2026 CYBRA / Lubnysash1980). The existing license and
original entrypoints are unchanged. The additive QA files are under the same
module license.

**Scope:** exact source baseline `f6ddf42f52b4324819d7b0a78c5d94e35b3ad1b2`; 21 paths, including
18 shell scripts parsed by `bash -n`, module manifest/license, component map,
and the existing snapshot menu placeholder. These are static source checks,
not a running scheduler, a verified Golden backup, stake/trading operation,
or controller approval. This module is a backup/supervisor stack, not
proof of financial staking or a financial wallet.

## TEST, MAIN review, independent verification / synchronization

Linux or Termux, Python 3.8+ and Bash. No third-party Python dependencies.
Original runtime tools are checked for **presence** only; they are not invoked
(except Bash syntax-only on hash-matched source). No installation occurs.

From the exact checked-out candidate:
```sh
python3 -B -m unittest discover -s modules/stakeawtodump/qa -p 'test_*.py' -v
python3 -B modules/stakeawtodump/qa/preflight.py --root "$PWD" --mode TEST > stake-test.json
python3 -B modules/stakeawtodump/qa/verify_preflight.py stake-test.json
python3 -B modules/stakeawtodump/qa/preflight.py --root "$PWD" --mode MAIN_REVIEW > stake-main.json
python3 -B modules/stakeawtodump/qa/verify_preflight.py stake-main.json
python3 -B modules/stakeawtodump/qa/verify_preflight.py stake-test.json --compare-main stake-main.json
```

Preflight intentionally returns exit 2, even when local source checks are
green. Run the review commands separately because the runtime remains
BLOCKED. Verifier exit 0 means receipt schema and SHA consistency, **not**
production acceptance. The optional `--scheduler-plan 1 0 0` describes a
proposed PM2/nohup/cron ownership topology, not the active process inventory.
One expected scheduler must be chosen; duplicate owners block the candidate.
Neither a configured PM2_HOME nor a declared topology is proof of isolation.
Never run the original install/start/stop/status/dump/restore scripts as part
of these checks. In particular, original status is not read-only.

The verifier compares sanitized evidence and exact pinned source; it does not
merge, synchronize real services, start PM2/nohup, modify crontab or Redis,
run daemons, archive live files, invoke network or Git writes, or move funds.
It rejects rehashed false approvals. A SHA by itself is not a signature or
independent attestation.

## Fix Binary / Smart Dump review (no automatic repair)

Exact original findings:
- install writes completion despite missing dependencies; start/stop/dump
  can report success even when a child fails;
- daemon controls use global PM2/PID patterns, including forced kills,
  restart/resurrect; reused PID and multiple supervisors are unsafe;
- raw PM2 dumps/jlist, crontab and arbitrary state risk secret exposure;
- broad autogit stages and pushes all changes, may reset a commit;
- restore copies unpinned backup into live paths with wide PM2 restart;
- status can say green while autogit is false and writes Redis/local state;
- snapshot bar-menu source is a placeholder; runtime cron ownership unverified.

The new acceptance layer refuses live activation and provides a deterministic
minimal fix plan rather than weakening old checks. Preserve originals;
next implement owner-scoped process identity, single schedule lease,
least-data encrypted dump, independent archive digest/restore to fresh
storage, explicit source allowlist, atomic receipts and nonzero child status.
Verify each corrected revision separately, then independent IT, OPS, Safety,
QA and Hash review. No automatic Fix or manifest-preserving substitution is
performed here.

Local adjacent IDs STAKE-QA-01..20 are separate from the Ledger's 50 canonical
IDs. Related Ledger dump gates remain separate and unmodified. The owner
requirements can be linked to P02/P03/P04/P05/P06/P07/P11/P12 for the
Parliament mapping. Runtime dispatch, financial posting, merge/promotion,
Golden acceptance, actual PM2/Termux/cron/Redis observations are all
unverified/false. No live processes were touched.
