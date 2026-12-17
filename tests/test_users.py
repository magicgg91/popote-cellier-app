import pytest

from app import users
from app.db import connect, migrate
from tests.conftest import add_user


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    return conn


def test_default_profile(conn):
    profile = users.profile(conn, add_user(conn, "alice", "Alice"))
    assert profile["settings"] == {"theme": "auto", "accent": "terracotta", "language": "auto", "onboarded": False, "show_nutrition": False}
    modules = {m["id"]: m for m in profile["modules"]}
    assert modules["recipes"] == {"id": "recipes", "available": True, "allowed": True, "enabled": True}
    assert modules["cellar"] == {"id": "cellar", "available": True, "allowed": True, "enabled": True}
    assert list(modules) == ["recipes", "stock", "cellar", "planning", "meals"]


def test_unavailable_module(conn, monkeypatch):
    # Un module pas encore livré : ni autorisé ni activable.
    monkeypatch.setitem(users.MODULES, "garden", False)
    alice = add_user(conn, "alice", "Alice")
    bob = add_user(conn, "bob", "Bob", admin=False)
    assert next(m for m in users.modules(conn, alice) if m["id"] == "garden") == {"id": "garden", "available": False, "allowed": False, "enabled": False}
    with pytest.raises(ValueError):
        users.set_module(conn, alice, "garden", True)
    with pytest.raises(ValueError):
        users.set_allowed(conn, bob, "garden", True)


def test_update_settings(conn):
    uid = add_user(conn, "alice", "Alice")
    users.update_settings(conn, uid, {"theme": "dark", "accent": "olive", "onboarded": True})
    assert users.profile(conn, uid)["settings"]["accent"] == "olive"
    with pytest.raises(ValueError):
        users.update_settings(conn, uid, {"accent": "fluo"})
    with pytest.raises(ValueError):
        users.update_settings(conn, uid, {"theme": "light", "unknown": 1})
    # Rien n'est appliqué quand une valeur est refusée.
    assert users.profile(conn, uid)["settings"]["theme"] == "dark"


def test_modules_are_per_user(conn):
    alice = add_user(conn, "alice", "Alice")
    bob = add_user(conn, "bob", "Bob")
    users.set_module(conn, alice, "recipes", False)
    assert users.modules(conn, alice)[0]["enabled"] is False
    assert users.modules(conn, bob)[0]["enabled"] is True
    with pytest.raises(KeyError):
        users.set_module(conn, alice, "garage", True)


def test_module_grants(conn):
    admin = add_user(conn, "alice", "Alice", admin=True)
    bob = add_user(conn, "bob", "Bob", admin=False)
    users.set_allowed(conn, bob, "stock", False)
    stock = next(m for m in users.modules(conn, bob) if m["id"] == "stock")
    # Retiré par l'admin : ni autorisé ni affiché, et la personne ne peut pas le réactiver.
    assert stock == {"id": "stock", "available": True, "allowed": False, "enabled": False}
    with pytest.raises(PermissionError):
        users.set_module(conn, bob, "stock", True)
    # Son propre choix est gardé : rendu par l'admin, le module revient comme il était.
    users.set_allowed(conn, bob, "recipes", False)
    users.set_allowed(conn, bob, "recipes", True)
    assert users.modules(conn, bob)[0]["enabled"] is True
    # Un admin a toujours tous les modules.
    users.set_allowed(conn, admin, "stock", False)
    assert users.module_allowed(conn, admin, "stock")
    with pytest.raises(KeyError):
        users.set_allowed(conn, bob, "garage", True)


def test_language_migration(tmp_path):
    """Avant l'anglais, chacun avait « fr » sans l'avoir choisi : la migration passe à « auto »."""
    from app.db import list_migrations

    conn = connect(tmp_path / "old.sqlite3")
    old = tmp_path / "old-migrations"
    old.mkdir()
    for version, file in list_migrations():
        if version <= 13:
            (old / file.name).write_text(file.read_text(encoding="utf-8"), encoding="utf-8")
    migrate(conn, old)
    uid = add_user(conn, "alice", "Alice")
    conn.execute("UPDATE user_settings SET theme = 'dark', accent = 'olive' WHERE user_id = ?", (uid,))
    assert migrate(conn)[0] == 14
    assert users.profile(conn, uid)["settings"] == {"theme": "dark", "accent": "olive", "language": "auto", "onboarded": False, "show_nutrition": False}
    with pytest.raises(Exception):
        conn.execute("UPDATE user_settings SET language = 'de' WHERE user_id = ?", (uid,))


def test_language_follows_setting_then_browser(conn):
    uid = add_user(conn, "alice", "Alice")
    assert users.language(conn, uid) == "fr"
    assert users.language(conn, uid, "en-GB,en;q=0.9,fr;q=0.8") == "en"
    assert users.language(conn, uid, "de-DE,fr;q=0.5,en;q=0.7") == "en"
    assert users.language(conn, uid, "de, it;q=x") == "fr"
    users.update_settings(conn, uid, {"language": "fr"})
    assert users.language(conn, uid, "en-GB") == "fr"
