# Mandatory UAH transaction protection (candidate after PR78)

Protection is REQUIRED in the controller and cannot be disabled with a raw flag,
request parameter, or AUTO owner grant. A controller status, including LIVE and
100% readiness, is **not** authorization for any transaction. The controller's
readiness-only result explicitly says transaction_authorized=false.

The candidate contains no real bank adapter, production trusted signing keys,
production authorization/risk issuers, or provisioned reservation store. Current
real state remains OFF. The existing G7 engine and mock adapters are fixtures,
not a production authorization service. Tests generate keys and fixture
reservations only.

## Required future dispatch boundary

The approved live adapter must call
`finance_gates.authorize_live_transaction(operation, request_bytes, authorization, risk_approval)`
immediately before the protected dispatch. It validates:

1. Reviewed deployment policy with three distinct Ed25519 public keys
   (owner AUTO, independent risk/readiness verifier, transaction authorizer),
   provisioned merchant/rail/scope and a pinned reservation store. Existing
   G8 and owner grant plus all 12 production readiness checks must pass.
2. A separate authorization from the trusted transaction authorizer, which
   must authenticate the payer and obtain actual explicit consent for this
   exact transaction before signing. Never accept chat, status, account label
   or generic AUTO grant as consent.
3. Integer positive UAH amount, payer/beneficiary binding, canonical command,
   operation, provider request digest, reference, exact release and current
   epoch. Both signatures and request semantics are checked.
4. Independent signed risk approval for the exact authorized intent with
   explicit ALLOW and all six boolean checks true: payer_authorized,
   limits_reserved, blacklist_clear, fraud_clear, beneficiary_verified,
   operation_authorized. The real risk service must enforce and reserve
   limits, not merely sign booleans. G7 mock output is not such evidence.
5. A single durable exclusive reservation per merchant/operation-family/
   authoritative business reference. Invoice/hold share the create family.
   The idempotency key is derived from that stable identity, never caller
   chosen. Reservation persists across epoch/release rotations. No automated
   retry, deletion or release, even if audit, I/O or the later operation fails.
   A partial record blocks reuse. Unknown/uncertain outcomes need provider
   reconciliation. Current scheme conservatively permits one reservation per
   reference and operation family, not arbitrary partial captures/refunds.
6. Audit successful before permitting, followed by fresh readiness, epoch,
   expiry and G8 checks. The authorization decision uses the shared G8/OFF
   lock with durable reservation; future transport dispatch integration must
   independently prove no stale/reused permit and concurrent stop behavior.
   No promise to cancel in-flight requests.

The approved command is canonical compact ASCII sorted JSON containing exactly
operation, reference, amount_minor, currency, payer_sha256, beneficiary_sha256,
provider_request_sha256. The final digest binds the exact provider request
(method, full approved endpoint and serialized body, as specified by the future
adapter; no credentials in the digest input record). The guard validates the
command and digest binding; actual provider serialization and dispatch
verification remain required and **not implemented** here. The live adapter
must never use a returned receipt as a reusable token. Status-only
`assert_live_allowed` is not a dispatch entrypoint.

## Signed protocol

Both input envelopes are strict JSON bytes, exact keys payload/signature,
Ed25519 hex signature of domain + NUL + canonical payload. Separate domains
cybra.live.transaction.v1 and cybra.live.risk.v1. Common fields: schema=1,
rail=UAH, provider=monobank-acquiring, release_sha, merchant_binding_sha256,
epoch, reservation_store_id, operation, issued_at, expires_at. User intent
also includes reference, idempotency_key, amount_minor, currency, payer_sha256,
beneficiary_sha256, request_sha256 (command digest), expires within 120s.
Risk approval additionally includes intent_sha256 (canonical user payload
digest), decision, exact checks, nonzero risk_evidence_sha256. Risk max 60s,
issued no earlier than the user authorization and expires no later. Trusted
time and issuer/authority provisioning remain external production gates.

The private state root and live-tx-reservations must already exist with 0700.
identity.json (0600 regular unlinked file) binds schema=1, reservation_store_id,
merchant_binding_sha256 to approved policy. No automatic creation or reset.
The trusted deployment must guarantee stable authenticated business
references and non-rollback storage. Restoring or deleting markers, restoring
old epoch/identity, compromising same-UID/root/runtime, or untrusted clock
invalidates the security assumptions. This implementation cannot detect all
malicious deletion/rollback or cross-host replays; real deployment requires
a single durable authoritative reservation system with independent recovery,
cross-host concurrency and anti-rollback verification. Current local file
reservation is a fixture-proven decision primitive, not production custody.

No raw payment data, tokens, or signed authorization payloads logged; receipts
contain digests only. Digests are not proof of actual execution or settlement.
All error paths return a redacted denial. Failed command must not be retried
automatically. All existing production flags false; no real payments.
