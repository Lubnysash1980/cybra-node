"""Config-controlled finance assembly. Starting never initiates a payment."""
import argparse
import json
import os
import finance_live_deployment as deployment
import finance_live_controller as live
import finance_provider

def status():
    result={"schema":1,"requested_mode":"OFF","effective_mode":"OFF","network_enabled":False,
        "transaction_protection":"REQUIRED","financial_posting":False,"controller":live.status()}
    try:
        cfg=deployment.config();result["requested_mode"]=cfg["mode"]
        if cfg["mode"]=="MOCK": result["effective_mode"]="MOCK"
        elif cfg["mode"]=="LIVE":
            # No fallback to mock if live requested.
            deployment.load_deployment()
            if result["controller"]["live_allowed"]:
                result["effective_mode"]="LIVE";result["network_enabled"]=True
        return result
    except Exception:
        result["error"]="CONFIG_OR_APPROVED_DEPLOYMENT_BLOCKED"
        return result

def start():
    cfg=deployment.config()
    if cfg["mode"] in ("OFF","MOCK"):
        # Explicit OFF/start revokes previous grants; edits are checked at each call.
        live.disable()
    elif cfg["mode"]=="LIVE":
        deployment.load_deployment()
        live.arm_auto()
    return status()

def get_provider():
    try:
        cfg=deployment.config()
        if cfg["mode"]=="MOCK": return finance_provider.get_provider()
        if cfg["mode"]=="LIVE":
            deployment.load_deployment()
            if not live.status()["live_allowed"]: raise RuntimeError("live controller blocked; no fallback")
            from finance_monobank_live import LiveMonobankProvider
            return LiveMonobankProvider()
    except Exception:
        raise RuntimeError("payment provider blocked; no fallback") from None
    raise RuntimeError("payment mode OFF")

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=("init","status","start"))
    a=parser.parse_args(argv);os.umask(0o077)
    try:
        if a.command=="init":deployment.init_config()
        result=start() if a.command=="start" else status()
    except Exception:
        result=status();result["error"]="START_BLOCKED"
        print(json.dumps(result,sort_keys=True));return 2
    print(json.dumps(result,sort_keys=True))
    return 2 if a.command=="start" and result["requested_mode"]=="LIVE" and result["effective_mode"]!="LIVE" else 0

if __name__=="__main__": raise SystemExit(main())
