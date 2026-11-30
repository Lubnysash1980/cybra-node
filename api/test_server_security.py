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
            "state_100", "open_rides", "get_ride", "map_markers", "map_add",
            "map_zone", "map_zones_list", "wallet_connect", "wallet_list",
            "wallet_remove", "wallet_balance",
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


    def test_registration_fails_before_creating_an_account_without_otp_delivery(self):
        register = FUNCTIONS["register"]
        nodes = list(register.body)
        guard_index = next(
            i for i, node in enumerate(nodes)
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.UnaryOp)
            and isinstance(node.test.op, ast.Not)
            and isinstance(node.test.operand, ast.Name)
            and node.test.operand.id == "DEV_OTP_ENABLED"
        )
        write_index = next(
            i for i, node in enumerate(nodes)
            if any(
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Attribute)
                and child.func.attr == "hset"
                for child in ast.walk(node)
            )
        )
        self.assertLess(guard_index, write_index)

    def test_price_negotiation_is_scoped_to_ride_participants(self):
        self.assertIn("def require_ride_participant", SOURCE)
        for name in ("price_offer", "price_counter", "price_accept", "price_negotiate"):
            with self.subTest(endpoint=name):
                self.assertTrue(
                    any(
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id == "require_ride_participant"
                        for node in ast.walk(FUNCTIONS[name])
                    ),
                    name,
                )

    def test_price_acceptance_uses_authenticated_identity_not_request_claim(self):
        fn = ast.get_source_segment(SOURCE, FUNCTIONS["price_accept"])
        self.assertIn('"accepted_by", user["sub"]', fn)
        self.assertNotIn('"accepted_by", body.who', fn)

    def test_price_suggestion_bounds_distance(self):
        fn = FUNCTIONS["price_suggest"]
        self.assertTrue(any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "Query"
            for node in ast.walk(fn)
        ))


    def test_pydantic_v1_constraints_use_regex_keyword(self):
        requirements = Path(__file__).with_name("requirements.txt").read_text(encoding="utf-8")
        self.assertIn("pydantic==1.10.18", requirements)
        self.assertIn('regex="^(rider|driver|both)$"', SOURCE)
        self.assertIn('regex="^(en|uk|es|de|fr|ar|zh)$"', SOURCE)
        self.assertNotIn("pattern=", SOURCE)

    def test_numeric_and_address_inputs_are_bounded(self):
        self.assertIn("lat: float = Field(..., ge=-90, le=90)", SOURCE)
        self.assertIn("lon: float = Field(..., ge=-180, le=180)", SOURCE)
        self.assertIn('amount: float = Field(..., gt=0)', SOURCE)
        self.assertIn('regex="^0x[a-fA-F0-9]{40}$"', SOURCE)


if __name__ == "__main__":
    unittest.main()
