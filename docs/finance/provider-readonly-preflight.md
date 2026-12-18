# CYBRA G1/G2/G3 provider onboarding and G5 daily fixture audit
Date: 2026-12-18. Scope: review candidate stacked on exact PR76; no production changes.

## Official API reference
- Monobank acquiring test environment: https://monobank.ua/api-docs/acquiring/dev/test
- Acquiring reference: https://api.monobank.ua/docs/acquiring.html
- Merchant details: https://monobank.ua/api-docs/acquiring/methods/ia/get--api--merchant--details

Monobank documents test acquiring credentials obtained in its API portal; a live merchant terminal is not required for this test environment. Test access and live merchant approval are different. Do not assume that a successful response proves the token is test-only or that the business model (in particular custody, escrow, payouts, or transfers) is approved. Test and production credentials can use the same host. No wallet private keys or real card data are required or accepted here.

## New read-only adapter
- `ledger/base/finance_provider_preflight.py`: default prints blocked/no-network status. Explicit `--probe` on owner TTY only, after confirming TEST, asks for optional independently known merchant ID and a test credential with hidden input; neither is put in arguments, env, Git, receipt, vault, PM2 or logs.
- GET only on exact official host, endpoints `/api/merchant/details` and `/api/merchant/pubkey`; TLS verification, bounded response, no redirects, no automatic retry, no env proxy. Error messages are fixed and redacted. Probe performs no statement retrieval, invoice creation, payment, authorization, capture, void, refund, transfer, payout, wallet, or chain operation.
- Credential lifetime restricted to interactive process. Python cannot guarantee memory erasure, and owner device trust still matters. Use only the official test credential. Never paste a credential into chat or echo it into a command. This is not production G3 KMS or authenticated workload identity; production vault remains OPEN.
- Receipt contains status, identity match flag if independently provided, fingerprint of retrieved ECDSA public key (not a trusted pin yet). The receipt does not contain merchant ID, merchant name, EDRPOU, token, account details, or raw response. Successful read-only probe does not close G1/G2/G3 or establish a real payment.

## Daily fixture reconciliation
`ledger/base/finance_daily_recon.py` reuses the independent comparison in finance_recon.py. It accepts two explicit declared-complete normalized **fixture** exports, each for the same half-open UTC day with separate source labels, and produces a nonmutating result with count of missing/extra/mismatched rows and source hashes. Invalid dates, missing completeness flag, wrong source, nonfixture scope, duplicate transaction IDs and incorrect currency/status fail closed. An empty matched fixture is not evidence of actual settlement. No cron/PM2 installation, bank data fetch, or mutation. External provider completeness, independently signed/authenticated exports, fees and partial refund settlement remain live gates.
```
python ledger/base/finance_daily_recon.py --day 2026-12-18 \
  --ledger-fixture /private/ledger-fixture.json --psp-fixture /private/psp-fixture.json
```
Input files must be private regular 0600, not linked. Both export schemas: schema=1, source=ledger_fixture or psp_fixture, environment=fixture, from_epoch/to_epoch equal UTC day bounds, complete=true, rows=[{transaction_id,amount_minor,currency,status}]. A matched day is exit 0; differences exit 3; invalid input exit 2.

## Acceptance / remaining
- Existing 77 cases remain unchanged. New preflight and daily reconciliation tests are synthetic and mock all transport. No actual Test API call until the owner supplies an official TEST credential directly on their terminal. 
- G1/G2: obtain authorized live acquiring agreement and verify merchant permissions, identity and legal/regulatory scope separately. Real custody or payouts are not acquiring.
- G3: production vault/KMS, workload identity, separate credentials, rotation/revocation and independent review.
- G4–G6: controlled test environment invoice, signed webhook, ambiguous-operation reconciliation, hold/capture/void/refund and actual provider settlement evidence; no live retry. Daily fixture check available; recurring authenticated external settlement job not implemented.
- G7/G8: actual provider enforcement, HUB delivery/ACK, on-call and recovery/restore drill. 
- Required CI #73 remains open until exact-head hosted CI and verified repository enforcement on applicable branches. No auto-merge, no billing/admin setting changes.
- Both LIVE flags and LIVE_ADAPTER_IMPLEMENTED remain false; no source changes to verified financial guard or existing provider. BSC remains deferred.
