"""Password-encrypted Ledger file containers. Requires cryptography.
Run as python -m modules.smart_dump.ledger_encrypt_runtime.
Use private directories and non-sensitive sample files until reviewed.
"""
import argparse
import getpass
import os
import tempfile
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"CYBRA-LEDGER-ENC-v1\x00"
LIMIT = 64 * 1024 * 1024

def key(password, salt):
    return Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(password.encode("utf-8"))

def read_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("regular file required")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 128)
    if len(data) >= LIMIT + 128:
        raise ValueError("file exceeds size limit")
    return data

def publish(destination, data):
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    if not destination.parent.is_dir() or destination.parent.is_symlink():
        raise ValueError("private existing destination directory required")
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp, destination)
        fd = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)

def encrypt(source, destination, password):
    data = read_file(source)
    if len(data) > LIMIT:
        raise ValueError("plaintext exceeds 64 MiB")
    salt, nonce = os.urandom(16), os.urandom(12)
    header = MAGIC + salt + nonce
    sealed = AESGCM(key(password, salt)).encrypt(nonce, data, header)
    publish(destination, header + sealed)

def decrypt(source, destination, password):
    data = read_file(source)
    n = len(MAGIC)
    if not data.startswith(MAGIC) or len(data) < n + 44:
        raise ValueError("invalid encrypted container")
    salt, nonce = data[n:n+16], data[n+16:n+28]
    plain = AESGCM(key(password, salt)).decrypt(nonce, data[n+28:], data[:n+28])
    if len(plain) > LIMIT:
        raise ValueError("plaintext exceeds 64 MiB")
    publish(destination, plain)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=["encrypt", "decrypt"])
    p.add_argument("source", type=Path)
    p.add_argument("destination", type=Path)
    args = p.parse_args()
    password = getpass.getpass("Ledger passphrase: ")
    if not password:
        p.error("empty passphrase")
    if args.operation == "encrypt":
        if len(password) < 12:
            p.error("passphrase must contain at least 12 characters")
        if password != getpass.getpass("Confirm passphrase: "):
            p.error("passphrases differ")
        encrypt(args.source, args.destination, password)
    else:
        decrypt(args.source, args.destination, password)
    print("Operation completed; physical media and production readiness not verified.")

if __name__ == "__main__":
    main()
