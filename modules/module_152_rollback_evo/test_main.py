import importlib.util
import io
import tarfile
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("rollback_plan", HERE / "main.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class RollbackPlanTests(unittest.TestCase):
    def make_tar(self, path, member_name):
        with tarfile.open(path, "w:gz") as archive:
            data = b"safe"
            info = tarfile.TarInfo(member_name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))

    def test_safe_archive_is_only_a_plan_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            backups = Path(tmp) / "backups"
            backups.mkdir()
            path = backups / "safe.tar.gz"
            self.make_tar(path, "CYBRA/state.json")
            result = mod.audit_archive(path)
            self.assertTrue(result["safe"])
            plan = mod.build_plan(Path(tmp))
            self.assertFalse(plan["restore_performed"])
            self.assertEqual(plan["mode"], "plan_only")
            self.assertEqual(plan["archives_found"], 1)
            self.assertEqual(plan["safe_candidates"], 1)

    def test_path_traversal_archive_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.tar.gz"
            self.make_tar(path, "../outside.txt")
            result = mod.audit_archive(path)
            self.assertFalse(result["safe"])
            self.assertEqual(result["reason"], "unsafe_member_paths_or_links")


if __name__ == "__main__":
    unittest.main()
