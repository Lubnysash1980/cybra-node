"""Operator-controlled Monobank acquiring connectivity check.

No invoices, payment/hold/capture/refund, transfers, statements, webhooks,
persistent credentials, automatic retry, or production promotion. The same API
host serves test and production credentials; response cannot prove test origin.
"""
import argparse
import base64
import binascii
import getpass
import hashlib
import http.client
import json
import os
import re
import ssl
import sys
import warnings
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
import finance_gates

HOST = "api.monobank.ua"
PATHS = ("/api/merchant/details", "/api/merchant/pubkey")
MAX_BODY = 65536
TOKEN = re.compile(r"[!-~]{1,512}\Z")
ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")


class ProbeBlocked(RuntimeError):
    """Only fixed, non-sensitive reason codes are exposed."""


def guard():
    finance_gates.assert_sandbox_only()
    if os.environ.get("FINANCE_ENV", "sandbox") != "sandbox":
        raise ProbeBlocked("environment_not_sandbox")


def base_report():
    return {
        "schema": 1, "provider": "monobank_acquiring",
        "scope": "read_only_connectivity", "financial_posting": False,
        "finance_uah_live": False, "finance_bsc_live": False,
        "production_ready": False, "provider_test_environment_attested": False,
        "merchant_agreement_verified": False, "kyc_verified": False,
        "credential_persisted": False, "payments_enabled": False,
    }


def get_json(path, token):
    """Only fixed GET requests on verified TLS; no redirects or proxy env."""
    guard()
    if path not in PATHS:
        raise ProbeBlocked("endpoint_not_allowed")
    if not isinstance(token, str) or not TOKEN.fullmatch(token) or token == "CYBRA_MOCK_ONLY":
        raise ProbeBlocked("invalid_token")
    conn = None
    try:
        conn = http.client.HTTPSConnection(HOST, port=443, timeout=8,
                                            context=ssl.create_default_context())
        conn.request("GET", path, headers={"X-Token": token, "Accept": "application/json",
                                          "User-Agent": "CYBRA-readonly-preflight/1"})
        response = conn.getresponse()
        status = response.status
        if status != 200:
            raise ProbeBlocked({
                400: "provider_rejected_request", 401: "credential_rejected",
                403: "credential_rejected", 429: "rate_limited",
            }.get(status, "provider_http_error"))
        content_type = response.getheader("Content-Type", "").partition(";")[0].strip().lower()
        if content_type != "application/json":
            raise ProbeBlocked("provider_content_type")
        declared = response.getheader("Content-Length")
        if declared is not None and (not declared.isdecimal() or int(declared) > MAX_BODY):
            raise ProbeBlocked("provider_response_size")
        raw = response.read(MAX_BODY + 1)
        if len(raw) > MAX_BODY:
            raise ProbeBlocked("provider_response_size")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ProbeBlocked("provider_response_shape")
        return data
    except ProbeBlocked:
        raise
    except (OSError, http.client.HTTPException):
        raise ProbeBlocked("provider_transport_error") from None
    except (ValueError, TypeError, UnicodeError):
        raise ProbeBlocked("provider_response_invalid") from None
    finally:
        if conn is not None:
            conn.close()


def fingerprint_public_key(value):
    if not isinstance(value, str) or len(value) > 8192:
        raise ProbeBlocked("invalid_public_key")
    try:
        key = serialization.load_pem_public_key(base64.b64decode(value, validate=True))
        if not isinstance(key, ec.EllipticCurvePublicKey) or key.key_size < 256:
            raise ValueError()
        der = key.public_bytes(serialization.Encoding.DER,
                               serialization.PublicFormat.SubjectPublicKeyInfo)
        return hashlib.sha256(der).hexdigest()
    except (ValueError, TypeError, binascii.Error):
        raise ProbeBlocked("invalid_public_key") from None


def probe(token, expected_merchant=None, *, request=None):
    """Expected merchant ID is obtained independently from operator records.
    Do not infer test credential provenance or merchant authorization from 200.
    """
    guard()
    if not isinstance(token, str) or not TOKEN.fullmatch(token) or token == "CYBRA_MOCK_ONLY":
        raise ProbeBlocked("invalid_token")
    if expected_merchant is not None and (not isinstance(expected_merchant, str)
                                           or not ID.fullmatch(expected_merchant)):
        raise ProbeBlocked("invalid_expected_merchant")
    transport = get_json if request is None else request
    details = transport(PATHS[0], token)
    if not isinstance(details, dict):
        raise ProbeBlocked("invalid_merchant_response")
    merchant = details.get("merchantId")
    if not isinstance(merchant, str) or not ID.fullmatch(merchant):
        raise ProbeBlocked("invalid_merchant_response")
    if expected_merchant is not None and merchant != expected_merchant:
        # No additional request when known identity mismatches.
        raise ProbeBlocked("merchant_mismatch")
    guard()
    pubkey = transport(PATHS[1], token)
    if not isinstance(pubkey, dict):
        raise ProbeBlocked("invalid_public_key")
    digest = fingerprint_public_key(pubkey.get("key"))
    return {
        **base_report(),
        "status": "READ_ONLY_CONNECTIVITY_PASS",
        "transport": "official_https" if request is None else "fixture",
        "credential_origin": "operator_declared_test_not_provider_attested",
        "merchant_binding": "matches_operator_reference" if expected_merchant else "unverified",
        "public_key_sha256": digest,
        "public_key_trust": "retrieved_not_independently_pinned",
        "payments_enabled": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true", help="explicit TTY-only read-only test credential check")
    args = parser.parse_args()
    report = base_report()
    try:
        guard()
        if not args.probe:
            print(json.dumps({**report, "status": "PROBE_NOT_RUN"}, sort_keys=True))
            return 0
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            raise ProbeBlocked("interactive_terminal_required")
        # Credential is not accepted in arguments, env, a file, or piped input.
        if input("Only a test token from api.monobank.ua. Type TEST to confirm: ") != "TEST":
            raise ProbeBlocked("operator_confirmation_required")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            expected = getpass.getpass("Expected merchant ID (optional, Enter to skip): ") or None
            token = getpass.getpass("Monobank TEST token (hidden input): ")
        try:
            report = probe(token, expected)
        finally:
            # Python cannot promise memory erasure; no cache, file or log.
            del token
        print(json.dumps(report, sort_keys=True))
        return 0
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        print(json.dumps({**report, "status": "BLOCKED", "reason": "operator_input_not_available"}))
        return 2
    except Exception as exc:
        # Do not print arbitrary exception messages that could contain data.
        allowed = {
            "environment_not_sandbox","endpoint_not_allowed","invalid_token",
            "provider_rejected_request","credential_rejected","rate_limited",
            "provider_http_error","provider_content_type","provider_response_size",
            "provider_response_shape","provider_transport_error","provider_response_invalid",
            "invalid_public_key","invalid_expected_merchant","invalid_merchant_response",
            "merchant_mismatch","interactive_terminal_required","operator_confirmation_required"
        }
        reason = str(exc) if type(exc) is ProbeBlocked and str(exc) in allowed else "guard_or_probe_error"
        print(json.dumps({**base_report(), "status": "BLOCKED", "reason": reason}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
