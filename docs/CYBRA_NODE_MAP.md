# CYBRA node map

Last mapped: 2026-11-29
Repository: Lubnysash1980/cybra-node
Branch: `feature/cybra-readonly-contract-catalog-20261128`
Mode: **recovery and mapping only**. No tests, repairs, deployments, restarts, or PM2 mutations are performed by this map.

## 1. Node control plane found in Git

### PM2 ecosystem definition

Source: `ecosystem.config.js`

| Process name | Script path | Arguments | Interpreter | Restart policy in source |
|---|---|---|---|---|
| `cybra-autonode` | `modules/module_114_autonode/daemon.py` | none | `python3` by default | autorestart enabled |
| `cybra-watchdog` | `modules/module_121_parlament/watchdog.sh` | `daemon` | `bash` | autorestart enabled |
| `cybra-orchestrator` | `modules/module_121_parlament/orchestrator.py` | `daemon --interval 600` | `python3` by default | autorestart enabled |
| `cybra-executor` | `modules/module_121_parlament/executor.py` | `auto` | `python3` by default | one-shot; autorestart disabled |

Shared configuration recorded in source:
- Root: `CYBRA_HOME` environment variable, otherwise the directory containing the ecosystem file.
- Logs: `<ROOT>/logs`.
- Python executable: `PYTHON_BIN`, default `python3`.
- Working directory: `ROOT`.
- Per-process stdout/stderr log files: `logs/<process>.out.log` and `logs/<process>.err.log`.
- Restart limits/backoff, startup/kill timeouts, merged logs and timestamps are configured in the ecosystem definition.

This table maps the checked-in PM2 definition only. It does **not** claim these four entries match the phone's currently running PM2 list.

## 2. Node module anchors

| Area | Repository path | Evidence currently recorded | Mapping state |
|---|---|---|---|
| Autonomous node daemon | `modules/module_114_autonode/` | ecosystem points to `daemon.py`; README exists | path mapped; internal file inventory pending |
| Parliament watchdog | `modules/module_121_parlament/` | ecosystem points to `watchdog.sh`; README exists | path mapped; internal file inventory pending |
| Parliament orchestrator | `modules/module_121_parlament/` | ecosystem points to `orchestrator.py` | path mapped; internal file inventory pending |
| Parliament executor | `modules/module_121_parlament/` | ecosystem points to `executor.py` | path mapped; one-shot behavior documented in ecosystem source |
| Contract TUI | `modules/module_19_contract_tui_menu/` | menu inventory points to `bin/cybra_menu.sh` | menu anchor mapped; module expansion pending |
| Solidity layer | `src/` and `modules/module_*/contracts/` | source inventory summarized in contract map | cross-reference contract map |

The module READMEs for modules 114 and 121 currently contain only generated placeholder text; they are not treated as full architectural descriptions.

## 3. Runtime boundary — deliberately separate from Git

The following are runtime/local facts and must be mapped from a preserved snapshot or user-provided export, not inferred from Git:
- actual PM2 process names, IDs, status, restart counts and script paths on the phone;
- local `CYBRA_HOME`, environment values (never copy secrets), local state and manifest files;
- local logs and backup locations;
- Redis process, keys and persistence configuration;
- actual node health, network bindings, RPC endpoints and domain/TLS state.

No local PM2 process, Termux file, log, wallet file, or `.env` is changed by this repository mapping work.

## 4. Recovery map schema for each node component

Each component will receive these fields as its inventory is recovered:
1. stable component ID and display name;
2. layer: boot / process manager / daemon / orchestrator / executor / API / storage / network / observability;
3. exact repository path(s);
4. entry point and interpreter/runtime;
5. dependencies and required environment variable **names only**;
6. inputs, outputs, state files and log paths;
7. process relationship and startup order;
8. PM2 definition versus observed local PM2 state;
9. recovery source: Git commit, backup archive, or local snapshot identifier;
10. mapping status: `mapped`, `partially-mapped`, `not-yet-located`, or `external-runtime-only`.

## 5. Mapping status

- `mapped`: a concrete repository path or configuration entry has been read.
- `partially-mapped`: only an anchor or partial description is present.
- `not-yet-located`: the component is expected but no exact source path has been established.
- `external-runtime-only`: evidence must come from a local runtime snapshot, not repository files.

Current mapped anchors: 4 PM2 process definitions and their script paths; 3 module directories referenced by the ecosystem/menu structure.
Current runtime process count/status: **not established in this Git-only pass**.

## 6. Next mapping-only sequence

1. Inventory all node-related directories and entry points without executing them.
2. Map dependencies and connections between autonode, watchdog, orchestrator and executor.
3. Add API, storage/Redis, network/RPC and observability layers when exact source paths are located.
4. Reconcile Git process definitions with a separately preserved PM2 snapshot only when one is supplied.
5. Link every node component to the central `docs/CYBRA_WORK_MAP.md`.

No validation or repair is implied by completing these mapping steps.
