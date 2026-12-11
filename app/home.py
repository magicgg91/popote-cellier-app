"""Accueil à tuiles : disposition choisie par chaque personne, contenu des tuiles."""

from __future__ import annotations

import random
import re
import sqlite3
from datetime import date, timedelta

from . import cellar, planning, stock, stock_recipe, users

# Tuiles connues : module dont elles dépendent, contenus possibles, largeur et contenu par défaut.
# Toutes se règlent en moitié ou en pleine largeur, comme dans Listo ; le contenu
# (photo ou compact, nombre d'éléments) seulement là où il a un sens.
WIDTHS = ("half", "full")
COUNTS = ("3", "6")
TILES: dict[str, dict] = {
    "search": {"module": "recipes", "contents": (), "default": ("full", "")},
    "recipe_of_day": {"module": "recipes", "contents": ("photo", "compact"), "default": ("full", "photo")},
    "add_recipe": {"module": "recipes", "contents": (), "default": ("full", "")},
    "import_recipe": {"module": "recipes", "contents": (), "default": ("half", "")},
    "favorites": {"module": "recipes", "contents": COUNTS, "default": ("full", "3")},
    "recent": {"module": "recipes", "contents": COUNTS, "default": ("full", "3")},
    "stock_soon": {"module": "stock", "contents": COUNTS, "default": ("full", "3")},
    "stock_below": {"module": "stock", "contents": COUNTS, "default": ("full", "3")},
    "scan_product": {"module": "stock", "contents": (), "default": ("half", "")},
    # Demande aussi les recettes (voir ALSO).
    "stock_recipes": {"module": "stock", "contents": COUNTS, "default": ("full", "3")},
    "cellar_now": {"module": "cellar", "contents": COUNTS, "default": ("full", "3")},
    "cellar_rebuy": {"module": "cellar", "contents": COUNTS, "default": ("full", "3")},
    "cellar_tastings": {"module": "cellar", "contents": COUNTS, "default": ("full", "3")},
    "add_bottle": {"module": "cellar", "contents": (), "default": ("half", "")},
    "planning_menu": {"module": "planning", "contents": (), "default": ("full", "")},
}
# Tuiles « Courses » : une par liste Listo choisie (contenu : l'identifiant de la liste,
# vide pour la liste par défaut). Elles ne dépendent d'aucun module mais de la liaison
# avec Listo, et se remplissent dans le navigateur (le nombre est lu à chaque ouverture).
SHOPPING_TILES = ("shopping_1", "shopping_2", "shopping_3")
for _tile in SHOPPING_TILES:
    TILES[_tile] = {"module": "listo", "contents": (), "default": ("half", "")}
LIST_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
# Tuiles qui demandent un second module actif.
ALSO = {"stock_recipes": "recipes"}
DEFAULT_LAYOUT = ["search", "planning_menu", "recipe_of_day", "add_recipe", "stock_soon", "stock_below", "stock_recipes", "cellar_now", "cellar_rebuy", "favorites", "recent"]
# La recette du jour évite celles tirées ces derniers jours.
NO_REPEAT_DAYS = 30


def _enabled_modules(conn: sqlite3.Connection, user_id: int) -> set[str]:
    """Modules actifs, plus « listo » quand la liaison avec Listo est établie (ou à reconnecter)."""
    enabled = {m["id"] for m in users.modules(conn, user_id) if m["enabled"]}
    if users.listo_status(conn, user_id) in ("connected", "lost"):
        enabled.add("listo")
    return enabled


def layout(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Tuiles de la personne, dans l'ordre, sans celles d'un module désactivé."""
    customized = conn.execute("SELECT customized FROM user_home WHERE user_id = ?", (user_id,)).fetchone()
    if customized:
        tiles = [tile for tile in _stored(conn, user_id) if tile["id"] in TILES]
    else:
        tiles = [default_tile(tile) for tile in DEFAULT_LAYOUT]
    enabled = _enabled_modules(conn, user_id)
    return [tile for tile in tiles if _available(tile["id"], enabled)]


def _available(tile_id: str, enabled: set[str]) -> bool:
    return TILES[tile_id]["module"] in enabled and ALSO.get(tile_id, TILES[tile_id]["module"]) in enabled


def default_tile(tile_id: str) -> dict:
    width, content = TILES[tile_id]["default"]
    return {"id": tile_id, "width": width, "content": content}


def save_layout(conn: sqlite3.Connection, user_id: int, tiles: list[dict]) -> None:
    """Enregistre la disposition. ValueError si une tuile, une largeur ou un contenu est inconnu."""
    seen = set()
    for tile in tiles:
        spec = TILES.get(tile["id"])
        if spec is None:
            raise ValueError(f"Tuile inconnue : {tile['id']}")
        if tile["width"] not in WIDTHS:
            raise ValueError(f"Largeur inconnue pour {tile['id']} : {tile['width']}")
        if tile["id"] in SHOPPING_TILES:
            if tile["content"] and not LIST_ID.match(tile["content"]):
                raise ValueError(f"Liste inconnue pour {tile['id']} : {tile['content']}")
        elif tile["content"] not in (spec["contents"] or ("",)):
            raise ValueError(f"Contenu non permis pour {tile['id']} : {tile['content']}")
        if tile["id"] in seen:
            raise ValueError(f"Tuile en double : {tile['id']}")
        seen.add(tile["id"])
    # Les tuiles d'un module désactivé restent enregistrées à leur place.
    enabled = _enabled_modules(conn, user_id)
    hidden = [t for t in _stored(conn, user_id) if t["id"] in TILES and not _available(t["id"], enabled) and t["id"] not in seen]
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM user_tiles WHERE user_id = ?", (user_id,))
        conn.executemany(
            "INSERT INTO user_tiles (user_id, position, tile, width, content) VALUES (?, ?, ?, ?, ?)",
            [(user_id, n, t["id"], t["width"], t["content"]) for n, t in enumerate([*tiles, *hidden])],
        )
        conn.execute("INSERT INTO user_home (user_id) VALUES (?) ON CONFLICT (user_id) DO UPDATE SET customized = 1", (user_id,))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _stored(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    rows = conn.execute("SELECT tile, width, content FROM user_tiles WHERE user_id = ? ORDER BY position", (user_id,))
    return [{"id": r["tile"], "width": r["width"], "content": r["content"]} for r in rows]


def reset_layout(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("DELETE FROM user_tiles WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM user_home WHERE user_id = ?", (user_id,))


def catalog(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Toutes les tuiles des modules actifs, avec leurs contenus possibles et leur réglage par défaut."""
    enabled = _enabled_modules(conn, user_id)
    return [
        {"id": tile, "module": spec["module"], "contents": list(spec["contents"]), "default": default_tile(tile)}
        for tile, spec in TILES.items()
        if _available(tile, enabled)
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


def stock_recipes_tile(conn: sqlite3.Connection, user_id: int, today: date, limit: int) -> dict:
    """Tuile « Avec mon stock » : les recettes faisables d'abord, puis celles où il manque peu."""
    found = stock_recipe.suggest(conn, user_id, None, today)
    recipes = [*found["ready"], *found["almost"]]
    return {
        "household": found["household"],
        "several": len(found["households"]) > 1,
        "items": recipes[:limit],
        "total": found["total"],
        "ready": len(found["ready"]),
    }


def home(conn: sqlite3.Connection, user_id: int, today: date) -> dict:
    tiles = layout(conn, user_id)
    data: dict = {}
    for tile in tiles:
        if tile["id"] == "recipe_of_day":
            data["recipe_of_day"] = recipe_of_day(conn, today)
        elif tile["id"] == "favorites":
            data["favorites"] = favorites(conn, user_id, int(tile["content"]))
        elif tile["id"] == "recent":
            data["recent"] = recent(conn, user_id, int(tile["content"]))
        elif tile["id"] in ("stock_soon", "stock_below"):
            kind = tile["id"].removeprefix("stock_")
            data[tile["id"]] = stock.alerts(conn, user_id, kind, today, int(tile["content"]))
        elif tile["id"] == "stock_recipes":
            data["stock_recipes"] = stock_recipes_tile(conn, user_id, today, int(tile["content"]))
        elif tile["id"] == "cellar_now":
            data["cellar_now"] = cellar.now(conn, user_id, today, int(tile["content"]))
        elif tile["id"] == "cellar_rebuy":
            data["cellar_rebuy"] = cellar.rebuy(conn, user_id, today, int(tile["content"]))
        elif tile["id"] == "cellar_tastings":
            data["cellar_tastings"] = cellar.recent_tastings(conn, user_id, int(tile["content"]))
        elif tile["id"] == "planning_menu":
            data["planning_menu"] = planning.upcoming(conn, user_id, today)
    return {"tiles": tiles, "data": data}
