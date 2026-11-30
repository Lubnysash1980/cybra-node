import json
import os
import unittest

os.environ.setdefault("CYBRA_JWT_SECRET", "test-only-secret-value-that-is-at-least-32-bytes")
import server
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi import HTTPException


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.hashes = {}
        self.lists = {}

    def setex(self, key, ttl, value):
        self.values[key] = value

    def getdel(self, key):
        return self.values.pop(key, None)

    def hset(self, key, field, value):
        self.hashes.setdefault(key, {})[field] = value

    def rpush(self, key, value):
        self.lists.setdefault(key, []).append(value)


class WalletSignatureTests(unittest.TestCase):
    def setUp(self):
        self.original_redis = server.r
        self.redis = FakeRedis()
        server.r = self.redis
        self.user = {"sub": "test-user-1", "role": "rider"}
        self.account = Account.create()

    def tearDown(self):
        server.r = self.original_redis

    def signed_body(self, signer=None, address=None):
        address = address or self.account.address
        challenge = server.wallet_challenge(address, self.user)
        signer = signer or self.account
        signed = Account.sign_message(
            encode_defunct(text=challenge["message"]),
            private_key=signer.key,
        )
        return server.WalletIn(
            address=address,
            role="rider",
            signature=signed.signature.hex(),
        )

    def test_valid_signature_connects_and_records_verified_owner(self):
        body = self.signed_body()
        result = server.wallet_connect(body, self.user)
        record = json.loads(
            self.redis.hashes["cybra:taxi:wallet:data"][body.address]
        )
        self.assertTrue(result["verified"])
        self.assertTrue(record["verified"])
        self.assertEqual(record["owner"], self.user["sub"])
        self.assertEqual(record["chain_id"], 56)

    def test_signature_from_another_wallet_is_rejected(self):
        other = Account.create()
        body = self.signed_body(signer=other)
        with self.assertRaises(HTTPException) as raised:
            server.wallet_connect(body, self.user)
        self.assertEqual(raised.exception.status_code, 403)
        self.assertNotIn("cybra:taxi:wallet:data", self.redis.hashes)

    def test_wallet_challenge_is_single_use(self):
        body = self.signed_body()
        server.wallet_connect(body, self.user)
        with self.assertRaises(HTTPException) as raised:
            server.wallet_connect(body, self.user)
        self.assertEqual(raised.exception.status_code, 401)

    def test_challenge_is_scoped_to_authenticated_user(self):
        body = self.signed_body()
        with self.assertRaises(HTTPException) as raised:
            server.wallet_connect(body, {"sub": "different-user", "role": "rider"})
        self.assertEqual(raised.exception.status_code, 401)

    def test_invalid_address_is_rejected_before_nonce_creation(self):
        with self.assertRaises(HTTPException) as raised:
            server.wallet_challenge("not-an-address", self.user)
        self.assertEqual(raised.exception.status_code, 422)
        self.assertFalse(self.redis.values)


if __name__ == "__main__":
    unittest.main()
