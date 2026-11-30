import ast
import unittest
from pathlib import Path

SOURCE = Path(__file__).with_name("server.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)
FUNCTIONS = {
    node.name: node
    for node in TREE.body
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
}


def has_auth_dependency(function):
    for node in ast.walk(function):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        if node.func.id != "Depends" or not node.args:
            continue
        arg = node.args[0]
        if isinstance(arg, ast.Name) and arg.id == "current_user":
            return True
        if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name) and arg.func.id == "require_role":
            return True
    return False


class ApiSecurityTests(unittest.TestCase):
    def test_no_fixed_development_otp(self):
        self.assertNotIn('dev_code = "1234"', SOURCE)
        self.assertIn('DEV_OTP_ENABLED = os.environ.get("CYBRA_DEV_OTP", "0") == "1"', SOURCE)
        self.assertIn("secrets.randbelow(1_000_000)", SOURCE)

    def test_jwt_secret_must_be_configured(self):
        self.assertIn('if not JWT_SECRET or len(JWT_SECRET) < 32:', SOURCE)

    def test_cors_is_not_open_to_every_origin(self):
        self.assertIn("allow_origins=CORS_ORIGINS", SOURCE)
        self.assertNotIn('allow_origins=["*"]', SOURCE)

    def test_sensitive_endpoints_require_authentication(self):
        protected = (
            "state_100", "open_rides", "get_ride", "map_add", "map_zone",
            "wallet_connect", "wallet_list", "wallet_remove", "wallet_balance",
            "price_per_km", "ai_interests", "ai_match", "payment_commission",
            "payment_instant", "payment_contract", "post_event", "events_stats",
        )
        for name in protected:
            with self.subTest(endpoint=name):
                self.assertIn(name, FUNCTIONS)
                self.assertTrue(has_auth_dependency(FUNCTIONS[name]), name)

    def test_ride_state_changes_check_ownership_or_status(self):
        self.assertIn('if r.hget(key, "status") != "accepted"', SOURCE)
        self.assertIn('if r.hget(key, "status") != "in_progress"', SOURCE)
        self.assertIn('if user["sub"] not in (r.hget(key, "rider"), r.hget(key, "driver")):', SOURCE)


if __name__ == "__main__":
    unittest.main()
