"""Configuration lue dans les variables d'environnement.

Toutes les variables sont documentées dans `.env.example`. Aucune valeur
propre à une installation n'est écrite dans le code. Les secrets ne passent
jamais par une variable : ils vivent dans le dossier des données (clés
générées au premier lancement, secret du client OIDC déposé à la main).
"""

from __future__ import annotations

import base64
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

OIDC_SECRET_FILE = "oidc-client-secret"
# Anciens noms (avant le préfixe POPOTE_) : signalés au démarrage pour aider la mise à jour.
RENAMED = {
    "APP_URL": "POPOTE_PUBLIC_URL",
    "LOG_LEVEL": "POPOTE_LOG_LEVEL",
    "OIDC_ISSUER": "POPOTE_OIDC_ISSUER",
    "OIDC_CLIENT_ID": "POPOTE_OIDC_CLIENT_ID",
    "OIDC_CLIENT_SECRET": f"le fichier DATA_DIR/{OIDC_SECRET_FILE}",
    "OIDC_SCOPES": None,
    "OIDC_ADMIN_GROUP": None,
    "OIDC_ALLOWED_GROUPS": None,
    "SESSION_SECRET": None,
    "AUTH_DEV_USER": "POPOTE_DEV_USER",
}


def _on(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() == "on"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    log_level: str = "info"
    public_url: str = ""
    session_days: int = 30
    oidc: bool = False
    oidc_issuer: str = ""
    oidc_client_id: str = "popote-cellier"
    oidc_name: str = "SSO"
    local_login: bool = True
    dev_user: str = ""
    update_check: bool = True
    # Lecture des étiquettes : modèle de vision local (Ollama), et modèle de Claude en secours.
    ollama_url: str = ""
    ollama_model: str = "qwen2.5vl"
    claude_model: str = "claude-opus-5-5"
    renamed: tuple[str, ...] = ()
    invalid: tuple[str, ...] = ()

    @property
    def db_path(self) -> Path:
        return self.data_dir / "popote.sqlite3"

    @property
    def secure_cookies(self) -> bool:
        return self.public_url.startswith("https://")

    @property
    def dev(self) -> bool:
        return bool(self.dev_user)

    @property
    def session_max_age(self) -> int:
        return self.session_days * 24 * 60 * 60

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        invalid = []
        days = env.get("POPOTE_SESSION_DAYS", "30").strip() or "30"
        try:
            session_days = int(days)
            if not 1 <= session_days <= 365:
                raise ValueError
        except ValueError:
            invalid.append("POPOTE_SESSION_DAYS doit être un nombre de jours entre 1 et 365")
            session_days = 30
        return cls(
            data_dir=Path(env.get("DATA_DIR", "./data")).resolve(),
            log_level=env.get("POPOTE_LOG_LEVEL", "info").lower(),
            public_url=env.get("POPOTE_PUBLIC_URL", "").strip().rstrip("/"),
            session_days=session_days,
            oidc=_on(env.get("POPOTE_OIDC"), False),
            oidc_issuer=env.get("POPOTE_OIDC_ISSUER", "").strip().rstrip("/"),
            oidc_client_id=env.get("POPOTE_OIDC_CLIENT_ID", "").strip() or "popote-cellier",
            oidc_name=env.get("POPOTE_OIDC_NAME", "").strip() or "SSO",
            local_login=_on(env.get("POPOTE_LOCAL_LOGIN"), True),
            dev_user=env.get("POPOTE_DEV_USER", "").strip(),
            update_check=_on(env.get("POPOTE_UPDATE_CHECK"), True),
            ollama_url=env.get("POPOTE_OLLAMA_URL", "").strip().rstrip("/"),
            ollama_model=env.get("POPOTE_OLLAMA_MODEL", "").strip() or "qwen2.5vl",
            claude_model=env.get("POPOTE_CLAUDE_MODEL", "").strip() or "claude-opus-5-5",
            renamed=tuple(name for name in RENAMED if env.get(name)),
            invalid=tuple(invalid),
        )

    @property
    def oidc_secret_path(self) -> Path:
        return self.data_dir / OIDC_SECRET_FILE

    def oidc_client_secret(self) -> str:
        try:
            return self.oidc_secret_path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def check(self) -> list[str]:
        """Renvoie la liste des erreurs de configuration bloquantes."""
        errors = list(self.invalid)
        for old in self.renamed:
            new = RENAMED[old]
            errors.append(f"{old} n'est plus lue : " + (f"utilisez {new}" if new else "retirez-la"))
        if self.ollama_url and not self.ollama_url.startswith(("https://", "http://")):
            errors.append("POPOTE_OLLAMA_URL doit commencer par http:// ou https://")
        if self.dev:
            if self.public_url:
                errors.append("POPOTE_DEV_USER sert au développement seulement : il est refusé avec POPOTE_PUBLIC_URL")
            if self.oidc:
                errors.append("POPOTE_DEV_USER et POPOTE_OIDC=on ne vont pas ensemble")
            return errors
        if not self.public_url:
            errors.append("POPOTE_PUBLIC_URL est obligatoire (adresse publique de l'application)")
        elif not self.public_url.startswith(("https://", "http://")):
            errors.append("POPOTE_PUBLIC_URL doit commencer par https://")
        if self.oidc:
            if not self.oidc_issuer.startswith("https://"):
                errors.append("POPOTE_OIDC=on demande POPOTE_OIDC_ISSUER, en https")
            if not self.oidc_client_secret():
                errors.append(f"POPOTE_OIDC=on demande le secret du client dans {self.oidc_secret_path}")
        elif not self.local_login:
            errors.append("POPOTE_LOCAL_LOGIN=off demande POPOTE_OIDC=on : sinon personne ne peut se connecter")
        return errors

    def _key_file(self, name: str, make) -> str:
        path = self.data_dir / name
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        value = make()
        path.touch(mode=0o600)
        path.write_text(value, encoding="utf-8")
        return value

    def session_secret(self) -> str:
        """Clé de signature des sessions, générée une fois dans le dossier des données."""
        return self._key_file("session.key", lambda: secrets.token_urlsafe(48))

    def master_key(self) -> bytes:
        """Clé de chiffrement des secrets de double authentification (32 octets)."""
        value = self._key_file("secret.key", lambda: base64.b64encode(secrets.token_bytes(32)).decode())
        return base64.b64decode(value)
