# CYBRA contract map

Last mapped: 2026-11-29
Repository: Lubnysash1980/cybra-node
Branch: `feature/cybra-readonly-contract-catalog-20261128`
Mode: **source recovery and mapping only**. No compilation, tests, security review, signing, deployment, or on-chain transaction is performed by this map.

## 1. Inventory totals and counting rules

The existing catalog records 14 non-test Solidity source files:
- 10 under `src/`;
- 4 under `modules/module_*/contracts/`.

The catalog target of 500 is a target for **catalog records**, not a claim that 500 deployable or deployed smart contracts exist.

Keep these classes separate:
- Solidity source contracts;
- interfaces and libraries;
- test files;
- legacy TUI/menu actions;
- automation modules;
- deployed contracts supported by independent chain evidence.

A menu action is not a smart contract. A Solidity file is not proof of compilation, audit, or deployment.

## 2. Solidity source map — `src/`

The following 10 source files are listed by `catalog/README.md`:

| Source path | Contract / component | Mapping note |
|---|---|---|
| `src/CYBRABinaryMixerLicense.sol` | CYBRABinaryMixerLicense | source catalog entry |
| `src/CYBRADualLicenseRoyalty15.sol` | CYBRADualLicenseRoyalty15 | source catalog entry |
| `src/CYBRAEscrow.sol` | CYBRAEscrow | financial escrow layer; reads responsibility state |
| `src/CYBRAExoskeletonAIParliament.sol` | CYBRAExoskeletonAIParliament | Parliament / AI governance component |
| `src/CYBRALevelController.sol` | CYBRALevelController | level controller |
| `src/CYBRAP2PPurchase.sol` | CYBRAP2PPurchase | ERC-20 P2P purchase escrow |
| `src/CYBRARefundClaim.sol` | CYBRARefundClaim | refund claim component |
| `src/CYBRAResponsibilityContract.sol` | CYBRAResponsibilityContract | responsibility state machine |
| `src/CYBRASelfLearning.sol` | CYBRASelfLearning | self-learning component |
| `src/CYBRASelfLearningV2.sol` | CYBRASelfLearningV2 | versioned self-learning component |

## 3. Module contract map — `modules/module_*/contracts/`

The existing catalog README identifies four additional Solidity sources by component name and directory pattern:

| Component | Known location | Exact module directory |
|---|---|---|
| TimeLock | `modules/module_*/contracts/` | not expanded in the current summary |
| Anchor | `modules/module_*/contracts/` | not expanded in the current summary |
| Escrow | `modules/module_*/contracts/` | not expanded in the current summary |
| Reputation | `modules/module_*/contracts/` | not expanded in the current summary |

These four rows remain partially mapped until the exact module directory and filename are recorded from the repository tree. Do not invent paths.

## 4. Known contract relationships

The checked-in project README describes this core relationship:

```text
CYBRAResponsibilityContract
        |
        | RESPONSIBILITY_ID
        v
     CYBRAEscrow
        |
        +-- deposit / depositedAmount
        +-- TRUE_100 -> release to seller
        +-- RESPONSIBILITY_OPEN -> settlement
        +-- timeout -> buyer
```

Additional source-level anchors:
- `CYBRAEscrow.sol` declares an interface to read `true100()`, `responsibilityOpen()`, buyer, seller and `RESPONSIBILITY_ID()` from the responsibility contract.
- `CYBRAP2PPurchase.sol` is described in the project README as a P2P agreement using ERC-20 escrow, mutual signatures and evidence.
- The project README identifies v1.0.1 as frozen and says future changes should use separately versioned contracts rather than silently changing v1.

This is a map of documented source relationships, not an independent semantic or security assessment.

## 5. Tests and historical evidence

The catalog README records 11 Solidity test files separately from deployable sources.
The root project README states: `forge test` — `107 tests passed, 0 failed`.

That test result is **README-reported historical evidence**; it was not rerun in this mapping-only pass and must not be presented as a current test run.

## 6. Deployment evidence

The existing catalog audit records:
- confirmed on-chain deployments: 0 in that audit;
- no committed deployment registry or address artifact was found in the catalog tree audit.

A deployment record may be upgraded to `onchain-confirmed` only when all of the following are independently recorded:
- chain ID and network;
- contract address;
- deployment transaction hash;
- source/version association.

No wallet secret, seed phrase, private key, or signing material belongs in this map.

## 7. Required mapping fields for each contract

For every source, extend the inventory with:
1. stable contract ID and exact file path;
2. contract names, interfaces, libraries and inheritance;
3. compiler pragma and pinned compiler configuration;
4. imports and dependency graph;
5. constructor parameters and role/permission model;
6. external calls and token/native-asset interactions;
7. events, state variables and cross-contract references;
8. associated test paths (recorded, not executed in this phase);
9. version/frozen status and source commit;
10. deployment evidence fields, left empty until independently confirmed;
11. mapping status: `source-located`, `partially-mapped`, `test-reference-located`, or `deployment-evidence-pending`.

## 8. Mapping-only next sequence

1. Expand the four module contract paths to exact filenames.
2. Map imports, interfaces, inheritance and cross-contract calls for all 14 sources.
3. Associate the 11 test files with their target contracts.
4. Map V2Pool and V3Pool as separate integration surfaces; do not count SDK references as deployed pool contracts.
5. Reconcile token, factory, router, quoter and position-manager source references.
6. Link each contract record to the 500-item catalog without duplicating menu actions or test files.

No repair, testing, compilation, audit, deployment, or transaction is implied by completion of the mapping.
