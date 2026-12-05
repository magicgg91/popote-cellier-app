"""Chiffrement des secrets gardés en base (secret TOTP, jetons Listo, clés d'API)
et empreintes (codes de secours, clés d'API).

La clé maîtresse vient de la variable POPOTE_SECRET_KEY (voir `Settings.master_key`) ;
trois sous-clés en sont tirées. Une copie de la base seule ne livre donc ni
les secrets ni de quoi deviner les codes de secours.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class Sealer:
    def __init__(self, master_key: bytes):
        self._totp = hmac.new(master_key, b"popote:totp", hashlib.sha256).digest()
        self._codes = hmac.new(master_key, b"popote:recovery", hashlib.sha256).digest()
        self._prints = hmac.new(master_key, b"popote:fingerprint", hashlib.sha256).digest()

    def seal(self, secret: bytes, context: str) -> str:
        nonce = secrets.token_bytes(12)
        sealed = AESGCM(self._totp).encrypt(nonce, secret, context.encode())
        return base64.b64encode(nonce + sealed).decode()

    def open(self, value: str, context: str) -> bytes:
        """Lève une exception si la valeur a été modifiée ou si la clé a changé."""
        raw = base64.b64decode(value)
        return AESGCM(self._totp).decrypt(raw[:12], raw[12:], context.encode())

    def code_hash(self, code: str) -> str:
        normalized = code.lower().replace("-", "").replace(" ", "")
        return hmac.new(self._codes, normalized.encode(), hashlib.sha256).hexdigest()

    def fingerprint(self, secret: str, context: str) -> str:
        """Empreinte stable d'un secret (pour le reconnaître sans le garder en clair)."""
        return hmac.new(self._prints, f"{context}:{secret}".encode(), hashlib.sha256).hexdigest()[:32]
