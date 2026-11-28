import importlib.util
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cybra_menu_tester", HERE / "tester.py")
tester = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tester)


class MainMenuParserTests(unittest.TestCase):
    def test_only_main_dispatch_is_counted(self):
        source = """def action_one():
    case "$SUB" in
        1) echo nested ;;
    esac
while true; do
    case "$CHOICE" in
        1) action_one ;;
        402) bash \"$HOME/CYBRA/modules/module_402_menu_doctor/main.sh\" ;;
        0|q|Q|exit|quit) exit 0 ;;
    esac
done
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cybra_menu.sh"
            path.write_text(source, encoding="utf-8")
            original = tester.TUI
            tester.TUI = path
            try:
                parsed = tester.parse_cases()
            finally:
                tester.TUI = original
        self.assertEqual(set(parsed), {"1", "402"})
        self.assertEqual(parsed["1"], "action_one")
        self.assertIn("module_402_menu_doctor", parsed["402"])

    def test_duplicate_main_dispatch_is_marked(self):
        source = """case "$CHOICE" in
    87) action_cleanup ;;
    87) action_restore ;;
    0|q|Q|exit|quit) exit 0 ;;
esac
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cybra_menu.sh"
            path.write_text(source, encoding="utf-8")
            original = tester.TUI
            tester.TUI = path
            try:
                parsed = tester.parse_cases()
            finally:
                tester.TUI = original
        self.assertTrue(parsed["87"].startswith("DUP:"))


class MenuTesterSafetyTests(unittest.TestCase):
    def test_run_requires_argv_and_uses_shell_false(self):
        rc, _ = tester._run("bash -n something")
        self.assertNotEqual(rc, 0)
        class Result:
            returncode = 0
            stdout = "ok"
            stderr = ""
        with patch.object(tester.subprocess, "run", return_value=Result()) as run:
            rc, out = tester._run(["bash", "-n", "menu.sh"])
        self.assertEqual(rc, 0)
        self.assertEqual(out, "ok")
        self.assertIs(run.call_args.kwargs["shell"], False)

    def test_source_mutations_blocked_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cybra_menu.sh"
            path.write_text("unchanged", encoding="utf-8")
            original = tester.TUI
            tester.TUI = path
            try:
                with patch.dict(tester.os.environ, {}, clear=True):
                    self.assertIn("blocked", tester.fix_stage_1()[1])
                    self.assertIn("blocked", tester.fix_stage_2()[1])
                    self.assertIn("blocked", tester.fix_stage_6()[1])
                    self.assertIn("blocked", tester.fix_stage_7()[1])
                self.assertEqual(path.read_text(encoding="utf-8"), "unchanged")
            finally:
                tester.TUI = original

    def test_placeholder_generation_and_git_commit_are_never_enabled(self):
        self.assertIn("blocked", tester.fix_stage_3()[1])
        self.assertIn("blocked", tester.fix_stage_4()[1])
        self.assertIn("blocked", tester.fix_stage_8()[1])

    def test_read_only_stage_requires_zero_stubs_and_warnings(self):
        report = {"counts": {"FAIL": 0, "MISS": 0, "STUB": 1, "WARN": 0}}
        with patch.object(tester, "test_all", return_value=report):
            result = tester.run_all_stages()
        self.assertFalse(result[0]["ok"])

    def test_read_only_stage_passes_only_without_static_failures(self):
        report = {"counts": {"FAIL": 0, "MISS": 0, "STUB": 0, "WARN": 0, "INTER": 3, "OK": 10}}
        with patch.object(tester, "test_all", return_value=report):
            result = tester.run_all_stages()
        self.assertTrue(result[0]["ok"])


if __name__ == "__main__":
    unittest.main()
