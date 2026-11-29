import importlib.util
import json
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

    def test_decimal_and_binary_bit_units_are_reported(self):
        decimal = mod.size_unit(125)["bit_units"]["decimal"]
        binary = mod.size_unit(128)["bit_units"]["binary"]
        self.assertEqual(decimal["unit"], "kbit")
        self.assertEqual(decimal["value"], 1.0)
        self.assertEqual(binary["unit"], "Kibit")
        self.assertEqual(binary["value"], 1.0)

    def test_workload_bytes_raise_complexity_level(self):
        telemetry = {"telemetry_complete": True, "ram_pct": 20,
                     "cpu_pct": 15, "disk_pct": 30}
        low = mod.derive_complexity(1024, 1024 * 1024, telemetry)
        high = mod.derive_complexity(950 * 1024, 1024 * 1024, telemetry)
        self.assertEqual(low["level"], 7)
        self.assertEqual(high["level"], 1)
        self.assertEqual(high["workload_pct_of_available_ram"], 92.773)

    def test_missing_or_stale_telemetry_fails_closed(self):
        result = mod.derive_complexity(1024, 1024 * 1024, None)
        self.assertEqual(result["level"], 1)
        self.assertFalse(result["telemetry_complete"])

    def test_boolean_resource_metrics_are_invalid(self):
        telemetry = {"telemetry_complete": True, "ram_pct": True,
                     "cpu_pct": 10, "disk_pct": 20}
        result = mod.derive_complexity(1024, 1024 * 1024, telemetry)
        self.assertEqual(result["level"], 1)
        self.assertFalse(result["telemetry_complete"])

    def test_png_pixel_dimensions_are_metadata_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.png"
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 12, 8) + bytes([8, 6, 0, 0, 0]))
            self.assertEqual(mod.image_pixels(path), 96)
            metadata = mod.image_metadata(path)
            self.assertEqual(metadata["bits_per_pixel"], 32)
            self.assertEqual(metadata["pixel_bits"], 3072)


    def test_png_without_ihdr_chunk_is_not_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.png"
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"NOPE" + struct.pack(">II", 12, 8) + bytes([8, 6, 0, 0, 0]))
            self.assertIsNone(mod.image_metadata(path))

    def test_jpeg_pixel_dimensions_are_metadata_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.jpg"
            header = (bytes([0xFF, 0xD8, 0xFF, 0xC0]) +
                      struct.pack(">H", 8) + bytes([8]) +
                      struct.pack(">HH", 7, 9) + bytes([1]))
            path.write_bytes(header)
            self.assertEqual(mod.image_pixels(path), 63)
            metadata = mod.image_metadata(path)
            self.assertEqual(metadata["bits_per_pixel"], 8)
            self.assertEqual(metadata["pixel_bits"], 504)

    def test_gif_pixel_depth_is_read_from_logical_screen_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.gif"
            # GIF89a, 10x5, global color table, 8-bit palette indices.
            header = b"GIF89a" + struct.pack("<HH", 10, 5) + bytes([0x87, 0, 0])
            path.write_bytes(header)
            metadata = mod.image_metadata(path)
            self.assertEqual(metadata["pixels"], 50)
            self.assertEqual(metadata["bits_per_pixel"], 8)
            self.assertEqual(metadata["pixel_bits"], 400)

    def test_level_telemetry_must_be_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "state" / "7levels_state.json"
            state.parent.mkdir(parents=True)
            old_root = mod.ROOT
            try:
                mod.ROOT = root
                state.write_text('{"updated":"2000-01-01T00:00:00+00:00"}', encoding="utf-8")
                self.assertIsNone(mod.read_level_telemetry())
                from datetime import datetime, timezone
                state.write_text(json.dumps({
                    "updated": datetime.now(timezone.utc).isoformat(),
                    "telemetry_complete": True,
                    "ram_pct": 30, "cpu_pct": 20, "disk_pct": 40
                }), encoding="utf-8")
                self.assertTrue(mod.read_level_telemetry()["telemetry_complete"])
            finally:
                mod.ROOT = old_root

    def test_scan_aggregates_pixel_bits_without_decoding_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "catalog").mkdir()
            png = root / "catalog" / "image.png"
            png.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 12, 8) + bytes([8, 6, 0, 0, 0]))
            old_root, old_roots = mod.ROOT, mod.SCAN_ROOTS
            try:
                mod.ROOT = root
                mod.SCAN_ROOTS = ("catalog",)
                report = mod.scan()
            finally:
                mod.ROOT, mod.SCAN_ROOTS = old_root, old_roots
            self.assertEqual(report["levels"][0]["pixel_count"], 96)
            self.assertEqual(report["levels"][0]["uncompressed_pixel_bits"], 3072)
            self.assertEqual(report["levels"][0]["uncompressed_pixel_bit_units"]["decimal"]["value"], 3.072)

    def test_scan_limit_is_reported_as_truncated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "modules").mkdir()
            (root / "modules" / "a.py").write_text("a")
            (root / "modules" / "b.py").write_text("b")
            old_root, old_roots, old_limit = mod.ROOT, mod.SCAN_ROOTS, mod.MAX_FILES
            try:
                mod.ROOT, mod.SCAN_ROOTS, mod.MAX_FILES = root, ("modules",), 1
                report = mod.scan()
            finally:
                mod.ROOT, mod.SCAN_ROOTS, mod.MAX_FILES = old_root, old_roots, old_limit
            self.assertTrue(report["limits"]["files_truncated"])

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
            self.assertEqual(report["levels"][2]["module_count"], 1)
            self.assertEqual(report["levels"][2]["omitted_modules"], 0)
            self.assertEqual(report["groups"]["data_storage"]["files"], 1)
            self.assertTrue(report["read_only"])


if __name__ == "__main__":
    unittest.main()
