"""No external network or real credentials: strict read-only probe regression."""
import base64
import contextlib
import http.client
import io
import json
import os
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ledger/base"))
import finance_provider_preflight as pre
import finance_gates

TOKEN="synthetic-test-token"
MERCHANT="fixtureMerchant1"


def key_b64(key=None):
    key=key or ec.generate_private_key(ec.SECP256R1()).public_key()
    return base64.b64encode(key.public_bytes(serialization.Encoding.PEM,
                    serialization.PublicFormat.SubjectPublicKeyInfo)).decode("ascii")


def fixture_request(path,token):
    if path==pre.PATHS[0]:
        return {"merchantId":MERCHANT,"merchantName":"DO_NOT_ECHO","edrpou":"12345678"}
    if path==pre.PATHS[1]:
        return {"key":key_b64()}
    raise AssertionError("unapproved path")


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{"FINANCE_UAH_LIVE":"false",
            "FINANCE_BSC_LIVE":"false","FINANCE_ENV":"sandbox"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_success_fixture_no_promotion_no_token_no_pii(self):
        req=Mock(side_effect=fixture_request)
        result=pre.probe(TOKEN,MERCHANT,request=req)
        self.assertEqual(result["status"],"READ_ONLY_CONNECTIVITY_PASS")
        self.assertEqual(result["transport"],"fixture")
        self.assertEqual(result["merchant_binding"],"matches_operator_reference")
        self.assertRegex(result["public_key_sha256"],r"^[0-9a-f]{64}$")
        for name in ("production_ready","financial_posting","payments_enabled",
                     "provider_test_environment_attested","merchant_agreement_verified","kyc_verified"):
            self.assertIs(result[name],False)
        text=json.dumps(result)
        for value in (TOKEN,MERCHANT,"DO_NOT_ECHO","12345678"):
            self.assertNotIn(value,text)
        self.assertEqual([c.args for c in req.call_args_list],[(pre.PATHS[0],TOKEN),(pre.PATHS[1],TOKEN)])

    def test_no_expected_identity_is_unverified(self):
        self.assertEqual(pre.probe(TOKEN,request=fixture_request)["merchant_binding"],"unverified")

    def test_wrong_merchant_stops_before_key(self):
        req=Mock(side_effect=fixture_request)
        with self.assertRaisesRegex(pre.ProbeBlocked,"merchant_mismatch"):
            pre.probe(TOKEN,"different",request=req)
        req.assert_called_once_with(pre.PATHS[0],TOKEN)

    def test_invalid_merchant_shape(self):
        for value in ([],{},{"merchantId":True},{"merchantId":"bad\nid"}):
            with self.assertRaisesRegex(pre.ProbeBlocked,"invalid_merchant_response"):
                pre.probe(TOKEN,request=lambda *a:value)

    def test_invalid_token_no_request(self):
        for value in (None,"","CYBRA_MOCK_ONLY","bad\nheader"," space","x"*513):
            req=Mock()
            with self.assertRaisesRegex(pre.ProbeBlocked,"invalid_token"):
                pre.probe(value,request=req)
            req.assert_not_called()

    def test_invalid_expected_merchant_no_request(self):
        req=Mock()
        with self.assertRaisesRegex(pre.ProbeBlocked,"invalid_expected_merchant"):
            pre.probe(TOKEN,"bad id",request=req)
        req.assert_not_called()

    def test_live_flags_and_environment_denied(self):
        for key,val in (("FINANCE_UAH_LIVE","true"),("FINANCE_BSC_LIVE","true"),("FINANCE_ENV","production")):
            req=Mock()
            with patch.dict(os.environ,{key:val}),self.assertRaises(RuntimeError):
                pre.probe(TOKEN,request=req)
            req.assert_not_called()

    def test_code_promotion_denied(self):
        with patch.object(finance_gates,"LIVE_ADAPTER_IMPLEMENTED",True),self.assertRaises(RuntimeError):
            pre.probe(TOKEN,request=lambda *a:self.fail("network"))
    
    def test_unallowlisted_endpoint_no_socket(self):
        with patch.object(pre.http.client,"HTTPSConnection") as conn:
            for path in ("/api/merchant/invoice/create","/api/merchant/invoice/cancel","https://other.invalid"):
                with self.assertRaisesRegex(pre.ProbeBlocked,"endpoint_not_allowed"):
                    pre.get_json(path,TOKEN)
            conn.assert_not_called()

    def test_keys_require_ecdsa_and_valid_pem(self):
        for value in (None,"bad!","",key_b64(rsa.generate_private_key(public_exponent=65537,key_size=2048).public_key())):
            with self.assertRaisesRegex(pre.ProbeBlocked,"invalid_public_key"):
                pre.fingerprint_public_key(value)

    def test_key_fingerprint_stable(self):
        key=key_b64()
        self.assertEqual(pre.fingerprint_public_key(key),pre.fingerprint_public_key(key))
        self.assertNotEqual(pre.fingerprint_public_key(key),pre.fingerprint_public_key(key_b64()))

    def fake_http(self,status=200,body=b'{"merchantId":"fixtureMerchant1"}',headers=None):
        headers={"Content-Type":"application/json",**(headers or {})}
        response=Mock(status=status)
        response.getheader.side_effect=lambda name,default=None:headers.get(name,default)
        response.read.side_effect=lambda limit:body[:limit]
        conn=Mock()
        conn.getresponse.return_value=response
        return conn,response

    def test_fixed_host_tls_get_no_redirect_no_retry(self):
        conn,_=self.fake_http()
        with patch.object(pre.http.client,"HTTPSConnection",return_value=conn) as factory:
            self.assertEqual(pre.get_json(pre.PATHS[0],TOKEN)["merchantId"],MERCHANT)
        self.assertEqual(factory.call_args.args,(pre.HOST,))
        context=factory.call_args.kwargs["context"]
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode,pre.ssl.CERT_REQUIRED)
        self.assertEqual(conn.request.call_args.args,("GET",pre.PATHS[0]))
        self.assertEqual(conn.request.call_args.kwargs["headers"]["X-Token"],TOKEN)
        self.assertEqual(conn.request.call_count,1)
        conn.close.assert_called_once()

    def test_http_errors_are_redacted_and_no_retry(self):
        for status,reason in ((301,"provider_http_error"),(400,"provider_rejected_request"),
            (403,"credential_rejected"),(429,"rate_limited"),(500,"provider_http_error")):
            conn,r=self.fake_http(status,body=TOKEN.encode())
            with patch.object(pre.http.client,"HTTPSConnection",return_value=conn):
                with self.assertRaisesRegex(pre.ProbeBlocked,reason):
                    pre.get_json(pre.PATHS[0],TOKEN)
            self.assertEqual(conn.request.call_count,1)
            r.read.assert_not_called()

    def test_size_and_type_denial(self):
        for body,headers,reason in ((b"{}",{"Content-Length":"999999"},"provider_response_size"),
            (b"{}",{"Content-Type":"text/html"},"provider_content_type"),
            (b"x"*(pre.MAX_BODY+1),{},"provider_response_size")):
            conn,_=self.fake_http(body=body,headers=headers)
            with patch.object(pre.http.client,"HTTPSConnection",return_value=conn),self.assertRaisesRegex(pre.ProbeBlocked,reason):
                pre.get_json(pre.PATHS[0],TOKEN)

    def test_malformed_json_and_nonobject_rejected(self):
        for body in (b"not json",b"[]",b"true"):
            conn,_=self.fake_http(body=body)
            with patch.object(pre.http.client,"HTTPSConnection",return_value=conn),self.assertRaises(pre.ProbeBlocked):
                pre.get_json(pre.PATHS[0],TOKEN)

    def test_transport_timeout_is_redacted(self):
        conn=Mock()
        conn.request.side_effect=TimeoutError(TOKEN)
        with patch.object(pre.http.client,"HTTPSConnection",return_value=conn),self.assertRaisesRegex(pre.ProbeBlocked,"provider_transport_error"):
            pre.get_json(pre.PATHS[0],TOKEN)
        conn.close.assert_called_once()

    def test_default_cli_no_network(self):
        with patch.object(sys,"argv",["probe"]),patch.object(pre,"get_json") as req,contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(pre.main(),0)
        req.assert_not_called()
        self.assertEqual(json.loads(out.getvalue())["status"],"PROBE_NOT_RUN")

    def test_non_tty_probe_no_credentials_or_network(self):
        with patch.object(sys,"argv",["probe","--probe"]),patch.object(sys.stdin,"isatty",return_value=False),patch.object(pre.getpass,"getpass") as secret,patch.object(pre,"get_json") as req,contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(pre.main(),2)
        secret.assert_not_called(); req.assert_not_called()
        self.assertEqual(json.loads(out.getvalue())["reason"],"interactive_terminal_required")

if __name__=="__main__": unittest.main()
