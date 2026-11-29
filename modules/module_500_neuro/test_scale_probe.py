import importlib.util
import struct
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cybra_scale_probe", HERE / "scale_probe.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class ScaleProbeTests(unittest.TestCase):
    def test_size_unit_tracks_bits_and_binary_units(self):
        result = mod.size_unit(1024 * 1024)
        self.assertEqual(result["bits"], 8 * 1024 * 1024)
        self.assertEqual(result["unit"], "MiB")
        self.assertEqual(result["value"], 1.0)

    def test_workload_bytes_raise_complexity_level(self):
        telemetry = {"telemetry_complete": True, "ram_pct": 20,
                     "cpu_pct": 15, "disk_pct": 30}
        low = mod.derive_complexity(1024, 1024 * 1024, telemetry)
        high = mod.derive_complexity(950 * 1024, 1024 * 1024, telemetry)
        self.assertEqual(low["level"], 7)
        self.assertEqual(high["level"], 1)
        self.assertEqual(high["workload_pct_of_available_ram"], 90.599)

    def test_missing_or_stale_telemetry_fails_closed(self):
        result = mod.derive_complexity(1024, 1024 * 1024, None)
        self.assertEqual(result["level"], 1)
        self.assertFalse(result["telemetry_complete"])

    def test_png_pixel_dimensions_are_metadata_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.png"
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + struct.pack(">II", 12, 8))
            self.assertEqual(mod.image_pixels(path), 96)


    def test_jpeg_pixel_dimensions_are_metadata_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.jpg"
            header = (bytes([0xFF, 0xD8, 0xFF, 0xC0]) +
                      struct.pack(">H", 8) + bytes([8]) +
                      struct.pack(">HH", 7, 9) + bytes([1]))
            path.write_bytes(header)
            self.assertEqual(mod.image_pixels(path), 63)

    def test_scan_aggregates_module_and_storage_levels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "modules" / "module_demo").mkdir(parents=True)
            (root / "state").mkdir()
            (root / "modules" / "module_demo" / "x.py").write_bytes(b"1234")
            (root / "state" / "state.json").write_bytes(b"123456")
            old_root, old_roots = mod.ROOT, mod.SCAN_ROOTS
            try:
                mod.ROOT = root
                mod.SCAN_ROOTS = ("modules", "state")
                report = mod.scan()
            finally:
                mod.ROOT, mod.SCAN_ROOTS = old_root, old_roots
            self.assertEqual(report["units"]["size"]["bytes"], 10)
            self.assertEqual(report["levels"][0]["bits"], 80)
            self.assertEqual(report["levels"][1]["directories"], 3)
            self.assertEqual(report["groups"]["module"]["files"], 1)
            self.assertEqual(report["groups"]["data_storage"]["files"], 1)
            self.assertTrue(report["read_only"])


if __name__ == "__main__":
    unittest.main()
