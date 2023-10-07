"""
TermLite v5 — Encrypted File Transfer
AES-256 encrypt/decrypt files before SFTP transit.
"""
import os
import base64
import hashlib
import secrets
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def generate_key() -> str:
    """Generate a random 256-bit key, return as base64."""
    return base64.b64encode(secrets.token_bytes(32)).decode()


def derive_key(passphrase: str, salt: bytes = None) -> tuple[str, str]:
    """Derive key from passphrase. Returns (key_b64, salt_b64)."""
    if not salt:
        salt = secrets.token_bytes(16)
    key = hashlib.pbkdf2_hmac("sha256", passphrase.encode(), salt, 200000)
    return base64.b64encode(key).decode(), base64.b64encode(salt).decode()


def encrypt_bytes(data: bytes, key_b64: str) -> bytes:
    """Encrypt data with AES-256-GCM. Returns nonce(12) + ciphertext."""
    key = base64.b64decode(key_b64)
    nonce = secrets.token_bytes(12)
    aesgcm = AESGCM(key)
    ct = aesgcm.encrypt(nonce, data, None)
    return nonce + ct


def decrypt_bytes(data: bytes, key_b64: str) -> bytes:
    """Decrypt AES-256-GCM. Input: nonce(12) + ciphertext."""
    key = base64.b64decode(key_b64)
    nonce = data[:12]
    ct = data[12:]
    aesgcm = AESGCM(key)
    return aesgcm.decrypt(nonce, ct, None)


def encrypt_file(src: str, dst: str, key_b64: str) -> int:
    """Encrypt a file. Returns output size."""
    with open(src, "rb") as f:
        data = f.read()
    encrypted = encrypt_bytes(data, key_b64)
    with open(dst, "wb") as f:
        f.write(encrypted)
    return len(encrypted)


def decrypt_file(src: str, dst: str, key_b64: str) -> int:
    """Decrypt a file. Returns output size."""
    with open(src, "rb") as f:
        data = f.read()
    decrypted = decrypt_bytes(data, key_b64)
    with open(dst, "wb") as f:
        f.write(decrypted)
    return len(decrypted)
