"""Configuration lue dans les variables d'environnement.

Toutes les variables sont documentées dans `.env.example`. Aucune valeur
propre à une installation n'est écrite dans le code.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    log_level: str

    @property
    def db_path(self) -> Path:
        return self.data_dir / "popote.sqlite3"

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        return cls(
            data_dir=Path(env.get("DATA_DIR", "./data")).resolve(),
            log_level=env.get("LOG_LEVEL", "info").lower(),
        )
