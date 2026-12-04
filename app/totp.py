"""Codes de double authentification (TOTP, RFC 6238) et QR code à scanner.

Le téléphone et le serveur partagent un secret ; toutes les 30 secondes,
chacun en tire un code à 6 chiffres. Compatible avec toutes les applications
d'authentification (Aegis, 2FAS, Google Authenticator, Bitwarden…).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import secrets
import struct
import time
from urllib.parse import quote, urlencode

import segno

PERIOD = 30
DIGITS = 6
ISSUER = "Popote & Cellier"


def new_secret() -> bytes:
    return secrets.token_bytes(20)  # 160 bits, taille recommandée


def to_base32(secret: bytes) -> str:
    return base64.b32encode(secret).decode().rstrip("=")


def step_at(timestamp: float) -> int:
    return int(timestamp // PERIOD)


def code(secret: bytes, step: int) -> str:
    digest = hmac.new(secret, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % 10**DIGITS
    return str(number).zfill(DIGITS)


def verify(secret: bytes, value: str, last_step: int | None = None, now: float | None = None) -> int | None:
    """Période reconnue, ou None. Tolère une période d'écart d'horloge ; refuse un
    code déjà utilisé (période inférieure ou égale à la dernière acceptée)."""
    value = (value or "").replace(" ", "")
    if len(value) != DIGITS or not value.isdigit():
        return None
    current = step_at(time.time() if now is None else now)
    found = None
    for step in (current - 1, current, current + 1):
        # Les trois comparaisons sont toujours faites : la durée ne trahit rien.
        if hmac.compare_digest(code(secret, step), value) and (last_step is None or step > last_step) and found is None:
            found = step
    return found


def otpauth_uri(secret: bytes, username: str) -> str:
    label = quote(f"{ISSUER}:{username}")
    params = urlencode({"secret": to_base32(secret), "issuer": ISSUER, "algorithm": "SHA1", "digits": DIGITS, "period": PERIOD})
    return f"otpauth://totp/{label}?{params}"


def qr_svg(uri: str) -> str:
    """QR code en SVG (noir sur blanc, marge comprise), affiché en image."""
    out = io.BytesIO()
    segno.make(uri, error="m").save(out, kind="svg", scale=8, border=2, dark="#000", light="#fff", xmldecl=False, svgns=True)
    return out.getvalue().decode()
