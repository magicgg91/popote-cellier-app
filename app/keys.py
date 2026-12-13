"""Clés et secrets de l'instance, rangés en base (aucun dans un fichier du dossier des données).

- La clé maîtresse (chiffrement des secrets) vient de la variable POPOTE_SECRET_KEY : elle ne
  doit pas vivre à côté de ce qu'elle chiffre (voir `Settings.master_key`).
- La clé de signature des sessions et le secret du client OIDC sont gardés dans `app_settings`,
  chiffrés par la clé maîtresse.
- Les anciens fichiers (`session.key`, `oidc-client-secret`, `secret.key`) sont repris au
  démarrage puis supprimés.
"""

from __future__ import annotations

import logging
import secrets
import sqlite3
from pathlib import Path

from .config import LEGACY_MASTER_FILE, LEGACY_SESSION_FILE, OIDC_SECRET_FILE, Settings
from .sealing import Sealer

log = logging.getLogger("popote.keys")
SESSION_KEY = "session_key"
OIDC_SECRET = "oidc_client_secret"  # nosec B105  # nom de la clé en base, pas un secret
VAPID_KEY = "vapid_private_key"


class KeysError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code = code
        self.status = status


def _get(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def _put(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value),
    )


def _open(conn: sqlite3.Connection, sealer: Sealer, key: str) -> str:
    """Valeur déchiffrée, ou "" si absente ou illisible (clé maîtresse changée)."""
    stored = _get(conn, key)
    if not stored:
        return ""
    try:
        return sealer.open(stored, key).decode()
    except Exception:  # noqa: BLE001 — clé maîtresse différente : la valeur est perdue
        log.warning("Secret « %s » illisible avec la clé POPOTE_SECRET_KEY actuelle.", key)
        return ""


def _seal(conn: sqlite3.Connection, sealer: Sealer, key: str, value: str) -> None:
    _put(conn, key, sealer.seal(value.encode(), key))


def _read_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _remove(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        log.warning("Impossible de supprimer %s : retirez-le à la main.", path)


def adopt_files(conn: sqlite3.Connection, settings: Settings, sealer: Sealer) -> list[str]:
    """Reprend en base les secrets encore dans des fichiers, puis supprime ces fichiers.

    `secret.key` n'est supprimé qu'une fois sa clé dans POPOTE_SECRET_KEY : sans la variable, il
    reste la seule copie de la clé qui chiffre les secrets en base.
    """
    done = []
    session_file = settings.data_dir / LEGACY_SESSION_FILE
    value = _read_file(session_file)
    if value:
        if not _get(conn, SESSION_KEY):
            _seal(conn, sealer, SESSION_KEY, value)
        _remove(session_file)
        done.append(LEGACY_SESSION_FILE)
    oidc_file = settings.data_dir / OIDC_SECRET_FILE
    value = _read_file(oidc_file)
    if value:
        if not _open(conn, sealer, OIDC_SECRET):
            _seal(conn, sealer, OIDC_SECRET, value)
        _remove(oidc_file)
        done.append(OIDC_SECRET_FILE)
    master_file = settings.data_dir / LEGACY_MASTER_FILE
    # `check()` a déjà refusé une variable différente du fichier : ici, c'est la même clé.
    if settings.secret_key and master_file.exists():
        _remove(master_file)
        done.append(LEGACY_MASTER_FILE)
    return done


def session_key(conn: sqlite3.Connection, sealer: Sealer) -> str:
    """Clé de signature des cookies de session, créée au premier lancement."""
    value = _open(conn, sealer, SESSION_KEY)
    if not value:
        # Première fois, ou clé maîtresse changée : nouvelle clé, les sessions ouvertes tombent.
        value = secrets.token_urlsafe(48)
        _seal(conn, sealer, SESSION_KEY, value)
    return value


def vapid_key(conn: sqlite3.Connection, sealer: Sealer) -> str:
    """Clé privée (P-256, PEM) qui signe les notifications du téléphone, créée au premier besoin.

    Une nouvelle clé (clé maîtresse changée) oblige chaque appareil à se réabonner : les
    abonnements refusés par le service de notification sont alors retirés d'eux-mêmes.
    """
    value = _open(conn, sealer, VAPID_KEY)
    if value:
        return value
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()
    # Deux demandes en même temps : la première clé écrite reste.
    if _get(conn, VAPID_KEY) is None:
        conn.execute("INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)", (VAPID_KEY, sealer.seal(pem.encode(), VAPID_KEY)))
    else:
        _seal(conn, sealer, VAPID_KEY, pem)
    return _open(conn, sealer, VAPID_KEY)


def oidc_secret(conn: sqlite3.Connection, sealer: Sealer) -> str:
    return _open(conn, sealer, OIDC_SECRET)


def oidc_status(conn: sqlite3.Connection, sealer: Sealer, settings: Settings) -> dict:
    """Ce que voit l'administrateur : jamais le secret, seulement ses quatre derniers caractères."""
    secret = oidc_secret(conn, sealer)
    return {
        "enabled": settings.oidc,
        "name": settings.oidc_name,
        "issuer": settings.oidc_issuer,
        "client_id": settings.oidc_client_id,
        "secret_set": bool(secret),
        "secret_hint": secret[-4:] if len(secret) >= 12 else "",
    }


def set_oidc_secret(conn: sqlite3.Connection, sealer: Sealer, value: str) -> None:
    """Enregistre le secret du client OIDC ("" : le retire)."""
    value = (value or "").strip()
    if not value:
        conn.execute("DELETE FROM app_settings WHERE key = ?", (OIDC_SECRET,))
        return
    if len(value) > 500 or any(ch.isspace() for ch in value):
        raise KeysError("oidc_secret_invalid")
    _seal(conn, sealer, OIDC_SECRET, value)
