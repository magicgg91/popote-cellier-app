"""Version de l'image et vérification d'une mise à jour (Réglages › À propos)."""

import json
from datetime import timedelta

import httpx
import pytest

from app import __version__, changelog, updates
from app.db import connect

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


# --- Version à venir (admin) : journal de la dernière image publiée, pas encore installée.

NEXT = "a" * 40


def remote_entries(*versions):
    return {"entries": [{"version": v, "date": "2026-12-20", "items": [{"kind": "new", "fr": f"Nouveauté {v}.", "en": f"New {v}."}]} for v in versions]}


def next_github(monkeypatch, head=NEXT, compare="ahead", remote=None, status=200, raw=None):
    """Faux GitHub : dernier passage de l'image, comparaison, journal distant."""
    calls = []

    def handler(request):
        url = str(request.url)
        calls.append(url)
        if status != 200:
            return httpx.Response(status, headers={"Location": "https://ailleurs.example/"})
        if "/actions/workflows/docker.yml/runs" in url:
            return httpx.Response(200, json={"workflow_runs": [{"head_sha": head}]})
        if "/compare/" in url:
            return httpx.Response(200, json={"status": compare, "ahead_by": 2 if compare == "ahead" else 0})
        if "/contents/web/changelog.json" in url:
            assert request.headers["Accept"] == "application/vnd.github.raw"
            return httpx.Response(200, content=raw if raw is not None else json.dumps(remote or remote_entries(51, 50, 49)).encode())
        return httpx.Response(404)

    monkeypatch.setattr(updates, "transport", httpx.MockTransport(handler))
    return calls


@pytest.fixture
def installed_49(monkeypatch):
    monkeypatch.setattr(changelog, "installed", lambda: changelog.clean_changelog(remote_entries(49, 48)))


def test_upcoming_available(monkeypatch, installed_49):
    calls = next_github(monkeypatch)
    result = updates.upcoming(True, env=ENV)
    assert result["status"] == "available"
    assert [e["version"] for e in result["entries"]] == [51, 50]
    assert calls[0].startswith("https://api.github.com/repos/exemple/popote/actions/workflows/docker.yml/runs?branch=main&status=success")
    assert calls[1] == f"https://api.github.com/repos/exemple/popote/compare/{SHA}...{NEXT}"
    assert calls[2] == f"https://api.github.com/repos/exemple/popote/contents/web/changelog.json?ref={NEXT}"


def test_upcoming_skips_installed_versions(monkeypatch, installed_49):
    # Une PR plus ancienne fusionnée après une plus récente : déjà installée, pas « à venir ».
    next_github(monkeypatch, remote=remote_entries(52, 48, 47))
    assert [e["version"] for e in updates.upcoming(True, env=ENV)["entries"]] == [52, 47]


def test_upcoming_at_most_ten(monkeypatch, installed_49):
    next_github(monkeypatch, remote=remote_entries(*range(70, 49, -1)))
    assert [e["version"] for e in updates.upcoming(True, env=ENV)["entries"]] == list(range(70, 60, -1))


def test_upcoming_nothing_new(monkeypatch, installed_49):
    calls = next_github(monkeypatch, head=SHA)
    assert updates.upcoming(True, env=ENV) == {"status": "none", "entries": []}
    assert len(calls) == 1
    updates.forget()
    next_github(monkeypatch, compare="behind")
    assert updates.upcoming(True, env=ENV)["status"] == "none"
    updates.forget()
    next_github(monkeypatch, remote=remote_entries(49, 48))
    assert updates.upcoming(True, env=ENV)["status"] == "none"


def test_upcoming_broken_remote_changelog(monkeypatch, installed_49):
    next_github(monkeypatch, raw=b'{"entries": [{"version": 50, "date": "2026-12-20", "items": [{"kind": "new", "fr": "<img>", "en": "x"}]}]}')
    assert updates.upcoming(True, env=ENV)["status"] == "none"
    updates.forget()
    next_github(monkeypatch, raw=b"pas du json")
    assert updates.upcoming(True, env=ENV) == {"status": "none", "entries": []}


def test_upcoming_too_big_or_redirected(monkeypatch, installed_49):
    next_github(monkeypatch, raw=b" " * (updates.NEXT_MAX_BYTES + 1))
    assert updates.upcoming(True, env=ENV)["status"] == "unknown"
    updates.forget()
    calls = next_github(monkeypatch, status=302)
    assert updates.upcoming(True, env=ENV)["status"] == "unknown"
    assert len(calls) == 1


def test_upcoming_disabled_dev_and_down(monkeypatch, installed_49):
    calls = next_github(monkeypatch)
    assert updates.upcoming(False, env=ENV)["status"] == "disabled"
    assert updates.upcoming(True, env={})["status"] == "dev"
    assert calls == []

    def down(request):
        raise httpx.ConnectError("injoignable")

    monkeypatch.setattr(updates, "transport", httpx.MockTransport(down))
    assert updates.upcoming(True, env=ENV) == {"status": "unknown", "entries": []}


def test_upcoming_kept_an_hour(monkeypatch, installed_49):
    calls = next_github(monkeypatch)
    start = updates.now()
    monkeypatch.setattr(updates, "now", lambda: start)
    updates.upcoming(True, env=ENV)
    updates.upcoming(True, env=ENV)
    assert len(calls) == 3
    monkeypatch.setattr(updates, "now", lambda: start + timedelta(minutes=50))
    updates.upcoming(True, env=ENV)
    assert len(calls) == 3
    monkeypatch.setattr(updates, "now", lambda: start + timedelta(minutes=63))
    updates.upcoming(True, env=ENV)
    assert len(calls) == 6


def test_api_upcoming_admin_only(logged_client, settings, monkeypatch, installed_49):
    monkeypatch.setenv("POPOTE_COMMIT", SHA)
    monkeypatch.setenv("POPOTE_SOURCE", "exemple/popote")
    remote = remote_entries(51, 50)
    remote["entries"][0]["items"].append({"kind": "fix", "fr": "Réservé.", "en": "Reserved.", "admin": True})
    next_github(monkeypatch, remote=remote)
    data = logged_client.get("/api/changelog/upcoming").json()
    assert data["status"] == "available" and [e["version"] for e in data["entries"]] == [51, 50]
    assert data["entries"][0]["items"][-1]["admin"] is True
    assert logged_client.post("/api/changelog/upcoming").status_code == 405
    conn = connect(settings.db_path)
    try:
        conn.execute("UPDATE users SET is_admin = 0")
    finally:
        conn.close()
    assert logged_client.get("/api/changelog/upcoming").status_code == 403


def test_api_upcoming_needs_a_session(client):
    assert client.get("/api/changelog/upcoming").status_code == 401
