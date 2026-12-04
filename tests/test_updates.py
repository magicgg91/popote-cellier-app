"""Version de l'image et vérification d'une mise à jour (Réglages › À propos)."""

from datetime import timedelta

import httpx
import pytest

from app import __version__, updates

SHA = "91bf53c0d6e2a4b8c1f0e9d8c7b6a5f4e3d2c1b0"
ENV = {"POPOTE_COMMIT": SHA, "POPOTE_SOURCE": "exemple/popote"}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    updates.forget()
    yield
    updates.forget()


def github(monkeypatch, status=200, body=None):
    """Faux GitHub : compte les appels et garde la dernière adresse demandée."""
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(status, json=body or {})

    monkeypatch.setattr(updates, "transport", httpx.MockTransport(handler))
    return calls


def test_about_from_the_image():
    about = updates.about(ENV)
    assert about["version"] == "91bf53c" and about["commit"] == SHA
    assert about["commit_url"] == f"https://github.com/exemple/popote/commit/{SHA}"
    assert about["author"] == "exemple" and about["author_url"] == "https://github.com/exemple"
    assert about["project_url"] == "https://github.com/exemple/popote"


def test_about_without_image_metadata():
    about = updates.about({})
    assert about["version"] == __version__ and about["commit"] == "" and about["commit_url"] == ""
    assert about["project_url"] == f"https://github.com/{updates.DEFAULT_SOURCE}"
    # Une valeur mal formée est ignorée.
    assert updates.about({"POPOTE_COMMIT": "pas-un-commit", "POPOTE_SOURCE": "https://ailleurs"})["project_url"].endswith(updates.DEFAULT_SOURCE)


def test_up_to_date(monkeypatch):
    calls = github(monkeypatch, body={"status": "identical", "ahead_by": 0, "behind_by": 0})
    result = updates.check(True, env=ENV)
    assert result["status"] == "up_to_date" and result["checked_at"]
    assert calls == [f"https://api.github.com/repos/exemple/popote/compare/{SHA}...main"]


def test_update_available(monkeypatch):
    github(monkeypatch, body={"status": "ahead", "ahead_by": 3, "behind_by": 0})
    result = updates.check(True, env=ENV)
    assert result["status"] == "available" and result["behind"] == 3
    assert result["compare_url"] == f"https://github.com/exemple/popote/compare/{SHA}...main"


@pytest.mark.parametrize("status", [404, 403, 500])
def test_github_refuses(monkeypatch, status):
    github(monkeypatch, status=status)
    assert updates.check(True, env=ENV)["status"] == "unknown"


def test_github_unreachable(monkeypatch):
    def down(request):
        raise httpx.ConnectError("injoignable")

    monkeypatch.setattr(updates, "transport", httpx.MockTransport(down))
    assert updates.check(True, env=ENV)["status"] == "unknown"


def test_answer_kept_then_refreshed(monkeypatch):
    calls = github(monkeypatch, body={"status": "identical", "ahead_by": 0})
    start = updates.now()
    monkeypatch.setattr(updates, "now", lambda: start)
    first = updates.check(True, env=ENV)
    # Gardée : ni la page suivante ni « Vérifier » dans la minute ne redemandent.
    assert updates.check(True, env=ENV) == first
    assert updates.check(True, force=True, env=ENV) == first
    assert len(calls) == 1
    monkeypatch.setattr(updates, "now", lambda: start + timedelta(minutes=2))
    updates.check(True, force=True, env=ENV)
    assert len(calls) == 2
    monkeypatch.setattr(updates, "now", lambda: start + updates.MAX_AGE + timedelta(minutes=3))
    updates.check(True, env=ENV)
    assert len(calls) == 3


def test_disabled_or_dev_asks_nothing(monkeypatch):
    calls = github(monkeypatch, body={"status": "identical"})
    assert updates.check(False, env=ENV) == {"status": "disabled"}
    assert updates.check(True, env={}) == {"status": "dev"}
    assert calls == []


def test_routes(logged_client, monkeypatch):
    monkeypatch.setenv("POPOTE_COMMIT", SHA)
    calls = github(monkeypatch, body={"status": "ahead", "ahead_by": 2})
    about = logged_client.get("/api/about").json()
    assert about["version"] == "91bf53c" and about["build"]
    assert logged_client.get("/api/about/update").json()["status"] == "available"
    assert logged_client.post("/api/about/update").json()["behind"] == 2
    assert len(calls) == 1


def test_routes_need_a_session(client):
    assert client.get("/api/about/update").status_code == 401
    assert client.post("/api/about/update").status_code == 401


def test_setting_off(tmp_path):
    from tests.conftest import make_settings

    assert make_settings(tmp_path).update_check is True
    assert make_settings(tmp_path, POPOTE_UPDATE_CHECK="off").update_check is False
