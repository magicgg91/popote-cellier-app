"""Une recette face au stock d'un foyer : ce qui manque, puis ce qu'on retire après cuisson.

Chaque ingrédient est rapproché d'un produit du foyer : association retenue
d'abord (la personne a choisi une fois), sinon même nom, sinon début du nom.
Les quantités suivent le nombre de personnes choisi et se convertissent à
l'intérieur d'une famille d'unités (g et kg, ml, cl et l). Rien n'est retiré
du stock sans validation.
"""

from __future__ import annotations

import sqlite3

from . import stock, stock_quick
from .stock import StockError

EPSILON = 1e-9


def ingredient_key(name: str) -> str:
    return stock_quick._key(name)[:120]


def _products(conn: sqlite3.Connection, household_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT p.id, p.name, p.unit, l.name AS location FROM stock_products p"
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


def check(conn: sqlite3.Connection, user_id: int, recipe_id: int, requested: int | None, servings: int | None) -> dict:
    recipe = conn.execute("SELECT id, title, servings FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    if recipe is None:
        raise StockError("recipe_not_found", 404)
    households = stock.readable_households(conn, user_id)
    household_id = stock.current_household(conn, user_id, requested)
    servings = servings or recipe["servings"]
    base = {"recipe": {"id": recipe["id"], "title": recipe["title"], "servings": recipe["servings"]}, "servings": servings, "households": households}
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
    items = []
    for row in conn.execute(
        "SELECT position, quantity, quantity_max, unit, name, note FROM recipe_ingredients WHERE recipe_id = ? ORDER BY position", (recipe_id,)
    ):
        key = ingredient_key(row["name"])
        quantity = round(row["quantity"] * factor, 6) if row["quantity"] else None
        remembered = key in links
        product = by_id.get(links[key]) if remembered else _guess(products, row["name"])
        item = {
            "position": row["position"], "name": row["name"], "note": row["note"], "quantity": quantity, "unit": row["unit"],
            "remembered": remembered, "product": None, "needed": None, "missing": None,
        }
        if product is None:
            # Sans produit : à acheter s'il a une quantité, sinon pas suivi (sel, poivre…).
            item["status"] = "untracked" if remembered or quantity is None else "missing"
        else:
            item["product"] = product
            needed = stock_quick.convert(quantity, row["unit"], product["unit"]) if quantity else None
            item["needed"] = needed
            if product["stock"] <= EPSILON:
                item["status"] = "missing"
            elif needed is None or product["stock"] + EPSILON >= needed:
                item["status"] = "ok"
            else:
                item["status"] = "partial"
                item["missing"] = stock_quick.convert(needed - product["stock"], product["unit"], row["unit"])
        items.append(item)
    return {
        **base,
        "household": {"id": household_id, "name": next(h["name"] for h in households if h["id"] == household_id), "access": access},
        "products": [{k: p[k] for k in ("id", "name", "unit", "stock", "location")} for p in products],
        "items": items,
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
    conn.execute(
        "INSERT INTO stock_ingredient_links (household_id, ingredient_key, product_id) VALUES (?, ?, ?)"
        " ON CONFLICT (household_id, ingredient_key) DO UPDATE SET product_id = excluded.product_id,"
        " updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
        (household_id, key, product_id),
    )


def forget(conn: sqlite3.Connection, user_id: int, household_id: int, ingredient: str) -> None:
    stock.require(conn, household_id, user_id, write=True)
    conn.execute("DELETE FROM stock_ingredient_links WHERE household_id = ? AND ingredient_key = ?", (household_id, ingredient_key(ingredient)))


def deduct(conn: sqlite3.Connection, user_id: int, household_id: int, items: list[dict]) -> dict:
    """Retire les quantités validées, lot qui périme le plus tôt d'abord ; un lot vidé disparaît.
    Plus que le stock : tout le stock du produit part."""
    stock.require(conn, household_id, user_id, write=True)
    if not items:
        raise StockError("nothing_to_remove")
    plan = []
    for item in items:
        product_id = item.get("product_id")
        row = conn.execute("SELECT household_id FROM stock_products WHERE id = ?", (product_id,)).fetchone()
        if not row or row["household_id"] != household_id:
            raise StockError("not_found", 404)
        plan.append((product_id, stock._quantity(item.get("quantity"))))
    removed = 0
    with stock.transaction(conn):
        for product_id, quantity in plan:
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
    return {"removed": removed}
