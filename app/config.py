"""Configuration lue dans les variables d'environnement.

Toutes les variables sont documentées dans `.env.example`. Aucune valeur
propre à une installation n'est écrite dans le code.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path


def _split(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(",") if part.strip())


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    log_level: str = "info"
    app_url: str = ""
    session_secret: str = ""
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = ""
    oidc_scopes: str = "openid profile email groups"
    oidc_admin_group: str = ""
    oidc_allowed_groups: tuple[str, ...] = ()
    auth_dev_user: str = ""

    @property
    def db_path(self) -> Path:
        return self.data_dir / "popote.sqlite3"

    @property
    def auth_mode(self) -> str:
        """`oidc` si un émetteur est configuré, `dev` si un utilisateur de
        développement est défini, sinon `none` (connexion impossible)."""
        if self.oidc_issuer:
            return "oidc"
        if self.auth_dev_user:
            return "dev"
        return "none"

    @property
    def secure_cookies(self) -> bool:
        return self.app_url.startswith("https://")

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        return cls(
            data_dir=Path(env.get("DATA_DIR", "./data")).resolve(),
            log_level=env.get("LOG_LEVEL", "info").lower(),
            app_url=env.get("APP_URL", "").rstrip("/"),
            session_secret=env.get("SESSION_SECRET", ""),
            oidc_issuer=env.get("OIDC_ISSUER", "").rstrip("/"),
            oidc_client_id=env.get("OIDC_CLIENT_ID", ""),
            oidc_client_secret=env.get("OIDC_CLIENT_SECRET", ""),
            oidc_scopes=env.get("OIDC_SCOPES", "openid profile email groups"),
            oidc_admin_group=env.get("OIDC_ADMIN_GROUP", ""),
            oidc_allowed_groups=_split(env.get("OIDC_ALLOWED_GROUPS", "")),
            auth_dev_user=env.get("AUTH_DEV_USER", ""),
        )

    def check(self) -> list[str]:
        """Renvoie la liste des erreurs de configuration bloquantes."""
        errors = []
        if self.auth_mode == "oidc":
            for name, value in (
                ("APP_URL", self.app_url),
                ("OIDC_CLIENT_ID", self.oidc_client_id),
                ("OIDC_CLIENT_SECRET", self.oidc_client_secret),
            ):
                if not value:
                    errors.append(f"{name} est obligatoire quand OIDC_ISSUER est défini")
        return errors

    def resolve_session_secret(self) -> str:
        """Clé de signature des sessions : la variable d'environnement, sinon
        une clé générée une fois et gardée dans le dossier des données."""
        if self.session_secret:
            return self.session_secret
        key_file = self.data_dir / "session.key"
        if key_file.exists():
            return key_file.read_text(encoding="utf-8").strip()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        key = secrets.token_urlsafe(48)
        key_file.touch(mode=0o600)
        key_file.write_text(key, encoding="utf-8")
        return key
