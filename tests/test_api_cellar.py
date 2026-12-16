"""API de la cave : routes, lecture d'étiquette, code-barres, réglages de lecture (admin),
tuiles, export. Données inventées ; modèles et Open Food Facts simulés."""

import io
import json
import zipfile

import httpx
from PIL import Image

from app import importer, openfoodfacts, sources, vision
from app.db import connect

KEY = "sk-ant-essai-0000000000009876"


def household(client, name="Chez nous"):
    return client.post("/api/households", json={"name": name}).json()["id"]


def jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 60), (120, 30, 50)).save(out, "JPEG")
    return out.getvalue()


def test_cellar_flow(logged_client):
    c = logged_client
    hid = household(c)
    assert c.get("/api/cellar").json()["household"]["id"] == hid
    places = c.post("/api/cellar/places", json={"household_id": hid, "room": "Cave", "name": "Casier A", "kind": "grid", "rows": 3, "cols": 4}).json()
    place = places["id"]
    assert places["manage"] is True and places["places"][0]["bottles"] == 0
    item = c.post("/api/cellar/items", json={
        "household_id": hid, "type": "wine", "name": "Clos des Essais", "producer": "Domaine Inventé", "vintage": 2019,
        "details": {"color": "red", "drink_from": 2024, "drink_until": 2032},
        "bottles": [{"place_id": place, "slot_row": 1, "slot_col": 1, "price": 15}, {"place_id": place, "slot_row": 1, "slot_col": 2}],
        "origin": {"name": {"source": "label", "method": "read", "confidence": "high", "reader": "ollama"}},
    }, params={"day": "2026-12-05"})
    assert item.status_code == 201
    item = item.json()
    assert item["count"] == 2 and item["window"] == "ready" and item["provenance"]["name"]["reader"] == "ollama"
    # Case déjà prise : refus expliqué.
    taken = c.post(f"/api/cellar/items/{item['id']}/bottles", json={"bottles": [{"place_id": place, "slot_row": 1, "slot_col": 1}]})
    assert taken.status_code == 409 and taken.json()["detail"]["code"] == "slot_taken"
    first, second = (b["id"] for b in item["bottles"])
    assert c.post(f"/api/cellar/bottles/{first}/swap", json={"other_id": second}).status_code == 204
    cells = {(b["slot_row"], b["slot_col"]): b["id"] for b in c.get(f"/api/cellar/places/{place}").json()["bottles"]}
    assert cells == {(1, 1): second, (1, 2): first}
    out = c.post(f"/api/cellar/bottles/{first}/out", json={"status": "drunk", "tasting": {"rating": 4.5, "comment": "Superbe", "guests": ["Élise"]}}).json()
    assert out["count"] == 1 and out["tastings"][0]["rating"] == 4.5
    reviewed = c.put(f"/api/cellar/items/{item['id']}/review", json={"rating": 4, "comment": "Bon"}).json()
    assert reviewed["my_rating"] == 4
    restored = c.post(f"/api/cellar/bottles/{first}/restore").json()
    assert restored["count"] == 2
    # Bouteille entamée : niveau par quarts.
    c.post(f"/api/cellar/bottles/{second}/open", params={"day": "2026-10-03"})
    level = c.put(f"/api/cellar/bottles/{second}/level", json={"level": 3}).json()
    assert next(b for b in level["bottles"] if b["id"] == second)["level"] == 3
    assert next(b for b in c.get(f"/api/cellar/places/{place}").json()["bottles"] if b["id"] == second)["level"] == 3
    assert c.put(f"/api/cellar/bottles/{second}/level", json={"level": 7}).json()["detail"]["code"] == "level_invalid"
    # Sur une bouteille fermée, un niveau l'entame ; « pleine » la referme.
    direct = c.put(f"/api/cellar/bottles/{first}/level", params={"day": "2026-11-02"}, json={"level": 2}).json()
    assert next((b["status"], b["opened_on"]) for b in direct["bottles"] if b["id"] == first) == ("opened", "2026-11-02")
    full = c.put(f"/api/cellar/bottles/{first}/level", json={"level": 4}).json()
    assert next((b["status"], b["level"]) for b in full["bottles"] if b["id"] == first) == ("cellar", None)
    assert c.put(f"/api/cellar/bottles/{first}/level", json={"level": None}).status_code == 422
    c.post(f"/api/cellar/bottles/{second}/restore")
    edited = c.put(f"/api/cellar/items/{item['id']}", json={"name": "Clos des Essais", "producer": "Domaine Inventé", "vintage": 2020, "details": {"color": "red"}}).json()
    assert edited["vintage"] == 2020 and "name" in edited["provenance"]
    assert c.get("/api/cellar/search", params={"q": "essais"}).json()["items"][0]["where"] == ["Cave › Casier A"]
    assert c.put("/api/cellar/items/999", json={"name": "X"}).status_code == 404
    assert c.post("/api/cellar/items", json={"household_id": hid, "type": "cider", "name": "X"}).status_code == 422
    assert c.delete(f"/api/cellar/places/{place}").json()["places"] == []
    assert c.delete(f"/api/cellar/items/{item['id']}").status_code == 204


def test_settings_and_tiles(logged_client):
    c = logged_client
    hid = household(c)
    c.post("/api/cellar/items", json={"household_id": hid, "type": "wine", "name": "À Boire", "details": {"drink_until": 2025}, "bottles": [{}]})
    first = c.get("/api/cellar/settings").json()
    assert first == {"hidden_types": [], "alert_months": 12, "table_columns": first["table_columns"], "vision": {"available": False, "remote": False, "service": ""}}
    assert first["table_columns"]["wine"] == ["country", "region", "producer", "abv", "window"]
    tiles = [{"id": "cellar_now", "width": "full", "content": "3"}, {"id": "cellar_tastings", "width": "half", "content": "3"}]
    c.put("/api/me/tiles", json={"tiles": tiles})
    data = c.get("/api/home").json()["data"]
    assert data["cellar_now"]["items"][0]["window"] == "past"
    assert data["cellar_tastings"]["items"] == []
    assert c.put("/api/cellar/settings", json={"hidden_types": ["wine"], "alert_months": 6}).json()["hidden_types"] == ["wine"]
    assert c.get("/api/home").json()["data"]["cellar_now"]["items"] == []
    assert c.put("/api/cellar/settings", json={"alert_months": 99}).status_code == 422
    # Colonnes de la table : par compte, ordre fixe, garde réservée aux vins.
    saved = c.put("/api/cellar/settings", json={"table_columns": {"wine": ["places", "vintage"]}}).json()
    assert saved["table_columns"]["wine"] == ["vintage", "places"] and saved["hidden_types"] == ["wine"]
    assert c.get(f"/api/cellar?household={hid}").json()["table_columns"]["wine"] == ["vintage", "places"]
    refused = c.put("/api/cellar/settings", json={"table_columns": {"gin": ["window"]}})
    assert refused.status_code == 422 and "column_invalid" in str(refused.json()["detail"])


def test_rebuy_api(logged_client):
    c = logged_client
    hid = household(c)
    item = c.post("/api/cellar/items", json={
        "household_id": hid, "type": "rum", "name": "Ambré d'Essai", "producer": "Rhumerie Inventée", "bottles": [{"purchased_at": "Caviste du Port"}],
    }).json()
    assert item["rebuy_at"] is None and item["bought_at"] == "Caviste du Port"
    marked = c.put(f"/api/cellar/items/{item['id']}/rebuy", json={"on": True}).json()
    assert marked["rebuy_at"]
    assert c.get("/api/cellar").json()["items"][0]["rebuy_at"] == marked["rebuy_at"]
    c.put("/api/me/tiles", json={"tiles": [{"id": "cellar_rebuy", "width": "full", "content": "3"}]})
    assert c.get("/api/home").json()["data"]["cellar_rebuy"]["items"][0]["bought_at"] == "Caviste du Port"
    assert c.put(f"/api/cellar/items/{item['id']}/rebuy", json={"on": False}).json()["rebuy_at"] is None
    # À la sortie, seulement si la personne a coché.
    bottle = item["bottles"][0]["id"]
    out = c.post(f"/api/cellar/bottles/{bottle}/out", json={"status": "drunk", "rebuy": True}).json()
    assert out["count"] == 0 and out["rebuy_at"]
    # « Annuler » : la bouteille reprend sa place.
    back = c.post(f"/api/cellar/bottles/{bottle}/restore", json={"slot_row": None, "slot_col": None}).json()
    assert back["count"] == 1 and back["rebuy_at"] is None
    assert c.post(f"/api/cellar/bottles/{bottle}/restore", json={"slot_row": "x"}).status_code == 422
    assert c.put("/api/cellar/items/999/rebuy", json={"on": True}).status_code == 404
    assert c.put(f"/api/cellar/items/{item['id']}/rebuy", json={}).status_code == 422


def test_tasted_elsewhere(logged_client):
    """Vin goûté ailleurs : fiche sans bouteille, avec sa dégustation (lieu compris) et « À acheter »."""
    c = logged_client
    hid = household(c)
    made = c.post("/api/cellar/items", json={
        "household_id": hid, "type": "wine", "name": "Cuvée des Amandiers", "producer": "Domaine Fictif", "vintage": 2021,
        "details": {"color": "red"}, "rebuy": True,
        "tasting": {"rating": 4.5, "comment": "Fruité", "place": "  Bistrot   du port ", "guests": ["Camille"], "tasted_on": "2026-12-12"},
    }, params={"day": "2026-12-13"})
    assert made.status_code == 201, made.text
    item = made.json()
    assert item["elsewhere"] is True and item["count"] == 0 and item["rebuy_at"]
    assert item["tasted"] == {"on": "2026-12-12", "place": "Bistrot du port", "rating": 4.5}
    assert item["tastings"][0]["place"] == "Bistrot du port" and item["tastings"][0]["guests"] == ["Camille"]
    # Une deuxième dégustation : la note est la moyenne, la date et le lieu ceux de la dernière.
    c.post(f"/api/cellar/items/{item['id']}/tastings", json={"rating": 3.5, "place": "Chez Hugo", "tasted_on": "2026-12-13"}, params={"day": "2026-12-13"})
    listed = c.get("/api/cellar", params={"day": "2026-12-13"}).json()
    summary = next(i for i in listed["items"] if i["id"] == item["id"])
    assert summary["tasted"] == {"on": "2026-12-13", "place": "Chez Hugo", "rating": 4.0} and listed["bottles"] == 0
    tasting = next(t for t in c.get(f"/api/cellar/items/{item['id']}").json()["tastings"] if t["place"] == "Chez Hugo")
    edited = c.put(f"/api/cellar/tastings/{tasting['id']}", json={"rating": 3.5, "place": ""}, params={"day": "2026-12-13"}).json()
    assert {t["place"] for t in edited["tastings"]} == {"", "Bistrot du port"}
    # Refus : dégustation vide, lieu trop long, dégustation avec des bouteilles.
    base = {"household_id": hid, "type": "rum", "name": "Ambré"}
    assert c.post("/api/cellar/items", json={**base, "tasting": {"comment": " "}}).json()["detail"]["code"] == "tasting_empty"
    assert c.post("/api/cellar/items", json={**base, "tasting": {"rating": 4, "place": "x" * 121}}).status_code == 422
    with_bottle = c.post("/api/cellar/items", json={**base, "bottles": [{}], "tasting": {"rating": 4}})
    assert with_bottle.json()["detail"]["code"] == "tasting_with_bottles"
    # « J'en ai acheté » : la fiche devient normale, garde ses dégustations, quitte « À acheter ».
    bought = c.post(f"/api/cellar/items/{item['id']}/bottles", json={"bottles": [{}]}).json()
    assert bought["elsewhere"] is False and bought["tasted"] is None and bought["rebuy_at"] is None and len(bought["tastings"]) == 2
    # La sortie de la dernière bouteille ne la refait pas « goûtée ailleurs ».
    out = c.post(f"/api/cellar/bottles/{bought['bottles'][0]['id']}/out", json={"status": "drunk"}).json()
    assert out["count"] == 0 and out["elsewhere"] is False
    # Export : le lieu suit.
    data = json.loads(zipfile.ZipFile(io.BytesIO(c.get("/api/export").content)).read("export.json"))
    assert {t["place"] for t in data["cellar"][0]["items"][0]["tastings"]} == {"", "Bistrot du port"}


def test_module_disabled(logged_client):
    logged_client.put("/api/me/modules/cellar", json={"enabled": False})
    # Désactivé par la personne : les routes restent permises (l'admin seul retire un module).
    assert logged_client.get("/api/cellar").status_code == 200


def test_label_reading(logged_client, monkeypatch):
    c = logged_client
    hid = household(c)
    photo = c.post("/api/photos", content=jpeg(), headers={"content-type": "image/jpeg"}).json()["id"]
    # Rien de configuré : lecture indisponible.
    assert c.post("/api/cellar/label", json={"household_id": hid, "photo_id": photo}).json()["detail"]["code"] == "vision_unavailable"
    status = c.put("/api/me/ai", json={"provider": "anthropic", "mode": "mine", "api_key": KEY, "limit": 5}).json()
    assert status["key_set"] and status["ready"] and KEY not in json.dumps(status)
    answer = {name: {"value": "", "printed": False, "sure": False} for name in vision.FIELDS}
    answer.update(type="wine", name={"value": "Clos des Essais", "printed": True, "sure": True}, vintage={"value": "2021", "printed": True, "sure": True})
    monkeypatch.setattr(vision, "ask_claude", lambda key, model, image: answer)
    c.post("/api/cellar/items", json={"household_id": hid, "type": "wine", "name": "Clos des Essais", "vintage": 2019, "bottles": [{}]})
    result = c.post("/api/cellar/label", json={"household_id": hid, "photo_id": photo}).json()
    assert result["fields"]["name"] == "Clos des Essais" and result["fields"]["photo_id"] == photo
    assert result["reader"] == "mine" and result["service"] == "Anthropic (Claude)" and result["origin"]["photo"]["source"] == "label"
    # Déjà en cave : la fiche de 2019 est proposée.
    assert result["matches"][0]["vintage"] == 2019
    assert c.get("/api/cellar/settings").json()["vision"] == {"available": True, "remote": True, "service": "Anthropic (Claude)"}
    assert c.get("/api/me/ai").json()["used"] == 1
    assert c.post("/api/cellar/label", json={"household_id": hid, "photo_id": "0" * 32}).json()["detail"]["code"] == "photo_invalid"
    # Échec précis : le code et ses précisions reviennent au navigateur.
    def timeout(key, model, image):
        raise vision.VisionError("vision_remote_timeout", seconds=120)

    monkeypatch.setattr(vision, "ask_claude", timeout)
    failed = c.post("/api/cellar/label", json={"household_id": hid, "photo_id": photo})
    assert failed.status_code == 503 and failed.json()["detail"] == {"code": "vision_remote_timeout", "seconds": 120}
    assert c.put("/api/me/ai", json={"mode": "cloud"}).json()["detail"]["code"] == "vision_mode_invalid"
    assert c.put("/api/me/ai", json={"unknown": 1}).status_code == 422


def test_ai_service_and_house_model(logged_client, settings, monkeypatch):
    c = logged_client
    status = c.get("/api/me/ai").json()
    assert status["provider"] is None and status["mode"] == "house_first" and not status["house"]["configured"]
    assert [p["id"] for p in status["providers"]] == list(vision.PROVIDERS)
    assert c.post("/api/me/ai/test").json()["detail"]["code"] == "vision_no_service"
    c.put("/api/me/ai", json={"provider": "custom", "base_url": "http://pc-essai:1234/v1", "model": "modele-essai"})
    monkeypatch.setattr(vision, "list_models", lambda provider, url, key: ["modele-essai"])
    checked = c.post("/api/me/ai/test").json()
    assert checked["model_found"] is True and checked["checked_at"] and checked["service"] == "pc-essai"
    # Modèle de la maison : réglé par l'administrateur dans l'interface, proposé à tous.
    house = c.put("/api/admin/house-model", json={"url": "http://nas-essai:11434", "model": "llava"}).json()
    assert house["configured"] and house["model"] == "llava" and not house["from_env"]
    assert c.get("/api/me/ai").json()["house"] == {"configured": True, "model": "llava", "trial_seconds": None}
    assert c.put("/api/admin/house-model", json={"url": "nas"}).json()["detail"]["code"] == "vision_url_invalid"
    monkeypatch.setattr(vision.httpx, "get", lambda url, timeout: httpx.Response(200, json={"models": [{"name": "llava:latest"}]}, request=httpx.Request("GET", url)))
    monkeypatch.setattr(vision.httpx, "post", lambda url, json, timeout: httpx.Response(
        200, json={"message": {"content": '{"text": "POPOTE 2019"}'}}, request=httpx.Request("POST", url)))
    c.put("/api/admin/house-model", json={"models": {"recipe": "llava:latest"}})
    tested = c.post("/api/admin/house-model/test").json()
    assert tested["model_found"] is True and tested["trial"]["ok"] and tested["trial"]["text"] == "POPOTE 2019"
    # Le test garde le modèle de chaque usage ; les modèles installés viennent à part.
    assert tested["models"] == {"label": "", "recipe": "llava:latest", "translation": ""}
    assert tested["installed"] == ["llava:latest"]
    # Le temps de l'essai est montré à tous, dans leur bloc « Lecture par IA ».
    assert tested["trial_seconds"] == tested["trial"]["seconds"]
    assert c.get("/api/me/ai").json()["house"]["trial_seconds"] == tested["trial"]["seconds"]
    # Modèle absent du serveur au moment de lire : son nom revient avec le code.
    monkeypatch.setattr(vision.httpx, "post", lambda url, json, timeout: httpx.Response(
        404, json={"error": "model 'llava' not found"}, request=httpx.Request("POST", url)))
    trial = c.post("/api/admin/house-model/test").json()["trial"]
    assert trial["ok"] is False and trial["code"] == "vision_local_model_missing" and trial["model"] == "llava"
    # Réservé à l'administrateur.
    conn = connect(settings.db_path)
    conn.execute("UPDATE users SET is_admin = 0")
    conn.close()
    assert c.get("/api/admin/house-model").status_code == 403
    assert c.get("/api/me/ai").status_code == 200


def test_barcode(logged_client, monkeypatch):
    c = logged_client
    hid = household(c)
    monkeypatch.setattr(openfoodfacts, "lookup", lambda code, language="fr": {
        "fields": {"name": "Rhum d'Essai", "brand": "Distillerie Fictive", "photo_url": None},
        "provenance": {"name": "high", "brand": "medium"},
    })
    found = c.get("/api/cellar/barcode/3012345678902", params={"household": hid}).json()
    assert found["fields"]["producer"] == "Distillerie Fictive"
    assert found["origin"]["producer"] == {"source": "openfoodfacts", "method": "read", "confidence": "medium", "reader": ""}
    item = c.post("/api/cellar/items", json={"household_id": hid, "type": "rum", "name": "Rhum d'Essai", "bottles": [{"barcode": "3012345678902"}]}).json()
    assert c.get("/api/cellar/barcode/3012345678902", params={"household": hid}).json() == {"barcode": "3012345678902", "item_id": item["id"]}
    assert c.get("/api/cellar/barcode/123", params={"household": hid}).status_code == 422


def test_export_has_the_cellar(logged_client):
    c = logged_client
    hid = household(c)
    c.post("/api/cellar/items", json={"household_id": hid, "type": "gin", "name": "Gin d'Essai", "bottles": [{"price": 30}]})
    archive = zipfile.ZipFile(io.BytesIO(c.get("/api/export").content))
    data = json.loads(archive.read("export.json"))
    assert data["cellar"][0]["items"][0]["name"] == "Gin d'Essai"
    assert data["cellar"][0]["items"][0]["bottles"][0]["price"] == 30


def test_grapeminds_key_routes(logged_client, monkeypatch):
    from app import grapeminds

    c = logged_client
    secret = "gm-essai-0000000000001111"
    saved = c.put("/api/me/grapeminds", json={"api_key": secret})
    assert saved.status_code == 200 and saved.json()["hint"] == "1111"
    assert secret not in saved.text and secret not in c.get("/api/me/grapeminds").text
    assert c.put("/api/me/grapeminds", json={"api_key": "a b"}).json()["detail"]["code"] == "grapeminds_key_invalid"

    def unauthorized(url, params=None, headers=None, timeout=None):
        return httpx.Response(401, json={"message": "Invalid API key"}, request=httpx.Request("GET", url))

    monkeypatch.setattr(grapeminds.httpx, "get", unauthorized)
    assert c.post("/api/me/grapeminds/test").json()["detail"]["code"] == "grapeminds_key_rejected"
    hid = household(c)
    reference = c.get("/api/cellar/grapeminds/reference", params={"household": hid, "name": "Inconnu"}).json()
    assert reference["reference"] is None and reference["key"]["set"] is True
    assert c.delete("/api/me/grapeminds").json() == {"set": False}
    refused = c.post("/api/cellar/grapeminds/search", json={"household_id": hid, "producer": "Domaine", "name": "Vin d'Essai"})
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "grapeminds_no_key"


def test_lmdw_route(logged_client, monkeypatch):
    from app import lmdw
    from tests.test_lmdw import PORT_CHARLOTTE, URL

    c = logged_client
    hid = household(c)
    monkeypatch.setattr(lmdw, "read", lambda url: lmdw.from_html(PORT_CHARLOTTE, lmdw.check_url(url)))

    def no_photo(*args, **kwargs):
        raise importer.ImportFailed("unreachable", "hors ligne")

    monkeypatch.setattr(importer, "fetch", no_photo)
    bad = c.post("/api/cellar/lmdw", json={"household_id": hid, "url": "https://example.invalid/a.html"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "lmdw_url_invalid"
    draft = c.post("/api/cellar/lmdw", json={"household_id": hid, "url": URL}).json()
    assert draft["fields"]["name"] == "Port Charlotte 10 ans" and draft["fields"]["photo_id"] is None
    assert draft["barcode"] == "5055807409940" and draft["bottle"] == {"volume_ml": 700} and draft["matches"] == []
    # Enregistrer le brouillon relu : provenance « La Maison du Whisky », adresse de la fiche gardée.
    item = c.post("/api/cellar/items", json={
        "household_id": hid, "type": draft["fields"]["type"], "name": draft["fields"]["name"], "producer": draft["fields"]["producer"],
        "country": draft["fields"]["country"], "region": draft["fields"]["region"], "abv": draft["fields"]["abv"], "details": draft["fields"]["details"],
        "bottles": [{**draft["bottle"], "barcode": draft["barcode"]}], "origin": draft["origin"],
    }).json()
    assert item["provenance"]["peat"]["source"] == "lmdw" and item["details"]["source_url"] == URL
    # La même fiche une seconde fois : la bouteille est reconnue par son code-barres.
    assert c.post("/api/cellar/lmdw", json={"household_id": hid, "url": URL}).json() == {"barcode": "5055807409940", "item_id": item["id"]}


def test_lmdw_search_routes(logged_client, monkeypatch):
    from app import lmdw

    c = logged_client
    hid = household(c)
    asked = []
    monkeypatch.setattr(lmdw, "search", lambda term: asked.append(term) or ([{"name": "Kilnaver 10 ans"}] if term == "Kilnaver" else []))
    found = c.post("/api/cellar/lmdw/search", json={"household_id": hid, "producer": "Kilnaver", "name": "Slogan de l'étiquette"}).json()
    assert found == {"query": "Kilnaver", "results": [{"name": "Kilnaver 10 ans"}]} and asked == ["Kilnaver Slogan de l'étiquette", "Kilnaver"]
    typed = c.post("/api/cellar/lmdw/search", json={"household_id": hid, "query": "rien"}).json()
    assert typed == {"query": "rien", "results": []}
    assert c.post("/api/cellar/lmdw/search", json={"household_id": hid + 999, "query": "x"}).status_code in (403, 404)

    def down(term):
        raise lmdw.LmdwError("lmdw_unavailable", 503)

    monkeypatch.setattr(lmdw, "search", down)
    refused = c.post("/api/cellar/lmdw/search", json={"household_id": hid, "query": "kilnaver"})
    assert refused.status_code == 503 and refused.json()["detail"]["code"] == "lmdw_unavailable"
    # Miniature servie par Popote ; une adresse hors du catalogue du site est refusée.
    monkeypatch.setattr(lmdw, "thumbnail", lambda url: lmdw.image_url(url) and jpeg())
    thumb = c.get("/api/cellar/lmdw/thumb", params={"url": "https://cdn.prod2.whisky.fr/media/catalog/product/k.jpg"})
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg" and "private" in thumb.headers["cache-control"]
    assert c.get("/api/cellar/lmdw/thumb", params={"url": "https://example.invalid/media/k.jpg"}).status_code == 404


def test_lmdw_link_after_search(logged_client, monkeypatch):
    """Bouteille saisie à la main : la fiche choisie après une recherche est relue, puis reliée."""
    from app import lmdw
    from tests.test_lmdw import PORT_CHARLOTTE, URL

    c = logged_client
    hid = household(c)
    found = lmdw.from_html(PORT_CHARLOTTE, URL)
    read = []
    monkeypatch.setattr(lmdw, "read", lambda url: read.append(url) or found)
    monkeypatch.setattr(importer, "fetch", lambda *args, **kwargs: (args[0], "image/jpeg", jpeg()))
    item = c.post("/api/cellar/items", json={"household_id": hid, "type": "whisky", "name": "Port Charlotte 10 ans", "producer": "Port Charlotte", "abv": 50}).json()
    check = c.post(f"/api/cellar/items/{item['id']}/lmdw/check", json={"url": URL}).json()
    assert read == [URL] and "abv" in check["same"] and {"region", "photo"} <= {change["field"] for change in check["changes"]}
    assert c.post(f"/api/cellar/items/{item['id']}/lmdw/check", json={"url": "https://example.invalid/a.html"}).json()["detail"]["code"] == "lmdw_url_invalid"
    # Sans champ ni adresse : refusé ; avec l'adresse seule, la fiche est reliée sans rien reprendre.
    assert c.post(f"/api/cellar/items/{item['id']}/lmdw/apply", json={"fields": []}).status_code == 422
    linked = c.post(f"/api/cellar/items/{item['id']}/lmdw/apply", json={"fields": [], "url": URL}).json()
    assert linked["details"]["source_url"] == URL and not linked["region"]
    # Désormais « Mettre à jour » relit cette fiche, sans adresse à donner.
    again = c.post(f"/api/cellar/items/{item['id']}/lmdw/apply", json={"fields": ["region"]}).json()
    assert again["region"] == found["fields"]["region"] and again["provenance"]["region"]["source"] == "lmdw"


def test_lmdw_photo_kept(logged_client, monkeypatch):
    from app import lmdw
    from tests.test_lmdw import PORT_CHARLOTTE, URL

    c = logged_client
    hid = household(c)
    monkeypatch.setattr(lmdw, "read", lambda url: {**lmdw.from_html(PORT_CHARLOTTE, URL), "barcode": None})
    monkeypatch.setattr(importer, "fetch", lambda *args, **kwargs: (args[0], "image/jpeg", jpeg()))
    draft = c.post("/api/cellar/lmdw", json={"household_id": hid, "url": URL}).json()
    assert draft["fields"]["photo_id"] and draft["origin"]["photo"]["source"] == "lmdw"


def test_lmdw_update(logged_client, monkeypatch):
    """Mise à jour d'une fiche depuis le site : champs qui diffèrent, état de chacun, application choisie."""
    from app import lmdw
    from tests.test_lmdw import PORT_CHARLOTTE, URL

    c = logged_client
    hid = household(c)
    found = lmdw.from_html(PORT_CHARLOTTE, URL)
    monkeypatch.setattr(lmdw, "read", lambda url: found)
    monkeypatch.setattr(importer, "fetch", lambda *args, **kwargs: (args[0], "image/jpeg", jpeg()))
    fields = found["fields"]
    # Fiche enregistrée avant la reprise des notes : degré lu sur le site (depuis changé), fût saisi à la main.
    details = {k: v for k, v in fields["details"].items() if k not in ("description", "nose", "palate", "finish")}
    item = c.post("/api/cellar/items", json={
        "household_id": hid, "type": "whisky", "name": fields["name"], "producer": fields["producer"], "country": fields["country"],
        "region": "Islay (Écosse)", "abv": 46, "details": {**details, "cask": "Bourbon"},
        "origin": {k: v for k, v in found["origin"].items() if k not in ("description", "nose", "palate", "finish", "region")},
    }).json()
    # Une fiche sans adresse du site ne peut pas être relue.
    other = c.post("/api/cellar/items", json={"household_id": hid, "type": "whisky", "name": "Malt d'Essai"}).json()
    assert c.post(f"/api/cellar/items/{other['id']}/lmdw/check").json()["detail"]["code"] == "lmdw_url_invalid"

    check = c.post(f"/api/cellar/items/{item['id']}/lmdw/check").json()
    states = {change["field"]: change["status"] for change in check["changes"]}
    assert states == {"abv": "changed", "region": "edited", "description": "new", "nose": "new", "palate": "new", "finish": "new", "photo": "new"}
    abv = next(change for change in check["changes"] if change["field"] == "abv")
    assert abv["value"] == 50.0 and abv["current"] == 46.0
    assert "name" in check["same"] and "cask" not in check["same"]
    photo_id = next(change["value"] for change in check["changes"] if change["field"] == "photo")
    # Rien n'a changé tant que la personne n'a pas choisi.
    assert c.get(f"/api/cellar/items/{item['id']}").json()["abv"] == 46

    bad = c.post(f"/api/cellar/items/{item['id']}/lmdw/apply", json={"fields": ["name"]})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "lmdw_fields_invalid"
    assert c.post(f"/api/cellar/items/{item['id']}/lmdw/apply", json={"fields": ["photo"]}).status_code == 422
    updated = c.post(f"/api/cellar/items/{item['id']}/lmdw/apply", json={"fields": ["abv", "nose", "description", "photo"], "photo_id": photo_id}).json()
    assert updated["abv"] == 50 and updated["details"]["nose"] == fields["details"]["nose"] and updated["photo_id"] == photo_id
    assert updated["region"] == "Islay (Écosse)" and updated["details"]["cask"] == "Bourbon"
    assert {updated["provenance"][k]["source"] for k in ("abv", "nose", "description", "photo")} == {"lmdw"}
    assert "region" not in updated["provenance"]
    again = c.post(f"/api/cellar/items/{item['id']}/lmdw/check").json()
    assert {change["field"] for change in again["changes"]} == {"region", "palate", "finish"}


def test_beer_api(logged_client):
    c = logged_client
    hid = household(c)
    item = c.post("/api/cellar/items", json={
        "household_id": hid, "type": "beer", "name": "Blonde d'Essai", "producer": "Brasserie Inventée", "vintage": 2024, "abv": 6.5,
        "details": {"style": "Tripel", "ibu": 30},
        "bottles": [{"volume_ml": 330, "best_before": "2026-12-20"}, {"volume_ml": 330, "best_before": "2027-03-01"}],
    }, params={"day": "2026-12-14"})
    assert item.status_code == 201
    item = item.json()
    assert item["vintage"] is None and item["best_before"] == "2026-12-20" and item["window"] == "ending"
    bottle = item["bottles"][1]["id"]
    later = c.put(f"/api/cellar/bottles/{bottle}", json={"volume_ml": 330, "best_before": "2027-04-01"}).json()
    assert next(b for b in later["bottles"] if b["id"] == bottle)["best_before"] == "2027-04-01"
    assert c.post(f"/api/cellar/bottles/{bottle}/open").status_code == 409
    bad = c.post(f"/api/cellar/items/{item['id']}/bottles", json={"bottles": [{"best_before": "bientôt"}]})
    assert bad.status_code == 422


def test_untappd_routes(logged_client, monkeypatch):
    """Untappd : mêmes routes que whisky.fr, sous /api/cellar/untappd."""
    from app import untappd
    from tests.test_untappd import URL, beer_page

    c = logged_client
    hid = household(c)
    monkeypatch.setattr(untappd, "read", lambda url: untappd.from_html(beer_page(), untappd.check_url(url)))
    monkeypatch.setattr(importer, "fetch", lambda *args, **kwargs: (args[0], "image/jpeg", jpeg()))
    bad = c.post("/api/cellar/untappd", json={"household_id": hid, "url": "https://untappd.com/user/x"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "untappd_url_invalid"
    draft = c.post("/api/cellar/untappd", json={"household_id": hid, "url": URL}).json()
    assert draft["fields"]["type"] == "beer" and draft["fields"]["details"]["ibu"] == 32 and draft["fields"]["photo_id"]
    assert draft["origin"]["photo"]["source"] == "untappd" and draft["url"] == URL
    item = c.post("/api/cellar/items", json={
        "household_id": hid, "type": "beer", "name": draft["fields"]["name"], "producer": draft["fields"]["producer"], "abv": draft["fields"]["abv"],
        "details": draft["fields"]["details"], "photo_id": draft["fields"]["photo_id"], "origin": draft["origin"], "bottles": [{"volume_ml": 330}],
    }).json()
    assert item["provenance"]["style"]["source"] == "untappd" and item["details"]["source_url"] == URL
    # Une bière saisie à la main, reliée ensuite à sa fiche, puis complétée.
    manual = c.post("/api/cellar/items", json={"household_id": hid, "type": "beer", "name": "Valfroid Triple", "producer": "Brasserie de Valfroid"}).json()
    check = c.post(f"/api/cellar/items/{manual['id']}/untappd/check", json={"url": URL}).json()
    assert {"ibu", "style", "photo"} <= {change["field"] for change in check["changes"]}
    done = c.post(f"/api/cellar/items/{manual['id']}/untappd/apply", json={"fields": ["ibu"], "url": URL}).json()
    assert done["details"]["ibu"] == 32 and done["details"]["source_url"] == URL and done["provenance"]["ibu"]["source"] == "untappd"
    assert c.post(f"/api/cellar/items/{manual['id']}/untappd/apply", json={"fields": []}).json()["detail"]["code"] == "untappd_fields_invalid"
    # Recherche et miniature.
    monkeypatch.setattr(untappd, "search", lambda term: [{"name": "Valfroid Triple"}] if term == "Valfroid Triple" else [])
    found = c.post("/api/cellar/untappd/search", json={"household_id": hid, "producer": "Brasserie de Valfroid", "name": "Valfroid Triple"}).json()
    assert found == {"query": "Valfroid Triple", "results": [{"name": "Valfroid Triple"}]}
    monkeypatch.setattr(untappd, "thumbnail", lambda url: untappd.image_url(url) and jpeg())
    assert c.get("/api/cellar/untappd/thumb", params={"url": "https://assets.untappd.com/site/beer_logos/b.jpeg"}).status_code == 200
    assert c.get("/api/cellar/untappd/thumb", params={"url": "https://cdn.prod2.whisky.fr/media/k.jpg"}).status_code == 404


def test_vandb_routes(logged_client, monkeypatch):
    """V and B : mêmes routes, sous /api/cellar/vandb ; un vin garde le lien vers sa fiche."""
    from app import vandb
    from tests.test_vandb import WINE_URL, product_page

    c = logged_client
    hid = household(c)
    page = product_page(
        name="Les Terres d'Essai 2021 - Domaine Imaginaire",
        cards=[("Couleur - Appellation", "Rouge - Côtes Fictives AOP"), ("% d'alcool", "alc. 13.5 % vol."), ("Contenance", "0.75 L")],
        techniques=[("Millésime", "2021")],
    )
    monkeypatch.setattr(vandb, "read", lambda url: vandb.from_html(page, vandb.check_url(url)))
    monkeypatch.setattr(importer, "fetch", lambda *args, **kwargs: (args[0], "image/jpeg", jpeg()))
    bad = c.post("/api/cellar/vandb", json={"household_id": hid, "url": "https://www.vandb.fr/eshop/verres/verre"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "vandb_url_invalid"
    draft = c.post("/api/cellar/vandb", json={"household_id": hid, "url": WINE_URL}).json()
    fields = draft["fields"]
    assert (fields["type"], fields["vintage"], fields["details"]["color"]) == ("wine", 2021, "red") and fields["photo_id"]
    item = c.post("/api/cellar/items", json={
        "household_id": hid, "type": "wine", "name": fields["name"], "producer": fields["producer"], "vintage": fields["vintage"], "abv": fields["abv"],
        "details": fields["details"], "photo_id": fields["photo_id"], "origin": draft["origin"], "bottles": [{"volume_ml": 750}],
    }).json()
    assert item["details"]["source_url"] == WINE_URL and item["provenance"]["appellation"]["source"] == "vandb"
    check = c.post(f"/api/cellar/items/{item['id']}/vandb/check").json()
    assert check["changes"] == [] and "appellation" in check["same"]


def test_lookup_routes(logged_client, monkeypatch):
    """Chercher en ligne : un site choisi inconnu est refusé ; la lecture de deux fiches rend un
    brouillon fusionné, avec la photo, les fiches et les autres valeurs."""
    from app import sites

    c = logged_client
    hid = household(c)
    bad = c.post("/api/cellar/lookup", json={"household_id": hid, "query": "valfroid", "sites": ["ailleurs"]})
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "lookup_sites_invalid"
    monkeypatch.setattr(sites, "lookup", lambda *args: {"query": args[0], "results": [], "errors": {"untappd": "untappd_unavailable"}, "args": list(args)})
    found = c.post("/api/cellar/lookup", json={"household_id": hid, "query": "valfroid", "type": "beer", "sites": ["vandb"]}).json()
    assert found["args"] == ["valfroid", "", "", "beer", ["vandb"]] and found["errors"] == {"untappd": "untappd_unavailable"}

    def read_many(urls):
        if urls == ["https://www.vandb.fr/eshop/biere/absente"]:
            raise sources.SourceError("vandb_not_found", 404)
        origin = {"name": {"source": "untappd", "method": "read", "confidence": "high", "reader": ""}}
        return {
            "fields": {"type": "beer", "name": "Valfroid Triple", "producer": "Brasserie de Valfroid", "abv": 8.5, "details": {"style": "Tripel"}},
            "origin": origin, "bottle": {"volume_ml": 330}, "barcode": None, "photo_url": "https://s3.eu-central-1.amazonaws.com/medusajs.essai/v.png",
            "photo_site": "vandb", "url": urls[0], "sources": [{"site": "untappd", "url": urls[0]}, {"site": "vandb", "url": urls[1]}],
            "alternatives": {"style": [{"value": "Blonde - Triple", "source": "vandb"}]},
        }

    monkeypatch.setattr(sites, "read_many", read_many)
    monkeypatch.setattr(importer, "fetch", lambda *args, **kwargs: (args[0], "image/jpeg", jpeg()))
    missing = c.post("/api/cellar/lookup/read", json={"household_id": hid, "urls": ["https://www.vandb.fr/eshop/biere/absente"]})
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "vandb_not_found"
    assert c.post("/api/cellar/lookup/read", json={"household_id": hid, "urls": []}).status_code == 422
    urls = ["https://untappd.com/b/valfroid-triple/424242", "https://www.vandb.fr/eshop/biere/valfroid-triple-33-cl"]
    draft = c.post("/api/cellar/lookup/read", json={"household_id": hid, "urls": urls}).json()
    assert draft["fields"]["photo_id"] and draft["origin"]["photo"]["source"] == "vandb"
    assert draft["alternatives"]["style"][0]["value"] == "Blonde - Triple" and len(draft["sources"]) == 2
    assert draft["item_id"] is None and draft["matches"] == [] and draft["bottle"] == {"volume_ml": 330}


def test_lookup_complete_routes(logged_client, monkeypatch):
    """Compléter depuis… : champs proposés avec le site de chaque valeur (vides « new », saisis
    « edited »), photo proposée même quand la fiche en a une ; reprise avec la provenance de chaque
    fiche, lien posé vers la fiche principale ; un champ non proposé est refusé."""
    from app import sites

    c = logged_client
    hid = household(c)
    photo = c.post("/api/photos", content=jpeg(), headers={"content-type": "image/jpeg"}).json()["id"]
    item = c.post("/api/cellar/items", json={
        "household_id": hid, "type": "beer", "name": "Valfroid Triple", "producer": "Valfroid", "abv": 8.0,
        "details": {}, "photo_id": photo, "bottles": [{"volume_ml": 330}],
    }).json()
    urls = ["https://untappd.com/b/valfroid-triple/424242", "https://www.vandb.fr/eshop/biere/valfroid-triple-33-cl"]
    r = lambda source: {"source": source, "method": "read", "confidence": "high", "reader": ""}  # noqa: E731
    found = {
        "fields": {"type": "beer", "name": "Valfroid Triple", "producer": "Brasserie de Valfroid", "abv": 8.5, "details": {"style": "Tripel", "serving_temp": "6-8 °C"}},
        "origin": {"name": r("untappd"), "producer": r("untappd"), "abv": r("untappd"), "style": r("untappd"), "serving_temp": r("vandb")},
        "bottle": {}, "barcode": None, "photo_url": "https://s3.eu-central-1.amazonaws.com/medusajs.essai/v.png", "photo_site": "vandb",
        "url": urls[0], "sources": [{"site": "untappd", "url": urls[0]}, {"site": "vandb", "url": urls[1]}], "alternatives": {},
    }
    monkeypatch.setattr(sites, "read_many", lambda got: found)
    monkeypatch.setattr(importer, "fetch", lambda *args, **kwargs: (args[0], "image/jpeg", jpeg()))
    check = c.post(f"/api/cellar/items/{item['id']}/lookup/check", json={"urls": urls}).json()
    by = {change["field"]: change for change in check["changes"]}
    assert (by["style"]["status"], by["style"]["source"]) == ("new", "untappd")
    assert (by["serving_temp"]["source"], by["producer"]["status"], by["producer"]["current"]) == ("vandb", "edited", "Valfroid")
    assert by["photo"]["status"] == "edited" and by["photo"]["current"] == photo and "name" in check["same"]
    assert check["name"] == "Valfroid Triple" and len(check["sources"]) == 2
    bad = c.post(f"/api/cellar/items/{item['id']}/lookup/apply", json={"urls": urls, "fields": ["vintage"]})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "lookup_fields_invalid"
    done = c.post(f"/api/cellar/items/{item['id']}/lookup/apply", json={"urls": urls, "fields": ["style", "serving_temp", "photo"], "photo_id": by["photo"]["value"]}).json()
    assert done["details"]["style"] == "Tripel" and done["details"]["serving_temp"] == "6-8 °C" and done["producer"] == "Valfroid"
    assert done["provenance"]["style"]["source"] == "untappd" and done["provenance"]["serving_temp"]["source"] == "vandb"
    assert done["photo_id"] == by["photo"]["value"] and done["provenance"]["photo"]["source"] == "vandb"
    assert done["details"]["source_url"] == urls[0]
    # Déjà reliée : rien à reprendre est refusé.
    assert c.post(f"/api/cellar/items/{item['id']}/lookup/apply", json={"urls": urls, "fields": []}).status_code == 422
    # Pas encore reliée : sans champ coché, la fiche est seulement reliée.
    other = c.post("/api/cellar/items", json={"household_id": hid, "type": "beer", "name": "Valfroid Triple", "details": {}, "bottles": [{"volume_ml": 330}]}).json()
    linked = c.post(f"/api/cellar/items/{other['id']}/lookup/apply", json={"urls": urls, "fields": []}).json()
    assert linked["details"]["source_url"] == urls[0] and "style" not in linked["details"]
