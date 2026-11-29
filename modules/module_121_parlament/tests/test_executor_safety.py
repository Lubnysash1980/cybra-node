import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
SPEC = importlib.util.spec_from_file_location("cybra_executor", HERE / "executor.py")
executor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(executor)


class ExecutorSafetyTests(unittest.TestCase):
    def test_auto_actions_blocked_without_mutation_flag(self):
        item = {"level": "auto", "action": "chmod_exec", "target": "file.sh", "action_name": "chmod"}
        with patch.dict(executor.os.environ, {}, clear=True), patch.object(executor.actions, "execute") as execute:
            done, failed = executor.auto_execute([item], verbose=False)
        self.assertEqual(done, [])
        self.assertEqual(failed, [item])
        execute.assert_not_called()

    def test_auto_actions_require_explicit_mutation_flag(self):
        item = {"level": "auto", "action": "chmod_exec", "target": "file.sh", "action_name": "chmod"}
        with patch.dict(executor.os.environ, {"PARLAMENT_ALLOW_MUTATIONS": "1"}), \
             patch.object(executor.actions, "execute", return_value=(True, "ok")) as execute:
            done, failed = executor.auto_execute([item], verbose=False)
        self.assertEqual(done, [item])
        self.assertEqual(failed, [])
        execute.assert_called_once()

    def test_solo_parliament_never_self_approves_vote_proposal(self):
        member = {"active": True, "role": "founder", "addr": "0x1111111111111111111111111111111111111111"}
        item = {"level": "vote", "action": "restart_autonode", "target": "",
                "check_id": "node.down", "detail": "offline",
                "action_name": "restart", "name": "AutoNode"}
        with patch.object(executor.P, "members", return_value={"members": [member]}), \
             patch.object(executor.P, "create_proposal", return_value=(True, "created", "P-1")) as create, \
             patch.object(executor.P, "sign_message") as sign, \
             patch.object(executor.P, "cast_vote") as vote, \
             patch.object(executor.P, "close_proposal") as close, \
             patch.object(executor.actions, "execute") as execute:
            proposals = executor.propose_actions([item])
        self.assertEqual(proposals[0]["pid"], "P-1")
        create.assert_called_once()
        sign.assert_not_called()
        vote.assert_not_called()
        close.assert_not_called()
        execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
