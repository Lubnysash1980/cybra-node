import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cybra_submodule_audit", HERE / "audit_submodules.py")
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


class SubmoduleAuditTests(unittest.TestCase):
    def test_parse_gitlinks_extracts_path_and_pinned_sha(self):
        raw = "160000 commit abcdef1234567890\tgit_module\n100644 blob 1234\tREADME.md"
        self.assertEqual(audit.parse_gitlinks(raw), [
            {"path": "git_module", "sha": "abcdef1234567890"}
        ])

    def test_parse_submodule_config_supports_git_config_list_format(self):
        raw = ("submodule.git_module.path=git_module\n"
               "submodule.git_module.url=https://example.invalid/repo.git\n")
        parsed = audit.parse_submodule_config(raw)
        self.assertEqual(parsed["git_module"]["path"], "git_module")
        self.assertEqual(parsed["git_module"]["url"], "https://example.invalid/repo.git")

    def test_parse_submodule_config_supports_get_regexp_format(self):
        raw = ("submodule.metrics.path modules/module_121_parlament/data/metrics_git\n"
               "submodule.metrics.url https://example.invalid/metrics.git\n")
        parsed = audit.parse_submodule_config(raw)
        self.assertEqual(parsed["metrics"]["path"], "modules/module_121_parlament/data/metrics_git")
        self.assertEqual(parsed["metrics"]["url"], "https://example.invalid/metrics.git")


if __name__ == "__main__":
    unittest.main()
