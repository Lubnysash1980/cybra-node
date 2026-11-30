import json
import os
import unittest

os.environ.setdefault("CYBRA_JWT_SECRET", "test-only-secret-value-that-is-at-least-32-bytes")
import server
from eth_keys import keys
from eth_utils import keccak
from fastapi import HTTPException


def sign_personal_message(private_key, message):
    raw = message.encode("utf-8")
    digest = keccak(
        b"\\x19Ethereum Signed Message:\\n"
        + str(len(raw)).encode("ascii")
        + raw
    )
    return "0x" + private_key.sign_msg_hash(digest).to_bytes().hex()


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
        self.private_key = keys.PrivateKey(bytes.fromhex("11" * 32))

    def tearDown(self):
        server.r = self.original_redis

    def signed_body(self, signer=None, address=None):
        signer = signer or self.private_key
        address = address or signer.public_key.to_checksum_address()
        challenge = server.wallet_challenge(address, self.user)
        signature = sign_personal_message(signer, challenge["message"])
        return server.WalletIn(address=address, role="rider", signature=signature)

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
        other = keys.PrivateKey(bytes.fromhex("22" * 32))
        body = self.signed_body(signer=other, address=self.private_key.public_key.to_checksum_address())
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
