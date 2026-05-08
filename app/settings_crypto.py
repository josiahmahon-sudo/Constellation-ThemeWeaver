"""Symmetric encryption for settings stored in the local DB.

Master key is generated on first use and lives in `.master_key` at the project
root. The key file should never be checked into source control. Anyone with
filesystem access to the project directory can decrypt — this protects against
casual snooping (e.g. backups, screen-shares), not a determined attacker.
"""
import os

from cryptography.fernet import Fernet, InvalidToken

_KEY_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", ".master_key")
)
_cipher: Fernet | None = None


def _get_cipher() -> Fernet:
    global _cipher
    if _cipher is not None:
        return _cipher
    if not os.path.exists(_KEY_PATH):
        key = Fernet.generate_key()
        with open(_KEY_PATH, "wb") as f:
            f.write(key)
        try:
            os.chmod(_KEY_PATH, 0o600)
        except OSError:
            pass
    else:
        with open(_KEY_PATH, "rb") as f:
            key = f.read()
    _cipher = Fernet(key)
    return _cipher


def encrypt(plain: str) -> str:
    if not plain:
        return ""
    return _get_cipher().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt(token: str) -> str:
    if not token:
        return ""
    try:
        return _get_cipher().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        return ""
