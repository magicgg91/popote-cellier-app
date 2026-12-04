"""Stock : accès par foyer, produits, lots, alertes, emplacements. Données inventées."""

from datetime import date

import pytest

from app import households, stock
from app.db import connect, migrate
from app.stock import StockError
from tests.conftest import add_user

TODAY = date(2026, 12, 4)


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    return conn


@pytest.fixture
def home(conn):
    """Un foyer : Alix propriétaire, Basile en lecture, Capucine sans accès au stock, Dorian dehors."""
    people = {name: add_user(conn, name.lower(), name) for name in ("Alix", "Basile", "Capucine", "Dorian")}
    hid = households.create(conn, people["Alix"], "Chez nous")
    for name, level in (("Basile", "read"), ("Capucine", "none")):
        households.request_join(conn, hid, people[name])
        households.accept(conn, hid, people["Alix"], people[name], {"stock": level, "cellar": "read"})
    return hid, people


def code(action):
    with pytest.raises(StockError) as error:
        action()
    return error.value.code


def add(conn, hid, uid, name, lots=(), **fields):
    return stock.create_product(conn, uid, hid, {"name": name, **fields}, list(lots))


def test_new_stock_gets_default_locations(conn, home):
    hid, people = home
    view = stock.overview(conn, people["Alix"], None, TODAY)
    assert view["household"] == {"id": hid, "name": "Chez nous", "access": "write"}
    assert [loc["name"] for loc in view["locations"]] == ["Frigo", "Congélateur", "Placard", "Cellier"]
    assert view["products"] == [] and view["counts"] == {"soon": 0, "below": 0, "usual": 0}


def test_default_locations_follow_the_language(conn, home):
    hid, people = home
    view = stock.overview(conn, people["Alix"], None, TODAY, "en")
    assert [loc["name"] for loc in view["locations"]] == ["Fridge", "Freezer", "Cupboard", "Pantry"]
    # Déjà créés : une autre langue ne change plus rien.
    assert [loc["name"] for loc in stock.overview(conn, people["Alix"], None, TODAY, "fr")["locations"]][0] == "Fridge"


def test_access_follows_the_household(conn, home):
    hid, people = home
    pid = add(conn, hid, people["Alix"], "Farine")
    # Lecture : on voit, on ne change rien.
    assert stock.overview(conn, people["Basile"], None, TODAY)["household"]["access"] == "read"
    assert stock.product(conn, pid, people["Basile"], TODAY)["name"] == "Farine"
    assert code(lambda: add(conn, hid, people["Basile"], "Sucre")) == "read_only"
    assert code(lambda: stock.delete_product(conn, pid, people["Basile"])) == "read_only"
    # Sans accès au stock, ou hors du foyer : rien.
    for name in ("Capucine", "Dorian"):
        assert stock.overview(conn, people[name], None, TODAY)["household"] is None
        assert code(lambda: stock.product(conn, pid, people[name], TODAY)) == "not_found"
        assert code(lambda: stock.overview(conn, people[name], hid, TODAY)) == "not_found"


def test_displayed_household_is_remembered(conn, home):
    hid, people = home
    other = households.create(conn, people["Basile"], "Chez Basile")
    # Par défaut, le premier foyer par ordre alphabétique.
    assert stock.current_household(conn, people["Basile"]) == other
    assert [h["name"] for h in stock.overview(conn, people["Basile"], None, TODAY)["households"]] == ["Chez Basile", "Chez nous"]
    assert stock.overview(conn, people["Basile"], hid, TODAY)["household"]["id"] == hid
    assert stock.current_household(conn, people["Basile"]) == hid
    # Un foyer où l'on n'a plus accès au stock n'est plus affiché.
    households.update_member(conn, hid, people["Alix"], people["Basile"], {"stock": "none", "cellar": "read"})
    assert stock.current_household(conn, people["Basile"]) == other


def test_lots_quantity_and_dates(conn, home):
    hid, people = home
    fridge = stock.overview(conn, people["Alix"], None, TODAY)["locations"][0]["id"]
    pid = add(
        conn, hid, people["Alix"], "  Œufs  frais ", location_id=fridge, category="fresh",
        lots=[{"quantity": 6, "use_by": "2026-12-20"}, {"quantity": 4, "use_by": "2026-12-06", "purchased_on": "2026-11-28"}],
    )
    product = stock.product(conn, pid, people["Alix"], TODAY)
    assert product["name"] == "Œufs frais" and product["quantity"] == 10 and product["lots_count"] == 2
    # Le lot qui périme le plus tôt d'abord, et c'est sa date qui s'affiche.
    assert [lot["use_by"] for lot in product["lots"]] == ["2026-12-06", "2026-12-20"]
    assert (product["next_date"], product["next_kind"], product["soon"], product["expired"]) == ("2026-12-06", "use_by", True, False)
    assert stock.product(conn, pid, people["Alix"], date(2026, 12, 7))["expired"] is True

    first = product["lots"][0]["id"]
    stock.update_lot(conn, first, people["Alix"], {"quantity": 2, "use_by": "2026-12-30"})
    assert stock.product(conn, pid, people["Alix"], TODAY)["soon"] is False
    stock.delete_lot(conn, first, people["Alix"])
    stock.add_lot(conn, pid, people["Alix"], {"quantity": 1.5, "best_before": "2026-12-10"})
    product = stock.product(conn, pid, people["Alix"], TODAY)
    assert product["quantity"] == 7.5 and product["next_kind"] == "best_before" and product["soon"] is True


def test_threshold_usual_and_counts(conn, home):
    hid, people = home
    add(conn, hid, people["Alix"], "Lait", unit="l", threshold=2, lots=[{"quantity": 1}])
    add(conn, hid, people["Alix"], "Café", unit="g", usual=True, lots=[{"quantity": 500}])
    add(conn, hid, people["Alix"], "Lessive", usual=True, threshold=1)  # épuisée
    add(conn, hid, people["Alix"], "Yaourts", unit="jar", lots=[{"quantity": 4, "use_by": "2026-12-05"}])
    view = stock.overview(conn, people["Alix"], None, TODAY)
    assert view["counts"] == {"soon": 1, "below": 2, "usual": 2}
    below = {p["name"]: p["below"] for p in view["products"]}
    assert below == {"Café": False, "Lait": True, "Lessive": True, "Yaourts": False}


def test_products_are_listed_by_location(conn, home):
    hid, people = home
    locs = {loc["name"]: loc["id"] for loc in stock.overview(conn, people["Alix"], None, TODAY)["locations"]}
    add(conn, hid, people["Alix"], "Riz", location_id=locs["Placard"])
    add(conn, hid, people["Alix"], "beurre", location_id=locs["Frigo"])
    add(conn, hid, people["Alix"], "Allumettes")
    add(conn, hid, people["Alix"], "Avocat", location_id=locs["Frigo"])
    names = [p["name"] for p in stock.overview(conn, people["Alix"], None, TODAY)["products"]]
    assert names == ["Avocat", "beurre", "Riz", "Allumettes"]


def test_values_are_checked(conn, home):
    hid, people = home
    other = households.create(conn, people["Dorian"], "Ailleurs")
    elsewhere = stock.add_location(conn, other, people["Dorian"], "Garage")
    for fields, expected in (
        ({"name": " "}, "name_invalid"),
        ({"name": "Riz", "unit": "barrel"}, "unit_invalid"),
        ({"name": "Riz", "category": "toys"}, "category_invalid"),
        ({"name": "Riz", "threshold": 0}, "threshold_invalid"),
        ({"name": "Riz", "location_id": elsewhere}, "location_invalid"),
    ):
        assert code(lambda: stock.create_product(conn, people["Alix"], hid, fields, [])) == expected
    for lot, expected in (({"quantity": 0}, "quantity_invalid"), ({"quantity": 1, "use_by": "31/12/2026"}, "date_invalid")):
        assert code(lambda: stock.create_product(conn, people["Alix"], hid, {"name": "Riz"}, [lot])) == expected
    assert conn.execute("SELECT COUNT(*) FROM stock_products").fetchone()[0] == 0


def test_update_and_delete_product(conn, home):
    hid, people = home
    pid = add(conn, hid, people["Alix"], "Farine", lots=[{"quantity": 1}])
    stock.update_product(conn, pid, people["Alix"], {"name": "Farine T55", "unit": "kg", "brand": "Moulin", "usual": True})
    product = stock.product(conn, pid, people["Alix"], TODAY)
    assert (product["name"], product["unit"], product["brand"], product["usual"]) == ("Farine T55", "kg", "Moulin", True)
    stock.delete_product(conn, pid, people["Alix"])
    assert conn.execute("SELECT COUNT(*) FROM stock_lots").fetchone()[0] == 0


def test_locations(conn, home):
    hid, people = home
    stock.ensure_locations(conn, hid)
    cave = stock.add_location(conn, hid, people["Alix"], "Bar du salon")
    assert code(lambda: stock.add_location(conn, hid, people["Alix"], "frigo")) == "location_taken"
    assert code(lambda: stock.add_location(conn, hid, people["Basile"], "Garage")) == "read_only"
    stock.rename_location(conn, cave, people["Alix"], "Garage")
    pid = add(conn, hid, people["Alix"], "Bières", location_id=cave)
    stock.delete_location(conn, cave, people["Alix"])
    assert stock.product(conn, pid, people["Alix"], TODAY)["location_id"] is None
    # Plus d'emplacement mais un produit : pas de retour des emplacements de départ.
    for loc in stock.locations(conn, hid):
        stock.delete_location(conn, loc["id"], people["Alix"])
    assert stock.overview(conn, people["Alix"], None, TODAY)["locations"] == []


def test_household_deletion_removes_its_stock(conn, home):
    hid, people = home
    add(conn, hid, people["Alix"], "Farine", lots=[{"quantity": 1}])
    households.delete(conn, hid, people["Alix"])
    for table in ("stock_products", "stock_lots", "stock_locations"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


# --- API


def test_api_stock(logged_client):
    assert logged_client.get("/api/stock").json()["household"] is None
    hid = logged_client.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    view = logged_client.get("/api/stock?day=2026-12-04").json()
    fridge = view["locations"][0]["id"]
    created = logged_client.post("/api/stock/products", json={
        "household_id": hid, "name": "Yaourts", "unit": "jar", "location_id": fridge,
        "lots": [{"quantity": 4, "use_by": "2026-12-06"}],
    })
    assert created.status_code == 201
    pid = created.json()["id"]
    assert logged_client.get("/api/stock?day=2026-12-04").json()["counts"]["soon"] == 1
    lot = created.json()["lots"][0]["id"]
    assert logged_client.put(f"/api/stock/lots/{lot}", json={"quantity": 2}).json()["quantity"] == 2
    bad = logged_client.post(f"/api/stock/products/{pid}/lots", json={"quantity": -1})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "quantity_invalid"
    assert logged_client.get("/api/stock?day=4-12-2026").status_code == 422
    locations = logged_client.post("/api/stock/locations", json={"household_id": hid, "name": "Cave"}).json()
    assert locations["locations"][-1]["name"] == "Cave"
    assert logged_client.delete(f"/api/stock/products/{pid}").status_code == 204
    assert logged_client.get(f"/api/stock/products/{pid}").status_code == 404


def test_search(conn, home):
    """Recherche globale : nom ou marque, sans accents, chaque mot ; foyer affiché seulement."""
    hid, people = home
    add(conn, hid, people["Alix"], "Crème fraîche", brand="Laiterie du Val", lots=[{"quantity": 1, "use_by": "2026-12-05"}])
    add(conn, hid, people["Alix"], "Lait demi-écrémé", unit="l", threshold=2, lots=[{"quantity": 1}])
    add(conn, hid, people["Alix"], "Farine 100%", unit="kg")
    other = households.create(conn, people["Dorian"], "Ailleurs")
    add(conn, other, people["Dorian"], "Crème dessert")
    found = stock.search(conn, people["Basile"], "creme fraiche", TODAY, 5)
    assert found["household"] == {"id": hid, "name": "Chez nous"}
    assert [p["name"] for p in found["items"]] == ["Crème fraîche"] and found["total"] == 1
    assert found["items"][0]["soon"] is True and found["items"][0]["quantity"] == 1
    assert [p["name"] for p in stock.search(conn, people["Alix"], "LAIT", TODAY, 5)["items"]] == ["Crème fraîche", "Lait demi-écrémé"]
    assert [p["name"] for p in stock.search(conn, people["Alix"], "lait val", TODAY, 5)["items"]] == ["Crème fraîche"]
    assert stock.search(conn, people["Alix"], "lait", TODAY, 1)["total"] == 2
    assert len(stock.search(conn, people["Alix"], "lait", TODAY, 1)["items"]) == 1
    # « % » et « _ » sont cherchés tels quels.
    assert [p["name"] for p in stock.search(conn, people["Alix"], "%", TODAY, 5)["items"]] == ["Farine 100%"]
    assert stock.search(conn, people["Alix"], "_", TODAY, 5)["total"] == 0
    assert stock.search(conn, people["Alix"], "  ", TODAY, 5) == {"household": None, "items": [], "total": 0}
    # Sans accès au stock : rien.
    assert stock.search(conn, people["Capucine"], "creme", TODAY, 5)["total"] == 0
    assert [p["name"] for p in stock.search(conn, people["Dorian"], "creme", TODAY, 5)["items"]] == ["Crème dessert"]


def test_api_search(logged_client):
    assert logged_client.get("/api/stock/search?q=yaourt").json() == {"household": None, "items": [], "total": 0}
    hid = logged_client.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    for name in ("Yaourts nature", "Yaourts aux fruits"):
        logged_client.post("/api/stock/products", json={"household_id": hid, "name": name})
    found = logged_client.get("/api/stock/search?q=yaourt&limit=1").json()
    assert found["total"] == 2 and [p["name"] for p in found["items"]] == ["Yaourts aux fruits"]
    assert logged_client.get("/api/stock/search?q=yaourt&limit=0").status_code == 422
