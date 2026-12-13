"""Configuration lue dans les variables d'environnement.

Toutes les variables sont documentées dans `.env.example`. Aucune valeur
propre à une installation n'est écrite dans le code. Aucun secret dans un
fichier du dossier des données : la clé maîtresse vient de POPOTE_SECRET_KEY,
les autres secrets (clé des sessions, secret du client OIDC, clés d'API) sont
en base, chiffrés par elle (voir `app/keys.py`).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

# Anciens fichiers de secrets, repris en base au démarrage puis supprimés (app/keys.py).
OIDC_SECRET_FILE = "oidc-client-secret"  # nosec B105  # nom du fichier, pas un secret
LEGACY_SESSION_FILE = "session.key"
LEGACY_MASTER_FILE = "secret.key"
# Clé fixe du mode développement seulement (refusé avec POPOTE_PUBLIC_URL).
DEV_MASTER_KEY = hashlib.sha256(b"popote-cellier:dev-only").digest()
# Anciens noms (avant le préfixe POPOTE_) : signalés au démarrage pour aider la mise à jour.
RENAMED = {
    "APP_URL": "POPOTE_PUBLIC_URL",
    "LOG_LEVEL": "POPOTE_LOG_LEVEL",
    "OIDC_ISSUER": "POPOTE_OIDC_ISSUER",
    "OIDC_CLIENT_ID": "POPOTE_OIDC_CLIENT_ID",
    "OIDC_CLIENT_SECRET": "Administration › Réglages",  # nosec B105  # où régler la valeur, pas un secret
    "OIDC_SCOPES": None,
    "OIDC_ADMIN_GROUP": None,
    "OIDC_ALLOWED_GROUPS": None,
    "SESSION_SECRET": None,  # nosec B105  # variable sans valeur par défaut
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
    # Lecture des étiquettes : modèle de vision de la maison (Ollama), commun à tous. Chacun peut
    # aussi relier son propre service d'IA dans Réglages › Connexions (rien ici).
    ollama_url: str = ""
    ollama_model: str = "qwen2.5vl"
    secret_key: str = ""
    # Porte MCP des assistants IA (/mcp) : rien n'existe sans POPOTE_MCP=on.
    mcp: bool = False
    mcp_sites: tuple[str, ...] = ("claude.ai", "claude.com")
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
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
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
            secret_key=env.get("POPOTE_SECRET_KEY", "").strip(),
            mcp=_on(env.get("POPOTE_MCP"), False),
            mcp_sites=tuple(
                site.strip().lower().strip(".") for site in (env.get("POPOTE_MCP_SITES") or "claude.ai,claude.com").split(",") if site.strip()
            ),
            renamed=tuple(name for name in RENAMED if env.get(name)),
            invalid=tuple(invalid),
        )

    @property
    def legacy_master_path(self) -> Path:
        return self.data_dir / LEGACY_MASTER_FILE

    def _legacy_master_key(self) -> bytes | None:
        try:
            return base64.b64decode(self.legacy_master_path.read_text(encoding="utf-8").strip(), validate=True)
        except (OSError, binascii.Error, ValueError):
            return None

    def _env_master_key(self) -> bytes | None:
        try:
            key = base64.b64decode(self.secret_key, validate=True)
        except (binascii.Error, ValueError):
            return None
        return key if len(key) == 32 else None

    def check(self) -> list[str]:
        """Renvoie la liste des erreurs de configuration bloquantes."""
        errors = list(self.invalid)
        if self.secret_key and self._env_master_key() is None:
            errors.append("POPOTE_SECRET_KEY doit contenir 32 octets en base64 (créez-la avec : openssl rand -base64 32)")
        elif self.secret_key and self.legacy_master_path.exists() and self._legacy_master_key() != self._env_master_key():
            # Sinon les secrets chiffrés par l'ancienne clé deviendraient illisibles sans prévenir.
            errors.append(
                f"POPOTE_SECRET_KEY diffère de l'ancienne clé {self.legacy_master_path} : copiez le contenu de ce fichier "
                "dans la variable (ou supprimez le fichier pour repartir d'une nouvelle clé, secrets en base perdus)"
            )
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
        if not self.secret_key:
            if self.legacy_master_path.exists():
                pass  # Transition : l'ancienne clé est encore lue, avec un avertissement (master_key).
            else:
                errors.append("POPOTE_SECRET_KEY est obligatoire (créez-la avec : openssl rand -base64 32)")
        if not self.public_url:
            errors.append("POPOTE_PUBLIC_URL est obligatoire (adresse publique de l'application)")
        elif not self.public_url.startswith(("https://", "http://")):
            errors.append("POPOTE_PUBLIC_URL doit commencer par https://")
        if self.oidc:
            if not self.oidc_issuer.startswith("https://"):
                errors.append("POPOTE_OIDC=on demande POPOTE_OIDC_ISSUER, en https")
        elif not self.local_login:
            errors.append("POPOTE_LOCAL_LOGIN=off demande POPOTE_OIDC=on : sinon personne ne peut se connecter")
        return errors

    def master_key(self) -> bytes:
        """Clé maîtresse (32 octets) qui chiffre les secrets rangés en base.

        POPOTE_SECRET_KEY ; à défaut, pour la transition, l'ancien fichier DATA_DIR/secret.key
        (supprimé dès que la variable contient la même clé) ; en développement, une clé fixe.
        """
        if self.secret_key:
            key = self._env_master_key()
            if key is None:
                raise ValueError("POPOTE_SECRET_KEY invalide")
            return key
        if self.legacy_master_path.exists():
            key = self._legacy_master_key()
            if key is None:
                raise ValueError("DATA_DIR/secret.key illisible")
            return key
        if self.dev:
            return DEV_MASTER_KEY
        raise ValueError("POPOTE_SECRET_KEY manquante")
