"""Real CLI smoke tests for Golden Smart Dump using isolated temporary files."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

class GoldenDumpRuntimeTests(unittest.TestCase):
    def invoke(self, module, *args):
        return subprocess.run([sys.executable, "-m", module, *map(str, args)],
                              cwd=ROOT, text=True, capture_output=True)

    def test_create_verify_restore_and_detect_corruption(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            source = base / "source"
            restored = base / "restored"
            source.mkdir()
            restored.mkdir()
            original = b"CYBRA golden dump runtime roundtrip"
            (source / "sample.bin").write_bytes(original)
            manifest = base / "golden.json"
            module = "modules.smart_dump.ledger_golden_dump_runtime"
            create = self.invoke(module, "create", source, manifest, "sample.bin")
            self.assertEqual(create.returncode, 0, create.stderr)
            verify = self.invoke(module, "verify", source, manifest)
            self.assertEqual(verify.returncode, 0, verify.stderr)
            self.assertEqual(json.loads(verify.stdout)["verified"], 1)
            expected = hashlib.sha256(original).hexdigest()
            restore = self.invoke("modules.smart_dump.ledger_runtime", "restore",
                                  restored, "--name", "sample.bin", "--source",
                                  source / "sample.bin", "--sha256", expected)
            self.assertEqual(restore.returncode, 0, restore.stderr)
            self.assertEqual((restored / "sample.bin").read_bytes(), original)
            self.assertEqual(self.invoke(module, "verify", restored, manifest).returncode, 0)
            (restored / "sample.bin").write_bytes(b"corrupted")
            self.assertNotEqual(self.invoke(module, "verify", restored, manifest).returncode, 0)
            self.assertNotEqual(self.invoke(module, "create", source, manifest, "sample.bin").returncode, 0)

if __name__ == "__main__":
    unittest.main()
