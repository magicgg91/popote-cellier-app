"""Empreintes des mots de passe avec scrypt (module hashlib, sans dépendance).

Un mot de passe n'est jamais gardé : seulement son empreinte, avec un sel
propre à chaque compte. Format : scrypt$N$r$p$sel$empreinte (base64).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import unicodedata

N, R, P = 2**15, 8, 1
KEY_LENGTH = 64
MAX_MEMORY = 64 * 1024 * 1024
MIN_LENGTH, MAX_LENGTH = 10, 200


def problem(password: object) -> str | None:
    """Code d'erreur si le nouveau mot de passe ne convient pas, sinon None."""
    if not isinstance(password, str) or not password:
        return "password_missing"
    if len(password) < MIN_LENGTH:
        return "password_short"
    if len(password) > MAX_LENGTH:
        return "password_long"
    return None


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int, length: int) -> bytes:
    data = unicodedata.normalize("NFC", password).encode()
    return hashlib.scrypt(data, salt=salt, n=n, r=r, p=p, maxmem=MAX_MEMORY, dklen=length)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, N, R, P, KEY_LENGTH)
    b64 = lambda raw: base64.b64encode(raw).decode()  # noqa: E731
    return f"scrypt${N}${R}${P}${b64(salt)}${b64(digest)}"


def verify(password: object, stored: str | None) -> bool:
    """Compare en temps constant ; une empreinte absente ou illisible ne valide rien."""
    if not isinstance(password, str) or not stored:
        return False
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        expected = base64.b64decode(digest)
        if algo != "scrypt":
            return False
        actual = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p), len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


_dummy: str | None = None


def dummy_hash() -> str:
    """Empreinte d'un mot de passe au hasard : un identifiant inconnu coûte le même temps."""
    global _dummy
    if _dummy is None:
        _dummy = hash_password(secrets.token_hex(16))
    return _dummy


def random_password() -> str:
    """Mot de passe provisoire lisible (sans 0, O, 1, l, I)."""
    alphabet = "23456789abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ"
    raw = "".join(secrets.choice(alphabet) for _ in range(15))
    return "-".join(raw[i : i + 5] for i in range(0, 15, 5))
