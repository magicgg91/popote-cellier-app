"""Les ingrédients d'une recette face à la cave d'un foyer : vin et spiritueux.

Un ingrédient se rapproche d'une fiche de la cave : fiche retenue pour ce foyer d'abord
(« Popote s'en souviendra »), sinon nom ou producteur (« Cointreau »), sinon type
(« gin », « rhum », « whisky »), sous-type d'un autre spiritueux (« cognac ») ou couleur
d'un vin (« vin blanc sec »). Seules comptent les bouteilles présentes (en cave ou
entamées) que la personne voit.

La cave compte des bouteilles, pas des centilitres : un spiritueux est là s'il en reste
une bouteille (« presque vide » au niveau ¼) ; un vin demandé à 75 cl prend la bouteille
entière. Bouteille proposée : une entamée d'abord, puis la moins chère, celles de garde
(« à boire à partir de » une année à venir) en dernier. Rien n'est écrit dans la cave
ici : l'écran « Après la recette » propose une action que la personne valide.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import date

from . import cellar, households, stock_equivalences, stock_quick, users
from .cellar import CellarError

# Couleurs de vin demandées par un ingrédient ; les termes les plus précis d'abord.
WINE_TERMS = (
    (("vin blanc", "white wine"), ("white",)),
    (("vin rouge", "red wine"), ("red",)),
    (("vin rose", "rose wine"), ("rose",)),
    (("champagne", "cremant", "vin mousseux", "mousseux", "vin effervescent", "prosecco", "cava", "sparkling wine"), ("sparkling",)),
    (("vin doux", "vin liquoreux", "vin moelleux", "sauterne", "sweet wine", "dessert wine"), ("sweet",)),
    (("vin", "wine"), ("red", "white", "rose", None)),
)
SPIRIT_TERMS = (
    (("gin",), "gin"),
    (("rhum", "rum"), "rum"),
    (("whisky", "whiskey", "bourbon", "scotch"), "whisky"),
    (("biere", "beer"), "beer"),
)
# Niveau d'une bouteille entamée signalé « presque vide » (en quarts).
LOW_LEVEL = 1
# Part d'une bouteille au-delà de laquelle la recette la prend entière.
WHOLE = 0.9
BOTTLE_ML = 750
# Nom retenu seulement à partir de cette longueur (évite « vin » pour « Vin de Savoie »).
NAME_MIN = 4


def key_of(name: str) -> str:
    return stock_quick._key(name)[:120]


def _starts(key: str, term: str) -> bool:
    return key == term or key.startswith(term + " ")


def wine_colors(key: str) -> tuple | None:
    for terms, colors in WINE_TERMS:
        if any(_starts(key, term) for term in terms):
            return colors
    return None


def spirit_type(key: str) -> str | None:
    for terms, kind in SPIRIT_TERMS:
        if any(_starts(key, term) for term in terms):
            return kind
    return None


def item_matches(item: dict, key: str) -> bool:
    """La fiche peut servir pour cet ingrédient (nom, producteur, type, sous-type, couleur)."""
    if not key:
        return False
    name, producer = key_of(item["name"]), key_of(item["producer"])
    if len(key) >= NAME_MIN and (key == name or name.startswith(key + " ") or (producer and key == producer)):
        return True
    if len(name) >= NAME_MIN and key.startswith(name + " "):
        return True
    if item["type"] == "wine":
        colors = wine_colors(key)
        return colors is not None and item["color"] in colors
    if item["type"] == "other_spirit":
        sub = key_of(item["subtype"])
        return bool(sub) and _starts(key, sub)
    return spirit_type(key) == item["type"]


def enabled(conn: sqlite3.Connection, user_id: int) -> bool:
    """Module Cave autorisé et activé par la personne."""
    return any(m["id"] == "cellar" and m["enabled"] for m in users.modules(conn, user_id))


@dataclass
class Cellar:
    """Cave d'un foyer vue par une personne : fiches, bouteilles présentes, liens retenus."""

    household_id: int
    access: str
    items: dict[int, dict] = field(default_factory=dict)
    bottles: dict[int, list] = field(default_factory=dict)
    links: dict[str, int | None] = field(default_factory=dict)


def load(conn: sqlite3.Connection, household_id: int, user_id: int, today: date) -> Cellar | None:
    """La cave du foyer pour cette personne, ou None si elle ne la voit pas."""
    access = households.access(conn, household_id, user_id)
    if access["cellar"] == "none":
        return None
    places = {
        row["id"]: f"{row['room']} › {row['name']}"
        for row in conn.execute("SELECT id, room, name FROM cellar_places WHERE household_id = ?", (household_id,))
    }
    found = Cellar(household_id, access["cellar"])
    for row in conn.execute("SELECT * FROM cellar_items WHERE household_id = ?", (household_id,)):
        if not cellar._type_allowed(access, row["type"]):
            continue
        details = json.loads(row["details"])
        start = details.get("drink_from")
        found.items[row["id"]] = {
            "id": row["id"], "type": row["type"], "subtype": row["subtype"], "name": row["name"], "producer": row["producer"],
            "vintage": row["vintage"], "color": details.get("color"), "early": bool(row["type"] == "wine" and start and start > today.year),
            "drink_from": start,
        }
        found.bottles[row["id"]] = []
    if found.items:
        for row in conn.execute(
            "SELECT b.* FROM cellar_bottles b JOIN cellar_items i ON i.id = b.item_id"
            " WHERE i.household_id = ? AND b.status IN ('cellar', 'opened') ORDER BY b.id",
            (household_id,),
        ):
            if row["item_id"] in found.bottles and cellar._place_allowed(access, row["place_id"]):
                found.bottles[row["item_id"]].append({
                    "id": row["id"], "status": row["status"], "level": row["level"], "price": row["price"],
                    "volume_ml": row["volume_ml"], "opened_on": row["opened_on"], "place": places.get(row["place_id"], ""),
                })
    # Avec un accès limité à des emplacements, une fiche sans bouteille visible n'existe pas.
    if access["cellar_places"] is not None:
        for item_id in [i for i, b in found.bottles.items() if not b]:
            del found.items[item_id], found.bottles[item_id]
    found.links = {
        row["ingredient_key"]: row["item_id"]
        for row in conn.execute("SELECT ingredient_key, item_id FROM cellar_ingredient_links WHERE household_id = ?", (household_id,))
    }
    return found


def load_for(conn: sqlite3.Connection, user_id: int, household_id: int | None, today: date, wanted: bool | None = None) -> Cellar | None:
    """Cave à consulter pour une recette : seulement si le module Cave est actif (ou demandé)."""
    if household_id is None:
        return None
    if wanted is None:
        wanted = enabled(conn, user_id)
    return load(conn, household_id, user_id, today) if wanted else None


def _bottle_order(item: dict, bottle: dict) -> tuple:
    """Entamée d'abord, puis la moins chère (prix inconnu ensuite), les bouteilles de garde en dernier."""
    opened = bottle["status"] == "opened"
    return (not opened, item["early"] and not opened, bottle["price"] is None, bottle["price"] or 0, bottle["id"])


def best_bottle(found: Cellar, item_id: int) -> dict | None:
    item = found.items[item_id]
    bottles = sorted(found.bottles.get(item_id, []), key=lambda b: _bottle_order(item, b))
    return bottles[0] if bottles else None


def _public_item(item: dict) -> dict:
    return {k: item[k] for k in ("id", "type", "subtype", "name", "producer", "vintage", "color", "early", "drink_from")}


def _needed_ml(quantity: float | None, unit: str) -> float | None:
    return stock_quick.convert(quantity, unit, "ml") if quantity else None


def describe(found: Cellar, item_id: int, quantity: float | None, unit: str, remembered: bool) -> dict:
    """Ce que la recette prend dans cette fiche, avec l'action proposée après la recette :
    « out » (vin pris entier), « open » (bouteille fermée), « level » (déjà entamée)."""
    item = found.items[item_id]
    bottle = best_bottle(found, item_id)
    needed = _needed_ml(quantity, unit)
    whole = bool(bottle and needed and needed >= (bottle["volume_ml"] or BOTTLE_ML) * WHOLE)
    action = None
    if bottle:
        action = "out" if whole else "open" if bottle["status"] == "cellar" else "level"
    return {
        "remembered": remembered,
        "item": _public_item(item),
        "bottle": bottle,
        "count": len(found.bottles.get(item_id, [])),
        "low": bool(bottle and bottle["status"] == "opened" and bottle["level"] is not None and bottle["level"] <= LOW_LEVEL),
        "whole": whole,
        "needed_ml": needed,
        "action": action,
    }


def candidates(found: Cellar, key: str, everything: bool = False) -> list[int]:
    """Fiches qui ont une bouteille présente et peuvent servir, la meilleure d'abord."""
    ids = [i for i, item in found.items.items() if found.bottles[i] and (everything or item_matches(item, key))]
    return sorted(ids, key=lambda i: _bottle_order(found.items[i], best_bottle(found, i)))


def find(found: Cellar | None, key: str, quantity: float | None, unit: str) -> dict | None:
    """Fiche retenue pour l'ingrédient (même sans bouteille : elle manque), sinon la
    meilleure qui convient ; None si rien, ou si « pas dans la cave » est retenu."""
    if found is None or not key:
        return None
    if key in found.links:
        item_id = found.links[key]
        if item_id is None:
            return None
        if item_id in found.items:
            return describe(found, item_id, quantity, unit, True)
    ids = candidates(found, key)
    return describe(found, ids[0], quantity, unit, False) if ids else None


def is_skipped(found: Cellar | None, key: str) -> bool:
    """« Pas dans la cave » retenu pour cet ingrédient."""
    return found is not None and key in found.links and found.links[key] is None


def is_linked(found: Cellar | None, key: str) -> bool:
    return found is not None and found.links.get(key) is not None


# --- Choix de la bouteille d'un ingrédient


def options(conn: sqlite3.Connection, user_id: int, household_id: int, ingredient: str, quantity: float | None, unit: str, today: date, everything: bool = False) -> dict:
    """Fiches proposées pour un ingrédient, en trois groupes : entamées, en cave (la moins
    chère d'abord), à garder (proposées en dernier). `everything` : toute la cave."""
    found = load(conn, household_id, user_id, today)
    if found is None:
        raise CellarError("not_found", 404)
    key = key_of(ingredient)
    if not key:
        raise CellarError("name_invalid")
    link = found.links.get(key, False)
    groups: dict[str, list] = {"opened": [], "cellar": [], "keep": []}
    for item_id in candidates(found, key, everything):
        entry = describe(found, item_id, quantity, unit, link == item_id)
        group = "opened" if entry["bottle"]["status"] == "opened" else "keep" if entry["item"]["early"] else "cellar"
        groups[group].append(entry)
    return {
        "household": household_id,
        "access": found.access,
        "ingredient": ingredient,
        "link": "auto" if link is False else "none" if link is None else "item",
        "item_id": link if isinstance(link, int) and not isinstance(link, bool) else None,
        "groups": groups,
        "everything": everything,
    }


def remember(conn: sqlite3.Connection, user_id: int, household_id: int, ingredient: str, item_id: int | None) -> None:
    """Retient la fiche d'un ingrédient pour ce foyer ; sans fiche : « pas dans la cave ».
    Une fiche retenue remplace le produit du stock retenu pour cet ingrédient."""
    cellar.require(conn, household_id, user_id, write=True)
    key = key_of(ingredient)
    if not key:
        raise CellarError("name_invalid")
    if item_id is not None:
        row = conn.execute("SELECT household_id FROM cellar_items WHERE id = ?", (item_id,)).fetchone()
        if not row or row["household_id"] != household_id:
            raise CellarError("not_found", 404)
        cellar._item_access(conn, item_id, user_id)
    with cellar.transaction(conn):
        conn.execute(
            "INSERT INTO cellar_ingredient_links (household_id, ingredient_key, item_id) VALUES (?, ?, ?)"
            " ON CONFLICT (household_id, ingredient_key) DO UPDATE SET item_id = excluded.item_id,"
            " updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
            (household_id, key, item_id),
        )
        if item_id is not None:
            conn.execute("DELETE FROM stock_ingredient_links WHERE household_id = ? AND ingredient_key = ?", (household_id, key))


def forget(conn: sqlite3.Connection, user_id: int, household_id: int, ingredient: str) -> None:
    cellar.require(conn, household_id, user_id, write=True)
    conn.execute("DELETE FROM cellar_ingredient_links WHERE household_id = ? AND ingredient_key = ?", (household_id, key_of(ingredient)))


def forget_bottle_link(conn: sqlite3.Connection, household_id: int, ingredient_key: str) -> None:
    """Un produit du stock retenu pour l'ingrédient remplace la fiche retenue."""
    conn.execute(
        "DELETE FROM cellar_ingredient_links WHERE household_id = ? AND ingredient_key = ? AND item_id IS NOT NULL",
        (household_id, ingredient_key),
    )


# --- Fiche d'une bouteille : les recettes qui l'utilisent


def uses(conn: sqlite3.Connection, user_id: int, item_id: int, today: date, limit: int = 50) -> dict:
    """Recettes qui peuvent prendre cette fiche : les boissons pour un spiritueux
    (« Cocktails avec cette bouteille »), les plats pour un vin. Avec le stock du foyer,
    chacune dit ce qui manque encore (stock et cave)."""
    from . import stock_recipe  # stock_recipe s'appuie sur ce module

    row, access = cellar._item_access(conn, item_id, user_id)
    household_id = row["household_id"]
    found = load(conn, household_id, user_id, today)
    details = json.loads(row["details"])
    item = found.items.get(item_id) or {
        "id": row["id"], "type": row["type"], "subtype": row["subtype"], "name": row["name"], "producer": row["producer"], "color": details.get("color"),
    }
    # Vin et bière : recettes de cuisine ; spiritueux : boissons (cocktails).
    drinks = row["type"] not in ("wine", "beer")
    where = "r.category = 'drink'" if drinks else "(r.category IS NULL OR r.category <> 'drink')"
    recipes = {
        r["id"]: r for r in conn.execute(
            "SELECT r.id, r.title, r.category, r.servings, r.photo_id, r.prep_minutes, r.cook_minutes, r.rest_minutes"
            f" FROM recipes r WHERE {where}"
        )
    }
    rows: dict[int, list] = {}
    if recipes:
        for ing in conn.execute(
            "SELECT recipe_id, position, quantity, quantity_max, unit, name, note FROM recipe_ingredients ORDER BY recipe_id, position"
        ):
            if ing["recipe_id"] in recipes:
                rows.setdefault(ing["recipe_id"], []).append(ing)
    with_stock = any(m["id"] == "stock" and m["enabled"] for m in users.modules(conn, user_id)) and access["stock"] != "none"
    products: list[dict] = []
    links: dict = {}
    equivalences: dict = {}
    if with_stock:
        products = stock_recipe._products(conn, household_id)
        links = {
            r["ingredient_key"]: r["product_id"]
            for r in conn.execute("SELECT ingredient_key, product_id FROM stock_ingredient_links WHERE household_id = ?", (household_id,))
        }
        equivalences = stock_equivalences.for_products(conn, [p["id"] for p in products])
    by_id = {p["id"]: p for p in products}
    result = []
    for recipe_id, ingredients in rows.items():
        used = None
        for ing in ingredients:
            key = key_of(ing["name"])
            link = found.links.get(key, False)
            if link is not None and (link == item_id or item_matches(item, key)):
                used = ing
                break
        if used is None:
            continue
        recipe = recipes[recipe_id]
        missing = None
        if with_stock:
            evaluated = [stock_recipe._evaluate(ing, 1, products, by_id, links, equivalences, found) for ing in ingredients]
            # Cette fiche compte comme là (si elle a une bouteille), même si une autre est proposée.
            present = bool(found.bottles.get(item_id))
            missing = [
                e["name"] for e, ing in zip(evaluated, ingredients, strict=True)
                if (ing is used and not present) or (ing is not used and e["status"] in ("missing", "partial"))
            ]
        result.append({
            **{k: recipe[k] for k in ("id", "title", "category", "servings", "photo_id")},
            "total_minutes": sum(recipe[k] or 0 for k in ("prep_minutes", "cook_minutes", "rest_minutes")) or None,
            "ingredient": {"name": used["name"], "quantity": used["quantity"], "unit": used["unit"]},
            "whole": bool((ml := _needed_ml(used["quantity"], used["unit"])) and ml >= BOTTLE_ML * WHOLE),
            "missing": missing,
        })
    result.sort(key=lambda r: (r["missing"] is None, len(r["missing"] or []), r["title"].casefold(), r["id"]))
    return {"kind": "drinks" if drinks else "dishes", "stock": with_stock, "recipes": result[:limit], "total": len(result)}

