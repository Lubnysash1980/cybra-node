"""Shared AES-256-GCM primitives; existing G8/G3 envelope formats preserved.
Callers provision separate random 32-byte keys and nonempty domain-specific AAD.
No password derivation, network, key storage or plaintext logging here.
"""
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

def _validate(key,aad):
    if type(key) is not bytes or len(key)!=32:
        raise ValueError("AES-256 key required")
    if type(aad) is not bytes or not aad:
        raise ValueError("nonempty domain AAD required")

def encrypt(key,plaintext,aad):
    _validate(key,aad)
    nonce=os.urandom(12)
    return nonce,AESGCM(key).encrypt(nonce,plaintext,aad)

def decrypt(key,nonce,ciphertext,aad):
    _validate(key,aad)
    if type(nonce) is not bytes or len(nonce)!=12 or type(ciphertext) is not bytes or len(ciphertext)<16:
        raise ValueError("invalid GCM envelope")
    return AESGCM(key).decrypt(nonce,ciphertext,aad)
