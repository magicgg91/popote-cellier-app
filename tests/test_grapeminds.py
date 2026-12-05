"""GrapeMinds : clé personnelle chiffrée, quota recalé, une requête par référence de vin,
reprise entre millésimes, champs appliqués sans écraser. Service simulé ; données inventées."""

import json

import httpx
import pytest

from app import cellar, grapeminds, households
from app.db import connect, migrate
from app.grapeminds import GrapeMindsError
from app.sealing import Sealer
from tests.conftest import add_user

SEALER = Sealer(b"k" * 32)
KEY = "gm-essai-0000000000004321"

WINE = {
    "id": 42, "lwin": "1234567", "display_name": "Les Terres d'Essai", "color": "red", "type": "wine", "sub_type": "still",
    "residual_sugar": "sec", "producer": {"id": 10, "name": "Domaine Imaginaire", "display_name": "Domaine Imaginaire"},
    "region": {"id": 5, "name": "Côtes Fictives", "country": "FR", "language": "fr"},
    "grapes": [{"id": 1, "name": "Syrah"}, {"id": 2, "name": "Grenache"}],
    "description": {"text": "Court.", "text_long": "Un rouge inventé, ample et frais.", "language": "fr"},
    "pairing": {"text": "Gibier.", "language": "fr"},
    "tasting_notes": {"text": "Fruits noirs.", "language": "fr"},
    "flavor_profile": {"sweetness": 1, "acidity": 3, "tannins": 4, "alcohol": 3, "body": 4, "finish": 4},
}


class Fake:
    """Faux GrapeMinds : répond selon le chemin, compte comme le vrai service."""

    def __init__(self):
        self.calls = []
        self.used = 10
        self.period = {"from": 2024, "to": 2032, "statement": "À boire de 2024 à 2032.", "young": "", "ripe": "", "storage": ""}
        self.status = {}

    def __call__(self, url, params=None, headers=None, timeout=None):
        path = url.removeprefix(grapeminds.BASE_URL)
        self.calls.append((path, params, headers["Authorization"]))
        request = httpx.Request("GET", url)
        status = self.status.get(path.split("/")[1] if path.count("/") > 1 else path, 200)
        if status in (401, 429, 500):
            extra = {"Retry-After": "12"} if status == 429 else {}
            return httpx.Response(status, json={"message": "non"}, headers=extra, request=request)
        self.used += 1
        counter = {"X-Monthly-Used": str(self.used), "X-Monthly-Limit": "250", "X-Monthly-Remaining": str(250 - self.used)}
        if path == "/ping":
            body = {"message": "API authentication successful", "authenticated_as": {"user_name": "Personne Inventée"}}
        elif path == "/wines/search":
            body = {"data": [{"id": 42, "display_name": "Les Terres d'Essai", "color": "red", "producer_display_name": "Domaine Imaginaire"}]}
        elif path == "/wines/42":
            body = {"data": WINE}
        elif path.startswith("/drinking-periods/"):
            if self.period is None:
                return httpx.Response(404, json={"generating": True}, headers=counter, request=request)
            body = self.period
        else:
            return httpx.Response(404, json={"generating": False}, headers=counter, request=request)
        return httpx.Response(200, json=body, headers=counter, request=request)


@pytest.fixture
def fake(monkeypatch):
    service = Fake()
    monkeypatch.setattr(grapeminds.httpx, "get", service)
    grapeminds._calls.clear()
    return service


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    return conn


@pytest.fixture
def home(conn):
    people = {name: add_user(conn, name.lower(), name) for name in ("Alix", "Basile")}
    hid = households.create(conn, people["Alix"], "Chez nous")
    households.request_join(conn, hid, people["Basile"])
    households.accept(conn, hid, people["Alix"], people["Basile"], {"stock": "read", "cellar": "write"})
    return hid, people


def code(action):
    with pytest.raises(GrapeMindsError) as error:
        action()
    return error.value.code


def test_key_is_personal_and_sealed(conn, home, fake):
    _, p = home
    assert grapeminds.key_status(conn, p["Alix"]) == {"set": False}
    status = grapeminds.save_key(conn, SEALER, p["Alix"], f"  {KEY} ")
    assert status["set"] and status["hint"] == "4321" and status["remaining"] == 250
    stored = conn.execute("SELECT * FROM user_api_keys").fetchone()
    assert KEY not in json.dumps(dict(stored))
    # Liée au compte : recopiée sur un autre compte, elle ne s'ouvre pas.
    conn.execute(
        "INSERT INTO user_api_keys (user_id, service, sealed, hint, fingerprint) VALUES (?, 'grapeminds', ?, ?, ?)",
        (p["Basile"], stored["sealed"], stored["hint"], stored["fingerprint"]),
    )
    assert code(lambda: grapeminds.check_key(conn, SEALER, p["Basile"])) == "grapeminds_key_unreadable"
    # Tester : /ping, le compteur suit celui de GrapeMinds ; le nom du compte n'est pas gardé.
    checked = grapeminds.check_key(conn, SEALER, p["Alix"])
    assert checked["used"] == 11 and checked["checked_at"] and "Inventée" not in json.dumps(checked)
    assert fake.calls[-1] == ("/ping", None, f"Bearer {KEY}")
    assert code(lambda: grapeminds.save_key(conn, SEALER, p["Alix"], "court")) == "grapeminds_key_invalid"
    assert grapeminds.delete_key(conn, p["Alix"]) == {"set": False}
    assert code(lambda: grapeminds.check_key(conn, SEALER, p["Alix"])) == "grapeminds_no_key"


def test_one_lookup_per_reference(conn, home, fake):
    hid, p = home
    grapeminds.save_key(conn, SEALER, p["Alix"], KEY)
    found = grapeminds.search(conn, SEALER, p["Alix"], hid, "Domaine Imaginaire", "Les Terres d'Essai")
    assert found["candidates"] == [{"id": 42, "name": "Les Terres d'Essai", "producer": "Domaine Imaginaire", "color": "red"}]
    fetched = grapeminds.fetch(conn, SEALER, p["Alix"], hid, "Domaine Imaginaire", "Les Terres d'Essai", 42)
    data = fetched["reference"]["data"]
    assert data["grapes"] == ["Syrah", "Grenache"] and data["country"] == "France" and data["description"] == "Un rouge inventé, ample et frais."
    assert data["period"]["from"] == 2024 and fetched["reference"]["enriched_by"] == "Alix"
    assert [c[0] for c in fake.calls] == ["/wines/search", "/wines/42", "/drinking-periods/42"]
    # Déjà connue du foyer (accents et majuscules ignorés) : plus aucune requête, même pour Basile sans clé.
    again = grapeminds.search(conn, SEALER, p["Basile"], hid, "domaine imaginaire", "LES TERRES D'ESSAI")
    assert again["reference"]["grapeminds_id"] == 42 and len(fake.calls) == 3
    assert grapeminds.key_status(conn, p["Alix"])["used"] == 13


def test_generating_period_and_quota(conn, home, fake):
    hid, p = home
    grapeminds.save_key(conn, SEALER, p["Alix"], KEY)
    fake.period = None
    fetched = grapeminds.fetch(conn, SEALER, p["Alix"], hid, "Domaine Imaginaire", "Les Terres d'Essai", 42)
    assert fetched["generating"] is True and fetched["reference"]["data"]["period"] is None
    fake.period = {"from": 5, "to": 15, "statement": "Garde."}
    again = grapeminds.fetch_period(conn, SEALER, p["Alix"], hid, "Domaine Imaginaire", "Les Terres d'Essai")
    assert again["reference"]["data"]["period"]["to"] == 15
    # Quota : refus propre quand les requêtes restantes ne suffisent pas.
    fake.used = 249
    grapeminds.check_key(conn, SEALER, p["Alix"])
    assert grapeminds.key_status(conn, p["Alix"])["remaining"] == 0
    assert code(lambda: grapeminds.search(conn, SEALER, p["Alix"], hid, "Autre Domaine", "Autre Vin")) == "grapeminds_quota"


def test_errors_are_not_counted(conn, home, fake):
    hid, p = home
    grapeminds.save_key(conn, SEALER, p["Alix"], KEY)
    fake.status = {"wines": 429}
    with pytest.raises(GrapeMindsError) as error:
        grapeminds.search(conn, SEALER, p["Alix"], hid, "Domaine Imaginaire", "Les Terres d'Essai")
    assert error.value.code == "grapeminds_busy" and error.value.retry_after == 12
    fake.status = {"wines": 401}
    assert code(lambda: grapeminds.search(conn, SEALER, p["Alix"], hid, "Domaine Imaginaire", "Les Terres d'Essai")) == "grapeminds_key_rejected"
    fake.status = {"wines": 500}
    assert code(lambda: grapeminds.search(conn, SEALER, p["Alix"], hid, "Domaine Imaginaire", "Les Terres d'Essai")) == "grapeminds_unavailable"
    assert grapeminds.key_status(conn, p["Alix"])["used"] == 0
    assert code(lambda: grapeminds.search(conn, SEALER, p["Alix"], hid, "", "ab")) == "grapeminds_query_short"


def test_window_years():
    assert grapeminds.window_years({"from": 2024, "to": 2035}, 2018) == (2024, 2035)
    assert grapeminds.window_years({"from": 5, "to": 20}, 2020) == (2025, 2040)
    assert grapeminds.window_years({"from": 5, "to": 20}, None) == (None, None)
    assert grapeminds.window_years({"from": 2035, "to": 2024}, 2018) == (None, None)
    assert grapeminds.window_years({"from": 500, "to": 2030}, 2018) == (None, 2030)


def test_apply_never_overwrites_unticked_fields(conn, home, fake):
    hid, p = home
    grapeminds.save_key(conn, SEALER, p["Alix"], KEY)
    first = cellar.create_item(conn, p["Alix"], hid, {"type": "wine", "name": "Les Terres d'Essai", "producer": "Domaine Imaginaire", "vintage": 2019, "region": "Ma région", "details": {}}, [])
    grapeminds.fetch(conn, SEALER, p["Alix"], hid, "Domaine Imaginaire", "Les Terres d'Essai", 42)
    grapeminds.apply(conn, first, p["Alix"], ["grapes", "description", "window", "flavor"])
    item = cellar.item(conn, first, p["Alix"], cellar.date(2026, 12, 5))
    assert item["region"] == "Ma région"
    assert item["details"]["grapes"] == ["Syrah", "Grenache"] and item["details"]["flavor"]["tannins"] == 4
    assert item["drink_from"] == 2024 and item["details"]["window_note"] == "À boire de 2024 à 2032."
    assert item["provenance"]["grapes"]["source"] == "grapeminds"
    assert item["provenance"]["drink_until"] == {**item["provenance"]["drink_until"], "method": "deduced", "confidence": "medium"}
    # Un autre millésime du même vin reprend la référence, sans requête.
    calls = len(fake.calls)
    second = cellar.create_item(conn, p["Basile"], hid, {"type": "wine", "name": "Les Terres d'Essai", "producer": "Domaine Imaginaire", "vintage": 2021}, [])
    grapeminds.apply(conn, second, p["Basile"], ["region", "grapes"])
    assert cellar.item(conn, second, p["Basile"], cellar.date(2026, 12, 5))["region"] == "Côtes Fictives"
    assert len(fake.calls) == calls
    # Une correction de la personne retire la provenance GrapeMinds.
    cellar.update_item(conn, first, p["Alix"], {"name": "Les Terres d'Essai", "producer": "Domaine Imaginaire", "vintage": 2019, "region": "Ma région", "details": {"grapes": ["Syrah"]}})
    assert "grapes" not in cellar.provenance(conn, first)
    assert code(lambda: grapeminds.apply(conn, first, p["Alix"], ["name"])) == "fields_invalid"
