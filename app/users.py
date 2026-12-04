"""Profil, préférences et modules par utilisateur (les comptes : accounts.py)."""

from __future__ import annotations

import sqlite3

# Modules fonctionnels. `available` passe à True quand le module est livré.
MODULES: dict[str, bool] = {
    "recipes": True,
    "stock": True,
    "cellar": False,
}
THEMES = ("light", "dark", "auto")
ACCENTS = ("terracotta", "olive", "blue", "plum", "fir")
LANGUAGES = ("fr",)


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
        # Liaison avec Listo : son état seulement (none, connected, lost), pour montrer « Envoyer à Listo ».
        "listo": {"status": listo_status(conn, user_id)},
    }


def listo_status(conn: sqlite3.Connection, user_id: int) -> str:
    row = conn.execute("SELECT status FROM listo_connections WHERE user_id = ?", (user_id,)).fetchone()
    return row["status"] if row else "none"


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
