import pytest

from app import users
from app.db import connect, migrate


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    return conn


def ident(sub, groups=()):
    return users.Identity(subject=sub, username=sub, display_name=sub.title(), groups=tuple(groups))


def test_first_account_is_admin_without_admin_group(conn):
    first = users.login(conn, ident("alice"))
    second = users.login(conn, ident("bob"))
    assert users.profile(conn, first)["user"]["is_admin"] is True
    assert users.profile(conn, second)["user"]["is_admin"] is False


def test_admin_group_followed_at_each_login(conn):
    uid = users.login(conn, ident("alice", ["famille"]), admin_group="admins")
    assert users.profile(conn, uid)["user"]["is_admin"] is False
    users.login(conn, ident("alice", ["famille", "admins"]), admin_group="admins")
    assert users.profile(conn, uid)["user"]["is_admin"] is True
    users.login(conn, ident("alice", ["famille"]), admin_group="admins")
    assert users.profile(conn, uid)["user"]["is_admin"] is False


def test_login_is_idempotent_and_updates_name(conn):
    uid = users.login(conn, ident("alice"))
    again = users.login(conn, users.Identity(subject="alice", display_name="Alice Martin"))
    assert again == uid
    assert users.profile(conn, uid)["user"]["name"] == "Alice Martin"


def test_default_profile(conn):
    profile = users.profile(conn, users.login(conn, ident("alice")))
    assert profile["settings"] == {"theme": "auto", "accent": "terracotta", "language": "fr", "onboarded": False}
    modules = {m["id"]: m for m in profile["modules"]}
    assert modules["recipes"] == {"id": "recipes", "available": True, "enabled": True}
    assert modules["cellar"] == {"id": "cellar", "available": False, "enabled": False}
    assert list(modules) == ["recipes", "stock", "cellar"]


def test_update_settings(conn):
    uid = users.login(conn, ident("alice"))
    users.update_settings(conn, uid, {"theme": "dark", "accent": "olive", "onboarded": True})
    assert users.profile(conn, uid)["settings"]["accent"] == "olive"
    with pytest.raises(ValueError):
        users.update_settings(conn, uid, {"accent": "fluo"})
    with pytest.raises(ValueError):
        users.update_settings(conn, uid, {"theme": "light", "unknown": 1})
    # Rien n'est appliqué quand une valeur est refusée.
    assert users.profile(conn, uid)["settings"]["theme"] == "dark"


def test_modules_are_per_user(conn):
    alice = users.login(conn, ident("alice"))
    bob = users.login(conn, ident("bob"))
    users.set_module(conn, alice, "recipes", False)
    assert users.modules(conn, alice)[0]["enabled"] is False
    assert users.modules(conn, bob)[0]["enabled"] is True
    with pytest.raises(ValueError):
        users.set_module(conn, alice, "stock", True)
    with pytest.raises(KeyError):
        users.set_module(conn, alice, "garage", True)
