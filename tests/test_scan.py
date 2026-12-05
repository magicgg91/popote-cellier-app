"""Scan : code-barres, lecture sur Open Food Facts, provenance. Données et codes inventés."""

import io
import json
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from PIL import Image

from app import households, importer, openfoodfacts, photos, stock
from app.db import connect, migrate
from app.stock import StockError
from tests.conftest import add_user

TODAY = date(2026, 12, 4)
# Codes inventés (préfixe 2 : usage interne), clé de contrôle juste.
JAM, TEA, UNKNOWN = "2000000000015", "2000000000022", "2000000000039"
OFF = "/api/v2/product/{}.json"
IMAGE = "https://images.openfoodfacts.org/images/products/200/000/000/0015/front_fr.3.400.jpg"


def png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), (180, 40, 60)).save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture
def off(monkeypatch):
    """Faux Open Food Facts : une confiture connue, un thé sans photo, le reste inconnu."""
    seen: list[httpx.Request] = []
    products = {
        JAM: {"product_name_fr": "Confiture  de fraises", "product_name": "Strawberry jam", "brands": "Les Vergers d'Ici, Groupe Fictif",
              "quantity": "370 g", "image_front_url": IMAGE},
        TEA: {"product_name": "Thé vert", "quantity": "20 x 2 g", "product_quantity": "40", "product_quantity_unit": "g"},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        url = str(request.url)
        if url == IMAGE:
            return httpx.Response(200, content=png(), headers={"content-type": "image/png"})
        for code, product in products.items():
            if request.url.host == "world.openfoodfacts.org" and request.url.path == OFF.format(code):
                return httpx.Response(200, json={"code": code, "status": 1, "product": product})
        return httpx.Response(404, json={"code": "", "status": 0, "status_verbose": "product not found"})

    monkeypatch.setattr(importer, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(importer, "_resolve", lambda host, port: ["93.184.215.14"])
    return seen


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    return conn


def test_barcode_check_digit():
    assert openfoodfacts.valid_barcode(JAM) and openfoodfacts.valid_barcode("20000011")
    for bad in ("2000000000016", "200000000001", "abcdefghijklm", "２０００００００００００１５", ""):
        assert not openfoodfacts.valid_barcode(bad)


@pytest.mark.parametrize(
    ("product", "expected"),
    [
        ({"quantity": "370 g"}, (370, "g")),
        ({"quantity": "1,5 L"}, (1.5, "l")),
        ({"quantity": "75cl"}, (75, "cl")),
        ({"quantity": "6 x 125 g", "product_quantity": 750, "product_quantity_unit": "g"}, (750, "g")),
        ({"quantity": "6 x 125 g"}, None),
        ({"quantity": "12 sachets"}, None),
    ],
)
def test_package_size(product, expected):
    assert openfoodfacts.package(product) == expected


def test_lookup_reads_name_brand_and_size(off):
    found = openfoodfacts.lookup(JAM)
    assert found["fields"] == {"name": "Confiture de fraises", "brand": "Les Vergers d'Ici", "unit": "g", "quantity": 370, "photo_url": IMAGE}
    assert found["provenance"] == {"name": "high", "brand": "high", "unit": "medium"}
    # L'application se nomme auprès d'Open Food Facts ; seul le code part.
    assert off[0].headers["user-agent"].startswith("PopoteCellier/")
    assert openfoodfacts.lookup(UNKNOWN) is None


def test_name_in_the_person_s_language(off):
    # Anglais : le nom anglais ; sans lui, le nom principal du produit, puis le français.
    assert openfoodfacts.lookup(JAM, "en")["fields"]["name"] == "Strawberry jam"
    assert "product_name_en" in off[-1].url.params["fields"].split(",")
    assert openfoodfacts.draft({"product_name_fr": "Thé vert", "product_name": "Green tea"}, "fr")["fields"]["name"] == "Thé vert"
    assert openfoodfacts.draft({"product_name_fr": "Thé vert", "product_name_en": "Green tea"}, "en")["fields"]["name"] == "Green tea"
    assert openfoodfacts.draft({"product_name_fr": "Thé vert", "product_name_de": "Grüner Tee"}, "en")["fields"]["name"] == "Thé vert"
    # Langue inconnue : comme le français.
    assert openfoodfacts.draft({"product_name_fr": "Thé vert", "product_name": "Green tea"}, "xx")["fields"]["name"] == "Thé vert"


def test_api_barcode_follows_the_account_language(logged_client, off):
    hid = logged_client.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    url = f"/api/stock/barcode/{JAM}?household={hid}"
    # Réglage « Automatique » : la langue du navigateur.
    assert logged_client.get(url, headers={"accept-language": "en-GB,en;q=0.9"}).json()["fields"]["name"] == "Strawberry jam"
    assert logged_client.get(url).json()["fields"]["name"] == "Confiture de fraises"
    logged_client.patch("/api/me/settings", json={"language": "fr"})
    assert logged_client.get(url, headers={"accept-language": "en"}).json()["fields"]["name"] == "Confiture de fraises"


def test_lookup_unavailable(monkeypatch):
    def down(request):
        raise httpx.ConnectError("hors ligne")

    monkeypatch.setattr(importer, "transport", httpx.MockTransport(down))
    monkeypatch.setattr(importer, "_resolve", lambda host, port: ["93.184.215.14"])
    with pytest.raises(openfoodfacts.Unavailable):
        openfoodfacts.lookup(JAM)


def test_barcode_is_unique_in_a_household(conn):
    alix = add_user(conn, "alix", "Alix")
    home = households.create(conn, alix, "Chez nous")
    other = households.create(conn, alix, "Au chalet")
    stock.create_product(conn, alix, home, {"name": "Confiture", "barcode": JAM}, [])
    with pytest.raises(StockError) as error:
        stock.create_product(conn, alix, home, {"name": "Autre confiture", "barcode": JAM}, [])
    assert (error.value.code, error.value.status) == ("barcode_taken", 409)
    # Le même produit peut exister dans un autre foyer.
    assert stock.create_product(conn, alix, other, {"name": "Confiture", "barcode": JAM}, [])
    assert stock.find_by_barcode(conn, home, JAM) is not None and stock.find_by_barcode(conn, home, TEA) is None
    with pytest.raises(StockError) as error:
        stock.create_product(conn, alix, home, {"name": "Thé", "barcode": "2000000000016"}, [])
    assert error.value.code == "barcode_invalid"


def test_provenance_disappears_when_changed(conn):
    alix = add_user(conn, "alix", "Alix")
    home = households.create(conn, alix, "Chez nous")
    pid = stock.create_product(
        conn, alix, home, {"name": "Confiture de fraises", "brand": "Les Vergers d'Ici", "unit": "g", "barcode": JAM},
        [{"quantity": 370}], {"name": "high", "brand": "high", "unit": "medium", "photo": "high"},
    )
    product = stock.product(conn, pid, alix, TODAY)
    # Pas de photo enregistrée : pas de provenance pour elle.
    assert set(product["provenance"]) == {"name", "brand", "unit"}
    assert product["provenance"]["unit"]["source"] == "openfoodfacts" and product["provenance"]["unit"]["confidence"] == "medium"
    fields = {k: product[k] for k in ("name", "brand", "unit", "barcode", "category", "location_id", "threshold", "usual", "photo_id")}
    stock.update_product(conn, pid, alix, {**fields, "brand": "Maison"})
    assert set(stock.product(conn, pid, alix, TODAY)["provenance"]) == {"name", "unit"}


def test_stock_photos_are_kept(conn, tmp_path):
    alix = add_user(conn, "alix", "Alix")
    home = households.create(conn, alix, "Chez nous")
    kept = photos.store(conn, tmp_path, png(), alix)["id"]
    lost = photos.store(conn, tmp_path, png(), alix)["id"]
    stock.create_product(conn, alix, home, {"name": "Confiture", "photo_id": kept}, [])
    later = datetime.now(timezone.utc) + timedelta(days=30)
    assert photos.collect_garbage(conn, tmp_path, later) == [lost]
    with pytest.raises(StockError) as error:
        stock.create_product(conn, alix, home, {"name": "Thé", "photo_id": lost}, [])
    assert error.value.code == "photo_invalid"


# --- API


def test_api_barcode(logged_client, off):
    hid = logged_client.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    url = f"/api/stock/barcode/{{}}?household={hid}"

    found = logged_client.get(url.format(JAM)).json()
    assert found["found"] is True and found["product_id"] is None
    assert found["fields"]["name"] == "Confiture de fraises" and found["fields"]["photo_id"]
    assert found["origin"] == {"name": "high", "brand": "high", "unit": "medium", "photo": "high"}
    # La photo est servie comme les autres.
    assert logged_client.get(f"/api/photos/{found['fields']['photo_id']}").status_code == 200

    created = logged_client.post("/api/stock/products", json={
        "household_id": hid, **{k: found["fields"][k] for k in ("name", "brand", "unit", "photo_id")},
        "barcode": JAM, "origin": found["origin"], "lots": [{"quantity": found["fields"]["quantity"]}],
    }).json()
    assert set(created["provenance"]) == {"name", "brand", "unit", "photo"} and created["barcode"] == JAM

    # Déjà en stock : le scan renvoie au produit, sans interroger Open Food Facts.
    calls = len(off)
    assert logged_client.get(url.format(JAM)).json() == {"barcode": JAM, "product_id": created["id"]}
    assert len(off) == calls

    assert logged_client.get(url.format(TEA)).json()["fields"] == {"name": "Thé vert", "unit": "g", "quantity": 40, "photo_id": None}
    assert logged_client.get(url.format(UNKNOWN)).json() == {"barcode": UNKNOWN, "product_id": None, "found": False}
    bad = logged_client.get(url.format("2000000000016"))
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "barcode_invalid"
    assert logged_client.get(f"/api/stock/barcode/{JAM}?household={hid + 1}").status_code == 404
    origin = logged_client.post("/api/stock/products", json={"household_id": hid, "name": "Thé", "origin": {"price": "high"}})
    assert origin.status_code == 422


def test_api_barcode_needs_write_access(client, settings, off):
    conn = connect(settings.db_path)
    owner = add_user(conn, "alix", "Alix")
    hid = households.create(conn, owner, "Chez Alix")
    conn.close()
    # La personne connectée par la session de test n'est pas dans le foyer.
    client.get("/auth/login", follow_redirects=False)
    assert client.get(f"/api/stock/barcode/{JAM}?household={hid}").status_code == 404


def test_export_keeps_only_visible_stock_photos(conn, tmp_path):
    from app import export

    alix, basile = add_user(conn, "alix", "Alix"), add_user(conn, "basile", "Basile")
    home = households.create(conn, alix, "Chez Alix")
    photo = photos.store(conn, tmp_path, png(), alix)["id"]
    stock.create_product(conn, alix, home, {"name": "Confiture", "photo_id": photo, "barcode": JAM}, [])
    mine = export.snapshot(conn, tmp_path, alix, family=False)
    assert [p["id"] for p in mine["photos"]] == [photo]
    assert mine["stock"][0]["products"][0]["barcode"] == JAM
    # Basile n'est pas dans le foyer : ni ce stock ni sa photo dans son export.
    assert export.snapshot(conn, tmp_path, basile, family=False)["photos"] == []
    assert [p["id"] for p in export.snapshot(conn, tmp_path, basile, family=True)["photos"]] == [photo]
