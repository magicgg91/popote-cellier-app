"""Comptes : administration, règle du dernier admin, migration, secours, briques de base. Données inventées."""

import sqlite3

import pytest

from app import accounts, households, passwords, rescue, totp, users
from app.db import connect, list_migrations, migrate
from app.limiter import Limiter
from app.main import create_app
from app.sealing import Sealer
from tests.conftest import BrowserClient, add_user
from tests.test_auth import login, prod_settings, setup_admin


@pytest.fixture
def conn(tmp_path):
    connection = connect(tmp_path / "t.sqlite3")
    migrate(connection)
    yield connection
    connection.close()


@pytest.fixture
def admin(tmp_path):
    with BrowserClient(create_app(prod_settings(tmp_path))) as client:
        setup_admin(client)
        yield client


# --- Administration.


def test_admin_creates_account_with_temporary_password(admin):
    response = admin.post("/api/admin/accounts", json={"username": "Dominique", "name": "Dominique", "is_admin": False})
    assert response.status_code == 201
    body = response.json()
    assert body["account"]["username"] == "dominique" and body["account"]["must_change_password"] is True
    assert len(body["temporary_password"]) == 17
    taken = admin.post("/api/admin/accounts", json={"username": "DOMINIQUE"})
    assert taken.status_code == 409 and taken.json()["detail"]["code"] == "username_taken"


def test_oidc_only_account_needs_oidc(admin):
    response = admin.post("/api/admin/accounts", json={"username": "dominique", "oidc_only": True})
    assert response.json()["detail"]["code"] == "oidc_off"


def test_admin_routes_refused_to_others(admin):
    temporary = admin.post("/api/admin/accounts", json={"username": "dominique"}).json()["temporary_password"]
    admin.post("/auth/logout")
    login(admin, "dominique", temporary)
    admin.post("/api/auth/new-password", json={"password": "mot-de-passe-neuf"})
    response = admin.get("/api/admin/accounts")
    assert response.status_code == 403 and response.json()["detail"]["code"] == "admin_only"


def test_admin_grants_modules(admin, monkeypatch):
    monkeypatch.setitem(users.MODULES, "garden", False)
    created = admin.post("/api/admin/accounts", json={"username": "dominique"}).json()
    dominique, temporary = created["account"]["id"], created["temporary_password"]
    listed = next(a for a in admin.get("/api/admin/accounts").json()["accounts"] if a["id"] == dominique)
    assert listed["modules"] == {"recipes": True, "stock": True, "cellar": True, "planning": True, "meals": True}
    response = admin.put(f"/api/admin/accounts/{dominique}/modules/stock", json={"allowed": False})
    assert response.status_code == 200
    assert next(a for a in response.json()["accounts"] if a["id"] == dominique)["modules"] == {"recipes": True, "stock": False, "cellar": True, "planning": True, "meals": True}
    assert admin.put(f"/api/admin/accounts/{dominique}/modules/garden", json={"allowed": True}).json()["detail"]["code"] == "module_unavailable"
    assert admin.put(f"/api/admin/accounts/{dominique}/modules/garage", json={"allowed": True}).status_code == 404
    assert admin.put("/api/admin/accounts/999/modules/stock", json={"allowed": True}).status_code == 404
    # Pour Dominique : le stock a disparu et ses routes sont refusées ; les recettes restent.
    admin.post("/auth/logout")
    login(admin, "dominique", temporary)
    admin.post("/api/auth/new-password", json={"password": "mot-de-passe-neuf"})
    stock = next(m for m in admin.get("/api/me").json()["modules"] if m["id"] == "stock")
    assert stock["allowed"] is False and stock["enabled"] is False
    for path in ("/api/stock", "/api/stock/locations", "/api/stock/search?q=lait"):
        response = admin.get(path)
        assert response.status_code == 403 and response.json()["detail"]["code"] == "module_forbidden", path
    assert admin.put("/api/me/modules/stock", json={"enabled": True}).json()["detail"]["code"] == "module_forbidden"
    assert admin.get("/api/recipes").status_code == 200
    assert admin.get("/api/admin/accounts").status_code == 403


def test_last_admin_with_password_is_kept(admin):
    me = admin.get("/api/me").json()["user"]["id"]
    response = admin.patch(f"/api/admin/accounts/{me}", json={"is_admin": False})
    assert response.status_code == 409 and response.json()["detail"]["code"] == "last_admin"
    assert admin.patch(f"/api/admin/accounts/{me}", json={"active": False}).json()["detail"]["code"] == "self"
    other = admin.post("/api/admin/accounts", json={"username": "dominique", "is_admin": True}).json()["account"]["id"]
    assert admin.patch(f"/api/admin/accounts/{me}", json={"is_admin": False}).status_code == 200
    accounts_list = admin.get("/api/me").json()  # toujours connecté, plus admin
    assert accounts_list["user"]["is_admin"] is False
    assert other


def test_reset_password_closes_sessions(tmp_path):
    app = create_app(prod_settings(tmp_path))
    with BrowserClient(app) as boss, BrowserClient(app) as user:
        setup_admin(boss)
        temporary = boss.post("/api/admin/accounts", json={"username": "dominique"}).json()["temporary_password"]
        login(user, "dominique", temporary)
        user.post("/api/auth/new-password", json={"password": "mot-de-passe-neuf"})
        uid = user.get("/api/me").json()["user"]["id"]
        reset = boss.post(f"/api/admin/accounts/{uid}/password").json()
        assert reset["temporary_password"] != temporary
        assert user.get("/api/me").status_code == 401
        assert login(user, "dominique", reset["temporary_password"]).json() == {"next": "password"}


def test_admin_rename_and_disable_2fa(admin):
    uid = admin.post("/api/admin/accounts", json={"username": "dominique"}).json()["account"]["id"]
    listed = admin.patch(f"/api/admin/accounts/{uid}", json={"name": "Dom"}).json()["accounts"]
    assert next(a for a in listed if a["id"] == uid)["name"] == "Dom"
    assert admin.delete(f"/api/admin/accounts/{uid}/totp").status_code == 200
    assert admin.delete("/api/admin/accounts/999/totp").status_code == 404


def test_export_never_contains_secrets(admin):
    archive = admin.get("/api/export?scope=family")
    import io
    import zipfile

    text = zipfile.ZipFile(io.BytesIO(archive.content)).read("export.json").decode()
    assert "scrypt$" not in text and "password" not in text and "totp" not in text


# --- Migration des comptes créés avant les comptes locaux.


def test_delete_account_keeps_shared_data(conn):
    admin = add_user(conn, "alix", password="cuillere-en-bois")
    dorian = add_user(conn, "dorian")
    eden = add_user(conn, "eden")
    alone = households.create(conn, dorian, "Studio")
    shared = households.create(conn, dorian, "Maison")
    other = households.create(conn, eden, "Chalet")
    for household, owner, member in ((shared, dorian, eden), (other, eden, dorian)):
        households.request_join(conn, household, member)
        households.accept(conn, household, owner, member, {"stock": "read", "cellar": "none"})
    recipe = conn.execute("INSERT INTO recipes (title, created_by) VALUES ('Gratin', ?)", (dorian,)).lastrowid
    conn.execute("INSERT INTO recipe_user (user_id, recipe_id, favorite, comment) VALUES (?, ?, 1, 'note')", (dorian, recipe))

    result = accounts.delete(conn, dorian)

    assert result == {"households_deleted": 1, "households_handed": 1}
    assert accounts.get(conn, dorian) is None
    assert conn.execute("SELECT 1 FROM households WHERE id = ?", (alone,)).fetchone() is None
    heir = conn.execute("SELECT role, stock_access, cellar_access FROM household_members WHERE household_id = ?", (shared,)).fetchall()
    assert [tuple(row) for row in heir] == [("owner", "write", "write")]
    assert conn.execute("SELECT COUNT(*) FROM household_members WHERE household_id = ?", (other,)).fetchone()[0] == 1
    assert conn.execute("SELECT created_by FROM recipes WHERE id = ?", (recipe,)).fetchone()[0] is None
    assert conn.execute("SELECT COUNT(*) FROM recipe_user WHERE user_id = ?", (dorian,)).fetchone()[0] == 0
    with pytest.raises(accounts.AccountError) as missing:
        accounts.delete(conn, dorian)
    assert missing.value.status == 404
    with pytest.raises(accounts.AccountError) as last:
        accounts.delete(conn, admin)
    assert last.value.code == "last_admin"


def test_admin_deletes_account_after_confirmation(admin):
    target = admin.post("/api/admin/accounts", json={"username": "dominique"}).json()["account"]["id"]
    me = next(a["id"] for a in admin.get("/api/admin/accounts").json()["accounts"] if a["username"] != "dominique")
    assert admin.request("DELETE", f"/api/admin/accounts/{me}", json={"confirm": "x"}).json()["detail"]["code"] == "self"
    wrong = admin.request("DELETE", f"/api/admin/accounts/{target}", json={"confirm": "dominic"})
    assert wrong.status_code == 422 and wrong.json()["detail"]["code"] == "confirm_mismatch"
    done = admin.request("DELETE", f"/api/admin/accounts/{target}", json={"confirm": " Dominique "})
    assert done.status_code == 200
    assert [a["username"] for a in done.json()["accounts"]] == [a["username"] for a in admin.get("/api/admin/accounts").json()["accounts"]]
    assert "dominique" not in [a["username"] for a in done.json()["accounts"]]
    entry = admin.get("/api/admin/audit").json()["entries"][0]
    assert entry["action"] == "account_deleted" and entry["detail"] == f"id={target}" and entry["target"] is None
    assert admin.request("DELETE", f"/api/admin/accounts/{target}", json={"confirm": "dominique"}).status_code == 404


def test_migration_keeps_existing_oidc_accounts(tmp_path):
    conn = connect(tmp_path / "old.sqlite3")
    old = tmp_path / "old-migrations"
    old.mkdir()
    for version, file in list_migrations():
        if version <= 5:
            (old / file.name).write_text(file.read_text(encoding="utf-8"), encoding="utf-8")
    migrate(conn, old)
    conn.executemany(
        "INSERT INTO users (subject, username, display_name, is_admin) VALUES (?, ?, ?, ?)",
        [("sub-a", "Alice", "Alice", 1), ("sub-b", "", "Bob", 0), ("sub-c", "alice", "Alice bis", 0), ("dev:Camille", "Camille", "Camille", 0)],
    )
    conn.execute("INSERT INTO user_settings (user_id, theme) VALUES (1, 'dark')")
    conn.execute("INSERT INTO recipes (title, created_by) VALUES ('Soupe', 2)")
    assert migrate(conn)[0] == 6
    rows = {r["id"]: r for r in conn.execute("SELECT * FROM users")}
    assert [rows[i]["username"] for i in (1, 2, 3, 4)] == ["compte-1", "compte-2", "compte-3", "camille"]
    assert rows[1]["oidc_sub"] == "sub-a" and rows[1]["oidc_only"] == 1 and rows[1]["is_admin"] == 1
    assert rows[4]["oidc_sub"] is None and rows[4]["oidc_only"] == 0
    assert conn.execute("SELECT theme FROM user_settings WHERE user_id = 1").fetchone()[0] == "dark"
    assert conn.execute("SELECT created_by FROM recipes").fetchone()[0] == 2
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    # Le compte relié retrouve sa place à la prochaine connexion OIDC.
    assert accounts.resolve_oidc(conn, "sub-a", "alice", "Alice") == ("ok", 1)


def test_username_unique_without_case(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    add_user(conn, "alice")
    with pytest.raises(accounts.AccountError):
        add_user(conn, "ALICE")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO users (username, display_name) VALUES ('a b', 'x')")


# --- Secours.


def test_rescue_command(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    conn = connect(tmp_path / "popote.sqlite3")
    migrate(conn)
    uid = add_user(conn, "camille", admin=False)
    conn.execute("UPDATE users SET oidc_only = 1, active = 0 WHERE id = ?", (uid,))
    assert rescue.main(["inconnu"]) == 1
    assert rescue.main(["camille"]) == 0
    temporary = capsys.readouterr().out.split("mot de passe provisoire : ")[1].split()[0]
    row = accounts.password_login(conn, "camille", temporary)
    assert row and row["is_admin"] and row["active"] and not row["oidc_only"] and row["must_change_password"]


# --- Briques de base.


def test_password_hash_roundtrip():
    digest = passwords.hash_password("crème brûlée")
    assert digest.startswith(f"scrypt${passwords.N}$8$1$")
    assert passwords.verify("crème brûlée", digest)
    assert passwords.verify("crème brûlée", digest)  # même texte, autre forme Unicode
    assert not passwords.verify("creme brulee", digest)
    assert not passwords.verify("x", "pas-une-empreinte") and not passwords.verify("x", None)


def test_totp_rfc6238_vector():
    # RFC 6238, annexe B : secret ASCII « 12345678901234567890 », SHA-1, 8 chiffres → 6 derniers.
    secret = b"12345678901234567890"
    assert totp.code(secret, 59 // 30) == "287082"
    assert totp.code(secret, 1111111109 // 30) == "081804"
    assert totp.verify(secret, "081804", now=1111111109) == 1111111109 // 30
    assert totp.verify(secret, "081804", last_step=1111111109 // 30, now=1111111109) is None


def test_sealer():
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"secret", "user:1")
    assert sealer.open(sealed, "user:1") == b"secret"
    with pytest.raises(Exception):
        sealer.open(sealed, "user:2")
    with pytest.raises(Exception):
        Sealer(b"z" * 32).open(sealed, "user:1")
    assert sealer.code_hash("AB-CD") == sealer.code_hash("abcd")


def test_owasp_scrypt_settings_and_rehash(monkeypatch):
    import app.passwords as module

    assert (module.N, module.R, module.P) == (2**10, 8, 1)  # réglage rapide des tests
    old = passwords.hash_password("une-phrase-assez-longue")
    monkeypatch.setattr(passwords, "N", 2**11)
    assert passwords.needs_rehash(old) and not passwords.needs_rehash(passwords.hash_password("x" * 12))
    assert not passwords.needs_rehash(None)


def test_production_scrypt_fits_in_memory_limit():
    # Réglage réel (N=2^17, r=8) : environ 128 Mio, sous la limite donnée à hashlib.
    assert 128 * 8 * 2**17 < passwords.MAX_MEMORY


def test_login_rehashes_weaker_digest(conn, monkeypatch):
    add_user(conn, "camille", password="une-phrase-assez-longue")
    monkeypatch.setattr(passwords, "N", 2**11)
    assert accounts.password_login(conn, "camille", "une-phrase-assez-longue")
    assert accounts.by_username(conn, "camille")["password_hash"].startswith("scrypt$2048$")
    assert accounts.password_login(conn, "camille", "une-phrase-assez-longue")


@pytest.mark.parametrize("password", ["password12", "aaaaaaaaaaaa", "abababababab", "1234567890", "qwertyuiop", "camille-2026!"])
def test_weak_passwords_refused(password):
    assert passwords.problem(password, "camille") == "password_common"


def test_good_password_and_temporary_password_accepted(conn):
    assert passwords.problem("cuillère-de-bois-42", "camille") is None
    assert len(passwords.common_passwords()) > 5000
    # Un mot de passe provisoire tiré au hasard n'est jamais refusé pour sa « faiblesse ».
    user_id = add_user(conn, "abc")
    accounts.set_password(conn, user_id, "abcabcabcabc", must_change=True)
    with pytest.raises(accounts.AccountError, match="password_common"):
        accounts.set_password(conn, user_id, "abcabcabcabc")


def test_limiter_blocks_then_forgets():
    now = [0.0]
    limiter = Limiter(now=lambda: now[0])
    for _ in range(4):
        assert limiter.try_acquire(["u:a"])
    assert not limiter.blocked(["u:a"])
    assert limiter.try_acquire(["u:a"])  # cinquième essai réservé, puis bloqué
    assert limiter.blocked(["u:a", "ip:x"]) and not limiter.blocked(["ip:x"])
    assert not limiter.try_acquire(["u:a"])
    now[0] = 15 * 60 + 1
    assert not limiter.blocked(["u:a"])


def test_limiter_success_releases_its_attempt():
    limiter = Limiter(now=lambda: 0.0)
    for _ in range(4):
        limiter.try_acquire({"ip:x": 5})
    assert limiter.try_acquire({"ip:x": 5}) and limiter.blocked(["ip:x"])
    limiter.release(["ip:x"])  # la cinquième tentative était la bonne
    assert not limiter.blocked(["ip:x"])


def test_limiter_is_atomic_under_parallel_attempts():
    import threading

    limiter = Limiter()
    allowed = []
    barrier = threading.Barrier(40)

    def attempt():
        barrier.wait()
        allowed.append(limiter.try_acquire(["pair:a|x"]))

    threads = [threading.Thread(target=attempt) for _ in range(40)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert allowed.count(True) == 5


def test_limiter_slows_an_account_down_instead_of_locking_it():
    now = [0.0]
    limiter = Limiter(now=lambda: now[0])
    for _ in range(10):
        assert limiter.try_acquire(slow=["u:a"])
        now[0] += 0.1
    assert not limiter.try_acquire(slow=["u:a"])  # 1 s à attendre
    now[0] += 1
    assert limiter.try_acquire(slow=["u:a"])
    assert not limiter.try_acquire(slow=["u:a"])  # puis 2 s
    now[0] += 2
    assert limiter.try_acquire(slow=["u:a"])
