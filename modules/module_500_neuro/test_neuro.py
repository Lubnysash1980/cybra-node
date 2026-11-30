import importlib.util
import unittest
import tempfile
import json
from unittest.mock import patch
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cybra_neuro", HERE / "neuro.py")
neuro = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(neuro)

class NeuroSafetyTests(unittest.TestCase):
    def test_reject_parent_traversal(self):
        with self.assertRaises(neuro.NeuroError):
            neuro.safe_source_path("modules/module_500_neuro/../../config/.env")
    def test_reject_non_module_path(self):
        with self.assertRaises(neuro.NeuroError):
            neuro.safe_source_path("config/settings.json")
    def test_reject_absolute_path(self):
        with self.assertRaises(neuro.NeuroError):
            neuro.safe_source_path("/tmp/payload.py")
    def test_isolated_apply_is_blocked(self):
        if neuro.ROOT.resolve() == (Path.home() / "CYBRA").resolve():
            self.skipTest("running in primary CYBRA root")
        with self.assertRaises(neuro.NeuroError):
            neuro.apply("not-a-real-patch", "watchdog")

    def test_menu_planner_requires_api_key(self):
        with patch.dict(neuro.os.environ, {}, clear=True):
            with self.assertRaisesRegex(neuro.NeuroError, "OPENAI_API_KEY"):
                neuro.plan_items("додати нові модулі")

    def test_sha_is_deterministic(self):
        self.assertEqual(neuro.sha256_bytes(b"CYBRA"), neuro.sha256_bytes(b"CYBRA"))
        self.assertNotEqual(neuro.sha256_bytes(b"CYBRA"), neuro.sha256_bytes(b"cybra"))

class NeuroCreationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.modules = self.root / "modules"
        self.modules.mkdir()
        self.staging = self.root / "neuro" / "staging"
        p = patch.multiple(neuro, ROOT=self.root, MODULES=self.modules,
                           NEURO=self.root / "neuro", STAGING=self.staging)
        p.start()
        self.addCleanup(p.stop)
        self.path = "modules/module_monitor/main.py"

    def test_creation_stages_without_execution(self):
        code = "raise RuntimeError('must not execute')\n"
        with patch.object(neuro, "_api_generate", return_value={
            "files": [{"path": self.path, "content": code}]
        }) as api:
            pid = neuro.create_program("Create monitor", [self.path])
        api.assert_called_once_with("Create monitor", {self.path: ""}, create=True)
        folder = self.staging / pid
        self.assertFalse((self.root / self.path).exists())
        self.assertEqual((folder / "files" / self.path).read_text(), code)
        manifest = json.loads((folder / "manifest.json").read_text())
        self.assertEqual(manifest["status"], "creation_review_only")
        self.assertEqual(manifest["runtime"], "not_run")
        self.assertEqual(manifest["files"][self.path]["after_sha256"], neuro.sha256_bytes(code.encode()))
        with self.assertRaises(neuro.NeuroError):
            neuro.propose(pid)

    def test_invalid_path_rejected_before_api(self):
        with patch.object(neuro, "_api_generate") as api:
            for path in ("../evil.py", "modules/module_monitor/../evil.py",
                         "modules/module_monitor/.env", "/tmp/a.py"):
                with self.subTest(path=path), self.assertRaises(neuro.NeuroError):
                    neuro.create_program("Create monitor", [path])
            api.assert_not_called()

    def test_existing_file_rejected(self):
        target = self.root / self.path
        target.parent.mkdir()
        target.write_text("original")
        with patch.object(neuro, "_api_generate") as api:
            with self.assertRaises(neuro.NeuroError):
                neuro.create_program("Create monitor", [self.path])
            api.assert_not_called()
        self.assertEqual(target.read_text(), "original")

    def test_invalid_response_rejected(self):
        for files in ([], [{"path": self.path, "content": "def :"}],
                      [{"path": "modules/module_other/main.py", "content": "pass"}],
                      [{"path": self.path, "content": "pass"}] * 2):
            with self.subTest(files=files), patch.object(neuro, "_api_generate", return_value={"files": files}):
                with self.assertRaises(neuro.NeuroError):
                    neuro.create_program("Create monitor", [self.path])
        self.assertFalse(self.staging.exists())

    def test_syntax_repair_succeeds(self):
        bad = {"files": [{"path": self.path, "content": "def :"}]}
        good = {"files": [{"path": self.path, "content": "print('monitor')"}]}
        with patch.object(neuro, "_api_generate", side_effect=[bad, good]) as api:
            pid = neuro.create_program("Create monitor", [self.path])
        self.assertEqual(api.call_count, 2)
        self.assertIn("syntax errors", api.call_args.args[0])
        manifest = json.loads((self.staging / pid / "manifest.json").read_text())
        self.assertEqual(manifest["generation_attempts"], 2)
        self.assertEqual(manifest["repair_attempts"], 1)
        self.assertEqual(manifest["runtime"], "not_run")

    def test_syntax_repair_exhausted(self):
        bad = {"files": [{"path": self.path, "content": "def :"}]}
        with patch.object(neuro, "_api_generate", return_value=bad) as api:
            with self.assertRaisesRegex(neuro.NeuroError, "after 3 repairs"):
                neuro.create_program("Create monitor", [self.path])
        self.assertEqual(api.call_count, 4)
        self.assertFalse(self.staging.exists())

    def test_path_violation_is_not_retried(self):
        bad = {"files": [{"path": "modules/module_other/main.py", "content": "pass"}]}
        with patch.object(neuro, "_api_generate", return_value=bad) as api:
            with self.assertRaises(neuro.NeuroError):
                neuro.create_program("Create monitor", [self.path])
        self.assertEqual(api.call_count, 1)
        self.assertFalse(self.staging.exists())

if __name__ == "__main__":
    unittest.main()
