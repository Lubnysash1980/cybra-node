# CYBRAFIX Binary Fix Library Smart Dump

Module for recording repair checkpoints and preserving verified repair evidence in the CYBRA development cycle. Related: cybra-node issue #17 and PR #18.

## Current implementation
- SQLite checkpoint journal with stable task/event identifiers, attempt history, dependency/conflict IDs and test counts.
- SHA-256 chained checkpoint records for corruption detection; not a substitute for signatures or an independently anchored audit log.
- Standard-library Python implementation; run tests from the repository root:

    python3 modules/smart_dump/smart_dump.py -v

## Integration contract
Executor/Worker reports a reproducible defect to NEURO and the Parliament IT department using the existing task route. A candidate patch is tested in staging, checked for compatibility and integrity, and associated with a GitHub commit, PR, CI result and rollback reference. Only a reviewed and approved repair may proceed through the existing deployment policy. Keep failed attempts and distinguish local test success from runtime-confirmed repairs.

The binary artifact library, automatic runtime dispatch, and Termux/Android compatibility are not yet implemented or verified by this checkpoint module. Do not execute arbitrary downloaded binaries or capture process memory, secrets or personal data.

## License and provenance
SPDX-License-Identifier: MIT

The newly authored source and documentation within this module are proposed under the [MIT License](LICENSE), subject to the rights holders' review. This does not relicense the rest of the CYBRA repository. Python and CI tooling retain their own licenses.

For every future repair artifact, record its source repository, commit SHA, applicable SPDX license identifier, notices, build target/ABI, SHA-256, CI evidence and approval. Do not redistribute third-party code or binaries without verified redistribution rights; unknown licensing blocks publication. Preserve required attribution and notices. No external binary artifacts are currently included.
