"""Lecture des étiquettes : modes, secours par Claude, plafond mensuel, clé chiffrée,
brouillon de fiche et provenance. Les modèles sont simulés ; données inventées."""

import json

import httpx
import pytest

from app import vision
from app.db import connect, migrate
from app.sealing import Sealer
from app.vision import VisionError
from tests.conftest import make_settings

SEALER = Sealer(b"k" * 32)
KEY = "sk-ant-essai-0000000000001234"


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
    return conn


@pytest.fixture
def calls(monkeypatch):
    """Simule les deux lecteurs ; chaque test règle ce qu'ils répondent."""
    seen = {"ollama": [], "claude": [], "local": LABEL, "remote": LABEL}

    def ollama(settings, image_b64):
        seen["ollama"].append(image_b64)
        if isinstance(seen["local"], Exception):
            raise seen["local"]
        return seen["local"]

    def claude(key, model, image_b64):
        seen["claude"].append((key, model))
        if isinstance(seen["remote"], Exception):
            raise seen["remote"]
        return seen["remote"]

    monkeypatch.setattr(vision, "ask_ollama", ollama)
    monkeypatch.setattr(vision, "ask_claude", claude)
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
    assert vision.draft({"type": "beer"}, "claude")["fields"] == {"type": "wine", "details": {}}


def test_local_first_falls_back_to_claude(conn, tmp_path, calls):
    s = settings(tmp_path)
    assert vision.mode(conn) == "local_first"
    assert vision.available(conn, s, SEALER) == {"available": True, "remote": False}
    result = vision.read(conn, s, SEALER, b"jpeg")
    assert result["reader"] == "ollama" and result["fallback"] is False and calls["claude"] == []
    vision.update(conn, SEALER, {"api_key": KEY})
    assert vision.available(conn, s, SEALER) == {"available": True, "remote": True}
    # Le modèle local échoue, ou ne trouve pas de nom : Claude prend la suite, et compte.
    calls["local"] = VisionError("vision_local_failed")
    result = vision.read(conn, s, SEALER, b"jpeg")
    assert result["reader"] == "claude" and result["fallback"] is True
    assert calls["claude"] == [(KEY, "claude-opus-5-5")]
    calls["local"] = answer(name=field(""))
    assert vision.read(conn, s, SEALER, b"jpeg")["reader"] == "claude"
    assert vision.used(conn) == 2


def test_modes(conn, tmp_path, calls):
    s = settings(tmp_path)
    vision.update(conn, SEALER, {"api_key": KEY, "mode": "local"})
    calls["local"] = VisionError("vision_local_failed")
    # En local seulement, rien ne part chez Anthropic, même en cas d'échec.
    assert code(lambda: vision.read(conn, s, SEALER, b"jpeg")) == "vision_local_failed"
    assert calls["claude"] == []
    vision.update(conn, SEALER, {"mode": "claude"})
    assert vision.read(conn, s, SEALER, b"jpeg")["reader"] == "claude"
    vision.update(conn, SEALER, {"mode": "off"})
    assert code(lambda: vision.read(conn, s, SEALER, b"jpeg")) == "vision_off"
    assert vision.available(conn, s, SEALER)["available"] is False
    # Sans Ollama ni clé : indisponible.
    vision.update(conn, SEALER, {"mode": "local_first", "api_key": ""})
    assert code(lambda: vision.read(conn, settings(tmp_path, ollama=False), SEALER, b"jpeg")) == "vision_unavailable"
    assert code(lambda: vision.update(conn, SEALER, {"mode": "cloud"})) == "vision_mode_invalid"


def test_monthly_limit(conn, tmp_path, calls):
    s = settings(tmp_path, ollama=False)
    vision.update(conn, SEALER, {"api_key": KEY, "limit": 1})
    vision.read(conn, s, SEALER, b"jpeg")
    assert code(lambda: vision.read(conn, s, SEALER, b"jpeg")) == "vision_limit_reached"
    assert len(calls["claude"]) == 1
    # Plafond à 0 : Claude n'est plus proposé.
    vision.update(conn, SEALER, {"limit": 0})
    assert vision.available(conn, s, SEALER)["available"] is False
    assert code(lambda: vision.update(conn, SEALER, {"limit": -1})) == "vision_limit_invalid"


def test_key_is_sealed_and_never_shown(conn, tmp_path):
    vision.update(conn, SEALER, {"api_key": KEY})
    stored = conn.execute("SELECT value FROM app_settings WHERE key = 'vision_claude_key'").fetchone()["value"]
    assert KEY not in stored
    status = vision.status(conn, settings(tmp_path), SEALER)
    assert status["claude"]["key_set"] is True and status["claude"]["key_hint"] == "1234"
    assert KEY not in json.dumps(status)
    # Une autre clé maîtresse ne l'ouvre pas : comme sans clé.
    assert vision.claude_key(conn, Sealer(b"z" * 32)) == ""
    assert code(lambda: vision.update(conn, SEALER, {"api_key": "avec espace"})) == "vision_key_invalid"
    vision.update(conn, SEALER, {"api_key": ""})
    assert vision.status(conn, settings(tmp_path), SEALER)["claude"]["key_set"] is False


def test_ask_ollama_request(monkeypatch, tmp_path):
    sent = {}

    def post(url, json, timeout):
        sent.update(url=url, body=json)
        return httpx.Response(200, json={"message": {"content": '{"type": "gin"}'}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(vision.httpx, "post", post)
    assert vision.ask_ollama(settings(tmp_path), "aW1hZ2U=") == {"type": "gin"}
    assert sent["url"] == "http://ollama:11434/api/chat"
    assert sent["body"]["model"] == "qwen2.5vl" and sent["body"]["format"] == vision.SCHEMA
    assert sent["body"]["messages"][0]["images"] == ["aW1hZ2U="]

    def broken(url, json, timeout):
        raise httpx.ConnectError("refusé")

    monkeypatch.setattr(vision.httpx, "post", broken)
    assert code(lambda: vision.ask_ollama(settings(tmp_path), "aW1hZ2U=")) == "vision_local_failed"


def test_ask_claude_request(monkeypatch):
    import anthropic
    from types import SimpleNamespace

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
