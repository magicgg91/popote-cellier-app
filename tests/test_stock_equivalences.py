"""Équivalences d'un produit (« 1 tasse = 120 g ») : retenues au retrait, appliquées, modifiées. Données inventées."""

import pytest

from app import households, recipes, stock, stock_equivalences, stock_recipe
from app.db import connect, migrate
from app.stock import StockError
from tests.conftest import add_user

PANCAKES = [
    {"quantity": 1, "unit": "cup", "name": "farine"},
    {"quantity": 2, "unit": "", "name": "œufs"},
    {"quantity": 2, "unit": "tbsp", "name": "sucre"},
]


@pytest.fixture
def kitchen(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    alix, basile = add_user(conn, "alix", "Alix"), add_user(conn, "basile", "Basile")
    hid = households.create(conn, alix, "Chez nous")
    households.request_join(conn, hid, basile)
    households.accept(conn, hid, alix, basile, {"stock": "read", "cellar": "none"})
    add = lambda name, unit, quantity: stock.create_product(conn, alix, hid, {"name": name, "unit": unit}, [{"quantity": quantity}])
    ids = {"flour": add("Farine", "g", 1000), "eggs": add("Œufs", "", 6), "sugar": add("Sucre", "g", 50)}
    recipe = recipes.save_recipe(conn, alix, {"title": "Pancakes d'essai", "servings": 4, "ingredients": PANCAKES})
    return conn, hid, alix, basile, ids, recipe


def items(conn, user, recipe, servings=None):
    return {item["name"]: item for item in stock_recipe.check(conn, user, recipe, None, servings)["items"]}


def stock_of(conn, product_id):
    return sum(lot["quantity"] for lot in stock._lots(conn, [product_id])[product_id])


def test_without_equivalence_the_quantity_is_asked(kitchen):
    conn, _, alix, _, _, recipe = kitchen
    flour = items(conn, alix, recipe)["farine"]
    assert flour["needed"] is None and flour["equivalence"] is None and flour["status"] == "ok"


def test_deduct_remembers_the_equivalence(kitchen):
    conn, hid, alix, _, ids, recipe = kitchen
    result = stock_recipe.deduct(conn, alix, hid, [
        {"product_id": ids["flour"], "quantity": 120, "remember": {"unit": "cup", "quantity": 120}},
        {"product_id": ids["eggs"], "quantity": 2},
    ], recipe)
    assert result == {"removed": 2, "remembered": 1}
    assert stock_of(conn, ids["flour"]) == 880
    [eq] = stock.product(conn, ids["flour"], alix, __import__("datetime").date(2026, 12, 8))["equivalences"]
    assert (eq["unit"], eq["quantity"], eq["to_unit"], eq["source"], eq["recipe_title"]) == ("cup", 120, "g", "deduct", "Pancakes d'essai")
    # La fois suivante : calculé seul, et pour 8 personnes, deux tasses.
    flour = items(conn, alix, recipe)["farine"]
    assert flour["needed"] == 120 and flour["equivalence"]["unit"] == "cup" and flour["status"] == "ok"
    assert items(conn, alix, recipe, 8)["farine"]["needed"] == 240


def test_equivalence_serves_its_unit_family_and_the_product_unit(kitchen):
    conn, _, alix, _, ids, recipe = kitchen
    # « 1 c. à café = 4 g » de sucre : 2 c. à soupe = 6 c. à café = 24 g.
    stock_equivalences.save(conn, alix, ids["sugar"], "tsp", 4)
    sugar = items(conn, alix, recipe)["sucre"]
    assert sugar["needed"] == pytest.approx(24) and sugar["status"] == "ok"
    # Le produit passe en kilos : l'équivalence, gardée en grammes, suit.
    stock.update_product(conn, ids["sugar"], alix, {"name": "Sucre", "unit": "kg"})
    assert items(conn, alix, recipe)["sucre"]["needed"] == pytest.approx(0.024)


def test_missing_is_given_back_in_the_recipe_unit(kitchen):
    conn, _, alix, _, ids, recipe = kitchen
    stock_equivalences.save(conn, alix, ids["sugar"], "tbsp", 30)  # 2 c. à soupe = 60 g, il y a 50 g
    sugar = items(conn, alix, recipe)["sucre"]
    assert sugar["status"] == "partial" and sugar["missing"] == pytest.approx(1 / 3)


def test_edit_and_delete_from_the_product(kitchen):
    conn, _, alix, basile, ids, _ = kitchen
    eid = stock_equivalences.save(conn, alix, ids["flour"], "cup", 120, "deduct", "Pancakes d'essai")
    assert stock_equivalences.save(conn, alix, ids["flour"], "cup", 125) == eid  # même unité : remplacée
    stock_equivalences.save(conn, alix, ids["flour"], "tbsp", 10)
    stock_equivalences.update(conn, alix, eid, "cup", 130)
    eqs = {eq["unit"]: eq for eq in stock_equivalences.for_products(conn, [ids["flour"]])[ids["flour"]]}
    assert eqs["cup"]["quantity"] == 130 and eqs["cup"]["source"] == "manual" and eqs["cup"]["recipe_title"] is None
    with pytest.raises(StockError) as error:
        stock_equivalences.update(conn, alix, eid, "tbsp", 10)
    assert error.value.code == "equivalence_exists"
    with pytest.raises(StockError) as error:
        stock_equivalences.delete(conn, basile, eid)
    assert error.value.code == "read_only"
    stock_equivalences.delete(conn, alix, eid)
    assert [eq["unit"] for eq in stock_equivalences.for_products(conn, [ids["flour"]])[ids["flour"]]] == ["tbsp"]
    # Le produit supprimé emporte ses équivalences.
    stock.delete_product(conn, ids["flour"], alix)
    assert conn.execute("SELECT count(*) FROM stock_equivalences").fetchone()[0] == 0


@pytest.mark.parametrize(
    ("unit", "quantity", "code"),
    [("kg", 1, "equivalence_useless"), ("g", 3, "equivalence_useless"), ("tasse", 1, "unit_invalid"), ("cup", 0, "quantity_invalid"), ("cup", -2, "quantity_invalid")],
)
def test_refuses_bad_equivalences(kitchen, unit, quantity, code):
    conn, hid, alix, _, ids, recipe = kitchen
    with pytest.raises(StockError) as error:
        stock_equivalences.save(conn, alix, ids["flour"], unit, quantity)
    assert error.value.code == code
    # Au retrait, une équivalence refusée annule tout le retrait.
    with pytest.raises(StockError):
        stock_recipe.deduct(conn, alix, hid, [
            {"product_id": ids["eggs"], "quantity": 2},
            {"product_id": ids["flour"], "quantity": 120, "remember": {"unit": unit, "quantity": quantity}},
        ], recipe)
    assert stock_of(conn, ids["eggs"]) == 6


def test_eggs_by_weight(kitchen):
    conn, hid, alix, _, _, recipe = kitchen
    # Œufs comptés en grammes dans un autre produit : « 1 œuf = 60 g » (à l'unité).
    eggs_g = stock.create_product(conn, alix, hid, {"name": "Œufs", "unit": "g"}, [{"quantity": 600}])
    stock_recipe.remember(conn, alix, hid, "œufs", eggs_g)
    stock_equivalences.save(conn, alix, eggs_g, "", 60)
    assert items(conn, alix, recipe)["œufs"]["needed"] == 120


def test_api_equivalences(logged_client):
    hid = logged_client.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    logged_client.get("/api/stock")
    pid = logged_client.post("/api/stock/products", json={"household_id": hid, "name": "Farine", "unit": "g", "lots": [{"quantity": 1000}]}).json()["id"]
    rid = logged_client.post("/api/recipes", json={
        "title": "Pancakes d'essai", "servings": 4, "category": "dessert", "tags": [], "source": "", "steps": [],
        "ingredients": [{"quantity": 1, "unit": "cup", "name": "farine"}],
    }).json()["id"]
    assert logged_client.get(f"/api/stock/recipe/{rid}").json()["items"][0]["needed"] is None
    done = logged_client.post("/api/stock/deduct", json={
        "household_id": hid, "recipe_id": rid, "items": [{"product_id": pid, "quantity": 120, "remember": {"unit": "cup", "quantity": 120}}],
    })
    assert done.json() == {"removed": 1, "remembered": 1}
    item = logged_client.get(f"/api/stock/recipe/{rid}").json()["items"][0]
    assert item["needed"] == 120 and item["equivalence"]["unit"] == "cup"
    product = logged_client.get(f"/api/stock/products/{pid}").json()
    [eq] = product["equivalences"]
    assert eq["recipe_title"] == "Pancakes d'essai" and product["quantity"] == 880
    product = logged_client.post(f"/api/stock/products/{pid}/equivalences", json={"unit": "tbsp", "quantity": 10})
    assert product.status_code == 201 and [e["unit"] for e in product.json()["equivalences"]] == ["cup", "tbsp"]
    product = logged_client.put(f"/api/stock/equivalences/{eq['id']}", json={"unit": "cup", "quantity": 125}).json()
    assert product["equivalences"][0]["quantity"] == 125 and product["equivalences"][0]["source"] == "manual"
    assert logged_client.post(f"/api/stock/products/{pid}/equivalences", json={"unit": "kg", "quantity": 1}).status_code == 422
    assert logged_client.delete(f"/api/stock/equivalences/{eq['id']}").json()["equivalences"][0]["unit"] == "tbsp"
    assert logged_client.delete(f"/api/stock/equivalences/{eq['id']}").status_code == 404
