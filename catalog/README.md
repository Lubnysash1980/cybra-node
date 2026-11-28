# CYBRA Catalog

`contracts.json` is a catalog of source contracts, legacy menu actions and automation modules. It is **not** a registry of deployed contracts.

## Current evidence inventory

- 163 legacy menu-action records were recovered.
- 14 Solidity source files are cataloged.
- 5 automation modules are cataloged.
- 182 total catalog records.
- The 163 legacy records map to 140 current menu entries; 23 have no current menu entry.
- Static handler audit: **145/145 dispatch cases have a present handler target** (95 shell functions and 50 script entrypoints).
- The six previously missing handlers were implemented:
  - IDs 74, 75, 77 and 78 now have search, invoice-preview, payment-status and backed-up custom-terms actions.
  - ID 151 creates local Ad Contract drafts.
  - ID 152 audits rollback archives in plan-only mode.

## What “static handler present” means

The audit checks that a menu case references a defined shell function, or that a dispatched script path exists in the repository. It does **not** execute the action or prove its end-to-end behavior. Runtime behavior must be tested separately before any menu item is marked fully functional.

The Ad Contract module writes a local draft only. The rollback module never extracts or restores an archive; a readable archive is not a trusted Golden Dump without a signed manifest and per-file hashes.

Run the audit:

```bash
python3 catalog/audit_handlers.py --write
python3 catalog/audit_handlers.py --check
```

## Catalog target of 500

The 500-record target remains a catalog expansion goal, not a claim that 500 deployed smart contracts exist. New entries must come from verified source files, implemented modules, or explicitly labeled backlog proposals. Never fabricate deployed addresses, ABIs, transaction hashes, or working handlers to fill the count.
