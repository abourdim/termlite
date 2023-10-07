"""
TermLite — Credential Vault v2
AES-256 (Fernet) + PBKDF2. Encrypted credentials + SSH keys.
"""
import base64
import hashlib
import json
import os
import time
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken

def _data_dir():
    return Path(os.environ.get("TERMLITE_DATA", Path.home() / ".local/share/termlite"))


def _derive_key(password: str, salt: bytes) -> bytes:
    raw = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return base64.urlsafe_b64encode(raw)


class Vault:
    def __init__(self):
        self._file = _data_dir() / "vault.json"
        self._fernet: Fernet | None = None
        self._salt: bytes = b""
        self._unlocked = False
        self._data: dict = {}
        self._load_meta()

    def _load_meta(self):
        if self._file.exists():
            try:
                raw = json.loads(self._file.read_text())
                self._salt = base64.b64decode(raw.get("salt", ""))
                self._data = raw.get("credentials", {})
            except Exception:
                pass

    def _save(self):
        self._file.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "salt": base64.b64encode(self._salt).decode(),
            "verify": self._encrypt("__vault_ok__") if self._fernet else "",
            "credentials": self._data,
            "updated_at": time.time(),
        }
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2))
        tmp.replace(self._file)

    @property
    def is_initialized(self) -> bool:
        return self._file.exists() and len(self._salt) > 0

    @property
    def is_unlocked(self) -> bool:
        return self._unlocked

    def initialize(self, master_password: str) -> bool:
        self._salt = os.urandom(32)
        key = _derive_key(master_password, self._salt)
        self._fernet = Fernet(key)
        self._unlocked = True
        self._data = {}
        self._save()
        return True

    def unlock(self, master_password: str) -> bool:
        if not self.is_initialized:
            return False
        key = _derive_key(master_password, self._salt)
        self._fernet = Fernet(key)
        try:
            raw = json.loads(self._file.read_text())
            verify = raw.get("verify", "")
            if verify and self._decrypt(verify) == "__vault_ok__":
                self._unlocked = True
                self._data = raw.get("credentials", {})
                return True
        except (InvalidToken, Exception):
            pass
        self._fernet = None
        return False

    def lock(self):
        self._fernet = None
        self._unlocked = False

    def _encrypt(self, plaintext: str) -> str:
        if not self._fernet:
            raise RuntimeError("Vault locked")
        return self._fernet.encrypt(plaintext.encode()).decode()

    def _decrypt(self, ciphertext: str) -> str:
        if not self._fernet:
            raise RuntimeError("Vault locked")
        return self._fernet.decrypt(ciphertext.encode()).decode()

    def store(self, key: str, secret: str) -> None:
        if not self._unlocked:
            raise RuntimeError("Vault locked")
        self._data[key] = self._encrypt(secret)
        self._save()

    def retrieve(self, key: str) -> str | None:
        if not self._unlocked:
            raise RuntimeError("Vault locked")
        ct = self._data.get(key)
        if not ct:
            return None
        try:
            return self._decrypt(ct)
        except InvalidToken:
            return None

    def remove(self, key: str) -> bool:
        if key in self._data:
            del self._data[key]
            self._save()
            return True
        return False

    def list_keys(self) -> list[str]:
        return list(self._data.keys())

    def change_password(self, old_pw: str, new_pw: str) -> bool:
        if not self.unlock(old_pw):
            return False
        plain = {}
        for k, ct in self._data.items():
            try:
                plain[k] = self._decrypt(ct)
            except InvalidToken:
                continue
        self._salt = os.urandom(32)
        key = _derive_key(new_pw, self._salt)
        self._fernet = Fernet(key)
        self._data = {k: self._encrypt(v) for k, v in plain.items()}
        self._save()
        return True


vault = Vault()
