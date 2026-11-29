# Controller Worker (module 350)

## Current safety contract

- All subprocess execution accepts argument arrays only and uses `shell=False`.
- Missing trusted baseline is a hard stop. This worker does not create, replace, or promote the baseline.
- Healing and process start-all actions are report-only unless `CYBRA_ALLOW_WORKER_ACTIONS=1` is explicitly supplied by an operator after review.
- Signature issues are reported for manual handling; the worker never creates or fabricates signatures.
- A successful worker cycle is diagnostic evidence, not proof that the whole CYBRA system is TRUE_100.

## Checks

```bash
python3 -m unittest discover -s modules/module_350_controller_worker -p 'test_*.py' -v
python3 modules/module_350_controller_worker/worker.py snapshot
```

Do not enable worker actions as a general unattended daemon until Parliament-bound action authorization, baseline provenance, and device-level rollback drills are verified.
