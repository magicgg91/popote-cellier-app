"""Courses de la semaine : repas comptés, besoins additionnés, stock suivi repas par repas. Données inventées."""

from datetime import date

import pytest

from app import households, planning, planning_shopping, recipes, stock, users
from app.db import connect, migrate
from tests.conftest import add_user

THURSDAY = date(2026, 12, 10)

CAKE = [
    {"quantity": 250, "unit": "g", "name": "farine"},
    {"quantity": 25, "unit": "cl", "name": "lait"},
    {"quantity": 3, "unit": "", "name": "œufs"},
    {"quantity": 100, "unit": "g", "name": "sucre"},
    {"quantity": 1, "unit": "", "name": "yaourt nature"},
    {"quantity": None, "unit": "", "name": "sel"},
]
CREPES = [
    {"quantity": 200, "unit": "g", "name": "farine"},
    {"quantity": 0.5, "unit": "l", "name": "lait"},
    {"quantity": 4, "unit": "", "name": "œufs"},
    {"quantity": 80, "unit": "g", "name": "beurre"},
]


@pytest.fixture
def week(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    alix, basile = add_user(conn, "alix", "Alix"), add_user(conn, "basile", "Basile")
    hid = households.create(conn, alix, "Maison")
    # Basile n'a pas accès au stock : il a la liste brute.
    households.request_join(conn, hid, basile)
    households.accept(conn, hid, alix, basile, {"stock": "none", "cellar": "none"})
    add = lambda name, unit, quantity, threshold=None: stock.create_product(  # noqa: E731
        conn, alix, hid, {"name": name, "unit": unit, "threshold": threshold}, [{"quantity": quantity, "use_by": "2026-12-09"}])
    ids = {
        "flour": add("Farine", "g", 500),
        "milk": add("Lait demi-écrémé", "cl", 50),
        "eggs": add("Œufs", "", 4),
        "sugar": add("Sucre", "g", 1000),
        "butter": add("Beurre", "g", 125, threshold=50),
    }
    cake = recipes.save_recipe(conn, alix, {"title": "Gâteau au yaourt", "servings": 4, "ingredients": CAKE})
    crepes = recipes.save_recipe(conn, alix, {"title": "Crêpes", "servings": 4, "ingredients": CREPES})
    meals = {
        # Mercredi, déjà cuisiné : ne compte pas.
        "wednesday": planning.add(conn, alix, hid, "2026-12-09", "dinner", recipe_id=crepes)["id"],
        # Ce midi : passé quand l'appareil dit « à partir du soir ».
        "lunch": planning.add(conn, alix, hid, "2026-12-10", "lunch", recipe_id=crepes)["id"],
        "cake": planning.add(conn, alix, hid, "2026-12-10", "dinner", recipe_id=cake)["id"],
        "crepes": planning.add(conn, alix, hid, "2026-12-11", "dinner", recipe_id=crepes, servings=6)["id"],
        "resto": planning.add(conn, alix, hid, "2026-12-12", "lunch", label="Resto")["id"],
        # La semaine suivante : pas dans celle-ci.
        "next": planning.add(conn, alix, hid, "2026-12-14", "dinner", recipe_id=cake)["id"],
    }
    planning.mark_cooked(conn, meals["wednesday"], alix, "2026-12-09")
    return conn, hid, alix, basile, ids, meals


def items(view):
    return {item["name"]: item for item in view["items"]}


def test_counted_meals(week):
    conn, hid, alix, _, _, meals = week
    view = planning_shopping.shopping(conn, alix, None, THURSDAY, THURSDAY, "dinner")
    assert view["household"]["id"] == hid and view["start"] == "2026-12-07"
    assert [m["id"] for m in view["meals"]] == [meals["cake"], meals["crepes"]]
    assert view["meals"][1]["servings"] == 6 and all(m["counted"] for m in view["meals"])
    assert view["free"] == 1
    # Sans heure donnée, le repas de ce midi compte.
    assert len(planning_shopping.shopping(conn, alix, None, THURSDAY, THURSDAY)["meals"]) == 3
    # Une semaine passée : rien à prévoir.
    assert planning_shopping.shopping(conn, alix, None, date(2026, 11, 30), THURSDAY)["meals"] == []


def test_stock_followed_meal_by_meal(week):
    conn, _, alix, _, ids, meals = week
    view = planning_shopping.shopping(conn, alix, None, THURSDAY, THURSDAY, "dinner")
    assert view["stock"] is True and view["access"] == "write"
    found = items(view)
    status = {name: item["status"] for name, item in found.items()}
    assert status == {"farine": "buy", "lait": "buy", "œufs": "buy", "sucre": "ok", "beurre": "low", "yaourt nature": "buy"}
    # Lait : 25 cl ce soir (il en reste 25), 75 cl vendredi : il en manque 50, dès vendredi.
    milk = found["lait"]
    assert milk["product"]["id"] == ids["milk"] and milk["unit"] == "cl"
    assert milk["quantity"] == 100 and milk["missing"] == 50 and milk["left"] == 0
    assert [u["left"] for u in milk["uses"]] == [25, -50]
    assert milk["first"] == {"day": "2026-12-11", "moment": "dinner"}
    assert found["farine"]["missing"] == 50 and found["œufs"]["missing"] == 5
    # Beurre : 120 g sur 125, il restera 5 g, sous le seuil de 50.
    assert found["beurre"]["left"] == 5 and found["beurre"]["missing"] is None
    # Pas de produit : à acheter tel quel ; le lot périmé avant le repas reste compté.
    assert found["yaourt nature"]["product"] is None and found["yaourt nature"]["missing"] == 1
    assert view["untracked"] == ["sel"]
    # Dans l'ordre où on en a besoin : ce soir d'abord.
    assert view["items"][0]["first"]["day"] == "2026-12-10"
    # Rien n'est retiré du stock.
    assert stock_quantity(conn, ids["milk"]) == 50


def stock_quantity(conn, product_id):
    return conn.execute("SELECT sum(quantity) AS q FROM stock_lots WHERE product_id = ?", (product_id,)).fetchone()["q"]


def test_skipped_meal_leaves_the_count(week):
    conn, _, alix, _, _, meals = week
    view = planning_shopping.shopping(conn, alix, None, THURSDAY, THURSDAY, "dinner", [meals["crepes"]])
    assert [m["counted"] for m in view["meals"]] == [True, False]
    status = {name: item["status"] for name, item in items(view).items()}
    assert status == {"farine": "ok", "lait": "ok", "œufs": "ok", "sucre": "ok", "yaourt nature": "buy"}


def test_raw_list_without_stock(week):
    conn, _, alix, basile, _, _ = week
    for view in (
        planning_shopping.shopping(conn, basile, None, THURSDAY, THURSDAY, "dinner"),
        (users.set_module(conn, alix, "stock", False), planning_shopping.shopping(conn, alix, None, THURSDAY, THURSDAY, "dinner"))[1],
    ):
        assert view["stock"] is False and "products" not in view
        found = items(view)
        # Les besoins s'additionnent quand l'unité le permet : 25 cl et 0,75 l.
        assert found["lait"]["quantity"] == 100 and found["lait"]["unit"] == "cl"
        assert found["farine"]["quantity"] == 550
        assert [u["title"] for u in found["farine"]["uses"]] == ["Gâteau au yaourt", "Crêpes"]
        assert all(item["status"] == "buy" for item in view["items"])
        assert view["untracked"] == ["sel"]


def test_without_recipes_or_household(week, tmp_path):
    conn, _, alix, _, _, _ = week
    users.set_module(conn, alix, "recipes", False)
    assert planning_shopping.shopping(conn, alix, None, THURSDAY, THURSDAY)["meals"] == []
    chloe = add_user(conn, "chloe", "Chloé")
    assert planning_shopping.shopping(conn, chloe, None, THURSDAY, THURSDAY)["household"] is None


def test_merge_units():
    assert planning_shopping._merge_unit("g", "kg") == 1000
    assert planning_shopping._merge_unit("cl", "l") == 100
    assert planning_shopping._merge_unit("", "") == 1
    assert planning_shopping._merge_unit("g", "cl") is None
    assert planning_shopping._merge_unit("", "bunch") is None


def test_api_shopping(logged_client):
    client = logged_client
    hid = client.post("/api/households", json={"name": "Maison"}).json()["id"]
    recipe = client.post("/api/recipes", json={"title": "Tarte fine", "servings": 4,
                                               "ingredients": [{"quantity": 2, "unit": "", "name": "pommes"}]}).json()["id"]
    meal = client.post("/api/planning/meals", json={"household_id": hid, "day": "2026-12-11", "moment": "dinner", "recipe_id": recipe}).json()["id"]
    params = {"day": "2026-12-10", "from_moment": "dinner"}
    view = client.get("/api/planning/shopping", params=params).json()
    assert [m["id"] for m in view["meals"]] == [meal]
    assert [i["name"] for i in view["items"]] == ["pommes"]
    skipped = client.get("/api/planning/shopping", params={**params, "skip": str(meal)}).json()
    assert skipped["items"] == [] and skipped["meals"][0]["counted"] is False
    assert client.get("/api/planning/shopping", params={**params, "skip": "x"}).status_code == 422
    assert client.get("/api/planning/shopping", params={**params, "from_moment": "brunch"}).status_code == 422


def test_api_day_and_start_are_read_apart(logged_client):
    """« day » (jour de l'appareil) et « start » (semaine affichée) sont deux paramètres distincts."""
    client = logged_client
    client.post("/api/households", json={"name": "Maison"})
    assert client.get("/api/planning", params={"day": "2026-12-10"}).json()["today"] == "2026-12-10"
    week = client.get("/api/planning", params={"day": "2026-12-10", "start": "2026-11-02"}).json()
    assert (week["today"], week["start"]) == ("2026-12-10", "2026-11-02")
    shopping = client.get("/api/planning/shopping", params={"day": "2026-12-10", "start": "2026-12-17"}).json()
    assert shopping["start"] == "2026-12-14"
