import io
import json
import unittest
from site_builder.ledger_live_rpc import check_rpc, check_configured_rpc

class Response:
    status=200
    def __init__(self,data): self.data=io.BytesIO(json.dumps(data).encode())
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def read(self,*args): return self.data.read(*args)

class LiveRPCTests(unittest.TestCase):
    def test_read_only_real_rpc_protocol(self):
        seen=[]
        def opener(req,timeout):
            payload=json.loads(req.data)
            seen.append(payload["method"])
            return Response({"jsonrpc":"2.0","id":1,"result":"0x38" if len(seen)==1 else "0x123"})
        result=check_rpc("https://rpc.example.org",56,opener=opener)
        self.assertEqual(seen,["eth_chainId","eth_blockNumber"])
        self.assertEqual(result["block_number"],291)
        self.assertFalse(result["funds_moved"])
    def test_wrong_chain_fails(self):
        def opener(req,timeout):
            return Response({"jsonrpc":"2.0","id":1,"result":"0x1"})
        with self.assertRaises(ValueError):
            check_rpc("https://rpc.example.org",56,opener=opener)
    def test_reject_insecure_url(self):
        for url in ("http://rpc.example.org","https://user:secret@rpc.example.org","file:///etc/passwd"):
            with self.subTest(url=url),self.assertRaises(ValueError):
                check_rpc(url,1,opener=lambda *a,**kw:None)
    def test_no_credentials_no_live_claim(self):
        from unittest.mock import patch
        with patch.dict("os.environ",{},clear=True):
            self.assertEqual(check_configured_rpc()["state"],"unavailable")
if __name__=="__main__": unittest.main()
