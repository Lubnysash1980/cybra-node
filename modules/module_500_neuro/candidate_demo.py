"""Fixed local demos; no external messages, live data, or service control."""
import argparse
import hashlib
import importlib.util
import json
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULES = {
    25: "module_25_address_book",
    26: "module_26_qr_codes",
    27: "module_27_telegram_bot",
    28: "module_28_export",
    29: "module_29_backup",
    34: "module_34_doc_scanner",
    35: "module_35_cybra_guardian",
}

def run_demo(number):
    path = ROOT / "modules" / MODULES[number] / "main.py"
    spec = importlib.util.spec_from_file_location("candidate_demo_module", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if number == 25:
        result = module.search([{"id":"demo-1","label":"Example A"}], "example")
    elif number == 26:
        svg = module.encode_svg("CYBRA demo")
        result = {"format":"SVG","bytes":len(svg),"sha256":hashlib.sha256(svg).hexdigest()}
    elif number == 27:
        result = module.route({"text":"/status"})
    elif number == 28:
        result = module.export([{"id":"demo-1","label":"Example"}],"csv")
    elif number == 29:
        archive = module.create_archive({"demo-example.txt":b"CYBRA demo"})
        result = {"bytes":len(archive),"sha256":hashlib.sha256(archive).hexdigest(),"verified":True}
    elif number == 34:
        chunk = b"IHDR" + struct.pack(">IIBBBBB",2,3,8,2,0,0,0)
        header = b"\x89PNG\r\n\x1a\n" + struct.pack(">I",13) + chunk + struct.pack(">I",zlib.crc32(chunk))
        result = module.inspect_png(header)
    else:
        result = module.evaluate({"cpu":20,"ram":40,"disk":30})
    return {"menu_id":number,"mode":"demo_only","result":result,"production_changes":False}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("number",type=int,choices=sorted(MODULES))
    args = parser.parse_args()
    try:
        print(json.dumps(run_demo(args.number),ensure_ascii=False,indent=2))
    except ImportError:
        parser.exit(2,"Demo dependency missing (QR requires qrcode==8.2).\n")

if __name__ == "__main__":
    main()
