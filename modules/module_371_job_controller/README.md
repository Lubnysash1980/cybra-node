# Job Controller (module 371)

## Current safety contract

- Subprocess commands must be argument arrays; shell strings are rejected.
- Job execution validates the command shape, NUL/size bounds, timeout (1–3600 seconds), and retry budget (0–5).
- Job state, retry records, and completion/failure records use atomic JSON replacement; a successful execution returns an explicit success result.
- Runtime start and BinMixer failover are disabled by default. The explicit opt-in `CYBRA_ALLOW_JOB_RECOVERY=1` is a temporary operator gate, not a substitute for verified Parliament authorization.
- Jobs remain queued when execution is blocked; the controller does not mark a blocked job as running or complete.
- Stop/kill-by-command-line is intentionally not implemented; broad `pkill -f` matching is prohibited.

## Checks

```bash
python3 -m unittest discover -s modules/module_371_job_controller -p 'test_*.py' -v
```

Do not enable automatic recovery in production until every recovery action is tied to an approved Parliament proposal and an isolated rollback drill passes.
