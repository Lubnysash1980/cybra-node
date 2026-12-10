# Ledger Pool / Escrow / QR — verified code audit and release gates

Status: **NOT production ready. Do not move real funds.**

## Inspected existing CYBRA modules
- `CYBRA/modules/module_137_escrow/escrow.py`: local draft TX plans; `mark_funded` explicitly returns false because no on-chain verification is implemented. `release_plan` requires `status=funded`, `fund_verified`, and all `release_requires` confirmations. There is no implemented trustworthy transition to verified funded state.
- `CYBRA/modules/module_137_escrow/contracts/Escrow.sol`: native-coin escrow with buyer release, seller/arbiter refund, dispute and arbitration. Needs deployed bytecode/address verification, adversarial contract tests, zero-address and zero-amount checks, duplicate deal-ID and deadlines review, and accounting invariants.
- `CYBRA/modules/module_340_payment_confirm/engine.py`: builds NBU QR v002 payload and PNG; generation is **not** payment confirmation. The health gate alone cannot establish paid status. Amount, IBAN, recipient, currency and reference must be independently validated against immutable invoice and bank settlement confirmation.
- `cybra-ads/docs/ledger-integration-mapping-2026-12-09.md`: Ledger Pool functional transaction flow explicitly marked not implemented.

## Mandatory tests (release blockers)
1. Pool: deposit, withdrawal, transfer, insufficient balance, wrong currency/network, duplicate/replayed request, concurrent withdrawals, crash-recovery and sum-of-balances conservation.
2. Escrow: hold only after verified funding; never release before all conditions; unauthorized release/refund, dispute freeze, timeout, arbitration permissions, reentrancy, repeated release, and refund-vs-release race.
3. QR: amount/IBAN/currency/recipient/reference validation, tampering, expiry, duplicate scan, mismatched invoice, forged webhook, confirmed settlement and idempotent callback; never infer paid status from QR generation.
4. Integrity: signed or independently trusted manifests, SHA-256 files and journal chain, interrupted write, rollback, symlink/path traversal, restore to staging and atomic promotion.
5. Integration: CI on same commit for Ledger + pool + escrow + QR, staging end-to-end with no real funds, independent security review before production.

## Required design
Use integer smallest-denomination amounts (never binary floating point) and unique idempotency keys. Maintain an append-only double-entry ledger, explicit `pending/held/released/refunded/disputed` states and verifiable evidence for each transition. Bank QR and blockchain payments are separate settlement rails; no unverified bank-to-chain equivalence.

Do not merge this PR on the strength of synthetic backup tests or unrelated green CI. The Stake Dump isolated contract workflow failed at commit `e70b135` and must be diagnosed.
