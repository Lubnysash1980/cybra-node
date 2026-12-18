# CYBRA Ledger UAH: conditional owner-controlled automatic readiness switch

Scope: candidate on PR77. No real rail, live secrets, external production attester,
deployment trust anchors, payment dispatch or billing configuration is installed.
The existing mocked providers and raw flag denial are retained. The new
controller implements the decision boundary, not a real bank adapter.

## State contract

- OFF is the default. Missing/corrupt/untrusted evidence, an unprovisioned
  release, an invalid signature, an expired grant, a raw LIVE flag, G8 stop or
  audit write failure must not authorize a real dispatch.
- AUTO is an explicit, time-bound owner arm: a separate signed AUTO grant for
  an approved UAH release, merchant binding, operation scope and current
  authorization epoch. It can wait for valid readiness evidence.
- LIVE is a **derived authorization state**, recalculated at every guarded
  operation. It requires all 12 signed readiness checks and the armed grant,
  configured reviewed adapter and trusted deployment policy, no emergency or
  incompatible flags. It is not a persistent live flag, and is not permission
  for any individual payment. Status never moves money.
- The percentage is the number of current, independently attested production
  checks passed / 12, rounded down. It is not pytest coverage. 100% evidence
  without a valid owner arm remains OFF. An AUTO arm is conditional within its
  validity window; renewed ready evidence may allow a future operation during
  that window. Explicit OFF or a G8 incident invalidates the epoch, so
  neither a prior arm nor the old signed grant can resume after clearing G8.
- Failed audit prevents dispatch authorization even if a read-only status
  snapshot previously showed LIVE. No previously returned snapshot/token is authority.
- UAH acquiring scope only; no BSC, custody, payouts, transfers or arbitrary
  operation. Existing mock guard and mock-only transport remain unchanged.

## CLI (review candidate, local owner)
```sh
python -B ledger/base/finance_live_controller.py status
python -B ledger/base/finance_live_controller.py disable
python -B ledger/base/finance_live_controller.py auto
```
`status` defaults OFF, 0/12 production attestations. `disable` rotates a private
generation under the G8 control lock; `auto` requires a valid signed owner
grant and configured reviewed policy/adapter. The candidate deliberately denies
`auto`. A command failure exits 2 and reports the observed state, not a false
claim that a failed OFF operation succeeded. These commands never start or
restart services. No daemon/polling is needed to recheck at the call boundary.

## Production evidence protocol (not provisioned)

Trust anchors must be separately provisioned by an independently reviewed
immutable release/deployment mechanism, **not** user-supplied files, flags,
request data or CLI arguments. `APPROVED_RELEASE=None` and
`LIVE_ADAPTER_IMPLEMENTED=False` are intentional. A later reviewed release
must bind its deployed SHA, authorized merchant fingerprint, explicit UAH
acquiring operation allowlist and distinct Ed25519 public keys (verifier and
owner). No signers/private keys are shipped. Current code does not attest
deployed artifact identity itself; trusted deployment/attestation is required.
Test signing keys are ephemeral within unit tests only.

In the existing owner-private control root (0700), inputs are private regular
0600 files with no links; duplicate JSON fields rejected. `LIVE_EPOCH` is
atomic random generation, changed by OFF, G8 engage and G8 reviewed clear.
Keep production authorization state out of restores; restoring old epochs or
same-UID state is unsafe. Protect device, time source and release trust; no
protection against a compromised runtime/root or rollback of all trusted state.

`live-readiness.json` and `live-owner-grant.json` contain exactly
`{"payload": {...}, "signature": "<128 lower-case hex characters>"}`.
Sign sorted, compact ASCII JSON bytes preceded by the applicable domain and
a NUL byte. Domains: `cybra.live.readiness.v1`, `cybra.live.owner.v1`.
Both bind schema=1, rail=UAH, provider=monobank-acquiring, exact release_sha
(40 hex), merchant_binding_sha256 (64 hex), epoch, operations (exact policy
list), integer issued_at/expires_at UTC seconds. Owner additionally signs
intent=AUTO_WHEN_ALL_READY; maximum grant 3600s. Readiness maximum validity
300s; exact checks object includes G1–G8, required_ci, independent_review,
deployed_adapter, runtime_health. Each row is exactly a status PASS/BLOCKED
and a nonzero evidence_sha256. The independent verifier must validate actual
artifacts, permissions, enforced CI, live rail and health before signing,
not simply trust these hashes or mock receipts. This candidate validates
signatures, binding and freshness; it does not implement that external
attester, revoke already-issued signatures remotely, or establish trustworthy
clock/rollback protection. Those remain deployment requirements.

`finance_gates.assert_live_allowed(operation)` delegates to the actual
controller; it serializes the authorization check/audit with OFF and G8 and
rejects unknown or unapproved operations. A future approved adapter must call
it immediately at its dispatch boundary and separately enforce authorized
transaction intent, per-user limits/risk, durable idempotency, reliable
settlement/reconciliation and stop before new dispatch. There is no live
adapter call today. The check cannot cancel a request already handed to a
transport, and the lock is not held across network I/O. Future adapter
integration must independently verify concurrent authorization/dispatch
semantics; a UI snapshot is not sufficient. Clearing G8 is not AUTO.

## Test and acceptance

Prior 105 tests preserved; additional signed-policy fixture tests use generated
keys, isolated state and patched explicitly test-only release policy. All
actual runtime constants remain closed. No production signer or attestation
is generated. Independent existing G8 tests retained; new tests exercise
epoch invalidation on engage/clear, signature/schema/scope/freshness failures,
owner OFF, AUTO waiting, synthetic 100% state, missing policy and audit failure.
Canonical Ledger mapping 50/50 unchanged, UAH/BSC live false, Golden not promoted.

## Mandatory transaction protection (successor candidate)
The transaction guard now adds a third independent trust key and a pinned
reservation-store identity; missing store or incorrect binding blocks readiness.
See transaction-protection.md. Controller status/readiness returns
transaction_authorized=false, including a synthetic LIVE decision. Only the
separate per-transaction signed authorization/risk and durable reservation
boundary can authorize a future dispatch. Neither real bank integration nor
production signer provision is implemented.
