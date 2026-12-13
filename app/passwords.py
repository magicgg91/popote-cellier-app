"""Empreintes des mots de passe avec scrypt (module hashlib, sans dépendance).

Un mot de passe n'est jamais gardé : seulement son empreinte, avec un sel
propre à chaque compte. Format : scrypt$N$r$p$sel$empreinte (base64). Les
paramètres sont dans l'empreinte : une empreinte plus faible que les réglages
actuels est refaite à la connexion suivante (`needs_rehash`).

Un nouveau mot de passe est refusé s'il est trop court, trop courant (liste
`common_passwords.txt`), fait de trop peu de caractères différents ou s'il
contient l'identifiant.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import unicodedata
from functools import cache
from pathlib import Path

# Recommandation OWASP pour scrypt : N=2^17, r=8, p=1 (environ 128 Mio par calcul).
N, R, P = 2**17, 8, 1
KEY_LENGTH = 64
MAX_MEMORY = 256 * 1024 * 1024
MIN_LENGTH, MAX_LENGTH = 10, 200
MIN_DISTINCT = 5
COMMON_FILE = Path(__file__).with_name("common_passwords.txt")


@cache
def common_passwords() -> frozenset[str]:
    lines = COMMON_FILE.read_text(encoding="utf-8").splitlines()
    return frozenset(line for line in lines if line and not line.startswith("#"))


def problem(password: object, username: str = "") -> str | None:
    """Code d'erreur si le nouveau mot de passe ne convient pas, sinon None."""
    if not isinstance(password, str) or not password:
        return "password_missing"
    if len(password) < MIN_LENGTH:
        return "password_short"
    if len(password) > MAX_LENGTH:
        return "password_long"
    lowered = unicodedata.normalize("NFC", password).lower()
    username = (username or "").strip().lower()
    if (
        len(set(lowered)) < MIN_DISTINCT
        or lowered in common_passwords()
        or (len(username) >= 3 and username in lowered)
    ):
        return "password_common"
    return None


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int, length: int) -> bytes:
    data = unicodedata.normalize("NFC", password).encode()
    return hashlib.scrypt(data, salt=salt, n=n, r=r, p=p, maxmem=MAX_MEMORY, dklen=length)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, N, R, P, KEY_LENGTH)
    b64 = lambda raw: base64.b64encode(raw).decode()  # noqa: E731
    return f"scrypt${N}${R}${P}${b64(salt)}${b64(digest)}"


def needs_rehash(stored: str | None) -> bool:
    """L'empreinte a été faite avec des réglages plus faibles qu'aujourd'hui."""
    try:
        algo, n, r, p, _salt, _digest = (stored or "").split("$")
        return algo != "scrypt" or (int(n), int(r), int(p)) != (N, R, P)
    except ValueError:
        return False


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
