# Module 152 — EVO Rollback Planner

Read-only archive inspection for backup candidates under `backups/`, `state/`, and `out/`. It checks tar readability, member paths, links, file counts, and uncompressed-size bounds.

It never extracts, overwrites, or restores files. A readable archive is not a trusted Golden Dump until a signed manifest and per-file hashes exist. A real restore workflow remains blocked pending a verified baseline, current-state backup, and device-level restore drill.

Tests: `python3 -m unittest discover -s modules/module_152_rollback_evo -p 'test_*.py' -v`.
