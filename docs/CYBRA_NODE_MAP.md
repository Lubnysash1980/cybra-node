# CYBRA node map

Last mapped: 2026-11-29  
Repository: Lubnysash1980/cybra-node  
Branch: `feature/cybra-readonly-contract-catalog-20261128`  
Mode: **recovery and mapping only**. No tests, repairs, deployments, restarts, or PM2 mutations are performed by this map.

## 1. Source of truth and separate runtime boundary

- Detailed machine-readable inventory: [`docs/CYBRA_NODE_INVENTORY.json`](./CYBRA_NODE_INVENTORY.json).
- PM2 source definition: `ecosystem.config.js`.
- Central project map: [`docs/CYBRA_WORK_MAP.md`](./CYBRA_WORK_MAP.md).
- Contract map: [`docs/CYBRA_CONTRACT_MAP.md`](./CYBRA_CONTRACT_MAP.md).

The PM2 ecosystem file describes intended repository configuration only. It is **not** evidence of the actual PM2 process table on the Android/Termux device.

## 2. PM2 process definitions found in Git

| Process | Entry point | Arguments | Role in source |
|---|---|---|---|
| `cybra-autonode` | `modules/module_114_autonode/daemon.py` | — | RPC/network monitor and watched-address polling |
| `cybra-watchdog` | `modules/module_121_parlament/watchdog.sh` | `daemon` | recurring multi-module cycle, default 900 seconds |
| `cybra-orchestrator` | `modules/module_121_parlament/orchestrator.py` | `daemon --interval 600` | scheduler daemon, default 600 seconds |
| `cybra-executor` | `modules/module_121_parlament/executor.py` | `auto` | one-shot auto-action task; autorestart disabled |

Shared PM2 settings in `ecosystem.config.js`: root from `CYBRA_HOME || __dirname`, working directory at root, Python from `PYTHON_BIN || python3`, logs under `<ROOT>/logs`, autorestart/restart backoff for persistent processes.

## 3. Node and control-plane modules

### NODE-001 — Autonode

Entry: `modules/module_114_autonode/daemon.py`

Mapped functions: `rpc`, `try_endpoint`, `check_watch`, `auto_recover`, `main`.

Related configuration:
- `modules/module_114_autonode/networks.json`
- `modules/module_114_autonode/watch.json`
- `config/networks.json`
- `config/telegram.env`

Inputs: JSON-RPC endpoint configuration and watched addresses.  
Outputs: `run/autonode.json`, `run/autonode_events.jsonl`, `logs/autonode.log`, optional Termux/Telegram notifications.

Important source behavior: the daemon prefers `$HOME/CYBRA/config/networks.json` when present, otherwise its module-local `networks.json`. Its `auto_recover()` probes candidate RPCs and can rewrite the selected config file. This is an automatic config mutation, not a read-only probe.

Configuration mismatch to resolve later: the ecosystem supports `CYBRA_HOME`, but this daemon hardcodes `$HOME/CYBRA` for several paths. Do not change it until local layout and backups are mapped.

### NODE-002 — Parliament watchdog

Entry: `modules/module_121_parlament/watchdog.sh`

Default interval: `PARLAMENT_INTERVAL=900` seconds. It runs a sequence including:
1. `executor.py auto`
2. `executor.py apply`
3. `progress.py tick`
4. `orchestrator.py run`
5. `evolve.py run`
6. `module_390_src/src.py cycle`
7. `module_390_src/cascade.py rotate`
8. `module_330_selfheal/engine.py cycle`
9. `health.py heal`
10. `completion.py run`
11. `module_320_controllers/controllers.py check`

Conditional steps: `self_audit.py` every 2 cycles, `sync.py` every 4 cycles, and `telegram_report.py` every 8 cycles by default.

This is **not a passive watchdog**. It invokes recovery, self-healing, executor and orchestrator actions.

### NODE-003 — Parliament orchestrator

Entry: `modules/module_121_parlament/orchestrator.py`

CLI mapped from source: `run`, `daemon --interval N`, `install [MID] [--dry]`, `verify`, `monitor`, `trend`, `alerts`, `catalog`, `missing`, `tasks`, `add-task`.

The daemon defaults to 600 seconds and runs scheduler ticks. A full `run` cycle can perform install/verify/test/fix/integration stages and writes cycle reports under `modules/module_121_parlament/data/orch_reports/`.

### NODE-004 — Parliament executor

Entry: `modules/module_121_parlament/executor.py`

CLI mapped: `run`, `auto`, `apply`. It plans actions, executes items at `auto` level, creates proposals for `vote/veto` items, and can execute approved proposals. PM2 config treats `auto` as one-shot and disables autorestart.

### NODE-005 — Controllers

Entry: `modules/module_320_controllers/controllers.py`

Mapped checks: level, exoskeleton, binary mixer, node state, integrity, Git sync, backend and signatures. The separate `auto_fix()` path can start/restart PM2 processes and create Git commits. The watchdog currently invokes `check`, not `fix`.

### NODE-006 — Self-heal

Entry: `modules/module_330_selfheal/engine.py`

Mapped functions: `detect_issues`, `heal`, `cycle`, `auto_loop`. The heal path can call `cybra-pm start`, `start-all`, or `restart`; it can also invoke completion/health actions and Git commits with `git add -A` and `git commit --allow-empty`. The watchdog invokes its `cycle` command.

### NODE-007 — SRC snapshot and recovery

Entry: `modules/module_390_src/src.py`

Mapped functions: `make_snapshot`, `health_ok`, `set_checkpoint`, `load_checkpoint`, `recover_from_snapshot`, `resurrect`, `cycle`, `daemon`.

The cycle can create snapshots/checkpoints and restore missing or empty code files. If the modules directory is absent, `resurrect()` can invoke `bootstrap_seed.sh`. The watchdog invokes `cycle`.

### NODE-008 — Snapshot cascade

Entry: `modules/module_390_src/cascade.py`

Mapped functions: `dirs`, `combine_batch`, `rotate`, `status`, `force`. The watchdog invokes `rotate`.

## 4. Architecture findings — preserve, then reconcile

| ID | Finding | Why it matters | Current action |
|---|---|---|---|
| NODE-RISK-001 | PM2 starts both watchdog and orchestrator. Watchdog also calls `orchestrator.py run` every default 900 seconds, while the separate orchestrator daemon runs scheduler ticks every 600 seconds. | Two orchestration paths may overlap; idempotency and task ownership are not established. | Map only; do not change processes. |
| NODE-RISK-002 | Watchdog calls self-heal and SRC recovery. | These are privileged actions, not passive monitoring; they may restart processes, commit files or restore code. | Do not run as part of mapping. |
| NODE-RISK-003 | Ecosystem supports `CYBRA_HOME`, while autonode hardcodes `$HOME/CYBRA` in key paths and selects between two network config files. | A custom root can create split state/config behavior. | Record precedence; defer changes. |
| NODE-RISK-004 | README files for modules 114 and 121 are generated placeholders. | Operational documentation is incomplete even though core source files exist. | Replace after full file-level mapping. |

## 5. Evidence and completion status

- Repository source paths and the listed function names were read from GitHub.
- Runtime process count, PID, current PM2 status and local file state: **not established**.
- No Python or shell module was executed.
- No PM2 process was queried, stopped, restarted, deleted or changed.
- No live RPC, DNS/TLS, domain or chain state was tested.
- Secrets are intentionally excluded; only configuration filenames and variable names belong in this map.

Mapping status: the primary control-plane entry points and their direct cycle dependencies are source-mapped. Full recursive dependency inventory, storage/Redis, API, RPC network matrix, local runtime reconciliation and module-level operational docs remain open.

## 6. Next mapping-only sequence

1. Expand the full file inventory of modules 114, 121, 320, 330 and 390.
2. Map every called script/function to exact source path and classify read-only vs mutating behavior.
3. Map the node's data/state/log/config paths and config precedence.
4. Compare PM2 source definitions against a separately backed-up Termux PM2 snapshot; do not change PM2 during reconciliation.
5. Link every node component to the central work map and update it after each commit.

No validation, repair, restore, restart, deployment or runtime change is implied by this map.
