import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
SPEC = importlib.util.spec_from_file_location("cybra_deployer", HERE / "deployer.py")
deployer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deployer)


class DeployerSafetyTests(unittest.TestCase):
    def test_testnet_deployment_blocked_without_explicit_gate(self):
        with patch.dict(deployer.os.environ, {}, clear=True), \
             patch.object(deployer, "_get_testnet_key") as get_key:
            result = deployer.deploy_testnet("Example", {})
        self.assertFalse(result[0])
        self.assertIn("disabled", result[1])
        get_key.assert_not_called()

    def test_auto_cycle_never_enables_testnet_from_config_alone(self):
        with patch.dict(deployer.os.environ, {}, clear=True), \
             patch.object(deployer, "_opt", side_effect=lambda key, default=None:
                          True if key == "deploy.auto_testnet" else False), \
             patch.object(deployer, "discover_contracts", return_value=[]), \
             patch.object(deployer, "deploy_testnet") as deploy:
            result = deployer.auto_cycle(verbose=False)
        self.assertEqual(result["deployed"], [])
        deploy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
