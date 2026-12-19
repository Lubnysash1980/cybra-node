"""Monobank acquiring contract adapter, MOCK TRANSPORT ONLY.
No real token or network path until sandbox credential provenance is established.
No payout, custody, balance mutation or automatic retry.
"""
import base64
import binascii
from dataclasses import dataclass
from datetime import datetime
import re
import time
from urllib.parse import urlsplit
import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
import finance_gates
from finance_idempotency import UncertainOperation

BASE = "https://api.monobank.ua/api/merchant"
STATES = {"created","processing","hold","success","failure","reversed","expired"}
ID = re.compile(r"[A-Za-z0-9_-]{1,128}")

class ProviderError(RuntimeError):
    pass

@dataclass(frozen=True)
class InvoiceReq:
    idempotency_key: str
    amount_minor: int
    reference: str
    description: str
    redirect_url: str
    webhook_url: str

def identifier(value):
    if not isinstance(value,str) or not ID.fullmatch(value):
        raise ValueError("invalid identifier")
    return value

def amount(value):
    if type(value) is not int or not 0 < value <= 9223372036854775807:
        raise ValueError("positive integer kopiykas required")
    return value

def https_url(value):
    u = urlsplit(value)
    if u.scheme != "https" or not u.hostname or u.username or u.password or u.fragment:
        raise ValueError("HTTPS URL required")
    return value

class MonobankProvider:
    def __init__(self, store, transport, pubkey_b64=None):
        finance_gates.assert_sandbox_only()
        if type(transport) is not httpx.MockTransport:
            raise ProviderError("network transport blocked pending sandbox credential provisioning")
        self.store = store
        self.pubkey_b64 = pubkey_b64
        self.http = httpx.Client(transport=transport, trust_env=False, follow_redirects=False, timeout=15)

    def close(self):
        self.http.close()

    def _req(self, method, path, **kw):
        finance_gates.assert_sandbox_only()
        try:
            response = self.http.request(method, BASE+path, headers={"X-Token":"CYBRA_MOCK_ONLY"}, **kw)
        except httpx.RequestError:
            raise ProviderError("provider transport failed; operation may be uncertain") from None
        if response.status_code != 200:
            raise ProviderError("provider HTTP "+str(response.status_code))
        try:
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError()
            return data
        except ValueError:
            raise ProviderError("invalid provider JSON") from None

    @staticmethod
    def _result(invoice_id, status, **kw):
        return {"provider_id":identifier(invoice_id),"status":status,"mode":"mock",
                "financial_posting":False, **kw}

    def create_transfer(self, req):
        raise ProviderError("acquiring invoice is not a bank transfer or payout")

    def create_invoice(self, req, payment_type="debit"):
        identifier(req.idempotency_key)
        identifier(req.reference)
        if payment_type not in ("debit","hold"):
            raise ValueError("invalid payment type")
        if not isinstance(req.description,str) or not 1 <= len(req.description) <= 128:
            raise ValueError("description required")
        body={"amount":amount(req.amount_minor),"ccy":980,
              "merchantPaymInfo":{"reference":req.reference,"destination":req.description},
              "redirectUrl":https_url(req.redirect_url),"webHookUrl":https_url(req.webhook_url),
              "paymentType":payment_type,"validity":3600}
        def dispatch():
            r=self._req("POST","/invoice/create",json=body)
            return self._result(r["invoiceId"],"created",page_url=https_url(r["pageUrl"]))
        finance_gates.assert_sandbox_only()
        return self.store.get_or_create("create:"+req.idempotency_key,body,dispatch)

    def auth(self, req):
        """Request card authorization, NOT escrow or confirmed reserved funds."""
        return self.create_invoice(req,"hold")

    def hold(self, req):
        """Compatibility alias for card auth only; never a custody/escrow service."""
        return self.auth(req)

    def capture(self, invoice_id, amount_minor=None):
        identifier(invoice_id)
        body={"invoiceId":invoice_id}
        if amount_minor is not None:
            body["amount"]=amount(amount_minor)
        finance_gates.assert_sandbox_only()
        def dispatch():
            if self.status(invoice_id)["status"]!="hold":
                raise ProviderError("invoice not in hold")
            self._req("POST","/invoice/finalize",json=body)
            return self._result(invoice_id,"capture_requested")
        return self.store.get_or_create("capture:"+invoice_id,body,dispatch)

    def void(self, invoice_id):
        identifier(invoice_id)
        body={"invoiceId":invoice_id}
        finance_gates.assert_sandbox_only()
        def dispatch():
            if self.status(invoice_id)["status"] not in ("hold","success"):
                raise ProviderError("invoice not cancellable")
            self._req("POST","/invoice/cancel",json=body)
            return self._result(invoice_id,"cancel_requested")
        return self.store.get_or_create("cancel:"+invoice_id,body,dispatch)

    def invoice_status(self, *, invoice_id):
        """Accept provider invoiceId, not a merchant reference."""
        identifier(invoice_id)
        if self.store.is_merchant_reference(invoice_id):
            raise ValueError("invoice_status requires provider invoiceId, not merchant reference")
        r=self._req("GET","/invoice/status",params={"invoiceId":invoice_id})
        if r.get("invoiceId")!=invoice_id or r.get("status") not in STATES:
            raise ProviderError("invalid invoice status")
        return r

    def status(self, invoice_id):
        r=self.invoice_status(invoice_id=invoice_id)
        return self._result(invoice_id,r["status"])

    def reconcile_ambiguous_create(self, idempotency_key, *, now=None):
        """Mock-only read reconciliation; no POST, no new key, no settlement credit."""
        finance_gates.assert_sandbox_only()
        key="create:"+identifier(idempotency_key)
        expected=self.store.uncertain_create(key)
        now=int(time.time()) if now is None else now
        if type(now) is not int or now < expected["created"]:
            raise ValueError("invalid reconciliation time")
        start=max(0,expected["created"]-300)
        rows=self.statement(start,now+1)
        matches=[r for r in rows if r.get("reference")==expected["reference"]]
        if len(matches)!=1:
            raise UncertainOperation("missing or nonunique statement match; retry remains blocked")
        row=matches[0]
        if row["amount_minor"]!=expected["amount_minor"] or row["currency"]!="UAH" or not start<=row["timestamp"]<=now:
            raise UncertainOperation("statement mismatch; retry remains blocked")
        invoice=row["provider_id"]
        detail=self.invoice_status(invoice_id=invoice)
        if (detail.get("invoiceId")!=invoice or detail.get("reference")!=expected["reference"] or
            type(detail.get("amount")) is not int or detail["amount"]!=expected["amount_minor"] or
            detail.get("ccy")!=expected["currency"] or detail.get("status")!=row["status"]):
            raise UncertainOperation("invoice status mismatch; retry remains blocked")
        try:
            created=datetime.fromisoformat(detail["createdDate"].replace("Z","+00:00"))
            if created.tzinfo is None or not start<=created.timestamp()<=now:
                raise ValueError()
        except (ValueError,KeyError,TypeError,AttributeError):
            raise UncertainOperation("invoice creation time mismatch; retry remains blocked") from None
        receipt=self._result(invoice,detail["status"],recovered=True,requires_manual_reconciliation=True)
        return self.store.record_reconciled_create(key,expected,receipt)

    def statement(self, from_ts, to_ts):
        if type(from_ts) is not int or type(to_ts) is not int or not 0<=from_ts<to_ts or to_ts-from_ts>366*86400:
            raise ValueError("invalid statement interval")
        rows={}
        cursor=from_ts
        while cursor<to_ts:
            end=min(cursor+31*86400,to_ts)
            data=self._req("GET","/statement",params={"from":cursor,"to":end})
            if not isinstance(data.get("list"),list):
                raise ProviderError("invalid statement")
            for item in data["list"]:
                try:
                    if not isinstance(item,dict):
                        raise ValueError()
                    key=identifier(item["invoiceId"])
                    if type(item["ccy"]) is not int or item["ccy"]!=980 or item["status"] not in STATES:
                        raise ValueError()
                    date=datetime.fromisoformat(item["date"].replace("Z","+00:00"))
                    if date.tzinfo is None:
                        raise ValueError()
                    reference=item.get("reference")
                    if reference is not None:
                        identifier(reference)
                    gross=amount(item["amount"])
                    profit=item.get("profitAmount")
                    if profit is not None and (type(profit) is not int or not 0<=profit<=9223372036854775807):
                        raise ValueError()
                    row={"provider_id":key,"reference":reference,"amount_minor":gross,
                         "status":item["status"],"currency":"UAH","timestamp":int(date.timestamp()),
                         "profit_amount_minor":profit,
                         "requires_manual_reconciliation":bool(item.get("cancelList")) or profit!=gross}
                except (ValueError,KeyError,TypeError,AttributeError,OverflowError,OSError):
                    raise ProviderError("invalid statement row") from None
                if key in rows and rows[key]!=row:
                    raise ProviderError("conflicting duplicate invoice")
                rows[key]=row
            cursor=end
        return list(rows.values())

    def verify_webhook(self, body_bytes, x_sign_b64):
        if not self.pubkey_b64:
            raise ProviderError("trusted webhook public key missing")
        try:
            key=serialization.load_pem_public_key(base64.b64decode(self.pubkey_b64,validate=True))
            if not isinstance(key,ec.EllipticCurvePublicKey):
                return False
            key.verify(base64.b64decode(x_sign_b64,validate=True),body_bytes,ec.ECDSA(hashes.SHA256()))
            return True
        except (InvalidSignature,ValueError,TypeError,binascii.Error):
            return False
