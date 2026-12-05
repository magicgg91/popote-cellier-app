import base64

import pytest

from app.config import DEV_MASTER_KEY, Settings
from tests.conftest import TEST_SECRET_KEY

PROD = {"POPOTE_PUBLIC_URL": "https://popote.exemple.fr", "POPOTE_SECRET_KEY": TEST_SECRET_KEY}


def settings(tmp_path, **env):
    return Settings.from_env({"DATA_DIR": str(tmp_path), **env})


def test_master_key_comes_from_variable(tmp_path):
    s = settings(tmp_path, **PROD)
    assert s.master_key() == base64.b64decode(TEST_SECRET_KEY) and len(s.master_key()) == 32
    assert list(tmp_path.iterdir()) == []  # aucun fichier de clé créé


def test_master_key_required_outside_development(tmp_path):
    env = {"POPOTE_PUBLIC_URL": "https://popote.exemple.fr"}
    assert any("POPOTE_SECRET_KEY est obligatoire" in e for e in settings(tmp_path, **env).check())
    assert settings(tmp_path, POPOTE_DEV_USER="Camille").master_key() == DEV_MASTER_KEY


@pytest.mark.parametrize("value", ["pas-du-base64!", base64.b64encode(b"trop courte").decode()])
def test_master_key_must_be_32_bytes_of_base64(tmp_path, value):
    errors = settings(tmp_path, **{**PROD, "POPOTE_SECRET_KEY": value}).check()
    assert errors == ["POPOTE_SECRET_KEY doit contenir 32 octets en base64 (créez-la avec : openssl rand -base64 32)"]


def test_legacy_key_file_still_read_without_variable(tmp_path):
    key = bytes(range(32))
    (tmp_path / "secret.key").write_text(base64.b64encode(key).decode() + "\n")
    s = settings(tmp_path, POPOTE_PUBLIC_URL="https://popote.exemple.fr")
    assert s.check() == [] and s.master_key() == key


def test_defaults(tmp_path):
    s = settings(tmp_path, **PROD)
    assert s.check() == []
    assert (s.oidc, s.local_login, s.session_days, s.oidc_name, s.oidc_client_id) == (False, True, 30, "SSO", "popote-cellier")
    assert s.session_max_age == 30 * 86400 and s.secure_cookies


def test_public_url_required_outside_development(tmp_path):
    no_url = settings(tmp_path, POPOTE_SECRET_KEY=TEST_SECRET_KEY)
    assert no_url.check() == ["POPOTE_PUBLIC_URL est obligatoire (adresse publique de l'application)"]
    assert settings(tmp_path, POPOTE_DEV_USER="Camille").check() == []
    assert len(settings(tmp_path, POPOTE_DEV_USER="Camille", **PROD).check()) == 1


def test_session_days(tmp_path):
    assert settings(tmp_path, POPOTE_SESSION_DAYS="7", **PROD).session_max_age == 7 * 86400
    assert settings(tmp_path, POPOTE_SESSION_DAYS="jamais", **PROD).check()
    assert settings(tmp_path, POPOTE_SESSION_DAYS="0", **PROD).check()


def test_oidc_needs_issuer(tmp_path):
    env = {**PROD, "POPOTE_OIDC": "on", "POPOTE_OIDC_ISSUER": "https://oidc.exemple.fr/"}
    s = settings(tmp_path, **env)
    assert s.oidc and s.oidc_issuer == "https://oidc.exemple.fr"
    assert s.check() == []  # le secret du client se saisit dans l'application
    assert len(settings(tmp_path, **{**env, "POPOTE_OIDC_ISSUER": ""}).check()) == 1
    assert settings(tmp_path, **{**env, "POPOTE_OIDC": "yes"}).oidc is False


def test_local_login_off_requires_oidc(tmp_path):
    assert settings(tmp_path, POPOTE_LOCAL_LOGIN="off", **PROD).check()


@pytest.mark.parametrize("old", ["APP_URL", "OIDC_ISSUER", "AUTH_DEV_USER", "OIDC_CLIENT_SECRET"])
def test_old_variable_names_are_reported(tmp_path, old):
    errors = settings(tmp_path, **{old: "x"}, **PROD).check()
    assert errors and errors[0].startswith(f"{old} n'est plus lue")


def test_invalid_config_stops_with_readable_message(tmp_path):
    from app.main import create_app

    with pytest.raises(SystemExit) as stop:
        create_app(settings(tmp_path, POPOTE_OIDC="on", POPOTE_OIDC_ISSUER="http://oidc.exemple.fr", **PROD))
    message = str(stop.value.code)
    assert message.startswith("Configuration invalide :\n- ")
    assert "POPOTE_OIDC_ISSUER" in message


def test_label_reading_settings():
    settings = Settings.from_env({"POPOTE_DEV_USER": "Camille", "POPOTE_OLLAMA_URL": "http://ollama:11434/"})
    assert settings.ollama_url == "http://ollama:11434" and settings.ollama_model == "qwen2.5vl"
    assert settings.check() == []
    wrong = Settings.from_env({"POPOTE_DEV_USER": "Camille", "POPOTE_OLLAMA_URL": "ollama:11434"})
    assert any("POPOTE_OLLAMA_URL" in error for error in wrong.check())
