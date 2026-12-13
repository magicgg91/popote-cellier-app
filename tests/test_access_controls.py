"""Contrôles d'accès et garde-fous divers du serveur : partage en lecture seule, export selon
les modules, photos, renouvellement MCP rejoué, archive modifiée, historique d'un autre,
appareil de notification, images et PDF démesurés. Données inventées."""

import io

import pytest
from PIL import Image

from app import cellar, export, households, mcp_auth, notifications, pdf_reader, photos, planning, public_links, recipes, restore, users
from app.api_recipes import can_view_photo
from app.db import connect, migrate
from app.notifications import NotificationError
from app.public_links import LinkError
from tests.conftest import add_user
from tests.test_mcp import client as mcp_client  # noqa: F401
from tests.test_mcp import connect_assistant, mcp_settings  # noqa: F401
from tests.test_notifications import ENDPOINT, device



@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    return conn


@pytest.fixture
def home(conn):
    """Alix propriétaire, Basile en lecture sur la cave, Capucine sans cave, Dorian dehors."""
    people = {name: add_user(conn, name.lower(), name) for name in ("Alix", "Basile", "Capucine", "Dorian")}
    hid = households.create(conn, people["Alix"], "Chez nous")
    for name, level in (("Basile", "read"), ("Capucine", "none")):
        households.request_join(conn, hid, people[name])
        households.accept(conn, hid, people["Alix"], people[name], {"stock": "read", "cellar": level})
    return hid, people


def jpeg(size=(40, 30)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (120, 30, 50)).save(out, "JPEG")
    return out.getvalue()


def code(action):
    with pytest.raises(Exception) as error:
        action()
    return getattr(error.value, "code", str(error.value))


def wine(conn, hid, uid, **fields):
    return cellar.create_item(conn, uid, hid, {"type": "wine", "name": "Clos des Essais", **fields}, [])


def test_read_only_member_cannot_share_a_bottle(conn, home):
    hid, p = home
    item = wine(conn, hid, p["Alix"])
    # Basile voit la bouteille, mais en lecture : il ne publie ni ne retire de lien.
    assert public_links.can_see(conn, p["Basile"], "bottle", item)
    with pytest.raises(LinkError) as error:
        public_links.create(conn, p["Basile"], "bottle", item)
    assert (error.value.code, error.value.status) == ("read_only", 403)
    link, created = public_links.create(conn, p["Alix"], "bottle", item)
    assert created
    with pytest.raises(LinkError) as error:
        public_links.remove(conn, p["Basile"], link["id"])
    assert error.value.code == "read_only"
    # Sans accès à la cave : le lien n'existe pas pour Capucine.
    with pytest.raises(LinkError) as error:
        public_links.remove(conn, p["Capucine"], link["id"])
    assert error.value.code == "not_found"
    public_links.remove(conn, p["Alix"], link["id"])


def test_personal_export_follows_allowed_modules(conn, home, tmp_path):
    _, p = home
    own = households.create(conn, p["Dorian"], "Chez Dorian")
    wine(conn, own, p["Dorian"])
    recipes.save_recipe(conn, p["Dorian"], {"title": "Soupe d'essai", "category": "main", "servings": 2, "ingredients": [], "steps": []})
    full = export.snapshot(conn, tmp_path, p["Dorian"], family=False)
    assert full["cellar"] and full["recipes"]
    # L'administrateur retire la cave et les recettes à Dorian : son export ne les contient plus.
    users.set_allowed(conn, p["Dorian"], "cellar", False)
    users.set_allowed(conn, p["Dorian"], "recipes", False)
    limited = export.snapshot(conn, tmp_path, p["Dorian"], family=False)
    assert "cellar" not in limited and limited["recipes"] == []
    # L'export de toute la famille (administrateur) reste complet.
    assert export.snapshot(conn, tmp_path, p["Alix"], family=True)["cellar"]


def test_photo_access(conn, home, tmp_path):
    hid, p = home
    photo = photos.store(conn, tmp_path, jpeg(), p["Alix"])["id"]
    wine(conn, hid, p["Alix"], photo_id=photo)
    assert can_view_photo(conn, photo, p["Alix"])
    assert can_view_photo(conn, photo, p["Basile"])
    assert not can_view_photo(conn, photo, p["Capucine"])
    assert not can_view_photo(conn, photo, p["Dorian"])
    assert not can_view_photo(conn, "inconnue", p["Alix"])
    # Une photo envoyée mais pas encore rangée n'est visible que de son auteur.
    loose = photos.store(conn, tmp_path, jpeg(), p["Dorian"])["id"]
    assert can_view_photo(conn, loose, p["Dorian"]) and not can_view_photo(conn, loose, p["Alix"])
    # Une photo de recette : visible de qui a les recettes.
    dish = photos.store(conn, tmp_path, jpeg(), p["Alix"])["id"]
    recipes.save_recipe(conn, p["Alix"], {"title": "Plat d'essai", "category": "main", "servings": 2, "photo_id": dish, "ingredients": [], "steps": []})
    assert can_view_photo(conn, dish, p["Dorian"])
    users.set_allowed(conn, p["Dorian"], "recipes", False)
    assert not can_view_photo(conn, dish, p["Dorian"])


def test_photo_route_hides_other_photos(logged_client, settings):
    c = logged_client
    db = connect(settings.db_path)
    other = add_user(db, "dorian", "Dorian")
    photo = photos.store(db, settings.data_dir, jpeg(), other)["id"]
    assert c.get(f"/api/photos/{photo}").status_code == 404
    mine = c.post("/api/photos", content=jpeg(), headers={"Content-Type": "image/jpeg"}).json()["id"]
    assert c.get(f"/api/photos/{mine}").status_code == 200


def test_mcp_refresh_replay_cuts_the_connection(mcp_client):  # noqa: F811
    c = mcp_client
    tokens = connect_assistant(c)
    form = {"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": tokens["client_id"]}
    renewed = c.post("/oauth/token", data=form).json()
    # La copie de l'ancien jeton revient : toute la connexion est retirée.
    assert c.post("/oauth/token", data=form).json()["error"] == "invalid_grant"
    again = c.post("/oauth/token", data={**form, "refresh_token": renewed["refresh_token"]})
    assert again.json()["error"] == "invalid_grant"
    assert c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={"Authorization": f"Bearer {renewed['access_token']}"}).status_code == 401


def test_mcp_resource_and_redirect_port(mcp_client):  # noqa: F811
    assert mcp_auth.resource_ok(None, "https://popote.test")
    assert mcp_auth.resource_ok("https://popote.test/mcp", "https://popote.test")
    assert mcp_auth.resource_ok("https://popote.test/mcp/", "https://popote.test")
    assert not mcp_auth.resource_ok("https://ailleurs.test/mcp", "https://popote.test")
    assert not mcp_auth.resource_ok(["https://popote.test/mcp"], "https://popote.test")
    sites = ("claude.ai",)
    assert mcp_auth.redirect_allowed(sites, "https://claude.ai/api/mcp/auth_callback")
    assert mcp_auth.redirect_allowed(sites, "https://claude.ai:443/api/mcp/auth_callback")
    assert not mcp_auth.redirect_allowed(sites, "https://claude.ai:8443/api/mcp/auth_callback")
    c = mcp_client
    client_id = c.post("/oauth/register", json={"client_name": "Essai", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"], "token_endpoint_auth_method": "none"}).json()["client_id"]
    response = c.get("/oauth/authorize", params={
        "response_type": "code", "client_id": client_id, "redirect_uri": "https://claude.ai/api/mcp/auth_callback", "state": "s",
        "code_challenge": "a" * 43, "code_challenge_method": "S256", "resource": "https://ailleurs.test/mcp",
    }, follow_redirects=False)
    assert response.status_code in (302, 303) and "error=invalid_target" in response.headers["location"]


def test_restored_link_must_be_https():
    assert restore._safe_details({"source_url": "javascript:alert(1)", "nose": "Fruits"}) == {"nose": "Fruits"}
    assert restore._safe_details({"source_url": "https://boutique.exemple.org/a b"}) == {}
    assert restore._safe_details({"source_url": "https://" + "a" * 500}) == {}
    assert restore._safe_details({"source_url": "https://boutique.exemple.org/fiche"}) == {"source_url": "https://boutique.exemple.org/fiche"}
    assert restore._safe_details(None) == {}


def test_unmark_cooked_keeps_the_history_of_someone_else(conn, home):
    hid, p = home
    rid = recipes.save_recipe(conn, p["Alix"], {"title": "Gratin d'essai", "category": "main", "servings": 4, "ingredients": [], "steps": []})
    meal = planning.add(conn, p["Alix"], hid, "2026-12-14", "dinner", recipe_id=rid)
    planning.mark_cooked(conn, meal["id"], p["Alix"], "2026-12-14")
    assert conn.execute("SELECT COUNT(*) FROM recipe_cooked WHERE user_id = ?", (p["Alix"],)).fetchone()[0] == 1
    # Basile annule « cuisiné » : le repas redevient prévu, l'historique d'Alix reste.
    assert planning.unmark_cooked(conn, meal["id"], p["Basile"])["cooked_on"] is None
    assert conn.execute("SELECT COUNT(*) FROM recipe_cooked WHERE user_id = ?", (p["Alix"],)).fetchone()[0] == 1
    planning.mark_cooked(conn, meal["id"], p["Alix"], "2026-12-14")
    planning.unmark_cooked(conn, meal["id"], p["Alix"])
    assert conn.execute("SELECT COUNT(*) FROM recipe_cooked WHERE user_id = ?", (p["Alix"],)).fetchone()[0] == 1


def test_device_of_someone_else_needs_its_keys(conn, home):
    _, p = home
    _, sub = device()
    notifications.subscribe(conn, p["Alix"], ENDPOINT, sub["p256dh"], sub["auth"])
    _, other = device()
    # Connaître l'adresse de l'appareil ne suffit pas pour le prendre.
    with pytest.raises(NotificationError) as error:
        notifications.subscribe(conn, p["Basile"], ENDPOINT, other["p256dh"], other["auth"])
    assert (error.value.code, error.value.status) == ("device_taken", 409)
    assert notifications.settings(conn, p["Alix"])["devices"] == 1


def test_big_images_and_pdf_limits(conn, tmp_path):
    # Une grande photo JPEG est lue à taille réduite et rangée à la taille d'affichage.
    big = photos.store(conn, tmp_path, jpeg((4000, 3000)), None)
    assert max(big["width"], big["height"]) <= photos.SIZES["full"]
    # Un flux compressé qui se déploie au-delà de la limite : refusé, sans tout décompresser.
    assert code(lambda: pdf_reader.read(bomb(pdf_reader.STREAM_LIMIT + 1_000_000))) == "pdf_too_big"
    assert code(lambda: pdf_reader.read(b"%PDF-1.4 broken")) in ("pdf_invalid", "pdf_empty")


def bomb(size: int) -> bytes:
    """PDF d'une page dont le contenu compressé fait quelques dizaines de Ko et se déploie en `size` octets."""
    import zlib

    stream = zlib.compress(b"0" * size, 9)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R >>",
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return out.getvalue()
