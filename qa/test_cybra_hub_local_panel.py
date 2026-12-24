"""CYBRA Hub local dashboard: loopback binding, no secrets, no mutation.

The HTTP server is started only inside an ephemeral local test and closed
before the test exits. Never exposes a public port or customer data.
"""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

from ops import cybra_hub_supervisor as hub
from ops import cybra_hub_local_panel as panel


class HubPanelLocalTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=hub.private_dir(Path(temp.name)/"private-hub")
        self.status={
            "format":1,"source":"cybra-hub-local","cycle":12,
            "generated_at":"2026-12-15T15:00:00+00:00",
            "modules":[
                {"name":"Ledger","status":"passed","detail":"50/50 local mapping"},
                {"name":"Smart Dump","status":"unverified","detail":"No real production dump"},
                {"name":"CYBRA Hub","status":"active","detail":"local PM2"},
            ],
        }
        hub.write_atomic(self.folder/"status.json",self.status)

    def client(self,path="/",method="GET",host=None,headers=None):
        server=panel.server_for_state(self.folder,0)
        self.assertEqual(server.server_address[0],"127.0.0.1")
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            port=server.server_port
            conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
            headers=dict(headers or {})
            if host is not None:
                headers["Host"]=host
            conn.request(method,path,headers=headers)
            response=conn.getresponse()
            result=response.status,response.read(),dict(response.getheaders())
            conn.close()
            return result
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_html_displays_only_safe_sanitized_local_module_status(self):
        code,body,headers=self.client()
        self.assertEqual(code,200)
        text=body.decode("utf-8")
        self.assertIn("CYBRA Hub",text)
        self.assertIn("Ledger",text)
        self.assertIn("Канонічні сценарії Ledger QA",text)
        self.assertNotIn("50/50",text)
        self.assertIn("meta http-equiv=\"refresh\"",text)
        self.assertNotIn("PRIVATE",headers.get("Content-Type",""))
        self.assertEqual(headers.get("Cache-Control"),"private, no-store")
        self.assertEqual(headers.get("X-Frame-Options"),"DENY")

    def test_status_api_returns_only_public_fields_no_token_credential_or_order(self):
        self.status["secret"]="DO_NOT_LEAK_KEY"
        self.status["orders"]=[{"title":"PRIVATE_TITLE"}]
        hub.write_atomic(self.folder/"status.json",self.status)
        code,body,headers=self.client("/api/status")
        self.assertEqual(code,200)
        report=json.loads(body)
        self.assertEqual(report["cycle"],12)
        self.assertEqual(report["modules"][0]["status"],"passed")
        self.assertFalse(report["live_money"])
        self.assertFalse(report["server_identity_attestation"])
        self.assertNotIn(b"DO_NOT_LEAK_KEY",body)
        self.assertNotIn(b"PRIVATE_TITLE",body)

    def test_markup_is_escaped_not_inserted_as_live_html(self):
        # Preserve the MAIN regression ID and strengthen the contract:
        # unrecognized markup must be suppressed, not merely escaped.
        self.status["modules"][0]["name"]="<script>alert(1)</script>"
        self.status["modules"][0]["detail"]="<img src=x onerror=alert(2)>"
        hub.write_atomic(self.folder/"status.json",self.status)
        for path in ("/","/api/status"):
            code,body,_=self.client(path)
            self.assertEqual(code,200)
            self.assertNotIn(b"<script>alert(1)</script>",body)
            self.assertNotIn(b"<img src=x",body)
            self.assertNotIn(b"alert(1)",body)
            self.assertNotIn(b"alert(2)",body)
        self.assertEqual(json.loads(self.client("/api/status")[1]),{"status":"unverified_local"})

    def test_unknown_module_label_fails_closed_without_markup(self):
        self.status["modules"][0]["name"]="<script>alert(1)</script>"
        hub.write_atomic(self.folder/"status.json",self.status)
        code,body,_=self.client("/api/status")
        self.assertEqual(code,200)
        self.assertEqual(json.loads(body),{"status":"unverified_local"})
        self.assertNotIn(b"alert(1)",body)

    def test_nested_receipt_detail_never_echoes_secrets_or_paths(self):
        self.status["modules"][0]["detail"]="<img src=x> PRIVATE_TOKEN /private/ledger"
        hub.write_atomic(self.folder/"status.json",self.status)
        for path in ("/","/api/status"):
            code,body,_=self.client(path)
            self.assertEqual(code,200)
            self.assertNotIn(b"PRIVATE_TOKEN",body)
            self.assertNotIn(b"/private/ledger",body)
            self.assertNotIn(b"<img src=x>",body)

    def test_invalid_timestamp_and_duplicate_module_fail_closed(self):
        self.status["generated_at"]="PRIVATE_TOKEN"
        self.assertIsNone(panel.sanitized_status(self.status))
        self.status["generated_at"]="2026-12-15T15:00:00+00:00"
        self.status["modules"].append(dict(self.status["modules"][0]))
        self.assertIsNone(panel.sanitized_status(self.status))

    def test_cross_site_browser_requests_are_denied(self):
        for headers in ({"Origin":"https://malicious.example"},
                        {"Origin":"null"},
                        {"Sec-Fetch-Site":"cross-site"}):
            with self.subTest(headers=headers):
                code,body,_=self.client("/api/status",headers=headers)
                self.assertEqual(code,403)
                self.assertEqual(body,b"Forbidden")

    def test_dns_rebinding_host_is_denied(self):
        code,body,_=self.client(host="malicious.example")
        self.assertEqual(code,403)
        self.assertEqual(body,b"Forbidden")

    def test_no_file_browsing_secrets_or_mutation(self):
        for path in ("/.env","/ledger.jsonl","/../../private",
                     "/supervisor.lock","/stack-dump.json"):
            with self.subTest(path=path):
                status,_,_=self.client(path)
                self.assertEqual(status,404)
        status,body,_=self.client("/",method="POST")
        self.assertEqual(status,405)
        self.assertEqual(body,b"Read-only")

    def test_unverified_when_no_valid_supervisor_evidence(self):
        (self.folder/"status.json").unlink()
        code,body,_=self.client("/api/status")
        self.assertEqual(code,200)
        self.assertEqual(json.loads(body)["status"],"unverified_local")
        code,html,_=self.client()
        self.assertEqual(code,200)
        self.assertIn("Ще немає",html.decode("utf-8"))

    def test_invalid_module_type_is_not_echoed(self):
        self.status["modules"][0]["status"]="approved_live_money"
        hub.write_atomic(self.folder/"status.json",self.status)
        code,body,_=self.client("/api/status")
        self.assertEqual(code,200)
        self.assertEqual(json.loads(body)["status"],"unverified_local")
        self.assertIsNone(panel.sanitized_status({"source":"wrong","format":1}))

    def test_panel_config_rejects_non_local_port_range(self):
        with self.assertRaises(ValueError):
            panel.server_for_state(self.folder,65536)
        with self.assertRaises(ValueError):
            panel.server_for_state(self.folder,-1)


if __name__=="__main__":
    unittest.main()
