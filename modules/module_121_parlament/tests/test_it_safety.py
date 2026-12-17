import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
MODULE_DIR = HERE.parent


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


health = load_module("parliament_health_under_test", MODULE_DIR / "health.py")
server = load_module("parliament_server_under_test", MODULE_DIR / "server.py")
actions = load_module("parliament_actions_under_test", MODULE_DIR / "actions.py")


class ParliamentITSafetyTests(unittest.TestCase):
    def test_health_heal_is_report_only(self):
        with patch.object(health, "health_parliament", return_value=(60, ["open proposals"])), \
             patch.object(health, "health_system", return_value=(70, ["watchdog offline"])):
            result = health.heal()
        self.assertEqual(len(result), 2)
        self.assertTrue(all(level == "blocked" for level, _ in result))
        self.assertTrue(all("no automatic mutation performed" in message for _, message in result))

    def test_server_rejects_invalid_proposal_ids(self):
        self.assertIsNotNone(server.PID_RE.fullmatch("PRP-20261128123456-a1b2c3"))
        self.assertIsNone(server.PID_RE.fullmatch('<script>alert(1)</script>'))

    def test_server_accepts_only_evm_addresses(self):
        self.assertIsNotNone(server.ADDRESS_RE.fullmatch("0x" + "a" * 40))
        self.assertIsNone(server.ADDRESS_RE.fullmatch("0x123"))
    
    def test_server_disables_static_file_fallback(self):
        source = (MODULE_DIR / "server.py").read_text(encoding="utf-8")
        self.assertIn('return s._send(404, b\'{"ok":false,"reason":"not found"}\')', source)
        self.assertNotIn("super().do_GET()", source)

    def test_server_renders_proposal_text_without_inner_html(self):
        source = (MODULE_DIR / "server.py").read_text(encoding="utf-8")
        self.assertIn("hdr.textContent =", source)
        self.assertNotIn("hdr.innerHTML =", source)

    def test_action_install_rejects_shell_metacharacters(self):
        with patch.object(actions, "_run") as run:
            ok, _ = actions._install_pkg("git; touch /tmp/pwned")
        self.assertFalse(ok)
        run.assert_not_called()

    def test_action_pip_install_rejects_shell_metacharacters(self):
        with patch.object(actions, "_run") as run:
            ok, _ = actions._pip_install("safe-package; touch /tmp/pwned")
        self.assertFalse(ok)
        run.assert_not_called()

    def test_pid_cleanup_rejects_paths_outside_cybra_run(self):
        with patch.object(actions, "H", Path("/tmp/cybra-test-root")):
            ok, _ = actions._rm_dead_pid("/tmp/important.pid")
        self.assertFalse(ok)

    def test_undo_is_not_an_automatic_action(self):
        self.assertEqual(actions.ACTIONS["undo_last"]["level"], "veto")

    def test_git_commit_never_stages_everything(self):
        source = (MODULE_DIR / "actions.py").read_text(encoding="utf-8")
        self.assertNotIn("git add -A", source)
        self.assertIn('"diff", "--cached", "--quiet"', source)



if __name__ == "__main__":
    unittest.main()
