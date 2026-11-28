# CYBRA Parliament — IT Department

The Parliament module includes governance, voting, health checks, orchestration and a read-only IT audit.

## IT Department audit

Run from the repository root or from any checkout path:

```bash
python3 modules/module_121_parlament/it_audit.py
python3 modules/module_121_parlament/it_audit.py --json
```

Or open the Parliament TUI and select **83) IT Department — повний read-only аудит**.

The audit checks required files, Python syntax, Bash syntax, regression tests, the non-mutating health repair entrypoint and the voting server's input/file-exposure protections. It writes the report to `modules/module_121_parlament/data/it_audit_latest.json`.

## Safety changes

- `health.py heal` is report-only. It no longer closes proposals, uses founder veto as an automatic fallback, restarts processes, commits arbitrary files or marks contract levels complete without evidence.
- The voting server binds to loopback, validates proposal IDs and voter addresses, bounds POST bodies, does not expose module files through static serving, and renders proposal titles as text.
- `actions.py` uses argument arrays instead of shell interpolation; file permission and PID cleanup actions are constrained to CYBRA paths; rollback requires the higher `veto` level; Git commit acts only on files already staged by an explicit operator and never runs `git add -A`.
- The watchdog is diagnostic-only by default. Legacy mutating cycles require an explicit `PARLAMENT_ALLOW_MUTATIONS=1` environment opt-in. Review each downstream module before enabling it.
- Paths resolve from `CYBRA_ROOT` or the module's actual checkout location, not only `~/CYBRA`.

## Voting server

Run `python3 modules/module_121_parlament/server.py` to bind to `127.0.0.1:8770`. Importing the module does not start the server. Only the explicit voting routes are served; source/config/data files are not exposed.

## Important limitation

The IT audit is read-only and does not prove that PM2 services are running on a phone or that live MetaMask signing works. Those require a separate device-level smoke test. Do not enable legacy watchdog mutations until the executor, orchestrator, evolve and self-heal modules have each passed their own safety review.

## Orchestrator execution gate

The Parliament Orchestrator is **manual-only** and is excluded from the default PM2 ecosystem. Its scheduled actions can install modules, edit TUI integration, run executor auto-fixes, advance execution state and deploy contracts.

- Default `run`, `daemon`, `verify/integrate`, `install`, scheduler mutation and direct mutating methods are blocked unless `CYBRA_ALLOW_ORCHESTRATOR_MUTATIONS=1` is explicitly set after review.
- Dry-run installation remains available without the mutation flag.
- The flag is an operator gate, not proof of Parliament approval. Production use still requires reviewed proposal authorization and a rollback plan.
- The PM2 executor is configured as `plan`, never `auto`.
- `executor.py auto` blocks auto-level actions unless `PARLAMENT_ALLOW_MUTATIONS=1` is explicitly set.
- A one-member/solo Parliament no longer auto-votes yes or executes vote/veto proposals. Proposals remain open for an explicit recorded decision.
- Watchdog self-audit computes roadmap candidates but does not rewrite `config/roadmap.json` or `docs/ROADMAP.md` unless `PARLAMENT_ALLOW_MUTATIONS=1`.
- Parliament audit, roadmap, gap, todo and stream modules honor `CYBRA_ROOT`; imports no longer create persistent directories as a side effect.
- Testnet contract transactions are blocked unless the separate `CYBRA_ALLOW_TESTNET_DEPLOY=1` gate is explicitly set; a config option alone cannot activate deployment.

Run the safety suite:

```bash
python3 -m unittest discover -s modules/module_121_parlament/tests -p 'test_*.py' -v
```
