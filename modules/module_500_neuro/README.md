# CYBRA NEURO — guarded code evolution

NEURO is a staged code-writing agent. Generation never edits live source files.

## End-to-end cycle controller

Run a coordinated diagnostic/progress cycle from the repository root:

```bash
python3 modules/module_500_neuro/evo_cycle.py run
python3 modules/module_500_neuro/evo_cycle.py scan
python3 modules/module_500_neuro/evo_cycle.py status
```

The controller connects the Parliament IT audit, centralized operability controllers, Parliament executor plan-only mode, Task Engine, Git task-to-commit mapping, failed/stale/blocked task classification, and the read-only EVO 3% gate. The executor is queried in plan-only mode; no Parliament action is executed by the coordinator. Controller auto-fix is report-only and routes repairs back through NEURO/Parliament. It writes:
- `neuro/cycle/latest.json` — last complete cycle report;
- `neuro/cycle/commit_map.json` — task records associated with commits by task ID, explicit SHA, or exact target path;
- `neuro/cycle/recovery_queue.json` — unfinished tasks routed to NEURO repair, stale revalidation, or human/Parliament assistance.

Failed tasks become NEURO repair candidates; obsolete/missing targets are revalidated rather than blindly recreated; permission, vote, and policy blocks are routed to assistance and never bypassed. Existing task records are not overwritten.

Task-to-commit provenance is strict: an explicit task ID in the commit message/body or a validated explicit commit SHA counts as mapped provenance. An exact target-path overlap is reported separately as `path_overlap` and is never treated as proof that the task was completed.

Recovery attempts are bounded at three. Exhausted or malformed retry metadata is routed to human/Parliament assistance; it is not retried indefinitely or bypassed.

The cycle controller is diagnostic/queue-building only. It does not approve proposals, change source files, rewrite the EVO baseline, perform wallet/contract actions, or restart PM2. A source fix must pass through NEURO staging and Parliament approval.

## New program creation (review only)

Create new Python files without modifying the repository's live source:

```bash
python3 modules/module_500_neuro/neuro.py create --task "Create a read-only system monitor returning JSON" modules/module_system_monitor/main.py
```

Set OPENAI_API_KEY securely in the environment before a real API request.
The create command accepts one to eight explicit Python paths, rejects existing files,
validates returned paths and syntax, and stages a manifest, hashes, and diff.
The status is creation_review_only; generated code is not executed, submitted to Parliament,
or applied. Runtime verification and approved creation are separate future gates.

Offline regression tests:

```bash
python3 -m unittest discover -s modules/module_500_neuro -p test_neuro.py -v
```

## Approved apply sequence

1. Generate and stage a patch:
   `python3 modules/module_500_neuro/neuro.py generate --task "Describe the exact code change" modules/module_121_parlament/evolve.py`
2. Submit to Parliament: `python3 modules/module_500_neuro/neuro.py propose PATCH_ID`
3. Review and approve the upgrade proposal through Parliament. NEURO cannot self-approve.
4. Apply only after approval, naming the exact process:
   `python3 modules/module_500_neuro/neuro.py apply PATCH_ID --restart PROCESS_NAME`

NEURO owns the Golden Dump, changed-file/full-suite tests, EVO 3% gate, explicit process restart, post-restart verification, and rollback. The 3% gate fails closed when no trusted baseline exists; this workflow never creates or lowers a baseline automatically.

## Existing safeguards and limits

- The approved apply sequence supports existing source files only. New Python files are supported in review-only creation staging.
- No secrets, configs, wallet files, user data, PM2 state, or arbitrary paths.
- No automatic merge to main.
- The coordinator does not claim a cycle is complete unless its audit, operability controllers, executor plan, Task Engine, Git index, and 3% gate all pass.
- Termux/PM2 runtime health still requires a device smoke test.

## Adaptive server complexity controller

The existing seven-level PM2 monitor (bin/cybra-7levels-pm2.py) now includes a bounded workload-footprint scan alongside RAM, CPU, and disk pressure. It measures regular-file bytes in the source/runtime/data roots, skips symlinks and generated/vendor directories, and caps work at 50,000 files. The measured footprint is compared with currently available RAM and participates in the same L1–L7 pressure decision. If the scan is incomplete, resource telemetry is unavailable, or any required measurement is invalid, the controller fails closed to L1. Level transitions still require two consecutive confirmations; critical pressure creates a review-only task, not an automatic restart.

The level monitor records workload_bytes, available_ram_bytes, and workload_pct with the resource telemetry. CI tests cover level mapping, workload-driven downshift, bounded scans, and missing telemetry. This does not authorize automatic install, deployment, process restart, or source mutation.

The NEURO coordinator runs the scale probe before the Task Engine. It caps Task Engine batch size by the measured level: L1=0 (skip), L2=1, L3=3, L4=5, L5=10, L6=20, L7=50, always bounded by the caller's requested limit. Invalid or incomplete scale evidence yields an effective limit of zero. This makes resource classification an actual workload gate rather than a dashboard-only metric. Skipping Task Engine keeps the cycle incomplete; it is not counted as success.

## Hierarchical scale probe

The cycle now runs a bounded, read-only scale inventory at every diagnostic pass:

```bash
python3 modules/module_500_neuro/scale_probe.py --json
```

It records raw file bits/bytes, decimal kbit/Mbit/Gbit/Tbit and binary Kibit/Mibit/Gibit/Tibit alongside binary KiB/MiB/GiB/TiB byte sizes, PNG/GIF/JPEG pixel dimensions, declared bits-per-pixel and estimated uncompressed pixel bits (header metadata only), module sizes, runtime/config groups, data-storage groups, repository totals, and evolution-evidence presence. It skips symlinks and generated/vendor directories, caps the scan at 50,000 files, and never prints file contents or secrets. A truncated scan or filesystem error blocks the scale check rather than being reported as success.

The eight conceptual stages are raw bits/pixel metadata, file/directory, module, service/runtime, data storage, server repository, system, and evolution evidence. Pixel counts and declared pixel depths are only reported where supported image headers exist; uncompressed pixel-bit totals are estimates from header color depth and dimensions, not decoded pixel data. No image decoding or visual-quality claim is made. The scale report also derives a workload-aware L1–L7 recommendation from total scanned bytes as a fraction of currently available RAM plus the latest complete `state/7levels_state.json` RAM/CPU/disk telemetry (maximum age 180 seconds). Missing, invalid, or stale telemetry forces `SAFE_MINIMAL` (L1). This is a recommendation/evidence field; it does not change the server's active level or authorize heavier jobs.
