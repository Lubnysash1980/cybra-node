# Central Controllers (module 320)

## Controller evidence model

Each controller must report observed evidence, not merely that a directory exists:

- **EVO7:** runs the module 96 unit-test suite.
- **Exoskeleton:** verifies the saved SHA-256 baseline against each protected file. Missing/empty lock state is not healthy.
- **BinaryMixer:** requires its exact Python implementation and shell entrypoint, then checks both syntaxes.
- **Node state:** reads the node's network telemetry and fails when it is missing, malformed, empty, or degraded.
- **Integrity:** asks Parliament to verify its hash chain.
- **Git sync:** checks the nested Git working tree.
- **Backend:** requires configured PID files, checks PID liveness, and confirms the process command line contains the configured match string; this avoids broad `pgrep -f` self-matches.
- **Signatures:** checks the presence of required signature artifacts for known contract states. It does **not** cryptographically verify signature validity; this limitation is printed explicitly. Malformed records and unknown statuses fail closed.

## Repair policy

`auto_fix()` is report-only. It creates repair candidates for NEURO/Parliament review and performs no source mutation or process restart.

## Tests

```bash
python3 -m unittest discover -s modules/module_320_controllers -p 'test_*.py' -v
python3 modules/module_320_controllers/controllers.py json
```

A green controller report is only as strong as the evidence each check verifies. Device-only PID, filesystem and chain checks still require a Termux acceptance run.
