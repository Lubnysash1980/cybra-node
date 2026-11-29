# module_300_pm — Process Supervisor

## Safety contract

- Supervisor loop, start, stop, restart and start-all are blocked unless `CYBRA_ALLOW_PM_ACTIONS=1` is explicitly set after review.
- Process commands are tokenized with `shlex.split` and launched as argv with `shell=False`; shell interpolation is not used.
- Every child receives mutation flags forced to `0`, regardless of the supervisor's inherited environment.
- Unattended `selfheal` and the supervisor process itself are disabled in `config/pm_processes.json`.
- Working directories and Python/bash script entrypoints must remain under `CYBRA_ROOT`; `bash -c` and arbitrary executable commands are rejected.
- Process discovery verifies PID liveness and a literal command-line identity through `/proc`; it does not trust a stale PID or use broad `pgrep -f` matching.
- PID records are written through atomic replacement.
- The supervisor remains disabled in the current phone PM configuration. It is not started by the default PM2 ecosystem.

## Tests

```bash
python3 -m unittest discover -s modules/module_300_pm -p 'test_*.py' -v
```

A CI test does not prove Termux `/proc` permissions or the actual device process inventory. Device acceptance remains required.
