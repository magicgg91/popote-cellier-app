import pytest

from app.db import connect, list_migrations, migrate


def test_migrations_apply_once(tmp_path):
    conn = connect(tmp_path / "test.sqlite3")
    first = migrate(conn)
    assert first == [v for v, _ in list_migrations()]
    assert migrate(conn) == []
    assert conn.execute("SELECT value FROM app_info WHERE key = 'created_at'").fetchone()


def test_failed_migration_rolls_back(tmp_path):
    directory = tmp_path / "migrations"
    directory.mkdir()
    (directory / "0001_ok.sql").write_text("CREATE TABLE a (id INTEGER);\n")
    (directory / "0002_bad.sql").write_text("CREATE TABLE b (id INTEGER);\nINSERT INTO nope VALUES (1);\n")
    conn = connect(tmp_path / "test.sqlite3")
    with pytest.raises(Exception):
        migrate(conn, directory)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "a" in tables and "b" not in tables
    assert [r[0] for r in conn.execute("SELECT version FROM schema_migrations")] == [1]


def test_invalid_migration_name(tmp_path):
    (tmp_path / "init.sql").write_text("SELECT 1;")
    with pytest.raises(ValueError):
        list_migrations(tmp_path)
