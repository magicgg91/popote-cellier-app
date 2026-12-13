"""Saisie rapide du stock : lecture, rapprochement, ajout. Données inventées."""

from datetime import date

import pytest

from app import households, stock, stock_quick
from app.db import connect, migrate
from app.stock import StockError
from tests.conftest import add_user


@pytest.fixture
def home(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    alix, basile = add_user(conn, "alix", "Alix"), add_user(conn, "basile", "Basile")
    hid = households.create(conn, alix, "Chez nous")
    households.request_join(conn, hid, basile)
    households.accept(conn, hid, alix, basile, {"stock": "read", "cellar": "none"})
    stock.ensure_locations(conn, hid)
    loc = {place["name"]: place["id"] for place in stock.locations(conn, hid)}
    add = lambda name, unit="", lots=(), **more: stock.create_product(conn, alix, hid, {"name": name, "unit": unit, **more}, list(lots))
    ids = {
        "eggs": add("Œufs", lots=[{"quantity": 10}], location_id=loc["Frigo"]),
        "flour": add("Farine de blé T55", "kg", [{"quantity": 1.5}], location_id=loc["Placard"]),
        "milk": add("Lait demi-écrémé", "l", [{"quantity": 1}], location_id=loc["Frigo"]),
        "butter": add("Beurre doux", "g", [{"quantity": 250}]),
        "salted": add("Beurre salé", "g"),
        "pasta": add("Pâtes", "packet", [{"quantity": 2}]),
    }
    return conn, hid, alix, basile, ids, loc


def test_split_keeps_decimal_commas():
    assert stock_quick.split("6 œufs, 1 kg farine\n2 L lait ; poireaux,1,5 kg pommes") == ["6 œufs", "1 kg farine", "2 L lait", "poireaux", "1,5 kg pommes"]
    assert stock_quick.split(" ,\n - ") == []


def test_names_match_existing_products():
    rows = [{"id": 1, "name": "Œufs"}, {"id": 2, "name": "Farine de blé T55"}, {"id": 3, "name": "Farine de seigle"}, {"id": 4, "name": "Riz"}]
    ids = lambda name: [row["id"] for row in stock_quick.candidates(rows, name)]
    assert ids("oeuf") == [1] and ids("ŒUFS") == [1]
    assert ids("farine") == [2, 3] and ids("farine de blé t55") == [2]
    assert ids("riz") == [4] and ids("ri") == [] and ids("…") == []


@pytest.mark.parametrize(
    ("quantity", "typed", "target", "expected"),
    [(500, "g", "kg", 0.5), (2, "l", "ml", 2000), (33, "cl", "l", 0.33), (2, "bunch", "", 2), (1, "kg", "", None), (1, "packet", "g", None), (2, "jar", "jar", 2)],
)
def test_convert(quantity, typed, target, expected):
    assert stock_quick.convert(quantity, typed, target) == expected


def test_preview(home):
    conn, hid, alix, _, ids, _ = home
    view = stock_quick.preview(conn, alix, hid, "6 œufs, 1 kg farine\n2 L lait\npoireaux\n500 g de beurre\n1 kg pâtes\n2 bottes de radis\n1 c. à soupe de sel")
    items = {item["raw"]: item for item in view["items"]}
    eggs = items["6 œufs"]
    assert eggs["product_id"] == ids["eggs"] and eggs["choices"][0] == {"id": ids["eggs"], "name": "Œufs", "location": "Frigo", "unit": "", "before": 10, "quantity": 6}
    assert items["1 kg farine"]["product_id"] == ids["flour"] and items["1 kg farine"]["choices"][0]["quantity"] == 1
    assert items["2 L lait"]["choices"][0]["quantity"] == 2
    leeks = items["poireaux"]
    assert (leeks["product_id"], leeks["choices"], leeks["name"], leeks["new"]) == (None, [], "Poireaux", {"quantity": 1, "unit": ""})
    # Deux beurres : la personne choisit ; chacun avec sa quantité convertie.
    butter = items["500 g de beurre"]
    assert butter["product_id"] is None and [(c["name"], c["quantity"]) for c in butter["choices"]] == [("Beurre doux", 500), ("Beurre salé", 500)]
    # Unités qui ne se convertissent pas : pas de quantité pour ce produit.
    assert items["1 kg pâtes"]["choices"][0]["quantity"] is None
    assert items["2 bottes de radis"]["new"] == {"quantity": 2, "unit": ""}
    assert items["1 c. à soupe de sel"]["new"] is None
    assert [loc["name"] for loc in view["locations"]][:2] == ["Frigo", "Congélateur"]
    # L'aperçu n'écrit rien.
    assert conn.execute("SELECT COUNT(*) FROM stock_lots").fetchone()[0] == 5


def test_apply(home):
    conn, hid, alix, _, ids, loc = home
    result = stock_quick.apply(conn, alix, hid, [
        {"product_id": ids["eggs"], "quantity": 6},
        {"product_id": ids["flour"], "quantity": 1},
        {"name": "Poireaux", "quantity": 3, "unit": "", "location_id": loc["Frigo"]},
    ], "2026-12-04")
    assert result == {"added": 2, "created": 1}
    eggs = stock.product(conn, ids["eggs"], alix, date(2026, 12, 4))
    assert eggs["quantity"] == 16 and any(lot["purchased_on"] == "2026-12-04" for lot in eggs["lots"])
    leeks = conn.execute("SELECT id, location_id FROM stock_products WHERE name = 'Poireaux'").fetchone()
    assert leeks["location_id"] == loc["Frigo"]


def test_apply_is_all_or_nothing(home):
    conn, hid, alix, basile, ids, _ = home
    other = households.create(conn, basile, "Ailleurs")
    elsewhere = stock.create_product(conn, basile, other, {"name": "Sel"}, [])
    before = conn.execute("SELECT COUNT(*) FROM stock_lots").fetchone()[0]
    for items, expected in (
        ([{"product_id": ids["eggs"], "quantity": 6}, {"product_id": elsewhere, "quantity": 1}], "not_found"),
        ([{"product_id": ids["eggs"], "quantity": 6}, {"name": "", "quantity": 1}], "name_invalid"),
        ([{"product_id": ids["eggs"], "quantity": 0}], "quantity_invalid"),
        ([{"name": "Riz", "quantity": 1, "unit": "botte"}], "unit_invalid"),
        ([], "nothing_to_add"),
    ):
        with pytest.raises(StockError) as error:
            stock_quick.apply(conn, alix, hid, items, "2026-12-04")
        assert error.value.code == expected
    assert conn.execute("SELECT COUNT(*) FROM stock_lots").fetchone()[0] == before
    # En lecture seule, ni aperçu ni ajout.
    for action in (lambda: stock_quick.preview(conn, basile, hid, "6 œufs"), lambda: stock_quick.apply(conn, basile, hid, [{"product_id": ids["eggs"], "quantity": 1}], "2026-12-04")):
        with pytest.raises(StockError) as error:
            action()
        assert error.value.code == "read_only"


def test_api_quick(logged_client):
    hid = logged_client.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    logged_client.get("/api/stock")
    preview = logged_client.post("/api/stock/quick/preview", json={"household_id": hid, "text": "6 œufs, 1 kg farine"}).json()
    assert [item["name"] for item in preview["items"]] == ["Œufs", "Farine"]
    items = [{"name": item["name"], **item["new"]} for item in preview["items"]]
    added = logged_client.post("/api/stock/quick?day=2026-12-04", json={"household_id": hid, "items": items})
    assert added.json() == {"added": 0, "created": 2}
    again = logged_client.post("/api/stock/quick/preview", json={"household_id": hid, "text": "6 oeufs"}).json()["items"][0]
    assert again["choices"][0]["before"] == 6 and again["product_id"] is not None
    too_long = logged_client.post("/api/stock/quick/preview", json={"household_id": hid, "text": "x" * 5000})
    assert too_long.status_code == 422
