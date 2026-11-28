# Task Engine (module 405)

## Lifecycle and safety

The engine detects component issues, creates task records, copies supported targets to a sandbox, runs syntax-only checks, and leaves passing work in `awaiting_approval`. It never applies live source changes; source mutation belongs to the reviewed NEURO + Parliament path.

- Subprocesses use argument arrays with `shell=False`; string commands are rejected.
- Repeated detector results are deduplicated by stable issue identity (`type + target + source`).
- Non-terminal tasks, including failed or awaiting-approval tasks, suppress duplicate creation. They remain visible for recovery/review rather than being silently retried forever.
- Terminal tasks may be recreated if the same issue is detected again.
- Task records and cycle statistics are persisted with temp-file + atomic replace, so interruption does not leave partially written JSON.
- Task records carry an issue fingerprint and an attempt counter.
- Missing targets are not recreated blindly; they must be revalidated.
- Sandbox source selection uses a fixed allowlist for known controller, health, menu and diagnostic components; task-provided paths are never used as copy sources.
- Python and shell files receive syntax checks; JSON files receive parse checks. Scripts are not executed as part of sandbox audit.
- The open-task index is built once per cycle (up to 50,000 records) to avoid repeated full-directory scans.
- A failed sandbox test is recorded and never applied.

## Checks

```bash
python3 -m unittest discover -s modules/module_405_task_engine -p 'test_*.py' -v
python3 modules/module_405_task_engine/engine.py detect
python3 modules/module_405_task_engine/engine.py stats
```

The Task Engine cycle may write task, sandbox, log, and statistics records. It is not a read-only command. Run it only in a workspace where those diagnostic artifacts are expected.
