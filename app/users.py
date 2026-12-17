"""Profil, préférences et modules par utilisateur (les comptes : accounts.py)."""

from __future__ import annotations

import sqlite3

from . import changelog

# Modules fonctionnels. `available` passe à True quand le module est livré.
MODULES: dict[str, bool] = {
    "recipes": True,
    "stock": True,
    "cellar": True,
    "planning": True,
    "meals": True,
}
THEMES = ("light", "dark", "auto")
ACCENTS = ("terracotta", "olive", "blue", "plum", "fir", "graphite")
LANGUAGES = ("auto", "fr", "en")


def language(conn: sqlite3.Connection, user_id: int, accept_language: str = "") -> str:
    """Langue de la personne : son réglage, ou en « auto » celle que demande son navigateur."""
    row = conn.execute("SELECT language FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
    if row and row["language"] in LANGUAGES[1:]:
        return row["language"]
    # En-tête Accept-Language : « en-GB,en;q=0.9,fr;q=0.8 ». On suit les préférences dans l'ordre.
    weighted = []
    for position, part in enumerate(accept_language.split(",")[:20]):
        tag, _, params = part.strip().partition(";")
        try:
            weight = float(params.strip()[2:]) if params.strip().startswith("q=") else 1.0
        except ValueError:
            weight = 0.0
        weighted.append((-weight, position, tag.strip().lower().split("-")[0]))
    for _, _, base in sorted(weighted):
        if base in LANGUAGES[1:]:
            return base
    return "fr"


def exists(conn: sqlite3.Connection, user_id: int) -> bool:
    return conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone() is not None


def allowed(conn: sqlite3.Connection, user_id: int) -> dict[str, bool]:
    """Modules que l'admin autorise à ce compte (sans réglage : autorisé ; un admin : tous)."""
    row = conn.execute("SELECT is_admin FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None or row["is_admin"]:
        return {module: True for module in MODULES}
    grants = {
        r["module"]: bool(r["allowed"])
        for r in conn.execute("SELECT module, allowed FROM user_module_grants WHERE user_id = ?", (user_id,))
    }
    return {module: grants.get(module, True) for module in MODULES}


def module_allowed(conn: sqlite3.Connection, user_id: int, module: str) -> bool:
    return MODULES.get(module, False) and allowed(conn, user_id).get(module, False)


def set_allowed(conn: sqlite3.Connection, user_id: int, module: str, value: bool) -> None:
    """Réglage de l'admin ; rien n'est effacé quand un module est retiré."""
    if module not in MODULES:
        raise KeyError(module)
    if not MODULES[module]:
        raise ValueError(f"Le module {module} n'est pas encore disponible")
    conn.execute(
        "INSERT INTO user_module_grants (user_id, module, allowed) VALUES (?, ?, ?)"
        " ON CONFLICT (user_id, module) DO UPDATE SET allowed = excluded.allowed",
        (user_id, module, int(value)),
    )


def modules(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Chaque module : livré (available), autorisé par l'admin (allowed), activé par la personne (enabled)."""
    chosen = {
        r["module"]: bool(r["enabled"])
        for r in conn.execute("SELECT module, enabled FROM user_modules WHERE user_id = ?", (user_id,))
    }
    granted = allowed(conn, user_id)
    return [
        {
            "id": module,
            "available": available,
            "allowed": available and granted[module],
            "enabled": available and granted[module] and chosen.get(module, True),
        }
        for module, available in MODULES.items()
    ]


def profile(conn: sqlite3.Connection, user_id: int) -> dict:
    user = conn.execute(
        "SELECT u.id, u.username, u.display_name, u.email, u.is_admin,"
        " s.theme, s.accent, s.language, s.onboarded, s.show_nutrition"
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
            # Calories et apports sur chaque recette : choix de la personne, désactivé par défaut.
            "show_nutrition": bool(user["show_nutrition"]),
        },
        "modules": modules(conn, user_id),
        # « Quoi de neuf » : numéro le plus récent pour ce compte, vu et bandeau fermé.
        "changelog": changelog.state(conn, user_id, bool(user["is_admin"])),
        # Liaison avec Listo : son état seulement (off : pas d'adresse ; none, connected, lost).
        "listo": {"status": listo_status(conn, user_id)},
    }


def listo_status(conn: sqlite3.Connection, user_id: int) -> str:
    row = conn.execute("SELECT status FROM listo_connections WHERE user_id = ?", (user_id,)).fetchone()
    return row["status"] if row else "off"


def update_settings(conn: sqlite3.Connection, user_id: int, changes: dict) -> None:
    """Valide tous les changements, puis les applique ensemble."""
    allowed = {"theme": THEMES, "accent": ACCENTS, "language": LANGUAGES}
    values = {}
    for key, value in changes.items():
        if key in ("onboarded", "show_nutrition"):
            if not isinstance(value, bool):
                raise ValueError(f"{key} doit être vrai ou faux")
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
    if not allowed(conn, user_id)[module]:
        raise PermissionError(module)
    conn.execute(
        "INSERT INTO user_modules (user_id, module, enabled) VALUES (?, ?, ?)"
        " ON CONFLICT (user_id, module) DO UPDATE SET enabled = excluded.enabled",
        (user_id, module, int(enabled)),
    )
