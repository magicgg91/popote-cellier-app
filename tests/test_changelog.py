"""« Quoi de neuf » : contrôle du journal, filtrage admin, numéros par compte, API. Données inventées."""

import copy
import os
from pathlib import Path

import pytest

from app import changelog
from app.changelog import ChangelogError, clean_changelog, entries_for, latest, news
from app.db import connect, migrate
from tests.conftest import add_user

WEB = Path(__file__).resolve().parent.parent / "web"

SAMPLE = {
    "entries": [
        {"version": 12, "date": "2026-12-10", "items": [
            {"kind": "new", "fr": "Une nouveauté.", "en": "Something new."},
            {"kind": "fix", "admin": True, "fr": "Réglage du serveur corrigé.", "en": "Server setting fixed."},
        ]},
        {"version": 11, "date": "2026-12-09", "items": [
            {"kind": "fix", "admin": True, "fr": "Seulement pour l'admin.", "en": "Admin only."},
        ]},
        {"version": 7, "date": "2026-12-01", "items": [
            {"kind": "better", "fr": "Plus rapide.", "en": "Faster."},
        ]},
    ]
}


def broken(change):
    data = copy.deepcopy(SAMPLE)
    change(data)
    return data


def test_clean_keeps_known_fields_only():
    data = broken(lambda d: (d["entries"][0].update(secret="x"), d["entries"][0]["items"][0].update(html="<b>", admin=False)))
    entries = clean_changelog(data)
    assert set(entries[0]) == {"version", "date", "items"}
    assert entries[0]["items"][0] == {"kind": "new", "fr": "Une nouveauté.", "en": "Something new."}
    assert entries[0]["items"][1]["admin"] is True
    assert [e["version"] for e in entries] == [12, 11, 7]


@pytest.mark.parametrize("change", [
    lambda d: d["entries"][0]["items"][0].update(fr="Un <script> caché"),
    lambda d: d["entries"][0]["items"][0].update(en="ligne\u0007"),
    lambda d: d["entries"][0]["items"][0].update(fr="   "),
    lambda d: d["entries"][0]["items"][0].pop("en"),
    lambda d: d["entries"][0]["items"][0].update(fr="x" * 301),
    lambda d: d["entries"][0]["items"][0].update(kind="update"),
    lambda d: d["entries"][0]["items"][0].update(admin="oui"),
    lambda d: d["entries"][0].update(items=[]),
    lambda d: d["entries"][0].update(items=[{"kind": "new", "fr": "a", "en": "a"}] * 21),
    lambda d: d["entries"][0].update(date="2026-02-30"),
    lambda d: d["entries"][0].update(date="2026-W50-3"),
    lambda d: d["entries"][0].update(version=True),
    lambda d: d["entries"][0].update(version="12"),
    lambda d: d["entries"][0].update(version=0),
    lambda d: d["entries"][1].update(version=12),
    lambda d: d["entries"].reverse(),
    lambda d: d.update(entries=[d["entries"][0]] * 501),
    lambda d: d.update(entries="pas une liste"),
])
def test_clean_refuses_the_whole_file(change):
    with pytest.raises(ChangelogError):
        clean_changelog(broken(change))


def test_entries_for_admin_and_others():
    entries = clean_changelog(SAMPLE)
    assert entries_for(entries, True) == entries
    family = entries_for(entries, False)
    # L'entrée 11 n'a que des lignes admin : elle disparaît ; la 12 perd sa ligne admin.
    assert [e["version"] for e in family] == [12, 7]
    assert family[0]["items"] == [{"kind": "new", "fr": "Une nouveauté.", "en": "Something new."}]
    assert latest(family) == 12 and latest([]) == 0


def test_news_rule():
    assert news(12, 0, 0) == {"banner": True, "badge": True}
    # Bandeau fermé : plus de bandeau, la pastille reste jusqu'à l'ouverture de la page.
    assert news(12, 7, 12) == {"banner": False, "badge": True}
    assert news(12, 12, 7) == {"banner": False, "badge": False}


def test_installed_changelog_is_valid_and_bilingual():
    entries = changelog.load(WEB / "changelog.json")
    for entry in entries:
        for item in entry["items"]:
            assert item["fr"].strip() and item["en"].strip()
    # Chaque PR ajoute une entrée en tête, avec son numéro (variable posée par la CI sur une PR).
    pr = os.environ.get("POPOTE_PR_NUMBER", "").strip()
    if pr:
        assert entries[0]["version"] == int(pr), f"web/changelog.json : ajoutez en tête l'entrée de la PR {pr}"


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(changelog, "installed", lambda: clean_changelog(SAMPLE))
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    return conn


def test_new_account_sees_no_banner(conn):
    uid = add_user(conn, "alix", "Alix")
    state = changelog.state(conn, uid, admin=True)
    assert state == {"latest": 12, "date": "2026-12-10", "seen": 12, "dismissed": 12}
    assert news(state["latest"], state["seen"], state["dismissed"]) == {"banner": False, "badge": False}


def test_existing_account_after_update(conn):
    uid = add_user(conn, "alix", "Alix")
    add_user(conn, "basile", "Basile", admin=False)
    conn.execute("UPDATE user_settings SET changelog_seen = 0, changelog_dismissed = 0")
    assert changelog.state(conn, uid, admin=True)["latest"] == 12
    other = conn.execute("SELECT id FROM users WHERE username = 'basile'").fetchone()["id"]
    # Basile ne voit pas les lignes admin : sa plus récente entrée reste la 12 (qui a une ligne pour lui).
    assert changelog.state(conn, other, admin=False) == {"latest": 12, "date": "2026-12-10", "seen": 0, "dismissed": 0}


def test_marks_only_go_up_and_stop_at_latest(conn):
    uid = add_user(conn, "alix", "Alix")
    conn.execute("UPDATE user_settings SET changelog_seen = 0, changelog_dismissed = 0")
    changelog.mark(conn, uid, dismissed=11)
    changelog.mark(conn, uid, seen=7)
    changelog.mark(conn, uid, seen=3, dismissed=5)
    state = changelog.state(conn, uid, admin=True)
    assert (state["seen"], state["dismissed"]) == (7, 11)
    changelog.mark(conn, uid, seen=999)
    assert changelog.state(conn, uid, admin=True)["seen"] == 12
    for bad in (-1, True, "12", 1.5):
        with pytest.raises(ValueError):
            changelog.mark(conn, uid, seen=bad)


def test_api_changelog(logged_client, settings):
    c = logged_client
    profile = c.get("/api/me").json()
    top = latest(changelog.installed())
    # Camille, créée au premier appel, ne voit pas « mis à jour ».
    assert profile["changelog"]["latest"] == top and profile["changelog"]["seen"] == top
    data = c.get("/api/changelog").json()
    assert data["entries"][0]["version"] == top and data["seen"] == top
    conn = connect(settings.db_path)
    conn.execute("UPDATE user_settings SET changelog_seen = 0, changelog_dismissed = 0")
    conn.commit()
    conn.close()
    assert c.post("/api/me/changelog", json={"dismissed": top}).json()["dismissed"] == top
    assert c.post("/api/me/changelog", json={"seen": top + 5}).json()["seen"] == top
    assert c.get("/api/me").json()["changelog"]["seen"] == top
    for body in ({"seen": -1}, {"seen": "3"}, {"seen": True}, {"other": 1}):
        assert c.post("/api/me/changelog", json=body).status_code == 422


def test_api_admin_lines_hidden_from_family(client, settings, monkeypatch):
    monkeypatch.setattr(changelog, "installed", lambda: clean_changelog(SAMPLE))
    conn = connect(settings.db_path)
    add_user(conn, "dominique", "Dominique")
    conn.commit()
    conn.close()
    client.get("/auth/login", follow_redirects=False)
    data = client.get("/api/changelog").json()
    assert [e["version"] for e in data["entries"]] == [12, 7]
    assert all(not item.get("admin") for e in data["entries"] for item in e["items"])
    assert client.get("/api/changelog/next").status_code == 403
    assert client.post("/api/changelog/next").status_code == 403


def test_broken_changelog_stops_the_server(monkeypatch, tmp_path):
    from app.main import create_app
    from tests.conftest import make_settings

    def refuse():
        raise ChangelogError("entrée 1 : date invalide")

    monkeypatch.setattr(changelog, "installed", refuse)
    with pytest.raises(SystemExit, match="changelog.json"):
        create_app(make_settings(tmp_path))
