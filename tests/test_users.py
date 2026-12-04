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
    assert profile["settings"] == {"theme": "auto", "accent": "terracotta", "language": "fr", "onboarded": False}
    modules = {m["id"]: m for m in profile["modules"]}
    assert modules["recipes"] == {"id": "recipes", "available": True, "enabled": True}
    assert modules["cellar"] == {"id": "cellar", "available": False, "enabled": False}
    assert list(modules) == ["recipes", "stock", "cellar"]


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
    with pytest.raises(ValueError):
        users.set_module(conn, alice, "cellar", True)
    with pytest.raises(KeyError):
        users.set_module(conn, alice, "garage", True)
