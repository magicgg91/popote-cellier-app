"""Secrets de l'instance : clé maîtresse en variable, le reste chiffré en base. Valeurs inventées."""

import base64

import pytest
from fastapi.testclient import TestClient

from app import keys
from app.db import connect, migrate
from app.main import create_app
from app.sealing import Sealer
from tests.conftest import TEST_SECRET_KEY, make_settings

PROD = {"POPOTE_DEV_USER": None, "POPOTE_PUBLIC_URL": "http://testserver"}


def stored(settings, key):
    conn = connect(settings.db_path)
    try:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None
    finally:
        conn.close()


def test_session_key_created_in_database_not_in_a_file(tmp_path):
    settings = make_settings(tmp_path, POPOTE_SECRET_KEY=TEST_SECRET_KEY, **PROD)
    create_app(settings)
    sealed = stored(settings, keys.SESSION_KEY)
    assert sealed
    assert sorted(p.name for p in tmp_path.iterdir() if not p.name.startswith("popote.sqlite3")) == []
    create_app(settings)
    assert stored(settings, keys.SESSION_KEY) == sealed  # gardée d'un démarrage à l'autre


def test_old_files_are_adopted_then_removed(tmp_path):
    master = bytes(range(32))
    (tmp_path / "secret.key").write_text(base64.b64encode(master).decode() + "\n")
    (tmp_path / "session.key").write_text("ancienne-cle-de-session\n")
    (tmp_path / "oidc-client-secret").write_text("ancien-secret-oidc-5678\n")
    legacy = make_settings(tmp_path, **PROD)
    create_app(legacy)
    assert not (tmp_path / "session.key").exists() and not (tmp_path / "oidc-client-secret").exists()
    assert (tmp_path / "secret.key").exists()  # seule copie de la clé tant que la variable manque
    conn = connect(legacy.db_path)
    sealer = Sealer(master)
    assert keys.session_key(conn, sealer) == "ancienne-cle-de-session"
    assert keys.oidc_secret(conn, sealer) == "ancien-secret-oidc-5678"
    conn.close()
    # La même clé copiée dans POPOTE_SECRET_KEY : le fichier disparaît.
    create_app(make_settings(tmp_path, POPOTE_SECRET_KEY=base64.b64encode(master).decode(), **PROD))
    assert not (tmp_path / "secret.key").exists()


def test_refuses_variable_different_from_old_key_file(tmp_path):
    (tmp_path / "secret.key").write_text(base64.b64encode(bytes(range(32))).decode())
    with pytest.raises(SystemExit) as stop:
        create_app(make_settings(tmp_path, POPOTE_SECRET_KEY=TEST_SECRET_KEY, **PROD))
    assert "diffère de l'ancienne clé" in str(stop.value.code)
    assert (tmp_path / "secret.key").exists()


def test_changed_master_key_renews_session_key(tmp_path):
    first = make_settings(tmp_path, POPOTE_SECRET_KEY=TEST_SECRET_KEY, **PROD)
    create_app(first)
    before = stored(first, keys.SESSION_KEY)
    other = base64.b64encode(b"\x01" * 32).decode()
    create_app(make_settings(tmp_path, POPOTE_SECRET_KEY=other, **PROD))
    assert stored(first, keys.SESSION_KEY) != before


@pytest.mark.parametrize("value", ["avec espace", "x" * 501])
def test_invalid_oidc_secret_refused(tmp_path, value):
    settings = make_settings(tmp_path)
    conn = connect(settings.db_path)
    migrate(conn)
    with pytest.raises(keys.KeysError):
        keys.set_oidc_secret(conn, Sealer(settings.master_key()), value)
    conn.close()


def test_short_secret_shows_no_hint(tmp_path):
    settings = make_settings(tmp_path)
    conn = connect(settings.db_path)
    migrate(conn)
    sealer = Sealer(settings.master_key())
    keys.set_oidc_secret(conn, sealer, "court")
    status = keys.oidc_status(conn, sealer, settings)
    assert status["secret_set"] and status["secret_hint"] == ""
    conn.close()


def test_dev_mode_needs_no_key(tmp_path):
    with TestClient(create_app(make_settings(tmp_path))) as client:
        assert client.get("/api/health").status_code == 200
