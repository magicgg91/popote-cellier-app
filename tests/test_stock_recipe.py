"""Recette face au stock : ce qui manque, associations retenues, retrait après cuisson. Données inventées."""

from datetime import date

import pytest

from app import households, recipes, stock, stock_recipe
from app.db import connect, migrate
from app.stock import StockError
from tests.conftest import add_user

TART = [
    {"quantity": 3, "unit": "", "name": "poireaux"},
    {"quantity": 250, "unit": "g", "name": "farine"},
    {"quantity": 3, "unit": "", "name": "œufs"},
    {"quantity": 100, "unit": "g", "name": "gruyère râpé"},
    {"quantity": 20, "unit": "cl", "name": "crème fraîche"},
    {"quantity": 200, "unit": "g", "name": "lardons"},
    {"quantity": 10, "unit": "cl", "name": "lait"},
    {"quantity": None, "unit": "", "name": "sel et poivre"},
]


@pytest.fixture
def kitchen(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    alix, basile = add_user(conn, "alix", "Alix"), add_user(conn, "basile", "Basile")
    hid = households.create(conn, alix, "Chez nous")
    households.request_join(conn, hid, basile)
    households.accept(conn, hid, alix, basile, {"stock": "read", "cellar": "none"})
    add = lambda name, unit="", lots=(): stock.create_product(conn, alix, hid, {"name": name, "unit": unit}, list(lots))
    ids = {
        "leeks": add("Poireaux", lots=[{"quantity": 4}]),
        "flour": add("Farine de blé T55", "kg", [{"quantity": 1, "best_before": "2027-06-01"}, {"quantity": 0.5, "best_before": "2027-03-01"}]),
        "eggs": add("Œufs", lots=[{"quantity": 6, "use_by": "2026-12-20"}, {"quantity": 4, "use_by": "2026-12-08"}]),
        "cheese": add("Gruyère", "g", [{"quantity": 50}]),
        "milk": add("Lait demi-écrémé", "l", [{"quantity": 1}]),
        "cream": add("Crème fraîche", "cl"),
    }
    recipe = recipes.save_recipe(conn, alix, {"title": "Tarte aux poireaux", "servings": 6, "ingredients": TART})
    return conn, hid, alix, basile, ids, recipe


def by_name(view):
    return {item["name"]: item for item in view["items"]}


def test_check_against_stock(kitchen):
    conn, hid, alix, _, ids, recipe = kitchen
    view = stock_recipe.check(conn, alix, recipe, None, None)
    assert view["household"]["id"] == hid and view["servings"] == 6
    items = by_name(view)
    statuses = {name: item["status"] for name, item in items.items()}
    assert statuses == {
        "poireaux": "ok", "farine": "ok", "œufs": "ok", "gruyère râpé": "partial",
        "crème fraîche": "missing", "lardons": "missing", "lait": "ok", "sel et poivre": "untracked",
    }
    # « farine » : la Farine de blé T55, 250 g comptés en kilos.
    assert items["farine"]["product"]["id"] == ids["flour"] and items["farine"]["needed"] == 0.25
    # Gruyère râpé : 50 g sur 100 g, il en manque 50 g.
    assert items["gruyère râpé"]["product"]["id"] == ids["cheese"] and items["gruyère râpé"]["missing"] == 50
    # Crème fraîche connue mais épuisée ; lardons inconnus.
    assert items["crème fraîche"]["product"]["id"] == ids["cream"] and items["lardons"]["product"] is None
    # Le lot qui périme d'abord vient en premier.
    assert items["œufs"]["product"]["lots"][0]["use_by"] == "2026-12-08"


def test_servings_scale_the_needs(kitchen):
    conn, _, alix, _, _, recipe = kitchen
    items = by_name(stock_recipe.check(conn, alix, recipe, None, 12))
    assert items["poireaux"]["quantity"] == 6 and items["poireaux"]["status"] == "partial" and items["poireaux"]["missing"] == 2
    assert items["farine"]["needed"] == 0.5


def test_remembered_links(kitchen):
    conn, hid, alix, basile, ids, recipe = kitchen
    stock_recipe.remember(conn, alix, hid, "Lardons", ids["cheese"])
    stock_recipe.remember(conn, alix, hid, "Lait", None)
    items = by_name(stock_recipe.check(conn, alix, recipe, None, None))
    assert items["lardons"]["product"]["id"] == ids["cheese"] and items["lardons"]["remembered"]
    assert items["lait"]["status"] == "untracked" and items["lait"]["product"] is None
    stock_recipe.forget(conn, alix, hid, "lait")
    assert by_name(stock_recipe.check(conn, alix, recipe, None, None))["lait"]["status"] == "ok"
    # Produit supprimé : l'association part avec lui.
    stock.delete_product(conn, ids["cheese"], alix)
    assert by_name(stock_recipe.check(conn, alix, recipe, None, None))["lardons"]["remembered"] is False
    # Lecture seule : on voit, on ne retient rien.
    assert stock_recipe.check(conn, basile, recipe, hid, None)["household"]["access"] == "read"
    with pytest.raises(StockError) as error:
        stock_recipe.remember(conn, basile, hid, "Lait", None)
    assert error.value.code == "read_only"


def test_deduct_takes_earliest_lots_first(kitchen):
    conn, hid, alix, _, ids, _ = kitchen
    result = stock_recipe.deduct(conn, alix, hid, [
        {"product_id": ids["eggs"], "quantity": 5},
        {"product_id": ids["flour"], "quantity": 0.25},
        {"product_id": ids["cheese"], "quantity": 100},
    ])
    assert result == {"removed": 3, "remembered": 0}
    lots = lambda pid: [(lot["quantity"], lot["use_by"] or lot["best_before"]) for lot in stock._lots(conn, [pid])[pid]]
    # Lot du 8 décembre vidé (4), puis 1 pris sur celui du 20.
    assert lots(ids["eggs"]) == [(5, "2026-12-20")]
    assert lots(ids["flour"]) == [(0.25, "2027-03-01"), (1, "2027-06-01")]
    # Plus que le stock : tout part.
    assert lots(ids["cheese"]) == []


def test_deduct_refuses_bad_items(kitchen):
    conn, hid, alix, basile, ids, _ = kitchen
    other = households.create(conn, basile, "Ailleurs")
    elsewhere = stock.create_product(conn, basile, other, {"name": "Sel"}, [{"quantity": 1}])
    before = conn.execute("SELECT SUM(quantity) FROM stock_lots").fetchone()[0]
    for items, expected in (
        ([{"product_id": ids["eggs"], "quantity": 1}, {"product_id": elsewhere, "quantity": 1}], "not_found"),
        ([{"product_id": ids["eggs"], "quantity": 0}], "quantity_invalid"),
        ([], "nothing_to_remove"),
    ):
        with pytest.raises(StockError) as error:
            stock_recipe.deduct(conn, alix, hid, items)
        assert error.value.code == expected
    with pytest.raises(StockError) as error:
        stock_recipe.deduct(conn, basile, hid, [{"product_id": ids["eggs"], "quantity": 1}])
    assert error.value.code == "read_only"
    assert conn.execute("SELECT SUM(quantity) FROM stock_lots").fetchone()[0] == before


def test_api_recipe_stock(logged_client):
    hid = logged_client.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    logged_client.get("/api/stock")
    pid = logged_client.post("/api/stock/products", json={"household_id": hid, "name": "Œufs", "lots": [{"quantity": 6}]}).json()["id"]
    recipe = logged_client.post("/api/recipes", json={
        "title": "Omelette", "servings": 2, "category": "main", "tags": [], "source": "", "steps": [],
        "ingredients": [{"quantity": 4, "unit": "", "name": "oeufs"}, {"quantity": 1, "unit": "", "name": "ciboulette"}],
    })
    assert recipe.status_code == 201, recipe.text
    rid = recipe.json()["id"]
    view = logged_client.get(f"/api/stock/recipe/{rid}?servings=4").json()
    assert [item["status"] for item in view["items"]] == ["partial", "missing"]
    assert logged_client.put("/api/stock/links", json={"household_id": hid, "ingredient": "ciboulette"}).status_code == 204
    assert logged_client.get(f"/api/stock/recipe/{rid}").json()["items"][1]["status"] == "untracked"
    assert logged_client.post("/api/stock/deduct", json={"household_id": hid, "items": [{"product_id": pid, "quantity": 4}]}).json() == {"removed": 1, "remembered": 0}
    assert logged_client.get(f"/api/stock/products/{pid}").json()["quantity"] == 2
    assert logged_client.get("/api/stock/recipe/999").status_code == 404


@pytest.mark.parametrize(
    ("name", "unit", "basic"),
    [
        ("Sel", "", True), ("sel et poivre", "", True), ("huile d'olive", "tbsp", True), ("Eau tiède", "", True),
        ("sel", "g", False), ("eau", "cl", False), ("poivron", "", False), ("huile de truffe", "", False),
    ],
)
def test_basic_foods(name, unit, basic):
    assert stock_recipe.is_basic(name, unit) is basic


def test_basic_food_counts_as_there_unless_measured(kitchen):
    conn, _, alix, _, _, _ = kitchen
    recipe = recipes.save_recipe(conn, alix, {"title": "Vinaigrette", "servings": 2, "ingredients": [
        {"quantity": 3, "unit": "tbsp", "name": "huile d'olive"}, {"quantity": 50, "unit": "cl", "name": "eau"},
    ]})
    items = by_name(stock_recipe.check(conn, alix, recipe, None, None))
    assert items["huile d'olive"]["status"] == "untracked" and items["huile d'olive"]["basic"]
    assert items["eau"]["status"] == "missing" and not items["eau"]["basic"]


def test_suggestions_with_my_stock(kitchen):
    conn, hid, alix, _, ids, tart = kitchen
    omelette = recipes.save_recipe(conn, alix, {"title": "Omelette", "servings": 2, "ingredients": [
        {"quantity": 3, "unit": "", "name": "œufs"}, {"quantity": 1, "unit": "tbsp", "name": "huile"}, {"quantity": None, "unit": "", "name": "sel"},
    ]})
    crepes = recipes.save_recipe(conn, alix, {"title": "Crêpes", "servings": 4, "ingredients": [
        {"quantity": 250, "unit": "g", "name": "farine"}, {"quantity": 2, "unit": "", "name": "œufs"},
        {"quantity": 50, "unit": "cl", "name": "lait"}, {"quantity": 50, "unit": "g", "name": "sucre"},
    ]})
    recipes.save_recipe(conn, alix, {"title": "Gratin", "servings": 4, "ingredients": [{"quantity": 1, "unit": "kg", "name": "pommes de terre"}]})
    found = stock_recipe.suggest(conn, alix, None, date(2026, 12, 6))
    assert found["household"]["id"] == hid
    # Les œufs périment le 8 : ils sont « à utiliser bientôt », et l'omelette passe devant.
    assert found["soon"] == [{"id": ids["eggs"], "name": "Œufs", "date": "2026-12-08"}]
    assert [(r["id"], r["uses"], r["missing"]) for r in found["ready"]] == [(omelette, ["Œufs"], [])]
    assert [(r["id"], r["missing"]) for r in found["almost"]] == [(crepes, ["sucre"])]
    # La tarte (3 manquants) et le gratin (rien en stock) ne sont pas proposés.
    assert tart not in [r["id"] for r in found["ready"] + found["almost"]] and found["total"] == 2


def test_suggestions_api_and_tile(logged_client):
    c = logged_client
    hid = c.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    c.post("/api/stock/products", json={"household_id": hid, "name": "Œufs", "lots": [{"quantity": 6}]})
    rid = c.post("/api/recipes", json={"title": "Œufs durs", "servings": 2, "ingredients": [{"quantity": 4, "name": "œufs"}, {"name": "sel"}]}).json()["id"]
    found = c.get("/api/stock/suggestions").json()
    assert [r["id"] for r in found["ready"]] == [rid]
    tile = c.get("/api/home").json()["data"]["stock_recipes"]
    assert tile["ready"] == 1 and tile["items"][0]["title"] == "Œufs durs"
