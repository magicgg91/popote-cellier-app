"""Double authentification facultative : secret TOTP chiffré et dix codes de secours.

Activation en deux temps : un secret « en attente » est créé et montré (QR code),
puis un premier code juste l'active et donne les codes de secours, visibles
une seule fois. Seule leur empreinte est gardée.
"""

from __future__ import annotations

import secrets
import sqlite3

from . import totp
from .accounts import AccountError, get, transaction
from .sealing import Sealer

RECOVERY_COUNT = 10
RECOVERY_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"  # sans 0, 1, i, l, o


def _context(user_id: int) -> str:
    return f"user:{user_id}"


def start(conn: sqlite3.Connection, sealer: Sealer, user_id: int) -> dict:
    """Nouveau secret en attente ; renvoie de quoi l'ajouter dans l'application d'authentification."""
    row = get(conn, user_id)
    if row["totp_enabled"]:
        raise AccountError("totp_enabled")
    secret = totp.new_secret()
    conn.execute("UPDATE users SET totp_secret = ? WHERE id = ?", (sealer.seal(secret, _context(user_id)), user_id))
    uri = totp.otpauth_uri(secret, row["username"])
    return {"secret": totp.to_base32(secret), "uri": uri, "qr_svg": totp.qr_svg(uri)}


def _secret(sealer: Sealer, row: sqlite3.Row) -> bytes | None:
    if not row["totp_secret"]:
        return None
    try:
        return sealer.open(row["totp_secret"], _context(row["id"]))
    except Exception:
        # Clé POPOTE_SECRET_KEY perdue ou changée : le code est refusé ; un admin désactive la 2FA.
        return None


def _use_totp(conn: sqlite3.Connection, sealer: Sealer, row: sqlite3.Row, code: str) -> bool:
    secret = _secret(sealer, row)
    step = totp.verify(secret, code, row["totp_last_step"]) if secret else None
    if step is None:
        return False
    conn.execute("UPDATE users SET totp_last_step = ? WHERE id = ?", (step, row["id"]))
    return True


def new_recovery_codes(conn: sqlite3.Connection, sealer: Sealer, user_id: int) -> list[str]:
    codes = []
    for _ in range(RECOVERY_COUNT):
        raw = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    conn.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user_id,))
    conn.executemany(
        "INSERT INTO recovery_codes (user_id, code_hash) VALUES (?, ?)",
        [(user_id, sealer.code_hash(code)) for code in codes],
    )
    return codes


def enable(conn: sqlite3.Connection, sealer: Sealer, user_id: int, code: str) -> list[str]:
    """Active la 2FA si le code correspond au secret en attente ; renvoie les codes de secours."""
    with transaction(conn):
        row = get(conn, user_id)
        if row["totp_enabled"]:
            raise AccountError("totp_enabled")
        if not _use_totp(conn, sealer, row, code):
            raise AccountError("code_invalid", 422)
        conn.execute("UPDATE users SET totp_enabled = 1 WHERE id = ?", (user_id,))
        return new_recovery_codes(conn, sealer, user_id)


def check(conn: sqlite3.Connection, sealer: Sealer, user_id: int, code: str) -> bool:
    """Second facteur : code à 6 chiffres de l'application, ou code de secours (usage unique)."""
    code = (code or "").strip()
    if not code:
        return False
    with transaction(conn):
        row = get(conn, user_id)
        if row is None or not row["totp_enabled"]:
            return False
        if code.replace(" ", "").isdigit():
            return _use_totp(conn, sealer, row, code)
        wanted = sealer.code_hash(code)
        match = None
        for r in conn.execute("SELECT id, code_hash FROM recovery_codes WHERE user_id = ? AND used_at IS NULL", (user_id,)):
            if secrets.compare_digest(r["code_hash"], wanted) and match is None:
                match = r["id"]
        if match is None:
            return False
        conn.execute("UPDATE recovery_codes SET used_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?", (match,))
        return True


def recovery_left(conn: sqlite3.Connection, user_id: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM recovery_codes WHERE user_id = ? AND used_at IS NULL", (user_id,)).fetchone()[0]


def disable(conn: sqlite3.Connection, user_id: int) -> None:
    with transaction(conn):
        conn.execute("UPDATE users SET totp_secret = NULL, totp_enabled = 0, totp_last_step = NULL WHERE id = ?", (user_id,))
        conn.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user_id,))
