"""Notifications : calcul selon les modules, lecture, réglages, résumé du téléphone (Web Push)."""

import json
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app import cellar, households, keys, listo, notifications, stock, users, webpush
from app.db import connect, migrate
from app.notifications import NotificationError
from app.sealing import Sealer
from app.webpush import PushError, b64url, unb64url
from tests.conftest import add_user, make_settings

# Midi à Paris (10 h UTC) le 6 décembre 2026.
MOMENT = datetime(2026, 12, 6, 10, 0, tzinfo=UTC)
TODAY = date(2026, 12, 6)
ENDPOINT = "https://fcm.googleapis.com/fcm/send/appareil-essai"


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    return conn


@pytest.fixture
def sealer():
    return Sealer(b"k" * 32)


@pytest.fixture
def home(conn):
    """Alix propriétaire du foyer ; Basile y lit le stock mais n'a pas accès à la cave."""
    people = {name: add_user(conn, name.lower(), name) for name in ("Alix", "Basile")}
    hid = households.create(conn, people["Alix"], "Chez nous")
    households.request_join(conn, hid, people["Basile"])
    households.accept(conn, hid, people["Alix"], people["Basile"], {"stock": "read", "cellar": "none"})
    notifications.update_settings(conn, people["Alix"], timezone_name="Europe/Paris")
    return hid, people


def kinds(conn, uid):
    return sorted(item["kind"] for item in notifications.listing(conn, uid, MOMENT)["items"])


def code(action):
    with pytest.raises(NotificationError) as error:
        action()
    return error.value.code


# --- Calcul


def test_stock_below_threshold_comes_and_goes(conn, home):
    hid, p = home
    milk = stock.create_product(conn, p["Alix"], hid, {"name": "Lait", "unit": "l", "threshold": 2}, [{"quantity": 1}])
    stock.create_product(conn, p["Alix"], hid, {"name": "Riz", "unit": "kg", "threshold": 1}, [{"quantity": 3}])
    found = notifications.listing(conn, p["Alix"], MOMENT)
    assert [(i["kind"], i["params"]["name"], i["read"]) for i in found["items"]] == [("stock_low", "Lait", False)]
    assert found["items"][0]["params"] == {"product_id": milk, "name": "Lait", "household": "", "quantity": 1, "threshold": 2, "unit": "l"}
    assert found["unread"] == 1
    # Basile lit le stock du foyer : il est prévenu aussi.
    assert kinds(conn, p["Basile"]) == ["stock_low"]
    # Lait racheté : la notification disparaît ; de nouveau sous le seuil : une nouvelle.
    stock.insert_lot(conn, milk, {"quantity": 2, "purchased_on": None, "use_by": None, "best_before": None})
    assert notifications.listing(conn, p["Alix"], MOMENT)["items"] == []
    conn.execute("DELETE FROM stock_lots WHERE product_id = ?", (milk,))
    assert kinds(conn, p["Alix"]) == ["stock_low"]


def test_use_by_two_days_before(conn, home):
    hid, p = home
    stock.create_product(conn, p["Alix"], hid, {"name": "Yaourt"}, [{"quantity": 4, "use_by": "2026-12-07"}])
    stock.create_product(conn, p["Alix"], hid, {"name": "Crème"}, [{"quantity": 1, "use_by": "2026-12-20"}])
    # Date de préférence (DDM) : jamais signalée.
    stock.create_product(conn, p["Alix"], hid, {"name": "Pâtes"}, [{"quantity": 1, "best_before": "2026-12-06"}])
    found = notifications.listing(conn, p["Alix"], MOMENT)["items"]
    assert [(i["kind"], i["params"]["name"], i["params"]["date"]) for i in found] == [("use_by", "Yaourt", "2026-12-07")]
    assert notifications.text("fr", "use_by", found[0]["params"], TODAY) == "Yaourt : à consommer demain"
    assert notifications.text("en", "use_by", found[0]["params"], TODAY + timedelta(days=2)) == "Yaourt: use-by date passed"
    assert notifications.text("fr", "use_by", {"name": "Œufs", "date": "2026-12-08"}, TODAY) == "Œufs : à consommer d'ici 2 jours"


def test_cellar_window_and_opened_bottles(conn, home):
    hid, p = home
    bottle = [{}]
    cellar.create_item(conn, p["Alix"], hid, {"type": "wine", "name": "Trop Tard", "vintage": 2015, "details": {"drink_until": 2025}}, bottle)
    cellar.create_item(conn, p["Alix"], hid, {"type": "wine", "name": "Fin Proche", "details": {"drink_until": 2027}}, bottle)
    cellar.create_item(conn, p["Alix"], hid, {"type": "wine", "name": "À Point", "details": {"drink_until": 2035}}, bottle)
    rum = cellar.create_item(conn, p["Alix"], hid, {"type": "rum", "name": "Rhum Essai"}, bottle)
    opened = cellar.item(conn, rum, p["Alix"], TODAY)["bottles"][0]["id"]
    cellar.open_bottle(conn, opened, p["Alix"], date(2025, 6, 1))
    found = {i["params"]["name"]: i for i in notifications.listing(conn, p["Alix"], MOMENT)["items"]}
    assert set(found) == {"Trop Tard 2015", "Fin Proche"}
    assert notifications.text("fr", "cellar_drink", found["Fin Proche"]["params"], TODAY) == "Fin Proche : à boire avant fin 2027"
    assert notifications.text("fr", "cellar_drink", found["Trop Tard 2015"]["params"], TODAY) == "Trop Tard 2015 : fin de garde passée (2025)"
    # Pas d'accès à la cave : rien sur la cave.
    assert kinds(conn, p["Basile"]) == []
    # Bouteilles entamées depuis longtemps : sur demande seulement (un spiritueux : plus d'un an).
    notifications.update_settings(conn, p["Alix"], {"cellar_opened": True})
    opened_found = [i for i in notifications.listing(conn, p["Alix"], MOMENT)["items"] if i["kind"] == "cellar_opened"]
    assert [i["params"]["name"] for i in opened_found] == ["Rhum Essai"]
    assert notifications.text("fr", "cellar_opened", opened_found[0]["params"], TODAY) == "Rhum Essai : entamée depuis 553 jours"
    # Type caché dans les réglages de la cave : plus signalé.
    cellar.update_settings(conn, p["Alix"], hidden_types=["rum"])
    assert "cellar_opened" not in kinds(conn, p["Alix"])


def test_wine_opened_five_days(conn, home):
    hid, p = home
    item = cellar.create_item(conn, p["Alix"], hid, {"type": "wine", "name": "Ouvert"}, [{}, {}])
    first, second = (b["id"] for b in cellar.item(conn, item, p["Alix"], TODAY)["bottles"])
    notifications.update_settings(conn, p["Alix"], {"cellar_opened": True})
    cellar.open_bottle(conn, first, p["Alix"], TODAY - timedelta(days=4))
    assert kinds(conn, p["Alix"]) == []
    cellar.open_bottle(conn, second, p["Alix"], TODAY - timedelta(days=5))
    assert kinds(conn, p["Alix"]) == ["cellar_opened"]


def test_modules_and_choices(conn, home):
    hid, p = home
    stock.create_product(conn, p["Alix"], hid, {"name": "Lait", "threshold": 2}, [])
    cellar.create_item(conn, p["Alix"], hid, {"type": "wine", "name": "Fin Proche", "details": {"drink_until": 2026}}, [{}])
    assert kinds(conn, p["Alix"]) == ["cellar_drink", "stock_low"]
    # Module Stock désactivé : plus rien sur le stock, et le type n'est plus proposé.
    users.set_module(conn, p["Alix"], "stock", False)
    assert kinds(conn, p["Alix"]) == ["cellar_drink"]
    assert notifications.settings(conn, p["Alix"])["available"]["stock_low"] is False
    users.set_module(conn, p["Alix"], "stock", True)
    # Type décoché par la personne.
    notifications.update_settings(conn, p["Alix"], {"cellar_drink": False})
    assert kinds(conn, p["Alix"]) == ["stock_low"]


def test_listo_waiting(conn, home, monkeypatch):
    hid, p = home
    monkeypatch.setattr(users, "listo_status", lambda conn, user_id: "connected")
    listo.enqueue(conn, p["Alix"], [{"name": "Lait", "quantity": "", "list_id": ""}])
    # En attente depuis moins d'une heure : rien encore.
    assert kinds(conn, p["Alix"]) == []
    later = datetime.now(UTC) + timedelta(hours=2)
    found = notifications.listing(conn, p["Alix"], later)["items"]
    assert [(i["kind"], i["params"]["count"]) for i in found] == [("listo_waiting", 1)]
    assert notifications.text("fr", "listo_waiting", found[0]["params"], TODAY) == "Listo ne répond pas : 1 envoi en attente"


def test_several_households_are_named(conn, home):
    hid, p = home
    other = households.create(conn, p["Alix"], "Chalet")
    stock.create_product(conn, p["Alix"], other, {"name": "Bois", "threshold": 3}, [])
    assert notifications.listing(conn, p["Alix"], MOMENT)["items"][0]["params"]["household"] == "Chalet"


# --- Lecture et réglages


def test_read_and_old_read_hidden(conn, home):
    hid, p = home
    stock.create_product(conn, p["Alix"], hid, {"name": "Lait", "threshold": 2}, [])
    stock.create_product(conn, p["Alix"], hid, {"name": "Beurre", "threshold": 1}, [])
    items = notifications.listing(conn, p["Alix"], MOMENT)["items"]
    assert notifications.mark_read(conn, p["Alix"], [items[0]["id"]], MOMENT) == {"unread": 1}
    # Les notifications d'une autre personne ne bougent pas.
    notifications.mark_read(conn, p["Basile"], [items[1]["id"]], MOMENT)
    assert notifications.unread(conn, p["Alix"]) == 1
    assert notifications.mark_read(conn, p["Alix"], moment=MOMENT) == {"unread": 0}
    assert notifications.count(conn, p["Alix"], MOMENT) == {"unread": 0}
    # Lue depuis plus de 30 jours : cachée, sans revenir comme nouvelle.
    later = MOMENT + timedelta(days=31)
    assert notifications.listing(conn, p["Alix"], later) == {"items": [], "unread": 0}


def test_settings(conn, home):
    hid, p = home
    found = notifications.settings(conn, p["Basile"])
    assert found["kinds"] == {
        "stock_low": True, "use_by": True, "cellar_drink": True, "cellar_opened": False, "listo_waiting": True, "meal_news": True, "meal_reminder": True,
    }
    assert found["available"] == {
        "stock_low": True, "use_by": True, "cellar_drink": True, "cellar_opened": True, "listo_waiting": False, "meal_news": True, "meal_reminder": True,
    }
    assert (found["digest_hour"], found["timezone"], found["devices"]) == (8, "", 0)
    changed = notifications.update_settings(conn, p["Basile"], {"use_by": False}, 19, "America/Montreal")
    assert (changed["kinds"]["use_by"], changed["digest_hour"], changed["timezone"]) == (False, 19, "America/Montreal")
    assert code(lambda: notifications.update_settings(conn, p["Basile"], {"other": True})) == "kind_invalid"
    assert code(lambda: notifications.update_settings(conn, p["Basile"], digest_hour=24)) == "hour_invalid"
    assert code(lambda: notifications.update_settings(conn, p["Basile"], timezone_name="Lune/Base")) == "timezone_invalid"


# --- Web Push


def device():
    """Appareil d'essai : sa clé privée (pour lire les messages reçus) et son abonnement."""
    private = ec.generate_private_key(ec.SECP256R1())
    public = private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    secret = b"secret-essai-16o"
    return private, {"endpoint": ENDPOINT, "p256dh": b64url(public), "auth": b64url(secret)}


def decrypt(body: bytes, private, auth: str) -> dict:
    """Ce que fait le navigateur à la réception (RFC 8291)."""
    salt, size, length = body[:16], int.from_bytes(body[16:20], "big"), body[20]
    sender_bytes, data = body[21:21 + length], body[21 + length:]
    assert size == 4096
    receiver_bytes = private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender_bytes))
    ikm = HKDF(hashes.SHA256(), 32, unb64url(auth), b"WebPush: info\x00" + receiver_bytes + sender_bytes).derive(shared)
    key = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    plain = AESGCM(key).decrypt(nonce, data, None)
    assert plain.endswith(b"\x02")
    return json.loads(plain[:-1])


def test_encryption_matches_rfc_8291_example():
    # Exemple publié dans la RFC 8291, annexe A (valeurs publiques, sans rapport avec une installation).
    sender = ec.derive_private_key(int.from_bytes(unb64url("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    body = webpush.encrypt(
        unb64url("V2hlbiBJIGdyb3cgdXAsIEkgd2FudCB0byBiZSBhIHdhdGVybWVsb24"),
        "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
        "BTBZMqHH6r4Tts7J_aSIgg", salt=unb64url("DGv6ra1nlYgDCS1FRnbzlw"), sender=sender,
    )
    assert b64url(body) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6c"
        "VPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
    )


def test_vapid_signature(conn, sealer):
    pem = keys.vapid_key(conn, sealer)
    assert keys.vapid_key(conn, sealer) == pem
    # La clé est en base, chiffrée : jamais en clair.
    stored = conn.execute("SELECT value FROM app_settings WHERE key = 'vapid_private_key'").fetchone()["value"]
    assert "PRIVATE KEY" not in stored
    header = webpush.vapid_header(pem, ENDPOINT + "?x=1", "https://popote.test", now=1_800_000_000)
    token, key = header.removeprefix("vapid t=").split(", k=")
    assert key == webpush.public_key(pem) and len(unb64url(key)) == 65
    head, claims, signature = token.split(".")
    assert json.loads(unb64url(claims)) == {"aud": "https://fcm.googleapis.com", "exp": 1_800_043_200, "sub": "https://popote.test"}
    raw = unb64url(signature)
    der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64url(key))
    public.verify(der, f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))


def test_subscription_is_checked(conn, home):
    hid, p = home
    _, sub = device()
    for endpoint in ("http://fcm.googleapis.com/x", "https://exemple.test/push", "https://fcm.googleapis.com.exemple.test/x", "https://fcm.googleapis.com:8443/x"):
        assert code(lambda: notifications.subscribe(conn, p["Alix"], endpoint, sub["p256dh"], sub["auth"])) == "endpoint_invalid"
    assert code(lambda: notifications.subscribe(conn, p["Alix"], ENDPOINT, "abc", sub["auth"])) == "keys_invalid"
    assert code(lambda: notifications.subscribe(conn, p["Alix"], ENDPOINT, sub["p256dh"], "abc")) == "keys_invalid"
    assert notifications.subscribe(conn, p["Alix"], "https://web.push.apple.com/abc", sub["p256dh"], sub["auth"])["devices"] == 1
    # Le même appareil passé à Basile (autre compte sur le téléphone) : il quitte Alix.
    notifications.subscribe(conn, p["Basile"], "https://web.push.apple.com/abc", sub["p256dh"], sub["auth"])
    assert notifications.settings(conn, p["Alix"])["devices"] == 0
    assert notifications.unsubscribe(conn, p["Basile"], "https://web.push.apple.com/abc")["devices"] == 0


class FakePush:
    def __init__(self):
        self.received = []
        self.status = 201

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.received.append(request)
        return httpx.Response(self.status)


@pytest.fixture
def push(monkeypatch):
    server = FakePush()
    monkeypatch.setattr(webpush, "transport", httpx.MockTransport(server.handle))
    return server


def test_daily_digest(conn, home, sealer, tmp_path, push):
    hid, p = home
    settings = make_settings(tmp_path, POPOTE_PUBLIC_URL="https://popote.test")
    private, sub = device()
    notifications.subscribe(conn, p["Alix"], **sub)
    stock.create_product(conn, p["Alix"], hid, {"name": "Lait", "threshold": 2}, [])
    for name in ("Yaourt", "Crème", "Beurre"):
        stock.create_product(conn, p["Alix"], hid, {"name": name}, [{"quantity": 1, "use_by": "2026-12-07"}])
    # 7 h à Paris : trop tôt (8 h par défaut).
    assert notifications.send_digests(conn, sealer, settings, MOMENT - timedelta(hours=4)) == 0
    assert notifications.send_digests(conn, sealer, settings, MOMENT) == 1
    request = push.received[0]
    assert str(request.url) == ENDPOINT
    assert request.headers["content-encoding"] == "aes128gcm" and request.headers["ttl"] == "86400"
    assert request.headers["authorization"].startswith("vapid t=")
    message = decrypt(request.content, private, sub["auth"])
    assert message["title"] == "4 choses à voir aujourd'hui"
    assert message["body"].split("\n") == ["Lait : sous le seuil", "Yaourt : à consommer demain", "Crème : à consommer demain", "et 1 autre"]
    assert message["url"] == "/#/notifications"
    # Une fois par jour, et rien de déjà envoyé : le lendemain, seulement le nouveau.
    assert notifications.send_digests(conn, sealer, settings, MOMENT + timedelta(hours=2)) == 0
    assert notifications.send_digests(conn, sealer, settings, MOMENT + timedelta(days=1)) == 0
    stock.create_product(conn, p["Alix"], hid, {"name": "Sel", "threshold": 1}, [])
    assert notifications.send_digests(conn, sealer, settings, MOMENT + timedelta(days=2)) == 1
    assert decrypt(push.received[-1].content, private, sub["auth"])["title"] == "1 chose à voir aujourd'hui"
    # Résumé dans la langue de la personne.
    users.update_settings(conn, p["Alix"], {"language": "en"})
    stock.create_product(conn, p["Alix"], hid, {"name": "Thé", "threshold": 1}, [])
    notifications.send_digests(conn, sealer, settings, MOMENT + timedelta(days=3))
    assert decrypt(push.received[-1].content, private, sub["auth"])["body"] == "Thé: below the minimum"


def test_gone_device_is_removed(conn, home, sealer, tmp_path, push):
    hid, p = home
    settings = make_settings(tmp_path)
    _, sub = device()
    notifications.subscribe(conn, p["Alix"], **sub)
    stock.create_product(conn, p["Alix"], hid, {"name": "Lait", "threshold": 2}, [])
    push.status = 410
    notifications.send_digests(conn, sealer, settings, MOMENT)
    assert notifications.settings(conn, p["Alix"])["devices"] == 0


def test_unreachable_service_is_retried(conn, home, sealer, tmp_path, monkeypatch):
    hid, p = home
    settings = make_settings(tmp_path)
    _, sub = device()
    notifications.subscribe(conn, p["Alix"], **sub)
    stock.create_product(conn, p["Alix"], hid, {"name": "Lait", "threshold": 2}, [])

    def down(request):
        raise httpx.ConnectError("hors ligne")

    monkeypatch.setattr(webpush, "transport", httpx.MockTransport(down))
    assert notifications.send_digests(conn, sealer, settings, MOMENT) == 0
    assert conn.execute("SELECT failures FROM push_subscriptions").fetchone()[0] == 1
    # Le service répond de nouveau : le résumé part au passage suivant.
    server = FakePush()
    monkeypatch.setattr(webpush, "transport", httpx.MockTransport(server.handle))
    assert notifications.send_digests(conn, sealer, settings, MOMENT + timedelta(minutes=5)) == 1


def test_send_refuses_unknown_service(conn, sealer):
    _, sub = device()
    with pytest.raises(PushError):
        webpush.send(keys.vapid_key(conn, sealer), "https://popote.test", {**sub, "endpoint": "https://exemple.test/x"}, {"title": "x"})


# --- API


def test_api(logged_client, push):
    client = logged_client
    assert client.get("/api/notifications").json() == {"items": [], "unread": 0}
    assert client.get("/api/notifications/count").json() == {"unread": 0}
    found = client.get("/api/notifications/settings").json()
    assert len(unb64url(found["push_key"])) == 65 and found["devices"] == 0
    changed = client.put("/api/notifications/settings", json={"kinds": {"cellar_opened": True}, "digest_hour": 7, "timezone": "Europe/Paris"}).json()
    assert changed["kinds"]["cellar_opened"] is True and changed["digest_hour"] == 7
    assert client.put("/api/notifications/settings", json={"digest_hour": 30}).json()["detail"] == {"code": "hour_invalid"}
    assert client.post("/api/notifications/test").status_code == 409
    private, sub = device()
    body = {"endpoint": sub["endpoint"], "expirationTime": None, "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}}
    assert client.post("/api/notifications/devices", json=body).json()["devices"] == 1
    assert client.post("/api/notifications/devices", json={**body, "endpoint": "https://exemple.test/x"}).status_code == 422
    assert client.post("/api/notifications/test").json() == {"reached": 1}
    assert decrypt(push.received[-1].content, private, sub["auth"])["body"] == "Les notifications arrivent bien sur cet appareil."
    assert client.post("/api/notifications/read", json={}).json() == {"unread": 0}
    assert client.post("/api/notifications/devices/remove", json={"endpoint": sub["endpoint"]}).json()["devices"] == 0
    client.post("/auth/logout")
    assert client.get("/api/notifications").status_code == 401


def test_beer_best_before(conn, home):
    """Bière : prévenue 30 jours avant sa date limite, la bouteille la plus pressée d'abord."""
    hid, p = home
    cellar.create_item(conn, p["Alix"], hid, {"type": "beer", "name": "Blonde d'essai"}, [{"best_before": "2026-12-16"}, {"best_before": "2027-03-01"}])
    cellar.create_item(conn, p["Alix"], hid, {"type": "beer", "name": "Brune d'essai"}, [{"best_before": "2027-02-01"}])
    found = [i for i in notifications.listing(conn, p["Alix"], MOMENT)["items"] if i["kind"] == "cellar_drink"]
    assert [(i["params"]["name"], i["params"]["date"]) for i in found] == [("Blonde d'essai", "2026-12-16")]
    assert notifications.text("fr", "cellar_drink", found[0]["params"], TODAY) == "Blonde d'essai : à boire d'ici 10 jours"
    assert notifications.text("en", "cellar_drink", {**found[0]["params"], "date": "2026-12-01"}, TODAY) == "Blonde d'essai: best-before date passed"
