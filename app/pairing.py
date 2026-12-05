"""Accords recette ↔ vin, par une liste fixe de familles de plat.

- Une recette a ses familles : choisies par la famille (`recipe_families`), sinon déduites
  de sa catégorie, de son titre, de ses étiquettes et de ses ingrédients (provenance « déduit »).
- Un vin a les siennes, tirées du texte « Accords mets et vins » (GrapeMinds) et du champ
  « Accords » ; à défaut, de sa couleur (accords classiques, moins sûrs).
- Une bouteille convient à une recette quand elles partagent au moins une famille. Seuls les
  vins en cave, visibles de la personne, sont proposés ; rien n'est envoyé à un service tiers.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date

from . import cellar
from .units import fold

FAMILIES = (
    "red_meat", "poultry", "pork", "charcuterie", "game", "fish", "seafood", "cheese",
    "savory_tart", "vegetables", "spicy", "dessert", "chocolate", "aperitif",
)

# Mots repérés (sans accents, singulier ; le pluriel en s ou x est accepté), en français et
# en anglais : GrapeMinds répond dans la langue demandée.
KEYWORDS: dict[str, tuple[str, ...]] = {
    "red_meat": (
        "viande rouge", "viandes rouges", "boeuf", "agneau", "veau", "entrecote", "cote de boeuf", "steak", "gigot",
        "daube", "bourguignon", "pot au feu", "onglet", "bavette", "hamburger", "burger", "grillade", "barbecue",
        "red meat", "beef", "lamb", "veal", "roast beef", "grilled meat",
    ),
    "poultry": (
        "volaille", "poulet", "canard", "magret", "confit de canard", "dinde", "pintade", "chapon", "caille", "lapin",
        "poultry", "chicken", "duck", "turkey", "rabbit",
    ),
    "pork": ("porc", "filet mignon", "travers", "cotelette de porc", "roti de porc", "pork"),
    "charcuterie": (
        "charcuterie", "jambon", "saucisson", "saucisse", "lardon", "lard", "chorizo", "pate de campagne", "pate en croute", "terrine", "rillette",
        "andouillette", "cassoulet", "choucroute", "bacon", "ham", "cured meat", "salami", "sausage",
    ),
    "game": ("gibier", "sanglier", "chevreuil", "cerf", "lievre", "faisan", "perdreau", "biche", "game", "venison", "wild boar"),
    "fish": (
        "poisson", "saumon", "cabillaud", "truite", "bar", "sole", "dorade", "lotte", "thon", "merlu", "colin", "sardine",
        "maquereau", "fish", "salmon", "cod", "trout", "tuna", "sea bass",
    ),
    "seafood": (
        "fruits de mer", "fruit de mer", "huitre", "crevette", "moule", "homard", "langoustine", "crustace", "coquillage",
        "coquille saint jacques", "saint jacques", "calamar", "seiche", "poulpe", "crabe",
        "seafood", "shellfish", "oyster", "shrimp", "prawn", "mussel", "lobster", "scallop", "crab",
    ),
    "cheese": (
        "fromage", "gruyere", "comte", "beaufort", "emmental", "chevre", "roquefort", "camembert", "brie", "reblochon",
        "raclette", "tartiflette", "parmesan", "mozzarella", "munster", "bleu", "fondue", "cheese", "cheeses",
    ),
    "savory_tart": ("tarte salee", "quiche", "tourte", "feuillete", "pizza", "savory tart", "savoury tart", "pie"),
    "vegetables": (
        "legume", "vegetarien", "poireau", "potimarron", "courge", "potiron", "champignon", "risotto", "ratatouille",
        "aubergine", "courgette", "asperge", "epinard", "salade", "vegetable", "vegetarian", "mushroom", "pumpkin",
    ),
    "spicy": ("epice", "curry", "piment", "thai", "asiatique", "tajine", "chili", "spicy", "asian", "indian"),
    "dessert": (
        "dessert", "gateau", "patisserie", "tarte aux fruits", "tarte aux pommes", "crepe", "creme brulee", "salade de fruits",
        "dessert aux fruits", "tarte tatin", "cake", "pastry", "pastries", "pudding",
    ),
    "chocolate": ("chocolat", "chocolate", "cacao"),
    "aperitif": ("aperitif", "amuse bouche", "tapas", "toast", "gougere", "aperitivo", "appetizer", "canape"),
}

# Accords classiques selon la couleur, quand le vin n'a aucun texte d'accords.
BY_COLOR: dict[str, tuple[str, ...]] = {
    "red": ("red_meat", "game", "cheese"),
    "white": ("fish", "seafood", "poultry"),
    "rose": ("charcuterie", "aperitif", "vegetables"),
    "sparkling": ("aperitif", "seafood"),
    "sweet": ("dessert", "cheese"),
    "orange": ("spicy", "cheese"),
}

# Dans un dessert, les ingrédients ne disent que le sucré.
SWEET_ONLY = ("dessert", "chocolate")
# Le titre d'une tarte, quiche… sans être un dessert en fait une tarte salée.
TART_WORDS = ("tarte", "quiche", "tourte")

_PATTERNS = {
    family: re.compile(r"\b(?:" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")(?:s|x)?\b")
    for family, words in KEYWORDS.items()
}


class PairingError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code = code
        self.status = status


def _norm(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", fold(text or "")) + " "


def families_in(text: str) -> list[str]:
    """Familles nommées dans un texte, dans l'ordre de la liste."""
    norm = _norm(text)
    return [family for family in FAMILIES if _PATTERNS[family].search(norm)]


def deduce_recipe(title: str, category: str | None, tags: list[str], ingredients: list[str]) -> list[str]:
    found = set(families_in(" · ".join([title, *tags])))
    from_ingredients = set(families_in(" · ".join(ingredients)))
    if category == "dessert":
        found = {f for f in found if f in SWEET_ONLY} | {f for f in from_ingredients if f in SWEET_ONLY} | {"dessert"}
    else:
        found |= from_ingredients
        found.discard("dessert")
        if any(f" {word}" in _norm(title) for word in TART_WORDS):
            found.add("savory_tart")
    if category == "drink":
        found = set()
    return [family for family in FAMILIES if family in found]


def wine_families(details: dict) -> tuple[list[str], str | None]:
    """Familles d'un vin et leur source : « text » (accords écrits), « color », ou None."""
    text = " · ".join([details.get("pairing_note") or "", *(details.get("pairings") or [])])
    found = families_in(text)
    if found:
        return found, "text"
    by_color = BY_COLOR.get(details.get("color") or "")
    return (list(by_color), "color") if by_color else ([], None)


# --- Familles d'une recette


def _recipe_rows(conn: sqlite3.Connection, recipe_ids: list[int] | None = None) -> list[dict]:
    where = ""
    params: tuple = ()
    if recipe_ids is not None:
        if not recipe_ids:
            return []
        where = f" WHERE r.id IN ({','.join('?' * len(recipe_ids))})"
        params = tuple(recipe_ids)
    rows = conn.execute(
        "SELECT r.id, r.title, r.category, r.servings, r.photo_id, r.prep_minutes, r.cook_minutes, r.rest_minutes,"
        " f.families FROM recipes r LEFT JOIN recipe_families f ON f.recipe_id = r.id" + where + " ORDER BY fold(r.title), r.id",
        params,
    ).fetchall()
    ids = [row["id"] for row in rows]
    tags: dict[int, list[str]] = {i: [] for i in ids}
    ingredients: dict[int, list[str]] = {i: [] for i in ids}
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        marks = ",".join("?" * len(chunk))
        for row in conn.execute(f"SELECT recipe_id, tag FROM recipe_tags WHERE recipe_id IN ({marks})", chunk):
            tags[row["recipe_id"]].append(row["tag"])
        for row in conn.execute(f"SELECT recipe_id, name FROM recipe_ingredients WHERE recipe_id IN ({marks}) ORDER BY position", chunk):
            ingredients[row["recipe_id"]].append(row["name"])
    result = []
    for row in rows:
        deduced = deduce_recipe(row["title"], row["category"], tags[row["id"]], ingredients[row["id"]])
        chosen = json.loads(row["families"]) if row["families"] is not None else None
        result.append({
            **{k: row[k] for k in ("id", "title", "category", "servings", "photo_id")},
            "total_minutes": sum(row[k] or 0 for k in ("prep_minutes", "cook_minutes", "rest_minutes")) or None,
            "families": chosen if chosen is not None else deduced,
            "source": "manual" if chosen is not None else "deduced",
            "deduced": deduced,
        })
    return result


def recipe_families(conn: sqlite3.Connection, recipe_id: int) -> dict:
    rows = _recipe_rows(conn, [recipe_id])
    if not rows:
        raise PairingError("recipe_not_found", 404)
    row = rows[0]
    return {"families": row["families"], "source": row["source"], "deduced": row["deduced"], "all": list(FAMILIES)}


def set_recipe_families(conn: sqlite3.Connection, user_id: int, recipe_id: int, families: list[str] | None) -> dict:
    """Familles choisies pour la recette ; None revient aux familles déduites."""
    if not conn.execute("SELECT 1 FROM recipes WHERE id = ?", (recipe_id,)).fetchone():
        raise PairingError("recipe_not_found", 404)
    if families is None:
        conn.execute("DELETE FROM recipe_families WHERE recipe_id = ?", (recipe_id,))
    else:
        if any(f not in FAMILIES for f in families):
            raise PairingError("family_invalid")
        ordered = [f for f in FAMILIES if f in set(families)]
        conn.execute(
            "INSERT INTO recipe_families (recipe_id, families, updated_by) VALUES (?, ?, ?)"
            " ON CONFLICT (recipe_id) DO UPDATE SET families = excluded.families, updated_by = excluded.updated_by,"
            " updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
            (recipe_id, json.dumps(ordered), user_id),
        )
    return recipe_families(conn, recipe_id)


# --- Rapprochements

# Ordre des bouteilles : fin de garde proche d'abord, puis prêtes, passées, inconnues, trop tôt.
WINDOW_ORDER = {"ending": 0, "ready": 1, "past": 2, None: 3, "early": 4}


def wines_for_recipe(conn: sqlite3.Connection, user_id: int, recipe_id: int, today: date, limit: int) -> dict:
    """Bouteilles en cave du foyer affiché qui conviennent à la recette."""
    mine = recipe_families(conn, recipe_id)
    families = set(mine["families"])
    base = {"families": mine["families"], "source": mine["source"], "items": [], "total": 0, "household": None}
    household_id = cellar.current_household(conn, user_id)
    if household_id is None or not families:
        return base
    access = cellar.require(conn, household_id, user_id)
    items = [i for i in cellar._visible_items(conn, household_id, access, user_id, today) if i["type"] == "wine" and i["count"] > 0]
    details = {
        row["id"]: json.loads(row["details"])
        for row in conn.execute(
            f"SELECT id, details FROM cellar_items WHERE id IN ({','.join('?' * len(items))})", [i["id"] for i in items]
        )
    } if items else {}
    places = {p["id"]: p for p in cellar._places(conn, household_id, access)}
    found = []
    for item in items:
        wine, by = wine_families(details[item["id"]])
        reasons = [f for f in wine if f in families]
        if not reasons:
            continue
        found.append({
            **{k: item[k] for k in ("id", "name", "producer", "vintage", "color", "appellation", "region", "count", "window", "drink_until")},
            "where": [f"{places[p]['room']} › {places[p]['name']}" for p in item["places"] if p in places],
            "reasons": reasons,
            "by": by,
        })
    found.sort(key=lambda i: (i["by"] != "text", WINDOW_ORDER.get(i["window"], 3), -len(i["reasons"]), fold(i["name"]), i["id"]))
    return {**base, "household": household_id, "items": found[:limit], "total": len(found)}


def recipes_for_wine(conn: sqlite3.Connection, user_id: int, item_id: int, today: date, limit: int) -> dict:
    """Recettes dont les familles rejoignent les accords du vin."""
    detail = cellar.item(conn, item_id, user_id, today)  # contrôle l'accès à la fiche
    if detail["type"] != "wine":
        return {"families": [], "by": None, "recipes": [], "total": 0}
    row = conn.execute("SELECT details FROM cellar_items WHERE id = ?", (item_id,)).fetchone()
    wine, by = wine_families(json.loads(row["details"]))
    wanted = set(wine)
    found = []
    for recipe in _recipe_rows(conn) if wanted else []:
        reasons = [f for f in recipe["families"] if f in wanted]
        if reasons:
            found.append({**{k: recipe[k] for k in ("id", "title", "category", "servings", "photo_id", "total_minutes")}, "reasons": reasons})
    found.sort(key=lambda r: (-len(r["reasons"]), fold(r["title"]), r["id"]))
    return {"families": wine, "by": by, "recipes": found[:limit], "total": len(found)}
