"""Accueil à tuiles : disposition choisie par chaque personne, contenu des tuiles."""

from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta

from . import stock, users

# Tuiles connues : module dont elles dépendent, tailles permises, taille par défaut.
TILES: dict[str, dict] = {
    "search": {"module": "recipes", "sizes": ("small", "wide"), "default": "wide"},
    "recipe_of_day": {"module": "recipes", "sizes": ("small", "wide", "large"), "default": "large"},
    "add_recipe": {"module": "recipes", "sizes": ("small", "wide"), "default": "wide"},
    "import_recipe": {"module": "recipes", "sizes": ("small", "wide"), "default": "small"},
    "favorites": {"module": "recipes", "sizes": ("wide", "large"), "default": "wide"},
    "recent": {"module": "recipes", "sizes": ("wide", "large"), "default": "wide"},
    "stock_soon": {"module": "stock", "sizes": ("wide", "large"), "default": "wide"},
    "stock_below": {"module": "stock", "sizes": ("wide", "large"), "default": "wide"},
    "scan_product": {"module": "stock", "sizes": ("small", "wide"), "default": "small"},
}
DEFAULT_LAYOUT = ["search", "recipe_of_day", "add_recipe", "stock_soon", "stock_below", "favorites", "recent"]
# Nombre d'éléments montrés selon la taille.
LIMITS = {
    "favorites": {"wide": 3, "large": 6},
    "recent": {"wide": 3, "large": 5},
    "stock_soon": {"wide": 3, "large": 6},
    "stock_below": {"wide": 3, "large": 6},
}
# La recette du jour évite celles tirées ces derniers jours.
NO_REPEAT_DAYS = 30


def _enabled_modules(conn: sqlite3.Connection, user_id: int) -> set[str]:
    return {m["id"] for m in users.modules(conn, user_id) if m["enabled"]}


def layout(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Tuiles de la personne, dans l'ordre, sans celles d'un module désactivé."""
    customized = conn.execute("SELECT customized FROM user_home WHERE user_id = ?", (user_id,)).fetchone()
    if customized:
        rows = conn.execute("SELECT tile, size FROM user_tiles WHERE user_id = ? ORDER BY position", (user_id,))
        tiles = [{"id": r["tile"], "size": r["size"]} for r in rows if r["tile"] in TILES]
    else:
        tiles = [{"id": tile, "size": TILES[tile]["default"]} for tile in DEFAULT_LAYOUT]
    enabled = _enabled_modules(conn, user_id)
    return [tile for tile in tiles if TILES[tile["id"]]["module"] in enabled]


def save_layout(conn: sqlite3.Connection, user_id: int, tiles: list[dict]) -> None:
    """Enregistre la disposition. ValueError si une tuile ou une taille est inconnue."""
    seen = set()
    for tile in tiles:
        spec = TILES.get(tile["id"])
        if spec is None:
            raise ValueError(f"Tuile inconnue : {tile['id']}")
        if tile["size"] not in spec["sizes"]:
            raise ValueError(f"Taille non permise pour {tile['id']} : {tile['size']}")
        if tile["id"] in seen:
            raise ValueError(f"Tuile en double : {tile['id']}")
        seen.add(tile["id"])
    # Les tuiles d'un module désactivé restent enregistrées à leur place.
    enabled = _enabled_modules(conn, user_id)
    hidden = [t for t in _stored(conn, user_id) if TILES.get(t["id"], {}).get("module") not in enabled and t["id"] not in seen]
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM user_tiles WHERE user_id = ?", (user_id,))
        conn.executemany(
            "INSERT INTO user_tiles (user_id, position, tile, size) VALUES (?, ?, ?, ?)",
            [(user_id, n, t["id"], t["size"]) for n, t in enumerate([*tiles, *hidden])],
        )
        conn.execute("INSERT INTO user_home (user_id) VALUES (?) ON CONFLICT (user_id) DO UPDATE SET customized = 1", (user_id,))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _stored(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    rows = conn.execute("SELECT tile, size FROM user_tiles WHERE user_id = ? ORDER BY position", (user_id,))
    return [{"id": r["tile"], "size": r["size"]} for r in rows]


def reset_layout(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("DELETE FROM user_tiles WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM user_home WHERE user_id = ?", (user_id,))


def catalog(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Toutes les tuiles des modules actifs, avec leurs tailles permises."""
    enabled = _enabled_modules(conn, user_id)
    return [
        {"id": tile, "module": spec["module"], "sizes": list(spec["sizes"]), "default": spec["default"]}
        for tile, spec in TILES.items()
        if spec["module"] in enabled
    ]


# --- Contenu des tuiles.


def _card(row: sqlite3.Row) -> dict:
    total = sum(row[k] or 0 for k in ("prep_minutes", "cook_minutes", "rest_minutes")) or None
    return {
        "id": row["id"],
        "title": row["title"],
        "photo_id": row["photo_id"],
        "category": row["category"],
        "servings": row["servings"],
        "total_minutes": total,
    }


_CARD_COLUMNS = "r.id, r.title, r.photo_id, r.category, r.servings, r.prep_minutes, r.cook_minutes, r.rest_minutes"


def recipe_of_day(conn: sqlite3.Connection, day: date, rng: random.Random | None = None) -> dict | None:
    """Recette du jour, la même pour toute la famille : tirée au hasard au
    premier affichage de la journée, puis gardée."""
    key = day.isoformat()
    row = conn.execute(
        f"SELECT {_CARD_COLUMNS} FROM daily_recipe d JOIN recipes r ON r.id = d.recipe_id WHERE d.day = ?",
        (key,),
    ).fetchone()
    if row:
        return _card(row)
    ids = [r[0] for r in conn.execute("SELECT id FROM recipes ORDER BY id")]
    if not ids:
        return None
    since = (day - timedelta(days=NO_REPEAT_DAYS)).isoformat()
    recent = {r[0] for r in conn.execute("SELECT recipe_id FROM daily_recipe WHERE day >= ? AND day < ?", (since, key))}
    choices = [i for i in ids if i not in recent] or ids
    chosen = (rng or random.SystemRandom()).choice(choices)
    # Si deux personnes ouvrent l'accueil en même temps, la première l'emporte.
    conn.execute("INSERT OR IGNORE INTO daily_recipe (day, recipe_id) VALUES (?, ?)", (key, chosen))
    conn.execute("DELETE FROM daily_recipe WHERE day < ?", ((day - timedelta(days=NO_REPEAT_DAYS * 2)).isoformat(),))
    return recipe_of_day(conn, day)


def favorites(conn: sqlite3.Connection, user_id: int, limit: int) -> dict:
    rows = conn.execute(
        f"SELECT {_CARD_COLUMNS} FROM recipes r JOIN recipe_user ru ON ru.recipe_id = r.id"
        " WHERE ru.user_id = ? AND ru.favorite = 1"
        " ORDER BY ru.rating IS NULL, ru.rating DESC, fold(r.title) LIMIT ?",
        (user_id, limit + 1),
    ).fetchall()
    total = conn.execute("SELECT count(*) FROM recipe_user WHERE user_id = ? AND favorite = 1", (user_id,)).fetchone()[0]
    return {"items": [_card(r) for r in rows[:limit]], "total": total}


def recent(conn: sqlite3.Connection, user_id: int, limit: int) -> list[dict]:
    """Recettes ajoutées par la famille ou cuisinées par la personne, les plus récentes d'abord."""
    rows = conn.execute(
        f"SELECT {_CARD_COLUMNS}, substr(r.created_at, 1, 10) AS added_on,"
        " (SELECT max(c.cooked_on) FROM recipe_cooked c WHERE c.recipe_id = r.id AND c.user_id = ?) AS cooked_on"
        " FROM recipes r",
        (user_id,),
    ).fetchall()
    events = []
    for row in rows:
        cooked = row["cooked_on"]
        if cooked and cooked >= row["added_on"]:
            events.append((cooked, "cooked", row))
        else:
            events.append((row["added_on"], "added", row))
    events.sort(key=lambda e: (e[0], e[2]["id"]), reverse=True)
    return [{**_card(row), "event": kind, "date": day} for day, kind, row in events[:limit]]


def home(conn: sqlite3.Connection, user_id: int, today: date) -> dict:
    tiles = layout(conn, user_id)
    data: dict = {}
    for tile in tiles:
        if tile["id"] == "recipe_of_day":
            data["recipe_of_day"] = recipe_of_day(conn, today)
        elif tile["id"] == "favorites":
            data["favorites"] = favorites(conn, user_id, LIMITS["favorites"][tile["size"]])
        elif tile["id"] == "recent":
            data["recent"] = recent(conn, user_id, LIMITS["recent"][tile["size"]])
        elif tile["id"] in ("stock_soon", "stock_below"):
            kind = tile["id"].removeprefix("stock_")
            data[tile["id"]] = stock.alerts(conn, user_id, kind, today, LIMITS[tile["id"]][tile["size"]])
    return {"tiles": tiles, "data": data}
