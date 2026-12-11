"""Une recette face au stock d'un foyer : ce qui manque, puis ce qu'on retire après cuisson.

Chaque ingrédient est rapproché d'un produit du foyer : association retenue
d'abord (la personne a choisi une fois), sinon même nom, sinon début du nom.
Les quantités suivent le nombre de personnes choisi et se convertissent à
l'intérieur d'une famille d'unités (g et kg, ml, cl et l). Rien n'est retiré
du stock sans validation.

Les aliments de base (sel, poivre, huile, eau) sont comptés comme toujours là,
sauf si la recette en donne une quantité pesée ou mesurée (g, cl…).

Avec le module Cave, le vin et les spiritueux se cherchent aussi dans la cave du foyer
(voir recipe_cellar) : bouteille retenue d'abord, puis le produit du stock retenu, puis un
produit en stock du même nom, puis une bouteille qui convient.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from . import recipe_cellar, stock, stock_equivalences, stock_quick, units
from .stock import StockError

EPSILON = 1e-9
# Aliments de base : premier mot du nom (forme de comparaison, au singulier).
BASIC_FIRST_WORDS = ("sel", "poivre", "eau", "salt", "pepper", "water")
BASIC_OILS = (
    "huile", "huile d olive", "huile de tournesol", "huile neutre", "huile vegetale", "huile de colza",
    "oil", "olive oil", "vegetable oil", "sunflower oil",
)
# « Avec mon stock » : au plus deux ingrédients manquants.
MAX_MISSING = 2


def ingredient_key(name: str) -> str:
    return stock_quick._key(name)[:120]


def _products(conn: sqlite3.Connection, household_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT p.id, p.name, p.unit, p.threshold, l.name AS location FROM stock_products p"
        " LEFT JOIN stock_locations l ON l.id = p.location_id WHERE p.household_id = ? ORDER BY p.name COLLATE NOCASE, p.id",
        (household_id,),
    ).fetchall()
    lots = stock._lots(conn, [row["id"] for row in rows])
    return [
        {
            **dict(row),
            "stock": sum(lot["quantity"] for lot in lots[row["id"]]),
            "lots": [{k: lot[k] for k in ("quantity", "use_by", "best_before")} for lot in lots[row["id"]]],
        }
        for row in rows
    ]


def is_basic(name: str, unit: str) -> bool:
    """Aliment de base compté comme toujours là : pas avec une quantité pesée ou mesurée."""
    key = ingredient_key(name)
    if not key or units.UNITS.get(unit, ("",))[0] in ("mass", "volume"):
        return False
    return key.split()[0] in BASIC_FIRST_WORDS or key in BASIC_OILS


def _guess(products: list[dict], name: str) -> dict | None:
    """Même nom ; sinon un produit dont le nom commence par celui de l'ingrédient
    (« farine » : « Farine de blé T55 ») ; sinon l'inverse (« gruyère râpé » : « Gruyère »).
    À égalité, celui qui est en stock."""
    key = ingredient_key(name)
    if not key:
        return None
    for test in (
        lambda k: k == key,
        lambda k: k.startswith(key + " "),
        lambda k: key.startswith(k + " "),
    ):
        found = [p for p in products if test(ingredient_key(p["name"]))]
        if found:
            return max(found, key=lambda p: p["stock"] > 0)
    return None


def _from_cellar(row, quantity: float | None, match: dict) -> dict:
    """Ingrédient pris dans la cave : « cellar », ou « missing » si la fiche retenue n'a plus de bouteille."""
    return {
        "position": row["position"], "name": row["name"], "note": row["note"], "quantity": quantity, "unit": row["unit"],
        "remembered": match["remembered"], "basic": False, "product": None, "needed": None, "missing": None, "equivalence": None,
        "status": "cellar" if match["bottle"] else "missing", "cellar": match,
    }


def _evaluate(row, factor: float, products: list[dict], by_id: dict, links: dict, equivalences: dict | None = None, cellar=None) -> dict:
    """Un ingrédient face au stock (et à la cave) : ok, partial (pas assez), missing,
    untracked (pas suivi), cellar (une bouteille de la cave).

    Unité qui ne se convertit pas (« 1 tasse » pour un produit en grammes) : équivalence
    retenue pour le produit, sinon needed reste None et l'écran demande la quantité."""
    key = ingredient_key(row["name"])
    quantity = round(row["quantity"] * factor, 6) if row["quantity"] else None
    if cellar is not None:
        if recipe_cellar.is_linked(cellar, key):
            return _from_cellar(row, quantity, recipe_cellar.find(cellar, key, quantity, row["unit"]))
        if key not in links and not recipe_cellar.is_skipped(cellar, key):
            held = _guess(products, row["name"])
            if not (held and held["stock"] > EPSILON):
                match = recipe_cellar.find(cellar, key, quantity, row["unit"])
                if match:
                    return _from_cellar(row, quantity, match)
    remembered = key in links
    product = by_id.get(links[key]) if remembered else _guess(products, row["name"])
    basic = is_basic(row["name"], row["unit"])
    item = {
        "position": row["position"], "name": row["name"], "note": row["note"], "quantity": quantity, "unit": row["unit"],
        "remembered": remembered, "basic": basic, "product": None, "needed": None, "missing": None, "equivalence": None, "cellar": None,
    }
    if product is None:
        # Sans produit : à acheter s'il a une quantité, sinon pas suivi (sel, poivre…).
        item["status"] = "untracked" if remembered or basic or quantity is None else "missing"
        return item
    item["product"] = product
    needed = stock_quick.convert(quantity, row["unit"], product["unit"]) if quantity else None
    equivalence = None
    if needed is None and quantity and equivalences:
        found = stock_equivalences.apply(quantity, row["unit"], product["unit"], equivalences.get(product["id"], []))
        if found:
            needed, equivalence = found
            item["equivalence"] = {k: equivalence[k] for k in ("id", "unit", "quantity", "to_unit")}
    item["needed"] = needed
    if product["stock"] <= EPSILON:
        item["status"] = "untracked" if basic else "missing"
    elif needed is None or basic or product["stock"] + EPSILON >= needed:
        item["status"] = "ok"
    else:
        item["status"] = "partial"
        rest = needed - product["stock"]
        item["missing"] = (
            stock_equivalences.back(rest, product["unit"], row["unit"], equivalence) if equivalence
            else stock_quick.convert(rest, product["unit"], row["unit"])
        )
    return item


def _soon(product: dict, today: date) -> str | None:
    """Date limite proche d'un produit en stock (mêmes délais que le stock), sinon None."""
    if product["stock"] <= EPSILON:
        return None
    limits = (("use_by", stock.SOON_USE_BY), ("best_before", stock.SOON_BEST_BEFORE))
    dates = [lot[kind] for lot in product["lots"] for kind, days in limits if lot[kind] and lot[kind] <= (today + timedelta(days=days)).isoformat()]
    return min(dates) if dates else None


def suggest(conn: sqlite3.Connection, user_id: int, requested: int | None, today: date, limit: int = 200, with_cellar: bool | None = None) -> dict:
    """« Avec mon stock » : recettes faisables (tout est là) ou presque (1 ou 2 manquants),
    celles qui utilisent un produit à consommer bientôt d'abord. La cave compte aussi."""
    households = stock.readable_households(conn, user_id)
    household_id = stock.current_household(conn, user_id, requested)
    if household_id is None:
        return {"households": households, "household": None, "soon": [], "ready": [], "almost": [], "total": 0}
    stock.require(conn, household_id, user_id)
    products = _products(conn, household_id)
    by_id = {p["id"]: p for p in products}
    links = {
        row["ingredient_key"]: row["product_id"]
        for row in conn.execute("SELECT ingredient_key, product_id FROM stock_ingredient_links WHERE household_id = ?", (household_id,))
    }
    soon = {p["id"]: d for p in products if (d := _soon(p, today))}
    equivalences = stock_equivalences.for_products(conn, list(by_id))
    cave = recipe_cellar.load_for(conn, user_id, household_id, today, with_cellar)
    ingredients: dict[int, list] = {}
    for row in conn.execute(
        "SELECT recipe_id, position, quantity, quantity_max, unit, name, note FROM recipe_ingredients ORDER BY recipe_id, position"
    ):
        ingredients.setdefault(row["recipe_id"], []).append(row)
    recipes = conn.execute(
        "SELECT r.id, r.title, r.category, r.servings, r.photo_id, r.prep_minutes, r.cook_minutes, r.rest_minutes, ru.favorite"
        " FROM recipes r LEFT JOIN recipe_user ru ON ru.recipe_id = r.id AND ru.user_id = ? ORDER BY fold(r.title), r.id",
        (user_id,),
    ).fetchall()
    ready, almost = [], []
    for recipe in recipes:
        items = [_evaluate(row, 1, products, by_id, links, equivalences, cave) for row in ingredients.get(recipe["id"], [])]
        found = [i for i in items if (i["status"] == "ok" and i["product"]) or i["status"] == "cellar"]
        missing = [i["name"] for i in items if i["status"] in ("missing", "partial")]
        if not found or len(missing) > MAX_MISSING:
            continue
        uses = sorted({i["product"]["name"] for i in found if i["product"] and i["product"]["id"] in soon}, key=str.casefold)
        bottles = list(dict.fromkeys(i["cellar"]["item"]["name"] for i in found if i["cellar"]))
        entry = {
            **{k: recipe[k] for k in ("id", "title", "category", "servings", "photo_id")},
            "total_minutes": sum(recipe[k] or 0 for k in ("prep_minutes", "cook_minutes", "rest_minutes")) or None,
            "favorite": bool(recipe["favorite"]),
            "missing": missing,
            "uses": uses,
            "bottles": bottles,
        }
        (almost if missing else ready).append(entry)
    order = lambda r: (not r["uses"], len(r["missing"]), not r["favorite"])  # noqa: E731 — tri stable : titre ensuite
    ready.sort(key=order)
    almost.sort(key=order)
    return {
        "households": households,
        "household": {"id": household_id, "name": next(h["name"] for h in households if h["id"] == household_id)},
        "soon": sorted(({"id": pid, "name": by_id[pid]["name"], "date": d} for pid, d in soon.items()), key=lambda p: (p["date"], p["name"].casefold())),
        "ready": ready[:limit],
        "almost": almost[:limit],
        "total": len(ready) + len(almost),
    }


def check(
    conn: sqlite3.Connection, user_id: int, recipe_id: int, requested: int | None, servings: int | None,
    today: date | None = None, with_cellar: bool | None = None,
) -> dict:
    recipe = conn.execute("SELECT id, title, servings, category FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    if recipe is None:
        raise StockError("recipe_not_found", 404)
    today = today or date.today()
    households = stock.readable_households(conn, user_id)
    household_id = stock.current_household(conn, user_id, requested)
    servings = servings or recipe["servings"]
    base = {
        "recipe": {"id": recipe["id"], "title": recipe["title"], "servings": recipe["servings"], "category": recipe["category"]},
        "servings": servings, "households": households, "cellar": None,
    }
    if household_id is None:
        return {**base, "household": None, "items": []}
    access = stock.require(conn, household_id, user_id)
    products = _products(conn, household_id)
    by_id = {p["id"]: p for p in products}
    links = {
        row["ingredient_key"]: row["product_id"]
        for row in conn.execute("SELECT ingredient_key, product_id FROM stock_ingredient_links WHERE household_id = ?", (household_id,))
    }
    factor = servings / recipe["servings"] if recipe["servings"] else 1
    equivalences = stock_equivalences.for_products(conn, list(by_id))
    cave = recipe_cellar.load_for(conn, user_id, household_id, today, with_cellar)
    items = [
        _evaluate(row, factor, products, by_id, links, equivalences, cave)
        for row in conn.execute(
            "SELECT position, quantity, quantity_max, unit, name, note FROM recipe_ingredients WHERE recipe_id = ? ORDER BY position", (recipe_id,)
        )
    ]
    return {
        **base,
        "household": {"id": household_id, "name": next(h["name"] for h in households if h["id"] == household_id), "access": access},
        "products": [{k: p[k] for k in ("id", "name", "unit", "stock", "location")} for p in products],
        "items": items,
        # La cave du foyer, consultée pour ce compte : son niveau d'accès (read, write).
        "cellar": {"access": cave.access} if cave else None,
    }


def remember(conn: sqlite3.Connection, user_id: int, household_id: int, ingredient: str, product_id: int | None) -> None:
    """Retient le produit d'un ingrédient pour ce foyer ; sans produit : « pas suivi dans le stock »."""
    stock.require(conn, household_id, user_id, write=True)
    key = ingredient_key(ingredient)
    if not key:
        raise StockError("name_invalid")
    if product_id is not None:
        row = conn.execute("SELECT household_id FROM stock_products WHERE id = ?", (product_id,)).fetchone()
        if not row or row["household_id"] != household_id:
            raise StockError("not_found", 404)
    if product_id is not None:
        recipe_cellar.forget_bottle_link(conn, household_id, key)
    conn.execute(
        "INSERT INTO stock_ingredient_links (household_id, ingredient_key, product_id) VALUES (?, ?, ?)"
        " ON CONFLICT (household_id, ingredient_key) DO UPDATE SET product_id = excluded.product_id,"
        " updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
        (household_id, key, product_id),
    )


def forget(conn: sqlite3.Connection, user_id: int, household_id: int, ingredient: str) -> None:
    stock.require(conn, household_id, user_id, write=True)
    conn.execute("DELETE FROM stock_ingredient_links WHERE household_id = ? AND ingredient_key = ?", (household_id, ingredient_key(ingredient)))


def deduct(conn: sqlite3.Connection, user_id: int, household_id: int, items: list[dict], recipe_id: int | None = None) -> dict:
    """Retire les quantités validées, lot qui périme le plus tôt d'abord ; un lot vidé disparaît.
    Plus que le stock : tout le stock du produit part.

    `remember` sur un élément ({unit, quantity}) : l'équivalence saisie est retenue pour le
    produit (« 1 tasse = 120 g »), avec le titre de la recette."""
    stock.require(conn, household_id, user_id, write=True)
    title = None
    if recipe_id is not None:
        row = conn.execute("SELECT title FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
        title = row["title"] if row else None
    if not items:
        raise StockError("nothing_to_remove")
    plan = []
    for item in items:
        product_id = item.get("product_id")
        row = conn.execute("SELECT household_id FROM stock_products WHERE id = ?", (product_id,)).fetchone()
        if not row or row["household_id"] != household_id:
            raise StockError("not_found", 404)
        plan.append((product_id, stock._quantity(item.get("quantity")), item.get("remember")))
    removed = 0
    remembered = 0
    with stock.transaction(conn):
        for product_id, quantity, remember in plan:
            if remember:
                stock_equivalences.save(conn, user_id, product_id, remember.get("unit"), remember.get("quantity"), "deduct", title)
                remembered += 1
            left = quantity
            for lot in stock._lots(conn, [product_id])[product_id]:
                if left <= EPSILON:
                    break
                take = min(lot["quantity"], left)
                if lot["quantity"] - take <= EPSILON:
                    conn.execute("DELETE FROM stock_lots WHERE id = ?", (lot["id"],))
                else:
                    conn.execute("UPDATE stock_lots SET quantity = ? WHERE id = ?", (round(lot["quantity"] - take, 6), lot["id"]))
                left -= take
            stock.touch(conn, product_id)
            removed += 1
    return {"removed": removed, "remembered": remembered}
