"""Garde des appels sortants : adresses publiques seulement, connexion à l'adresse vérifiée."""

import ipaddress

import httpx
import pytest

from app import importer, netguard
from app.db import connect, migrate


@pytest.mark.parametrize("address, public", [
    ("93.184.215.14", True),
    ("10.0.0.8", False),
    ("192.168.1.1", False),
    ("127.0.0.1", False),
    ("169.254.169.254", False),
    ("100.64.0.1", False),
    ("2606:2800:21f:cb07:6820:80da:af6b:8b2c", True),
    ("::1", False),
    ("fd00::1", False),
    ("::ffff:10.0.0.1", False),
    ("::ffff:93.184.215.14", True),
    ("64:ff9b::a00:1", False),          # NAT64 de 10.0.0.1
    ("64:ff9b::5db8:d70e", True),       # NAT64 de 93.184.215.14
    ("2002:a00:1::1", False),           # 6to4 de 10.0.0.1
])
def test_is_public(address, public):
    assert netguard.is_public(ipaddress.ip_address(address)) is public


def test_guard_connects_to_the_checked_address():
    """Le nom n'est résolu qu'une fois : la connexion part vers l'adresse vérifiée, le nom reste pour TLS et Host."""
    answers = iter([["93.184.215.14"], ["10.0.0.8"]])
    seen = []

    def handler(request):
        seen.append((request.url.host, request.headers["host"], request.extensions.get("sni_hostname")))
        return httpx.Response(200, text="ok")

    guard = netguard.GuardedTransport(httpx.MockTransport(handler), frozenset(), resolve=lambda host, port: next(answers), pin=True)
    with httpx.Client(transport=guard) as client:
        assert client.get("https://recettes.example/page").text == "ok"
        # Deuxième réponse du DNS : une adresse locale (rebinding), refusée avant toute connexion.
        with pytest.raises(netguard.Blocked):
            client.get("https://recettes.example/page")
    assert seen == [("93.184.215.14", "recettes.example", "recettes.example")]


def test_allowed_local_names():
    guard = netguard.GuardedTransport(httpx.MockTransport(lambda request: httpx.Response(204)), frozenset({"nas.lan"}), resolve=lambda host, port: ["192.168.1.20"])
    with httpx.Client(transport=guard) as client:
        assert client.get("http://nas.lan/").status_code == 204
        with pytest.raises(netguard.Blocked) as error:
            client.get("http://autre.lan/")
    assert error.value.code == "private"


def test_local_hosts_setting(tmp_path):
    conn = connect(tmp_path / "db.sqlite3")
    migrate(conn)
    assert netguard.load(conn) == []
    assert netguard.save(conn, ["Ollama.Maison.LAN.", " ", "ollama.maison.lan", "listo.lan"]) == ["ollama.maison.lan", "listo.lan"]
    assert netguard.local_hosts() == {"ollama.maison.lan", "listo.lan"}
    for bad in (["http://x.lan"], ["x.lan:8080"], ["a b"], [f"h{i}.lan" for i in range(21)]):
        with pytest.raises(ValueError):
            netguard.save(conn, bad)
    netguard.save(conn, [])
    assert netguard.local_hosts() == frozenset()


def test_admin_local_hosts_api(logged_client):
    assert logged_client.get("/api/admin/local-hosts").json() == {"hosts": [], "max": 20}
    saved = logged_client.put("/api/admin/local-hosts", json={"hosts": ["ollama.lan"]})
    assert saved.json()["hosts"] == ["ollama.lan"]
    bad = logged_client.put("/api/admin/local-hosts", json={"hosts": ["http://x"]})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "local_host_invalid"
    logged_client.put("/api/admin/local-hosts", json={"hosts": []})


def test_import_stops_a_slow_page(monkeypatch):
    """Une page envoyée octet par octet s'arrête au délai total."""
    clock = iter(range(0, 1000, 10))
    monkeypatch.setattr(importer.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(netguard.time, "monotonic", lambda: next(clock))

    def slow(request):
        return httpx.Response(200, headers={"content-type": "text/html"}, stream=httpx.ByteStream(b"<html>" * 10))

    monkeypatch.setattr(importer, "transport", httpx.MockTransport(slow))
    monkeypatch.setattr(importer, "_resolve", lambda host, port: ["93.184.215.14"])
    monkeypatch.setattr(importer, "TOTAL_TIMEOUT", 5)
    with pytest.raises(importer.ImportFailed) as error:
        importer.fetch("https://lent.example/recette", 10_000)
    assert error.value.code == "timeout"
