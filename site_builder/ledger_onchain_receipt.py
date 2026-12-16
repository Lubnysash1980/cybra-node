"""Verify a real on-chain transaction and receipt using a configured trusted RPC.

This never signs, broadcasts, or creates a transaction. Only actual chain responses
qualify as live evidence; no mock response is accepted in the live workflow.
"""
import json
import os
import re
import urllib.request
from site_builder.ledger_live_rpc import check_rpc

HASH = re.compile(r"0x[0-9a-fA-F]{64}\\Z")

def _rpc(url, method, params):
    request = urllib.request.Request(
        url,
        data=json.dumps({"jsonrpc":"2.0","id":1,"method":method,"params":params}).encode(),
        headers={"Content-Type":"application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        if response.status != 200:
            raise ValueError("RPC HTTP failure")
        payload = json.load(response)
    if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0" or payload.get("id") != 1 or "error" in payload:
        raise ValueError("RPC protocol failure")
    return payload.get("result")

def verify_onchain_receipt(url, chain_id, tx_hash):
    if not HASH.fullmatch(tx_hash):
        raise ValueError("Invalid transaction hash")
    health = check_rpc(url, chain_id, opener=urllib.request.urlopen)
    tx = _rpc(url,"eth_getTransactionByHash",[tx_hash])
    receipt = _rpc(url,"eth_getTransactionReceipt",[tx_hash])
    if not isinstance(tx,dict) or not isinstance(receipt,dict):
        raise ValueError("Transaction or receipt not confirmed by live RPC")
    if tx.get("hash","").lower() != tx_hash.lower() or receipt.get("transactionHash","").lower() != tx_hash.lower():
        raise ValueError("Transaction hash mismatch")
    if not tx.get("blockHash") or tx.get("blockHash") != receipt.get("blockHash"):
        raise ValueError("Transaction and receipt block mismatch")
    block_number = int(receipt["blockNumber"],16)
    if block_number > health["block_number"]:
        raise ValueError("Receipt block is ahead of chain head")
    if receipt.get("status") not in ("0x0","0x1"):
        raise ValueError("Missing execution status")
    return {"state":"verified_onchain_receipt","chain_id":chain_id,
            "transaction_hash":tx_hash,"block_number":block_number,
            "confirmations":health["block_number"]-block_number+1,
            "execution_success":receipt["status"]=="0x1",
            "funds_moved_by_test":False}

if __name__=="__main__":
    url=os.environ["CYBRA_LEDGER_RPC_URL"]
    chain=int(os.environ["CYBRA_LEDGER_CHAIN_ID"])
    tx_hash=os.environ["CYBRA_LEDGER_TX_HASH"]
    print(json.dumps(verify_onchain_receipt(url,chain,tx_hash),sort_keys=True))
