"""Comptes, préférences et modules par utilisateur."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

# Modules fonctionnels. `available` passe à True quand le module est livré.
MODULES: dict[str, bool] = {
    "recipes": True,
    "stock": False,
    "wine": False,
    "spirits": False,
}
THEMES = ("light", "dark", "auto")
ACCENTS = ("terracotta", "olive", "blue", "plum", "fir")
LANGUAGES = ("fr",)


@dataclass(frozen=True)
class Identity:
    """Ce que le fournisseur d'identité dit de la personne."""

    subject: str
    username: str = ""
    display_name: str = ""
    email: str = ""
    groups: tuple[str, ...] = ()


def login(conn: sqlite3.Connection, identity: Identity, admin_group: str = "") -> int:
    """Crée ou met à jour le compte à chaque connexion et renvoie son id.

    Rôle administrateur : si un groupe administrateur est configuré, il suit
    l'appartenance à ce groupe à chaque connexion ; sinon le premier compte
    créé devient administrateur.
    """
    name = identity.display_name or identity.username or identity.subject
    row = conn.execute("SELECT id FROM users WHERE subject = ?", (identity.subject,)).fetchone()
    conn.execute("BEGIN IMMEDIATE")
    try:
        if row is None:
            first = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
            is_admin = (admin_group in identity.groups) if admin_group else first
            cur = conn.execute(
                "INSERT INTO users (subject, username, display_name, email, is_admin, last_login_at)"
                " VALUES (?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))",
                (identity.subject, identity.username, name, identity.email, int(is_admin)),
            )
            user_id = cur.lastrowid
            conn.execute("INSERT INTO user_settings (user_id) VALUES (?)", (user_id,))
        else:
            user_id = row["id"]
            conn.execute(
                "UPDATE users SET username = ?, display_name = ?, email = ?,"
                " last_login_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
                (identity.username, name, identity.email, user_id),
            )
            if admin_group:
                conn.execute(
                    "UPDATE users SET is_admin = ? WHERE id = ?",
                    (int(admin_group in identity.groups), user_id),
                )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return user_id


def exists(conn: sqlite3.Connection, user_id: int) -> bool:
    return conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone() is not None


def modules(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    chosen = {
        r["module"]: bool(r["enabled"])
        for r in conn.execute("SELECT module, enabled FROM user_modules WHERE user_id = ?", (user_id,))
    }
    return [
        {"id": module, "available": available, "enabled": available and chosen.get(module, True)}
        for module, available in MODULES.items()
    ]


def profile(conn: sqlite3.Connection, user_id: int) -> dict:
    user = conn.execute(
        "SELECT u.id, u.username, u.display_name, u.email, u.is_admin,"
        " s.theme, s.accent, s.language, s.onboarded"
        " FROM users u JOIN user_settings s ON s.user_id = u.id WHERE u.id = ?",
        (user_id,),
    ).fetchone()
    return {
        "user": {
            "id": user["id"],
            "username": user["username"],
            "name": user["display_name"],
            "email": user["email"],
            "is_admin": bool(user["is_admin"]),
        },
        "settings": {
            "theme": user["theme"],
            "accent": user["accent"],
            "language": user["language"],
            "onboarded": bool(user["onboarded"]),
        },
        "modules": modules(conn, user_id),
    }


def update_settings(conn: sqlite3.Connection, user_id: int, changes: dict) -> None:
    """Valide tous les changements, puis les applique ensemble."""
    allowed = {"theme": THEMES, "accent": ACCENTS, "language": LANGUAGES}
    values = {}
    for key, value in changes.items():
        if key == "onboarded":
            if not isinstance(value, bool):
                raise ValueError("onboarded doit être vrai ou faux")
            values[key] = int(value)
        elif key in allowed:
            if value not in allowed[key]:
                raise ValueError(f"Valeur refusée pour {key} : {value!r}")
            values[key] = value
        else:
            raise ValueError(f"Réglage inconnu : {key}")
    if values:
        # Les noms de colonnes viennent de la liste blanche ci-dessus.
        assignments = ", ".join(f"{key} = ?" for key in values)
        conn.execute(f"UPDATE user_settings SET {assignments} WHERE user_id = ?", (*values.values(), user_id))


def set_module(conn: sqlite3.Connection, user_id: int, module: str, enabled: bool) -> None:
    if module not in MODULES:
        raise KeyError(module)
    if not MODULES[module]:
        raise ValueError(f"Le module {module} n'est pas encore disponible")
    conn.execute(
        "INSERT INTO user_modules (user_id, module, enabled) VALUES (?, ?, ?)"
        " ON CONFLICT (user_id, module) DO UPDATE SET enabled = excluded.enabled",
        (user_id, module, int(enabled)),
    )
