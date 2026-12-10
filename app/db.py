"""Accès SQLite et migrations.

Les migrations sont des fichiers SQL numérotés dans `app/migrations/`
(`0001_init.sql`, `0002_…`). Chacune est appliquée une seule fois, dans
l'ordre, dans une transaction ; la table `schema_migrations` garde la trace.
On n'édite jamais une migration déjà livrée : on en ajoute une nouvelle.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path

from fastapi import Request

from .units import fold

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")
FOREIGN_KEYS_OFF = "-- popote: foreign_keys=off"


def connect(path: Path | str) -> sqlite3.Connection:
    """Ouvre la base avec les réglages communs (clés étrangères, WAL)."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    # Recherche sans tenir compte des accents ni des majuscules.
    conn.create_function("fold", 1, lambda text: fold(text) if text is not None else None, deterministic=True)
    return conn


def list_migrations(directory: Path = MIGRATIONS_DIR) -> list[tuple[int, Path]]:
    found = []
    for file in sorted(directory.glob("*.sql")):
        match = _NAME.match(file.name)
        if not match:
            raise ValueError(f"Nom de migration invalide : {file.name}")
        found.append((int(match.group(1)), file))
    versions = [v for v, _ in found]
    if len(versions) != len(set(versions)):
        raise ValueError("Deux migrations portent le même numéro")
    return found


def migrate(conn: sqlite3.Connection, directory: Path = MIGRATIONS_DIR) -> list[int]:
    """Applique les migrations manquantes et renvoie leurs numéros."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version INTEGER PRIMARY KEY,"
        " applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')))"
    )
    done = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    applied = []
    for version, file in list_migrations(directory):
        if version in done:
            continue
        sql = file.read_text(encoding="utf-8")
        # Une migration qui reconstruit une table (procédure SQLite en 12 étapes)
        # s'annonce en première ligne : clés étrangères suspendues, puis vérifiées.
        rebuild = sql.lstrip().startswith(FOREIGN_KEYS_OFF)
        if rebuild:
            conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN")
        try:
            for statement in _split(sql):
                conn.execute(statement)
            if rebuild and conn.execute("PRAGMA foreign_key_check").fetchone():
                raise sqlite3.IntegrityError(f"Migration {version} : clés étrangères invalides")
            conn.execute("INSERT INTO schema_migrations (version) VALUES (?)", (version,))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            if rebuild:
                conn.execute("PRAGMA foreign_keys = ON")
        applied.append(version)
    return applied


def _split(sql: str) -> list[str]:
    """Découpe un script en instructions ; un déclencheur (BEGIN … END) reste entier."""
    statements, buffer = [], ""
    for line in sql.splitlines(keepends=True):
        if line.lstrip().startswith("--"):
            continue
        buffer += line
        if sqlite3.complete_statement(buffer):
            if buffer.strip():
                statements.append(buffer.strip())
            buffer = ""
    if buffer.strip():
        raise ValueError("Instruction SQL incomplète à la fin de la migration")
    return statements


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    """Dépendance FastAPI : une connexion par requête, fermée à la fin."""
    conn = connect(request.app.state.settings.db_path)
    try:
        yield conn
    finally:
        conn.close()
