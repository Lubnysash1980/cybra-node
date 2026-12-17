"""Monobank acquiring contract adapter, MOCK TRANSPORT ONLY.
No real token or network path until sandbox credential provenance is established.
No payout, custody, balance mutation or automatic retry.
"""
import base64
import binascii
from dataclasses import dataclass
from datetime import datetime
import re
from urllib.parse import urlsplit
import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
import finance_gates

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

    def hold(self, req):
        return self.create_invoice(req,"hold")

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

    def status(self, invoice_id):
        identifier(invoice_id)
        r=self._req("GET","/invoice/status",params={"invoiceId":invoice_id})
        if r.get("invoiceId")!=invoice_id or r.get("status") not in STATES:
            raise ProviderError("invalid invoice status")
        return self._result(invoice_id,r["status"])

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
                key=identifier(item["invoiceId"])
                if item["ccy"]!=980 or item["status"] not in STATES:
                    raise ProviderError("unexpected statement currency/status")
                # Do not collapse partial refunds, fees or conflicting snapshots.
                date=datetime.fromisoformat(item["date"].replace("Z","+00:00"))
                if date.tzinfo is None:
                    raise ProviderError("statement timestamp missing timezone")
                row={"provider_id":key,"amount_minor":amount(item["amount"]),
                     "status":item["status"],"currency":"UAH","timestamp":int(date.timestamp()),
                     "profit_amount_minor":item.get("profitAmount"),
                     "requires_manual_reconciliation":bool(item.get("cancelList")) or item.get("profitAmount")!=item["amount"]}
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
