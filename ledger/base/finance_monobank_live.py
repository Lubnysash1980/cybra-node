"""Approved UAH acquiring invoice/hold transport; never automatic settlement.

The caller prepares an exact command, obtains independent signed transaction
and risk envelopes, then submits the command once. No arbitrary HTTP requests.
"""
import hashlib
import http.client
import ssl
from urllib.parse import urlsplit
import finance_live_controller as live
import finance_live_deployment as deployment
import finance_transaction_guard as tx

HOST="api.monobank.ua"
CREATE="/api/merchant/invoice/create"
DETAILS="/api/merchant/details"
MAX_RESPONSE=65536

class LivePaymentError(RuntimeError):
    """Redacted denial or uncertain submission. Never retry automatically."""

def _wire(policy,manifest,operation,reference,amount,payer):
    if (operation not in policy.operations or operation not in deployment.SUPPORTED_OPERATIONS
        or type(reference) is not str or not tx.ID.fullmatch(reference)
        or type(amount) is not int or not 0<amount<=10**15 or not tx._hex(payer)):
        raise ValueError("invalid acquiring command")
    body=live._canonical({"amount":amount,"ccy":980,
        "merchantPaymInfo":{"reference":reference,"destination":"CYBRA order "+reference},
        "redirectUrl":manifest["redirect_url"],"webHookUrl":manifest["webhook_url"],
        "paymentType":"hold" if operation=="hold" else "debit","validity":900})
    cmd=live._canonical({"operation":operation,"reference":reference,"amount_minor":amount,
        "currency":"UAH","payer_sha256":payer,"beneficiary_sha256":policy.merchant_binding_sha256,
        "provider_request_sha256":hashlib.sha256(b"POST\n"+("https://"+HOST+CREATE).encode()+b"\n"+body).hexdigest()})
    return cmd,body

def _connection():
    # Fixed origin, verified TLS, no proxies, redirects or retries.
    return http.client.HTTPSConnection(HOST,443,timeout=8,context=ssl.create_default_context())

def _response(conn):
    r=conn.getresponse()
    if r.status!=200 or r.getheader("Content-Type","").split(";")[0].strip().lower()!="application/json":
        raise ValueError("unexpected acquiring response")
    data=r.read(MAX_RESPONSE+1)
    if len(data)>MAX_RESPONSE:raise ValueError("oversize response")
    result=deployment._json(data)
    if type(result) is not dict:raise ValueError("invalid response")
    return result

class LiveMonobankProvider:
    def prepare_invoice(self,operation,reference,amount_minor,payer_sha256):
        """Return canonical bytes to sign; no network or mutation."""
        try:
            policy,manifest=deployment.load_deployment()
            return _wire(policy,manifest,operation,reference,amount_minor,payer_sha256)[0]
        except Exception:
            raise LivePaymentError("acquiring preparation blocked") from None

    def create_invoice(self,command_bytes,authorization,risk_approval):
        sent=False
        conn=None
        try:
            policy,manifest=deployment.load_deployment()
            if not live.status()["live_allowed"]:raise ValueError("not ready")
            if type(command_bytes) is not bytes or not 0<len(command_bytes)<=tx.MAX_REQUEST:raise ValueError("invalid command")
            cmd=deployment._json(command_bytes);live._exact(cmd,tx.COMMAND_FIELDS)
            exact,body=_wire(policy,manifest,cmd["operation"],cmd["reference"],cmd["amount_minor"],cmd["payer_sha256"])
            if exact!=command_bytes:raise ValueError("wire mismatch")
            token=deployment.credential_for(manifest)
            headers={"X-Token":token,"Accept":"application/json"}
            # Verify merchant identity before any mutation. Read-only and never retried.
            check=_connection()
            try:
                check.request("GET",DETAILS,headers=headers)
                details=_response(check)
                identity=details.get("merchantId")
                if type(identity) is not str or not identity.isascii() or not identity or hashlib.sha256(identity.encode("ascii")).hexdigest()!=policy.merchant_binding_sha256:
                    raise ValueError("wrong merchant")
            finally:check.close()
            conn=_connection()
            def send(receipt):
                nonlocal sent
                # Recheck signed policy/config/token under the transaction lock.
                if deployment.load_deployment()!=(policy,manifest) or deployment.credential_for(manifest)!=token:
                    raise ValueError("deployment changed")
                if receipt["provider_request_sha256"]!=cmd["provider_request_sha256"]:
                    raise ValueError("dispatch digest mismatch")
                # This is the first possible write to the provider. A failed or
                # partially transmitted POST remains uncertain, reservation consumed.
                sent=True
                conn.request("POST",CREATE,body=body,headers={**headers,"Content-Type":"application/json"})
            permit=tx._authorize(cmd["operation"],command_bytes,authorization,risk_approval,dispatch=send)
            result=_response(conn)
            invoice=result.get("invoiceId");page=result.get("pageUrl")
            if type(invoice) is not str or not tx.ID.fullmatch(invoice) or type(page) is not str or len(page)>2048:
                raise ValueError("invalid invoice result")
            if any(ord(c)<33 or ord(c)>126 for c in page):raise ValueError("invalid payment URL")
            p=urlsplit(page)
            if p.scheme!="https" or p.netloc!="pay.mbnk.biz" or not p.path.startswith("/") or p.fragment:
                raise ValueError("unapproved payment page")
            return {"status":"invoice_created","invoice_id":invoice,"payment_url":page,
                    "operation":cmd["operation"],"reservation_id":permit["reservation_id"],
                    "financial_posting":False,"retry_allowed":False}
        except Exception:
            raise LivePaymentError("live invoice outcome uncertain; reconcile before any new action" if sent else "live acquiring request blocked; no payment dispatched") from None
        finally:
            if conn is not None:conn.close()
