import stat

from app.config import Settings


def test_session_secret_generated_once(tmp_path):
    settings = Settings.from_env({"DATA_DIR": str(tmp_path)})
    first = settings.resolve_session_secret()
    assert first == settings.resolve_session_secret()
    mode = stat.S_IMODE((tmp_path / "session.key").stat().st_mode)
    assert mode == 0o600


def test_session_secret_from_env(tmp_path):
    settings = Settings.from_env({"DATA_DIR": str(tmp_path), "SESSION_SECRET": "abc"})
    assert settings.resolve_session_secret() == "abc"
    assert not (tmp_path / "session.key").exists()


def test_auth_mode_and_checks(tmp_path):
    assert Settings.from_env({"DATA_DIR": str(tmp_path)}).auth_mode == "none"
    oidc = Settings.from_env({"DATA_DIR": str(tmp_path), "OIDC_ISSUER": "https://a/", "AUTH_DEV_USER": "x"})
    assert oidc.auth_mode == "oidc" and oidc.oidc_issuer == "https://a"
    assert len(oidc.check()) == 3
    groups = Settings.from_env({"DATA_DIR": str(tmp_path), "OIDC_ALLOWED_GROUPS": "a, b,,c"})
    assert groups.oidc_allowed_groups == ("a", "b", "c")
