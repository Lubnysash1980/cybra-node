# CYBRA pool integration map

Last mapped: 2026-11-29  
Primary inventory branch: `feature/cybra-readonly-contract-catalog-20261128`

## V2 pool

Status: **not yet located in the two inspected branches**.

The recursive tracked-tree path scans of the primary catalog branch and the PancakeSwap V3 audit branch did not identify a dedicated PancakeSwap V2 implementation or file paths for a V2 factory, router, pair, or pool adapter. This is not proof that no V2-related logic exists under another name or in another branch.

Required evidence to map V2:
- factory address and chain ID;
- router address and ABI/source;
- pair address and pair ABI/source;
- token0/token1 and reserve reads;
- RPC adapter and read-only calls;
- test files and branch/commit provenance.

Do not classify the user's existing pool as a CYBRA V2 implementation without source and chain evidence.

## V3 read-only audit module — found on a separate branch

Branch: `feature/pancakeswap-v3-readonly-audit`  
Branch head: `a2ab3f0a4bfe21c04713d3f9063da85a13a1f11c`  
Module path: `modules/module_153_pancakeswap_v3_audit/`

Files:
- `README.md`
- `audit.mjs`
- `main.sh`
- `tests/audit.test.mjs`

The module is explicitly read-only. It:
- reads a transaction and receipt through public JSON-RPC;
- distinguishes not-found, pending/no-receipt, success and failure;
- counts ERC-20 Transfer logs and decodes ERC-721 Transfer logs;
- recognizes a position NFT mint only when the Transfer originates at the zero address and, if supplied, the log emitter matches the configured position manager;
- sorts token metadata while keeping decimals attached to the token;
- validates tick bounds and alignment against an explicitly supplied tick spacing.

It does **not** load wallets or `.env`, access private keys/seed phrases, sign, approve, mint, swap, transfer or send transactions. It requires Node.js 18+ and an existing ethers v6 package. The tests file contains four test cases, but this mapping pass did not run them.

Important limitation from the module README: a successful receipt does not prove that the intended position exists. Separate read-only checks of NFT contract, tokenId, ownerOf(tokenId), positions(tokenId), pool token ordering, fee tier, tick spacing and slot0 are required.

## Branch integration boundary

The V3 audit branch and primary catalog branch are diverged:
- primary catalog branch head at comparison: `defbcdc3d36612b7fae39b01b6f0706d4e96d197`;
- V3 audit branch head: `a2ab3f0a4bfe21c04713d3f9063da85a13a1f11c`;
- merge base: `b3cc929a86e448d8fdbc675df8d0c9069294e425`;
- V3 branch is 8 commits ahead and 166 commits behind the primary branch;
- compare reports 9 changed files, including four V3 audit module files and five evolution dashboard/registry changes.

Do not merge the entire V3 branch into the primary branch. If integration is approved later, transplant only the four reviewed V3 audit module files, reconcile `modules/.registry`, update module/catalog maps, and preserve the separate evolution dashboard changes for their own review.

## Next mapping tasks

1. Search historical branches and file contents for V2 factory/router/pair implementations.
2. Map V3 contract addresses/ABIs and exact read-only RPC calls; keep addresses network-scoped and evidence-backed.
3. Map the four V3 module files into the primary module inventory as branch-only until a controlled integration commit is made.
4. Keep V2 and V3 pool implementations separate; never infer one from the other.
5. No pool creation, approval, mint, swap, liquidity change, wallet connection or transaction is part of this mapping work.
