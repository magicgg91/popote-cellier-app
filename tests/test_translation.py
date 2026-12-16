"""Traduction du contenu : langue du texte, traduction par l'IA (modèle de la maison simulé),
traduction modifiée à la main, à refaire, foyer, « Tout traduire », pages publiques, export."""

import json

import httpx
import pytest

from app import translation, vision
from app.db import connect, migrate

RECIPE = {
    "title": "Poulet rôti au citron",
    "servings": 4,
    "ingredients": [
        {"group": "Pour la farce", "quantity": 2, "unit": "", "name": "citrons", "note": ""},
        {"group": "Pour la farce", "quantity": 30, "unit": "g", "name": "beurre", "note": "mou"},
        {"group": "", "quantity": 1, "unit": "", "name": "poulet", "note": ""},
    ],
    "steps": [{"text": "Préchauffez le four à 200 °C."}, {"text": "Faites rôtir le poulet pendant une heure."}],
}
WORDS = {
    "Poulet rôti au citron": "Lemon roast chicken", "Pour la farce": "For the stuffing", "citrons": "lemons",
    "beurre": "butter", "mou": "soft", "poulet": "chicken", "Préchauffez le four à 200 °C.": "Preheat the oven to 200 °C.",
    "Faites rôtir le poulet pendant une heure.": "Roast the chicken for an hour.",
    "Une triple dorée, ronde et généreuse.": "A golden, round and generous tripel.", "carbonade": "carbonade stew",
    "volaille": "poultry",
}


@pytest.fixture
def ollama(monkeypatch):
    """Modèle de la maison simulé : traduit mot à mot avec WORDS, note ce qu'on lui envoie."""
    sent = []

    def post(url, json, timeout):
        prompt = json["messages"][0]["content"]
        texts = __import__("json").loads(prompt.split("Texts:\n", 1)[1])
        sent.append({"model": json["model"], "texts": texts, "images": "images" in json["messages"][0], "prompt": prompt})
        answer = {"texts": [WORDS.get(t, f"[{t}]") for t in texts]}
        return httpx.Response(200, json={"message": {"content": __import__("json").dumps(answer)}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(vision.httpx, "post", post)
    monkeypatch.setattr(translation, "BACKGROUND", False)
    return sent


def house(c, **models):
    response = c.put("/api/admin/house-model", json={"url": "http://nas-essai:11434", "model": "qwen2.5vl", **({"models": models} if models else {})})
    assert response.status_code == 200, response.text


def add_recipe(c, **changes) -> dict:
    response = c.post("/api/recipes", json={**RECIPE, **changes})
    assert response.status_code == 201, response.text
    return response.json()


def test_detect_language():
    assert translation.detect("Préchauffez le four et mélangez la farine avec le beurre.") == "fr"
    assert translation.detect("Preheat the oven and mix the flour with the butter.") == "en"
    assert translation.detect("Margaux 2015") is None
    assert translation.detect("") is None


def test_recipe_language_and_translation(logged_client, ollama):
    c = logged_client
    recipe = add_recipe(c)
    # Langue déduite du texte ; rien n'est traduit sans geste.
    assert recipe["lang"] == "fr" and recipe["has_text"] and recipe["translation"] is None and ollama == []
    # Sans IA réglée : refus expliqué.
    assert c.post(f"/api/recipes/{recipe['id']}/translation", json={"lang": "en"}).json()["detail"]["code"] == "vision_unavailable"
    house(c, translation="mistral-small")
    done = c.post(f"/api/recipes/{recipe['id']}/translation", json={"lang": "en"}).json()
    tr = done["translation"]
    assert tr["lang"] == "en" and tr["source_lang"] == "fr" and tr["method"] == "ai" and tr["reader"] == "house" and not tr["stale"]
    assert tr["content"]["title"] == "Lemon roast chicken"
    assert tr["content"]["ingredients"][1] == {"group": "For the stuffing", "name": "butter", "note": "soft"}
    assert tr["content"]["ingredients"][2]["group"] == ""
    assert tr["content"]["steps"] == ["Preheat the oven to 200 °C.", "Roast the chicken for an hour."]
    # Le modèle de la traduction, sans image ; chaque texte une seule fois (groupe répété).
    assert ollama[-1]["model"] == "mistral-small" and not ollama[-1]["images"]
    assert ollama[-1]["texts"].count("Pour la farce") == 1 and len(ollama[-1]["texts"]) == 8
    assert "French to English" in ollama[-1]["prompt"] and "proper names" in ollama[-1]["prompt"]
    # Même langue que le texte : refusé.
    assert c.post(f"/api/recipes/{recipe['id']}/translation", json={"lang": "fr"}).json()["detail"]["code"] == "translation_same_language"
    # L'original change : la traduction est à refaire ; la lecture ne la remplace pas d'elle-même.
    changed = c.put(f"/api/recipes/{recipe['id']}", json={**RECIPE, "title": "Poulet rôti au citron et au thym"}).json()
    assert changed["lang"] == "fr" and changed["translation"]["stale"] is True
    assert changed["ingredients"][0]["name"] == "citrons"


def test_manual_translation_kept(logged_client, ollama):
    c = logged_client
    house(c)
    rid = add_recipe(c)["id"]
    tr = c.post(f"/api/recipes/{rid}/translation", json={"lang": "en"}).json()["translation"]
    content = tr["content"]
    content["title"] = "Roast chicken with lemon"
    edited = c.put(f"/api/recipes/{rid}/translation", json={"lang": "en", "content": content}).json()["translation"]
    assert edited["method"] == "manual" and edited["content"]["title"] == "Roast chicken with lemon" and not edited["stale"]
    # Forme différente de l'original : refusée.
    bad = {**content, "steps": content["steps"][:1]}
    assert c.put(f"/api/recipes/{rid}/translation", json={"lang": "en", "content": bad}).json()["detail"]["code"] == "translation_invalid"
    assert c.put(f"/api/recipes/{rid}/translation", json={"lang": "en", "content": {**content, "title": " "}}).status_code == 422
    # « Tout traduire » ne remplace jamais une traduction modifiée à la main, même à refaire.
    c.put(f"/api/recipes/{rid}", json={**RECIPE, "title": "Poulet au citron"})
    planned = c.post("/api/admin/translation/simulate", json={"target": "en"}).json()
    assert planned["total"] == 0 and planned["done"] == 1 and planned["redo"] == 0
    # « Retraduire » (geste de la personne) la remplace.
    again = c.post(f"/api/recipes/{rid}/translation", json={"lang": "en"}).json()["translation"]
    assert again["method"] == "ai" and not again["stale"]


def test_language_chosen_and_kept(logged_client):
    c = logged_client
    recipe = add_recipe(c, title="Lemon chicken", lang="en")
    assert recipe["lang"] == "en"
    # Sans langue envoyée, celle déjà connue reste.
    assert c.put(f"/api/recipes/{recipe['id']}", json=RECIPE).json()["lang"] == "en"
    assert c.put(f"/api/recipes/{recipe['id']}", json={**RECIPE, "lang": "fr"}).json()["lang"] == "fr"
    assert c.post("/api/recipes", json={**RECIPE, "lang": "de"}).status_code == 422


def cellar_item(c, details=None, lang=None) -> tuple[int, dict]:
    hid = c.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    body = {"household_id": hid, "type": "beer", "name": "Valfroid Triple", "producer": "Brasserie de Valfroid",
            "details": details if details is not None else {"description": "Une triple dorée, ronde et généreuse.", "pairings": ["carbonade", "volaille"], "style": "tripel"}}
    if lang:
        body["lang"] = lang
    response = c.post("/api/cellar/items", json=body)
    assert response.status_code == 201, response.text
    return hid, response.json()


def test_cellar_translation(logged_client, ollama):
    c = logged_client
    house(c)
    hid, item = cellar_item(c)
    assert item["lang"] == "fr" and item["has_text"] and item["translation"] is None
    done = c.post(f"/api/cellar/items/{item['id']}/translation", json={"lang": "en"}).json()
    # Seuls les textes libres partent ; le nom, le producteur et le style restent.
    assert done["translation"]["content"] == {"details": {"description": "A golden, round and generous tripel.", "pairings": ["carbonade stew", "poultry"]}}
    assert ollama[-1]["texts"] == ["Une triple dorée, ronde et généreuse.", "carbonade", "volaille"]
    assert done["name"] == "Valfroid Triple" and done["details"]["description"].startswith("Une triple")
    content = done["translation"]["content"]
    content["details"]["description"] = "A golden tripel."
    edited = c.put(f"/api/cellar/items/{item['id']}/translation", json={"lang": "en", "content": content}).json()
    assert edited["translation"]["method"] == "manual"
    assert c.put(f"/api/cellar/items/{item['id']}/translation", json={"lang": "en", "content": {"details": {}}}).json()["detail"]["code"] == "translation_invalid"
    # Fiche sans texte : rien à traduire.
    _, empty = cellar_item(c, details={})
    assert empty["has_text"] is False
    assert c.post(f"/api/cellar/items/{empty['id']}/translation", json={"lang": "en"}).json()["detail"]["code"] == "translation_empty"


def test_household_auto_translate(logged_client, ollama):
    c = logged_client
    house(c)
    hid, item = cellar_item(c)
    assert item["translation"] is None and c.get(f"/api/households/{hid}").json()["auto_translate"] is False
    assert c.put(f"/api/households/{hid}/auto-translate", json={"on": True}).json()["auto_translate"] is True
    # Fiche nouvelle : traduite dès l'enregistrement ; recette d'un membre du foyer aussi.
    auto = c.post("/api/cellar/items", json={
        "household_id": hid, "type": "beer", "name": "Autre", "details": {"description": "Une triple dorée, ronde et généreuse."}}).json()
    assert auto["translation"]["lang"] == "en" and auto["translation"]["method"] == "ai"
    recipe = add_recipe(c)
    assert recipe["translation"]["content"]["title"] == "Lemon roast chicken"


def test_translate_all(logged_client, settings, ollama):
    c = logged_client
    house(c)
    add_recipe(c)
    add_recipe(c, title="Lemon chicken", lang="en", ingredients=[], steps=[{"text": "Roast the chicken for an hour."}])
    cellar_item(c)
    cellar_item(c, details={})
    sent_before = len(ollama)
    planned = c.post("/api/admin/translation/simulate", json={"target": "all"}).json()
    # Simulation : des comptes par sorte et par langue, rien n'est envoyé.
    assert planned["recipes"] == {"en": 1, "fr": 1} and planned["cellar"] == {"en": 1, "fr": 0}
    assert planned["total"] == 3 and planned["redo"] == 0 and planned["done"] == 0 and "items" not in planned
    assert len(ollama) == sent_before
    # Les textes partiraient au modèle de la maison : environ 20 s par envoi.
    assert planned["reader"] == {"available": True, "house": True, "service": ""} and planned["minutes"] == 1
    only_en = c.post("/api/admin/translation/simulate", json={"target": "en"}).json()
    assert only_en["recipes"] == {"en": 1, "fr": 0} and only_en["total"] == 2
    assert c.post("/api/admin/translation/simulate", json={"target": "de"}).status_code == 422
    translation.start(settings, c.app.state.sealer, 1, "en", background=False)
    status = c.get("/api/admin/translation").json()
    assert status["running"] is False and status["done"] == 2 and status["failed"] == 0 and status["target"] == "en"
    after = c.post("/api/admin/translation/simulate", json={"target": "all"}).json()
    assert after["total"] == 1 and after["done"] == 2 and after["recipes"] == {"en": 0, "fr": 1}


def test_translate_all_stops_without_reader(logged_client, settings, ollama, monkeypatch):
    c = logged_client
    add_recipe(c)
    # Sans IA : refus avant de commencer.
    assert c.post("/api/admin/translation/start", json={"target": "all"}).json()["detail"]["code"] == "vision_unavailable"
    house(c)

    def down(url, json, timeout):
        raise httpx.ConnectError("refusé")

    monkeypatch.setattr(vision.httpx, "post", down)
    translation.start(settings, c.app.state.sealer, 1, "all", background=False)
    # Serveur injoignable : l'élément est repris une fois à la fin, puis compté en échec.
    status = translation.job_status()
    assert status["running"] is False and status["failed"] == 1 and status["done"] == 0
    # Plus de lecteur du tout (mode « off ») : « Tout traduire » s'arrête avec la raison.
    c.put("/api/me/ai", json={"mode": "off"})
    translation.start(settings, c.app.state.sealer, 1, "all", background=False)
    assert translation.job_status()["error"] == "vision_off"


def test_public_page_in_visitor_language(logged_client, ollama):
    c = logged_client
    house(c)
    rid = add_recipe(c)["id"]
    c.post(f"/api/recipes/{rid}/translation", json={"lang": "en"})
    link = c.post("/api/links", json={"kind": "recipe", "object_id": rid}).json()
    url = "/p/" + link["url"].rsplit("/", 1)[1]
    english = c.get(url, headers={"Accept-Language": "en-GB,en;q=0.9"}).text
    assert "Lemon roast chicken" in english and "Preheat the oven" in english and '<html lang="en"' in english
    french = c.get(url, headers={"Accept-Language": "fr-FR,fr;q=0.9"}).text
    assert "Poulet rôti au citron" in french and "Lemon roast chicken" not in french
    # Traduction à refaire : la page anglaise montre l'original.
    c.put(f"/api/recipes/{rid}", json={**RECIPE, "title": "Poulet au thym"})
    assert "Lemon roast chicken" not in c.get(url, headers={"Accept-Language": "en"}).text


def test_export_and_restore_keep_translations(tmp_path, logged_client, ollama):
    c = logged_client
    house(c)
    rid = add_recipe(c)["id"]
    c.post(f"/api/recipes/{rid}/translation", json={"lang": "en"})
    archive = c.get("/api/export?scope=family")
    assert archive.status_code == 200
    import io
    import zipfile

    data = json.loads(zipfile.ZipFile(io.BytesIO(archive.content)).read("export.json"))
    exported = next(r for r in data["recipes"] if r["id"] == rid)
    assert exported["lang"] == "fr" and exported["translations"][0]["content"]["title"] == "Lemon roast chicken"


def test_fill_languages(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    conn.execute("INSERT INTO recipes (title) VALUES ('Lemon chicken with the thyme')")
    conn.execute("INSERT INTO recipes (title) VALUES ('Poulet')")
    assert translation.fill_languages(conn) == 2
    assert [r["lang"] for r in conn.execute("SELECT lang FROM recipes ORDER BY id")] == ["en", "fr"]
    assert translation.fill_languages(conn) == 0
    conn.close()
