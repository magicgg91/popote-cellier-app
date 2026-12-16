"""Lecture des étiquettes : service d'IA de chacun (générique), modes, secours, plafond
mensuel par personne, clé chiffrée et jamais montrée, reprise des anciens réglages,
brouillon de fiche et provenance. Les modèles sont simulés ; données inventées."""

import json

import httpx
import pytest

from app import netguard, vision
from app.db import connect, migrate
from app.sealing import Sealer
from app.vision import VisionError
from tests.conftest import make_settings

SEALER = Sealer(b"k" * 32)
KEY = "sk-essai-0000000000001234"


def field(value, printed=True, sure=True):
    return {"value": value, "printed": printed, "sure": sure}


def answer(**values):
    base = {name: field("", False, False) for name in vision.FIELDS}
    base["type"] = values.pop("type", "wine")
    base.update(values)
    return base


LABEL = answer(
    name=field("Les Terres d'Essai"), producer=field("Domaine Imaginaire"), appellation=field("Côtes Fictives"),
    country=field("France"), vintage=field("2019"), color=field("red"), abv=field("13,5 %"), volume_cl=field("75 cl"),
    grapes=field("Syrah, Grenache", sure=False), drink_from=field("2023", False, False), drink_until=field("2030", False, True),
)


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    for name, admin in (("camille", 1), ("dominique", 0)):
        conn.execute("INSERT INTO users (username, display_name, is_admin) VALUES (?, ?, ?)", (name, name.title(), admin))
    return conn


ME, OTHER = 1, 2


@pytest.fixture
def calls(monkeypatch):
    """Simule les deux lecteurs ; chaque test règle ce qu'ils répondent."""
    seen = {"ollama": [], "claude": [], "openai": [], "local": LABEL, "remote": LABEL}

    def ollama(url, model, image_b64, task=None):
        seen["ollama"].append((url, model))
        seen["ollama_image"] = image_b64
        if task is vision.TRIAL:
            return {"text": vision.TRIAL_TEXT}
        if isinstance(seen["local"], Exception):
            raise seen["local"]
        return seen["local"]

    def claude(key, model, image_b64):
        seen["claude"].append((key, model))
        if isinstance(seen["remote"], Exception):
            raise seen["remote"]
        return seen["remote"]

    def openai(url, key, model, image_b64):
        seen["openai"].append((url, key, model))
        if isinstance(seen["remote"], Exception):
            raise seen["remote"]
        return seen["remote"]

    monkeypatch.setattr(vision, "ask_ollama", ollama)
    monkeypatch.setattr(vision, "ask_claude", claude)
    monkeypatch.setattr(vision, "ask_openai", openai)
    return seen


def settings(tmp_path, ollama=True):
    return make_settings(tmp_path, POPOTE_OLLAMA_URL="http://ollama:11434" if ollama else "")


def code(action):
    with pytest.raises(VisionError) as error:
        action()
    return error.value.code


def test_draft_and_provenance():
    result = vision.draft(LABEL, "ollama")
    assert result["fields"] == {
        "type": "wine", "name": "Les Terres d'Essai", "producer": "Domaine Imaginaire", "country": "France", "vintage": 2019, "abv": 13.5,
        "details": {"appellation": "Côtes Fictives", "color": "red", "grapes": ["Syrah", "Grenache"], "drink_from": 2023, "drink_until": 2030},
    }
    assert result["bottle"] == {"volume_ml": 750}
    origin = result["origin"]
    assert origin["name"] == {"source": "label", "method": "read", "confidence": "high", "reader": "ollama"}
    assert origin["grapes"]["confidence"] == "medium"
    assert origin["drink_from"] == {"source": "label", "method": "deduced", "confidence": "low", "reader": "ollama"}
    assert origin["drink_until"]["confidence"] == "medium"
    # Valeurs fantaisistes laissées de côté ; un spiritueux garde son âge, pas de couleur.
    odd = vision.draft(answer(type="whisky", name=field("Tourbe"), vintage=field("vers 1990"), age=field("12 ans"), color=field("red")), "claude")
    assert odd["fields"] == {"type": "whisky", "name": "Tourbe", "details": {}}
    aged = vision.draft(answer(type="whisky", name=field("Tourbe"), age=field("12")), "claude")
    assert aged["fields"]["details"] == {"age": 12}
    assert vision.draft({"type": "cider"}, "claude")["fields"] == {"type": "wine", "details": {}}


def test_house_first_falls_back_to_my_service(conn, tmp_path, calls):
    s = settings(tmp_path)
    assert vision.status(conn, s, SEALER, ME)["mode"] == "house_first"
    assert vision.available(conn, s, SEALER, ME) == {"available": True, "remote": False, "service": ""}
    result = vision.read(conn, s, SEALER, ME, b"jpeg")
    assert result["reader"] == "house" and not result["fallback"] and calls["openai"] == []
    vision.update(conn, SEALER, ME, {"provider": "openai", "api_key": KEY})
    assert vision.available(conn, s, SEALER, ME) == {"available": True, "remote": True, "service": "OpenAI (ChatGPT)"}
    # Le modèle de la maison échoue : le service de la personne prend le relais.
    calls["local"] = VisionError("vision_local_failed")
    result = vision.read(conn, s, SEALER, ME, b"jpeg")
    assert result["reader"] == "mine" and result["service"] == "OpenAI (ChatGPT)" and result["fallback"]
    assert calls["openai"][-1] == ("https://api.openai.com/v1", KEY, "gpt-5-mini")
    # Il répond sans nom : même chose.
    calls["local"] = answer(type="wine")
    assert vision.read(conn, s, SEALER, ME, b"jpeg")["reader"] == "mine"
    assert vision.used(conn, ME) == 2
    # Chacun a ses réglages : l'autre compte n'a pas de service et ne compte rien.
    assert vision.available(conn, s, SEALER, OTHER)["remote"] is False and vision.used(conn, OTHER) == 0


def test_modes(conn, tmp_path, calls):
    s = settings(tmp_path)
    vision.update(conn, SEALER, ME, {"provider": "anthropic", "api_key": KEY, "mode": "house"})
    calls["local"] = VisionError("vision_local_failed")
    # Maison seulement : pas de secours.
    assert code(lambda: vision.read(conn, s, SEALER, ME, b"jpeg")) == "vision_local_failed"
    vision.update(conn, SEALER, ME, {"mode": "mine"})
    assert vision.read(conn, s, SEALER, ME, b"jpeg")["reader"] == "mine"
    assert calls["claude"][-1] == (KEY, "claude-opus-5-5")
    vision.update(conn, SEALER, ME, {"mode": "off"})
    assert code(lambda: vision.read(conn, s, SEALER, ME, b"jpeg")) == "vision_off"
    assert vision.available(conn, s, SEALER, ME)["available"] is False
    vision.update(conn, SEALER, ME, {"mode": "house_first", "provider": ""})
    assert code(lambda: vision.read(conn, settings(tmp_path, ollama=False), SEALER, ME, b"jpeg")) == "vision_unavailable"
    assert code(lambda: vision.update(conn, SEALER, ME, {"mode": "cloud"})) == "vision_mode_invalid"


def test_monthly_limit(conn, tmp_path, calls):
    s = settings(tmp_path, ollama=False)
    vision.update(conn, SEALER, ME, {"provider": "mistral", "api_key": KEY, "limit": 1})
    vision.read(conn, s, SEALER, ME, b"jpeg")
    assert code(lambda: vision.read(conn, s, SEALER, ME, b"jpeg")) == "vision_limit_reached"
    assert len(calls["openai"]) == 1
    vision.update(conn, SEALER, ME, {"limit": 0})
    assert vision.available(conn, s, SEALER, ME)["available"] is False
    assert code(lambda: vision.update(conn, SEALER, ME, {"limit": -1})) == "vision_limit_invalid"


def test_key_is_sealed_never_shown_and_never_follows_another_address(conn, tmp_path):
    s = settings(tmp_path)
    vision.update(conn, SEALER, ME, {"provider": "openai", "api_key": KEY})
    stored = conn.execute("SELECT sealed FROM user_ai WHERE user_id = ?", (ME,)).fetchone()["sealed"]
    assert KEY not in stored
    status = vision.status(conn, s, SEALER, ME)
    assert KEY not in json.dumps(status) and status["key_hint"] == "1234" and status["ready"]
    # Nom court pour les phrases de l'interface (« Seulement ChatGPT »).
    assert status["service"] == "OpenAI (ChatGPT)" and status["service_short"] == "ChatGPT"
    # Scellée pour ce compte : illisible sous le contexte d'un autre, ou avec une autre clé maîtresse.
    with pytest.raises(Exception):
        SEALER.open(stored, f"ai-key:{OTHER}")
    assert vision._key(conn, Sealer(b"z" * 32), ME) == ""
    # Changer le modèle garde la clé ; changer de service ou d'adresse l'efface.
    vision.update(conn, SEALER, ME, {"model": "gpt-essai"})
    assert vision.status(conn, s, SEALER, ME)["key_set"]
    vision.update(conn, SEALER, ME, {"provider": "custom", "base_url": "http://pc-de-camille:11434/v1/", "model": "qwen2.5vl"})
    status = vision.status(conn, s, SEALER, ME)
    assert not status["key_set"] and status["base_url"] == "http://pc-de-camille:11434/v1" and status["service"] == "pc-de-camille"
    assert status["service_short"] == "pc-de-camille"
    # Adresse libre : la clé est facultative.
    assert status["ready"]
    vision.update(conn, SEALER, ME, {"api_key": KEY})
    vision.update(conn, SEALER, ME, {"base_url": "https://ailleurs.example/v1"})
    assert not vision.status(conn, s, SEALER, ME)["key_set"]
    for bad in ("ftp://x", "https://moi:secret@x.example", "pas une adresse", "https://x.example/?k=1"):
        assert code(lambda: vision.update(conn, SEALER, ME, {"base_url": bad})) == "vision_url_invalid"
    assert code(lambda: vision.update(conn, SEALER, ME, {"api_key": "avec espace"})) == "vision_key_invalid"
    assert code(lambda: vision.update(conn, SEALER, ME, {"model": "deux mots"})) == "vision_model_invalid"
    assert code(lambda: vision.update(conn, SEALER, ME, {"provider": "inconnu"})) == "vision_provider_invalid"
    assert code(lambda: vision.update(conn, SEALER, OTHER, {"provider": "custom"})) == "vision_url_invalid"
    # Retirer le service efface tout, sauf le mode et le plafond.
    vision.update(conn, SEALER, ME, {"mode": "mine", "limit": 7})
    vision.update(conn, SEALER, ME, {"provider": ""})
    status = vision.status(conn, s, SEALER, ME)
    assert status["provider"] is None and status["model"] == "" and not status["key_set"]
    assert status["mode"] == "mine" and status["limit"] == 7


def test_check(conn, monkeypatch):
    seen = []

    def models(provider, url, key):
        seen.append((provider, url, key))
        return ["gpt-5-mini", "gpt-autre"]

    monkeypatch.setattr(vision, "list_models", models)
    assert code(lambda: vision.check(conn, SEALER, ME)) == "vision_no_service"
    vision.update(conn, SEALER, ME, {"provider": "openai"})
    assert code(lambda: vision.check(conn, SEALER, ME)) == "vision_key_missing"
    vision.update(conn, SEALER, ME, {"api_key": KEY})
    assert vision.check(conn, SEALER, ME) == {"ok": True, "model_found": True}
    assert seen[-1] == ("openai", "https://api.openai.com/v1", KEY)
    assert vision.status(conn, settings_path(), SEALER, ME)["checked_at"]
    vision.update(conn, SEALER, ME, {"model": "gpt-introuvable"})
    assert vision.check(conn, SEALER, ME)["model_found"] is False


def settings_path():
    import tempfile
    from pathlib import Path

    return make_settings(Path(tempfile.mkdtemp()))


def test_adopt_legacy_admin_key(conn):
    legacy = SEALER.seal(KEY.encode(), vision.LEGACY_KEY_CONTEXT)
    for key, value in (("vision_claude_key", legacy), ("vision_mode", "claude"), ("vision_claude_limit", "20")):
        conn.execute("INSERT INTO app_settings (key, value) VALUES (?, ?)", (key, value))
    assert vision.adopt_legacy(conn, SEALER) is True
    status = vision.status(conn, settings_path(), SEALER, ME)
    assert status["provider"] == "anthropic" and status["key_hint"] == "1234" and status["mode"] == "mine" and status["limit"] == 20
    assert vision._key(conn, SEALER, ME) == KEY
    assert conn.execute("SELECT COUNT(*) FROM app_settings WHERE key LIKE 'vision_%'").fetchone()[0] == 0
    # Une seule fois ; rien pour l'autre compte.
    assert vision.adopt_legacy(conn, SEALER) is False
    assert vision.status(conn, settings_path(), SEALER, OTHER)["provider"] is None


def test_house_model_set_in_the_interface(conn, tmp_path, calls, monkeypatch):
    # Sans variable : pas de modèle de la maison, jusqu'à ce que l'administrateur le règle.
    s = settings(tmp_path, ollama=False)
    assert vision.house_status(conn, s)["configured"] is False
    assert code(lambda: vision.read(conn, s, SEALER, ME, b"jpeg")) == "vision_unavailable"
    vision.update_house(conn, {"url": "http://nas-maison:11434/", "model": "llava"})
    assert vision.house(conn, s) == {"url": "http://nas-maison:11434", "model": "llava", "models": {"label": "", "recipe": "", "translation": ""}}
    assert vision.read(conn, s, SEALER, ME, b"jpeg")["reader"] == "house"
    assert calls["ollama"][-1] == ("http://nas-maison:11434", "llava")
    assert vision.status(conn, s, SEALER, OTHER)["house"] == {"configured": True, "model": "llava", "trial_seconds": None}
    # La variable n'est qu'une valeur de départ : le réglage de l'interface l'emporte, même vide.
    with_env = settings(tmp_path)
    assert vision.house_status(conn, with_env)["url"] == "http://nas-maison:11434"
    vision.update_house(conn, {"url": ""})
    assert vision.house_status(conn, with_env)["configured"] is False
    assert code(lambda: vision.update_house(conn, {"url": "nas:11434"})) == "vision_url_invalid"
    assert code(lambda: vision.check_house(conn, with_env)) == "vision_house_missing"
    vision.update_house(conn, {"url": "http://nas-maison:11434", "model": "qwen2.5vl"})

    def tags(url, timeout):
        assert url == "http://nas-maison:11434/api/tags"
        return httpx.Response(200, json={"models": [{"name": "qwen2.5vl:latest"}, {"name": "llava:7b"}]}, request=httpx.Request("GET", url))

    monkeypatch.setattr(vision.httpx, "get", tags)
    checked = vision.check_house(conn, s)
    assert checked["model_found"] is True and vision.house_status(conn, s)["checked_at"]
    # Le test fait lire une petite image au modèle : réponse et temps.
    assert checked["trial"]["ok"] is True and checked["trial"]["text"] == vision.TRIAL_TEXT
    assert calls["ollama"][-1] == ("http://nas-maison:11434", "qwen2.5vl")
    assert vision.status(conn, s, SEALER, OTHER)["house"]["trial_seconds"] == checked["trial"]["seconds"]
    vision.update_house(conn, {"model": "mistral"})
    # Autre modèle : l'essai et la vérification précédents ne valent plus.
    assert vision.house_status(conn, s)["trial_seconds"] is None and vision.house_status(conn, s)["checked_at"] is None
    checked = vision.check_house(conn, s)
    assert checked["model_found"] is False and "trial" not in checked
    # Sans étiquette, Ollama cherche « :latest » : « llava » ne désigne pas « llava:7b ».
    vision.update_house(conn, {"model": "llava"})
    assert vision.check_house(conn, s)["model_found"] is False
    vision.update_house(conn, {"model": "llava:7b"})
    assert vision.check_house(conn, s)["model_found"] is True


def test_house_check_reports_trial_failure(conn, tmp_path, monkeypatch):
    s = settings(tmp_path)
    monkeypatch.setattr(vision.httpx, "get", lambda url, timeout: httpx.Response(
        200, json={"models": [{"name": "qwen2.5vl:latest"}]}, request=httpx.Request("GET", url)))

    def slow(url, json, timeout):
        # Essai de lecture (image) pour les étiquettes et les recettes, de traduction (texte) pour la traduction.
        assert (json["format"] == vision.TRIAL.schema and json["messages"][0]["images"]) or json["format"] == vision.TEXTS_SCHEMA
        raise httpx.ReadTimeout("trop long")

    monkeypatch.setattr(vision.httpx, "post", slow)
    trial = vision.check_house(conn, s)["trial"]
    assert trial["ok"] is False and trial["code"] == "vision_local_timeout" and trial["seconds"] >= 0

    def down(url, timeout):
        raise httpx.ConnectError("refusé")

    monkeypatch.setattr(vision.httpx, "get", down)
    assert code(lambda: vision.check_house(conn, s)) == "vision_local_unreachable"


def test_house_model_per_usage(conn, tmp_path, monkeypatch):
    """Un modèle par usage : vide, le modèle par défaut ; le test essaie chacun sur son usage."""
    s = settings(tmp_path)
    vision.update_house(conn, {"url": "http://nas-maison:11434", "model": "qwen2.5vl"})
    vision.update_house(conn, {"models": {"recipe": "qwen2.5vl:32b", "translation": " mistral-small "}})
    home = vision.house(conn, s)
    assert home["models"] == {"label": "", "recipe": "qwen2.5vl:32b", "translation": "mistral-small"}
    assert [vision.house_model(home, u) for u in vision.USAGES] == ["qwen2.5vl", "qwen2.5vl:32b", "mistral-small"]
    assert code(lambda: vision.update_house(conn, {"models": {"recipe": "deux mots"}})) == "vision_model_invalid"
    assert code(lambda: vision.update_house(conn, {"models": {"autre": "x"}})) == "vision_model_invalid"
    monkeypatch.setattr(vision.httpx, "get", lambda url, timeout: httpx.Response(
        200, json={"models": [{"name": "qwen2.5vl:latest"}, {"name": "mistral-small:latest"}]}, request=httpx.Request("GET", url)))
    asked = []

    def post(url, json, timeout):
        asked.append((json["model"], bool(json["messages"][0].get("images"))))
        content = '{"texts": ["Lemon roast chicken"]}' if json["format"] == vision.TEXTS_SCHEMA else '{"text": "POPOTE 2019"}'
        return httpx.Response(200, json={"message": {"content": content}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(vision.httpx, "post", post)
    checked = vision.check_house(conn, s)
    usages = {u["usage"]: u for u in checked["usages"]}
    assert usages["label"]["model"] == "qwen2.5vl" and usages["label"]["trial"]["ok"] and not usages["label"]["own"]
    # Modèle des recettes absent d'Ollama : signalé, sans essai.
    assert usages["recipe"]["model_found"] is False and "trial" not in usages["recipe"]
    assert usages["translation"]["trial"] == {"ok": True, "seconds": usages["translation"]["trial"]["seconds"], "text": "Lemon roast chicken"}
    # Un essai d'image pour le modèle des étiquettes, un essai de texte pour celui de la traduction.
    assert asked == [("qwen2.5vl", True), ("mistral-small", False)]
    # Une lecture de recette passe par son modèle ; vider le champ revient au modèle par défaut.
    vision.update_house(conn, {"models": {"recipe": ""}})
    assert vision.house(conn, s)["models"]["recipe"] == ""


def mock_service(monkeypatch, handler):
    """Faux service d'IA derrière la garde du réseau (netguard) : handler(request) → Response."""
    monkeypatch.setattr(vision, "transport", httpx.MockTransport(handler))


def test_ask_openai_request(monkeypatch):
    sent = []

    def post(request):
        body = json.loads(request.content)
        sent.append({"url": str(request.url), "body": body, "headers": request.headers})
        if body["response_format"]["type"] == "json_schema" and len(sent) == 1 and refuse_schema["on"]:
            return httpx.Response(400, json={"error": "response_format"})
        content = '```json\n{"type": "whisky"}\n```'
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    refuse_schema = {"on": False}
    mock_service(monkeypatch, post)
    assert vision.ask_openai("https://api.essai.example/v1", KEY, "modele-essai", "aW1hZ2U=") == {"type": "whisky"}
    body = sent[0]["body"]
    assert sent[0]["url"] == "https://api.essai.example/v1/chat/completions" and sent[0]["headers"]["authorization"] == f"Bearer {KEY}"
    assert body["model"] == "modele-essai" and body["response_format"]["json_schema"]["schema"] == vision.SCHEMA
    assert body["messages"][0]["content"][1]["image_url"]["url"] == "data:image/jpeg;base64,aW1hZ2U="
    # Un service qui ne connaît pas le schéma : seconde demande en JSON simple ; sans clé, pas d'en-tête.
    sent.clear()
    refuse_schema["on"] = True
    assert vision.ask_openai("http://pc:11434/v1", "", "m", "aW1hZ2U=") == {"type": "whisky"}
    assert [s["body"]["response_format"]["type"] for s in sent] == ["json_schema", "json_object"] and "authorization" not in sent[0]["headers"]

    for status, expected in ((401, "vision_key_rejected"), (429, "vision_busy"), (404, "vision_model_unknown"), (500, "vision_remote_failed")):
        mock_service(monkeypatch, lambda request, status=status: httpx.Response(status))
        assert code(lambda: vision.ask_openai("https://x.example/v1", KEY, "m", "aW1hZ2U=")) == expected


def test_custom_service_on_local_network_needs_admin(monkeypatch):
    """Un service d'IA sur le réseau local n'est joint que si l'administrateur autorise son nom."""
    reached = []
    mock_service(monkeypatch, lambda request: reached.append(request.url.host) or httpx.Response(200, json={"data": []}))
    monkeypatch.setattr(netguard, "_local_hosts", frozenset())
    assert code(lambda: vision.list_models("custom", "http://ollama.maison.lan:11434/v1", "")) == "vision_url_private"
    assert code(lambda: vision.ask_openai("http://ollama.maison.lan/v1", "", "m", "aW1hZ2U=")) == "vision_url_private"
    assert reached == []
    monkeypatch.setattr(netguard, "_local_hosts", frozenset({"ollama.maison.lan"}))
    assert vision.list_models("custom", "http://ollama.maison.lan:11434/v1", "") == []
    assert reached == ["ollama.maison.lan"]


def test_list_models(monkeypatch):
    def get(request):
        assert str(request.url) == "https://x.example/v1/models"
        if request.headers.get("Authorization") != f"Bearer {KEY}":
            return httpx.Response(401)
        return httpx.Response(200, json={"data": [{"id": "models/gemini-essai"}, {"id": "autre"}]})

    mock_service(monkeypatch, get)
    assert vision.list_models("gemini", "https://x.example/v1", KEY) == ["gemini-essai", "autre"]
    assert code(lambda: vision.list_models("openai", "https://x.example/v1", "mauvaise-cle")) == "vision_key_rejected"


def ollama_reply(content, status=200):
    def post(url, json, timeout):
        return httpx.Response(status, json={"message": {"content": content}} if status == 200 else {"error": content}, request=httpx.Request("POST", url))

    return post


def test_ask_ollama_request(monkeypatch, tmp_path):
    sent = {}
    flat = {"type": "gin", "name": "Gin d'Essai", "producer": "Distillerie Fictive", "abv": "41.5", "unsure": ["abv"]}

    def post(url, json, timeout):
        sent.update(url=url, body=json, timeout=timeout)
        return httpx.Response(200, json={"message": {"content": vision.json.dumps(flat)}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(vision.httpx, "post", post)
    answer = vision.ask_ollama("http://ollama:11434", "qwen2.5vl", "aW1hZ2U=")
    # Lecture rapide de la maison : consigne courte, réponse à plat remise en triplets.
    assert sent["url"] == "http://ollama:11434/api/chat"
    body = sent["body"]
    assert body["model"] == "qwen2.5vl" and body["format"] == vision.HOUSE_SCHEMA
    assert body["messages"][0]["content"] == vision.HOUSE_PROMPT and body["messages"][0]["images"] == ["aW1hZ2U="]
    assert body["think"] is False and body["keep_alive"] == vision.HOUSE_KEEP_ALIVE
    assert body["options"] == {"temperature": 0, "num_predict": vision.HOUSE_MAX_TOKENS}
    assert answer["type"] == "gin" and answer["name"] == field("Gin d'Essai")
    assert answer["abv"] == field("41.5", sure=False) and answer["vintage"] == field("", False, True)
    draft = vision.draft(answer, "house")
    assert draft["fields"]["name"] == "Gin d'Essai" and draft["origin"]["abv"]["confidence"] != draft["origin"]["name"]["confidence"]


def test_ask_ollama_retries_without_think(monkeypatch):
    bodies = []

    def post(url, json, timeout):
        bodies.append(dict(json))
        if "think" in json:
            return httpx.Response(400, json={"error": "model does not support thinking: think"}, request=httpx.Request("POST", url))
        return httpx.Response(200, json={"message": {"content": '{"type": "rum", "name": "Rhum"}'}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(vision.httpx, "post", post)
    assert vision.ask_ollama("http://ollama:11434", "llava", "aW1hZ2U=")["name"]["value"] == "Rhum"
    assert "think" in bodies[0] and "think" not in bodies[1]


@pytest.mark.parametrize("failure, expected, values", [
    (httpx.ConnectError("refusé"), "vision_local_unreachable", {}),
    (httpx.ConnectTimeout("pas de réponse"), "vision_local_unreachable", {}),
    (httpx.ReadTimeout("trop long"), "vision_local_timeout", {"seconds": int(vision.OLLAMA_TIMEOUT)}),
    (httpx.RemoteProtocolError("coupé"), "vision_local_failed", {}),
])
def test_ask_ollama_failures(monkeypatch, caplog, failure, expected, values):
    def broken(url, json, timeout):
        raise failure

    monkeypatch.setattr(vision.httpx, "post", broken)
    with pytest.raises(VisionError) as raised, caplog.at_level("WARNING", logger="popote.vision"):
        vision.ask_ollama("http://ollama:11434", "qwen2.5vl", "aW1hZ2U=")
    assert raised.value.code == expected and raised.value.values == values
    # La cause est notée dans les journaux, sans l'image.
    assert "http://ollama:11434" in caplog.text and "aW1hZ2U=" not in caplog.text


def test_ask_ollama_answers(monkeypatch, caplog):
    monkeypatch.setattr(vision.httpx, "post", ollama_reply("model 'qwen3-vl' not found", 404))
    with pytest.raises(VisionError) as raised:
        vision.ask_ollama("http://ollama:11434", "qwen3-vl", "aW1hZ2U=")
    assert raised.value.code == "vision_local_model_missing" and raised.value.values == {"model": "qwen3-vl"}
    monkeypatch.setattr(vision.httpx, "post", ollama_reply("plus de mémoire", 500))
    assert code(lambda: vision.ask_ollama("http://ollama:11434", "m", "aW1hZ2U=")) == "vision_local_failed"
    with caplog.at_level("WARNING", logger="popote.vision"):
        monkeypatch.setattr(vision.httpx, "post", ollama_reply('{"type": "wine", "name": "coup'))
        assert code(lambda: vision.ask_ollama("http://ollama:11434", "m", "aW1hZ2U=")) == "vision_local_unreadable"
        monkeypatch.setattr(vision.httpx, "post", ollama_reply('["pas un objet"]'))
        assert code(lambda: vision.ask_ollama("http://ollama:11434", "m", "aW1hZ2U=")) == "vision_local_unreadable"
    assert "illisible" in caplog.text


def jpeg(width, height):
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(out, "JPEG")
    return out.getvalue()


def test_house_gets_a_smaller_photo(conn, tmp_path, calls):
    from PIL import Image

    s = settings(tmp_path)
    vision.read(conn, s, SEALER, ME, jpeg(1600, 1200))
    sent = Image.open(vision.io.BytesIO(vision.base64.b64decode(calls["ollama_image"])))
    assert sent.size == (vision.HOUSE_IMAGE_SIDE, 768)
    # Photo déjà petite, ou illisible : envoyée telle quelle.
    small = jpeg(800, 600)
    assert vision.shrink(small) is small and vision.shrink(b"jpeg") == b"jpeg"
    vision.read(conn, s, SEALER, ME, b"jpeg")
    assert calls["ollama_image"] == vision.base64.b64encode(b"jpeg").decode()


def test_ask_claude_request(monkeypatch):
    from types import SimpleNamespace

    import anthropic

    sent = {}

    class Fake:
        def __init__(self, api_key, timeout, max_retries):
            sent["key"] = api_key
            self.messages = SimpleNamespace(create=self.create)

        def create(self, **request):
            sent["request"] = request
            return SimpleNamespace(stop_reason=sent.get("stop", "end_turn"), content=[
                SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text='{"type": "rum"}'),
            ])

    monkeypatch.setattr(anthropic, "Anthropic", Fake)
    assert vision.ask_claude(KEY, "claude-opus-5-5", "aW1hZ2U=") == {"type": "rum"}
    request = sent["request"]
    assert sent["key"] == KEY and request["model"] == "claude-opus-5-5"
    assert request["output_config"]["format"] == {"type": "json_schema", "schema": vision.SCHEMA}
    assert request["messages"][0]["content"][0]["source"] == {"type": "base64", "media_type": "image/jpeg", "data": "aW1hZ2U="}
    sent["stop"] = "refusal"
    assert code(lambda: vision.ask_claude(KEY, "claude-opus-5-5", "aW1hZ2U=")) == "vision_remote_failed"
