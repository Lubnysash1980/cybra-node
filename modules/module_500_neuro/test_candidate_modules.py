import importlib.util
import io
import struct
import unittest
import zipfile
import zlib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "modules" / ("module_" + name) / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

class CandidateTests(unittest.TestCase):
    def test_address(self):
        m = load("25_address_book")
        r = {"id":"demo-1","label":"Example"}
        self.assertEqual(m.search([r],"exam"), [r])
        with self.assertRaises(ValueError): m.search([r,r])
    def test_qr(self):
        m = load("26_qr_codes")
        self.assertIn(b"<svg", m.encode_svg("CYBRA demo"))
        with self.assertRaises(ValueError): m.encode_svg("x"*257)
    def test_telegram(self):
        m = load("27_telegram_bot")
        self.assertEqual(m.route({"text":"/status"})["text"],"OFFLINE_TEST_ONLY")
        self.assertFalse(m.route({"text":"/unknown"})["network"])
    def test_export(self):
        m = load("28_export")
        self.assertIn("demo-1", m.export([{"id":"demo-1","label":"Example"}],"csv"))
        with self.assertRaises(ValueError): m.export([{"id":"demo-1","label":"=1+1"}],"csv")
    def test_backup(self):
        m = load("29_backup")
        archive = m.create_archive({"demo-x.txt":b"demo"})
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            self.assertEqual(z.read("demo-x.txt"),b"demo")
        with self.assertRaises(ValueError): m.create_archive({"../x":b"demo"})
    def test_scanner(self):
        m = load("34_doc_scanner")
        chunk = b"IHDR" + struct.pack(">IIBBBBB",2,3,8,2,0,0,0)
        header = b"\x89PNG\r\n\x1a\n" + struct.pack(">I",13) + chunk + struct.pack(">I",zlib.crc32(chunk))
        self.assertEqual(m.inspect_png(header)["height"],3)
        self.assertFalse(m.inspect_png(header)["ocr"])
        with self.assertRaises(ValueError): m.inspect_png(header[:-1]+bytes([header[-1]^1]))
    def test_guardian(self):
        m = load("35_cybra_guardian")
        self.assertEqual(m.evaluate({"cpu":90,"ram":40,"disk":30})["status"],"review")
        self.assertEqual(m.evaluate({"cpu":float("nan"),"ram":40,"disk":30})["status"],"unknown")
        self.assertFalse(m.evaluate({"cpu":10,"ram":10,"disk":10})["control"])

    def test_all_demo_entrypoints(self):
        import candidate_demo
        for number in (25,26,27,28,29,34,35):
            with self.subTest(number=number):
                result = candidate_demo.run_demo(number)
                self.assertEqual(result["menu_id"], number)
                self.assertEqual(result["mode"], "demo_only")
                self.assertFalse(result["production_changes"])

    def test_demo_menu_and_catalog_mapping(self):
        import json
        import re
        source = (ROOT / "modules/module_19_contract_tui_menu/bin/cybra_menu.sh").read_text()
        catalog = json.loads((ROOT / "catalog/contracts.json").read_text())
        for number in (25,26,27,28,29,34,35):
            self.assertEqual(len(re.findall(r"^\s*" + str(number) + r"\)", source, re.M)), 1)
            item = next(x for x in catalog["items"] if x["id"] == f"legacy-{number:03}")
            self.assertEqual(item["menuItemId"], number)
            self.assertIn("candidate_demo.py", item["handler"])
