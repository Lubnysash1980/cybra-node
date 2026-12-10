"""Opt-in live EVM RPC health check. Read-only, no keys, signing or transfers."""
import json
import os
import urllib.parse
import urllib.request

def check_rpc(url, expected_chain_id, opener=None):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("RPC must be a clean HTTPS URL")
    if not isinstance(expected_chain_id, int) or isinstance(expected_chain_id, bool) or expected_chain_id <= 0:
        raise ValueError("Invalid expected chain ID")
    if opener is None:
        raise ValueError("Explicit trusted RPC transport required")
    results = {}
    for method in ("eth_chainId", "eth_blockNumber"):
        payload = json.dumps({"jsonrpc":"2.0","id":1,"method":method,"params":[]}).encode()
        request = urllib.request.Request(url, data=payload, headers={"Content-Type":"application/json"}, method="POST")
        with opener(request, timeout=10) as response:
            if getattr(response,"status",200) != 200:
                raise ValueError("RPC HTTP failure")
            data = json.load(response)
        if not isinstance(data,dict) or data.get("jsonrpc") != "2.0" or data.get("id") != 1 or "error" in data:
            raise ValueError("RPC protocol failure")
        value = data.get("result")
        if not isinstance(value,str) or not value.startswith("0x") or len(value) < 3:
            raise ValueError("Invalid RPC hex result")
        try:
            parsed_value = int(value[2:],16)
        except ValueError as exc:
            raise ValueError("Invalid RPC hex result") from exc
        results[method] = parsed_value
    if results["eth_chainId"] != expected_chain_id:
        raise ValueError("RPC chain mismatch")
    return {"state":"connected_read_only","chain_id":expected_chain_id,
            "block_number":results["eth_blockNumber"],"funds_moved":False}

def check_configured_rpc():
    url=os.environ.get("CYBRA_LEDGER_RPC_URL","")
    chain=os.environ.get("CYBRA_LEDGER_CHAIN_ID","")
    if not url or not chain:
        return {"state":"unavailable","reason":"No authorized RPC configured","funds_moved":False}
    return check_rpc(url,int(chain),opener=urllib.request.urlopen)

if __name__=="__main__":
    print(json.dumps(check_configured_rpc()))
