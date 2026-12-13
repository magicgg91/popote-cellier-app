"""Sessions gardées côté serveur.

Le cookie signé de Starlette porte un jeton au hasard ; la base n'en garde que
l'empreinte (SHA-256). Une session est valable tant que sa ligne existe, qu'elle
a servi depuis moins de `IDLE_SECONDS` et qu'elle a moins de `max_age` secondes
(POPOTE_SESSION_DAYS). La déconnexion supprime la ligne : une copie du cookie
ne sert plus à rien.
"""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

IDLE_SECONDS = 7 * 24 * 60 * 60
TOUCH_SECONDS = 5 * 60
FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _stamp(moment: datetime) -> str:
    return moment.strftime(FORMAT)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create(conn: sqlite3.Connection, user_id: int, method: str, user_agent: str = "") -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions (id, user_id, method, user_agent) VALUES (?, ?, ?, ?)",
        (_digest(token), user_id, method, (user_agent or "")[:200]),
    )
    return token


def check(conn: sqlite3.Connection, token: object, user_id: int, max_age: int) -> bool:
    """La session existe, appartient à ce compte et n'a expiré ni par inactivité ni par âge."""
    if not isinstance(token, str) or not token:
        return False
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (_digest(token),)).fetchone()
    if row is None or row["user_id"] != user_id:
        return False
    now = _now()
    seen = datetime.strptime(row["last_seen_at"], FORMAT).replace(tzinfo=timezone.utc)
    created = datetime.strptime(row["created_at"], FORMAT).replace(tzinfo=timezone.utc)
    if now - seen > timedelta(seconds=min(IDLE_SECONDS, max_age)) or now - created > timedelta(seconds=max_age):
        conn.execute("DELETE FROM sessions WHERE id = ?", (row["id"],))
        return False
    if now - seen > timedelta(seconds=TOUCH_SECONDS):
        conn.execute("UPDATE sessions SET last_seen_at = ? WHERE id = ?", (_stamp(now), row["id"]))
    return True


def key(token: object) -> str | None:
    """Identifiant en base de la session de ce jeton (son empreinte), ou None."""
    return _digest(token) if isinstance(token, str) and token else None


def delete(conn: sqlite3.Connection, token: object) -> None:
    if isinstance(token, str) and token:
        conn.execute("DELETE FROM sessions WHERE id = ?", (_digest(token),))


def delete_all(conn: sqlite3.Connection, user_id: int, keep: object = None) -> int:
    """Ferme les sessions du compte, sauf celle de ce jeton ; renvoie le nombre fermé."""
    kept = _digest(keep) if isinstance(keep, str) and keep else ""
    return conn.execute("DELETE FROM sessions WHERE user_id = ? AND id != ?", (user_id, kept)).rowcount


def count(conn: sqlite3.Connection, user_id: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM sessions WHERE user_id = ?", (user_id,)).fetchone()[0]


def purge(conn: sqlite3.Connection, max_age: int) -> None:
    """Oublie les sessions expirées (appelé à chaque connexion)."""
    now = _now()
    conn.execute(
        "DELETE FROM sessions WHERE last_seen_at < ? OR created_at < ?",
        (_stamp(now - timedelta(seconds=min(IDLE_SECONDS, max_age))), _stamp(now - timedelta(seconds=max_age))),
    )
