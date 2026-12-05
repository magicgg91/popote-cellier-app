import stat

import pytest

from app.config import Settings

PROD = {"POPOTE_PUBLIC_URL": "https://popote.exemple.fr"}


def settings(tmp_path, **env):
    return Settings.from_env({"DATA_DIR": str(tmp_path), **env})


def test_keys_generated_once_in_data_dir(tmp_path):
    s = settings(tmp_path, **PROD)
    assert s.session_secret() == s.session_secret()
    assert s.master_key() == s.master_key() and len(s.master_key()) == 32
    for name in ("session.key", "secret.key"):
        assert stat.S_IMODE((tmp_path / name).stat().st_mode) == 0o600


def test_defaults(tmp_path):
    s = settings(tmp_path, **PROD)
    assert s.check() == []
    assert (s.oidc, s.local_login, s.session_days, s.oidc_name, s.oidc_client_id) == (False, True, 30, "SSO", "popote-cellier")
    assert s.session_max_age == 30 * 86400 and s.secure_cookies


def test_public_url_required_outside_development(tmp_path):
    assert settings(tmp_path).check() == ["POPOTE_PUBLIC_URL est obligatoire (adresse publique de l'application)"]
    assert settings(tmp_path, POPOTE_DEV_USER="Camille").check() == []
    assert len(settings(tmp_path, POPOTE_DEV_USER="Camille", **PROD).check()) == 1


def test_session_days(tmp_path):
    assert settings(tmp_path, POPOTE_SESSION_DAYS="7", **PROD).session_max_age == 7 * 86400
    assert settings(tmp_path, POPOTE_SESSION_DAYS="jamais", **PROD).check()
    assert settings(tmp_path, POPOTE_SESSION_DAYS="0", **PROD).check()


def test_oidc_needs_issuer_and_secret_file(tmp_path):
    env = {**PROD, "POPOTE_OIDC": "on", "POPOTE_OIDC_ISSUER": "https://oidc.exemple.fr/"}
    s = settings(tmp_path, **env)
    assert s.oidc and s.oidc_issuer == "https://oidc.exemple.fr"
    assert len(s.check()) == 1  # secret absent
    (tmp_path / "oidc-client-secret").write_text("  le-secret\n")
    assert s.oidc_client_secret() == "le-secret" and s.check() == []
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
        create_app(settings(tmp_path, POPOTE_OIDC="on", POPOTE_OIDC_ISSUER="https://oidc.exemple.fr", **PROD))
    message = str(stop.value.code)
    assert message.startswith("Configuration invalide :\n- ")
    assert "oidc-client-secret" in message


def test_label_reading_settings():
    settings = Settings.from_env({"POPOTE_DEV_USER": "Camille", "POPOTE_OLLAMA_URL": "http://ollama:11434/"})
    assert settings.ollama_url == "http://ollama:11434" and settings.ollama_model == "qwen2.5vl"
    assert settings.claude_model == "claude-opus-5-5" and settings.check() == []
    wrong = Settings.from_env({"POPOTE_DEV_USER": "Camille", "POPOTE_OLLAMA_URL": "ollama:11434"})
    assert any("POPOTE_OLLAMA_URL" in error for error in wrong.check())
