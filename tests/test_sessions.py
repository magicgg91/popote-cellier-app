"""Sessions côté serveur, blocage par paire (compte, adresse) et journal de sécurité. Données inventées."""

from datetime import UTC, datetime, timedelta

from app import sessions
from app.main import create_app
from tests.conftest import BrowserClient, add_user
from tests.test_auth import PASSWORD, db, login, prod, prod_settings, setup_admin  # noqa: F401 (fixture)


def stamp(**delta):
    return (datetime.now(UTC) - timedelta(**delta)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_logout_invalidates_a_copied_cookie(prod):
    setup_admin(prod)
    stolen = prod.cookies.get("popote_session")
    prod.post("/auth/logout")
    with BrowserClient(prod.app) as other:
        other.cookies.set("popote_session", stolen)
        assert other.get("/api/me").status_code == 401
    assert db(prod).execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_session_token_is_only_stored_as_a_digest(prod):
    setup_admin(prod)
    stored = db(prod).execute("SELECT id FROM sessions").fetchone()[0]
    assert len(stored) == 64 and stored not in prod.cookies.get("popote_session")


def test_idle_session_expires(prod):
    setup_admin(prod)
    db(prod).execute("UPDATE sessions SET last_seen_at = ?", (stamp(days=8),))
    assert prod.get("/api/me").status_code == 401
    assert db(prod).execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_session_older_than_max_age_expires(tmp_path):
    with BrowserClient(create_app(prod_settings(tmp_path, POPOTE_SESSION_DAYS="2"))) as client:
        setup_admin(client)
        conn = db(client)
        conn.execute("UPDATE sessions SET created_at = ?", (stamp(days=3),))
        assert client.get("/api/me").status_code == 401


def test_active_session_is_touched_at_most_every_few_minutes(prod):
    setup_admin(prod)
    conn = db(prod)
    # Une seule valeur : deux appels à stamp() peuvent tomber de part et d'autre d'une seconde.
    recent = stamp(minutes=2)
    conn.execute("UPDATE sessions SET last_seen_at = ?", (recent,))
    prod.get("/api/me")
    assert conn.execute("SELECT last_seen_at FROM sessions").fetchone()[0] == recent
    conn.execute("UPDATE sessions SET last_seen_at = ?", (stamp(hours=1),))
    prod.get("/api/me")
    assert conn.execute("SELECT last_seen_at FROM sessions").fetchone()[0] > stamp(minutes=1)


def test_close_other_sessions(tmp_path):
    app = create_app(prod_settings(tmp_path))
    with BrowserClient(app) as first, BrowserClient(app) as second:
        setup_admin(first)
        login(second)
        assert first.get("/api/me/account").json()["sessions"] == 2
        assert first.post("/api/me/sessions/close-others").json()["sessions"] == 1
        assert first.get("/api/me").status_code == 200 and second.get("/api/me").status_code == 401


def test_purge_forgets_expired_sessions(prod):
    setup_admin(prod)
    conn = db(prod)
    uid = conn.execute("SELECT id FROM users").fetchone()[0]
    sessions.create(conn, uid, "password")
    conn.execute("UPDATE sessions SET last_seen_at = ? WHERE rowid = (SELECT MAX(rowid) FROM sessions)", (stamp(days=9),))
    sessions.purge(conn, 30 * 24 * 3600)
    assert sessions.count(conn, uid) == 1


def test_a_third_party_cannot_lock_an_account(tmp_path):
    app = create_app(prod_settings(tmp_path))
    with BrowserClient(app, client=("203.0.113.7", 1000)) as attacker, BrowserClient(app, client=("198.51.100.4", 1000)) as owner:
        setup_admin(owner)
        owner.post("/auth/logout")
        for _ in range(5):
            assert login(attacker, "camille", "mauvais-mot").status_code == 400
        assert login(attacker, "camille").status_code == 429  # la paire (compte, adresse) est bloquée
        assert login(owner, "camille").status_code == 200  # la personne entre depuis chez elle


def test_parallel_attempts_are_counted_before_checking(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    app = create_app(prod_settings(tmp_path))
    with BrowserClient(app) as client:
        setup_admin(client)
        client.post("/auth/logout")
        with ThreadPoolExecutor(20) as pool:
            codes = list(pool.map(lambda _: login(client, "camille", "mauvais-mot").status_code, range(20)))
        assert codes.count(400) == 5 and codes.count(429) == 15


def test_audit_log_records_security_events(prod):
    setup_admin(prod)
    login(prod, "camille", "mauvais-mot")
    login(prod, "personne", "mauvais-mot")
    created = prod.post("/api/admin/accounts", json={"username": "dominique", "name": "Dominique"}).json()
    uid = created["account"]["id"]
    prod.patch(f"/api/admin/accounts/{uid}", json={"is_admin": True})
    prod.post(f"/api/admin/accounts/{uid}/password")
    entries = prod.get("/api/admin/audit").json()["entries"]
    actions = [entry["action"] for entry in entries]
    assert actions[:6] == ["password_reset", "account_updated", "account_created", "login_failed", "login_failed", "login"]
    assert entries[1]["detail"] == "is_admin=1" and entries[1]["actor"] == "Camille" and entries[1]["target"] == "Dominique"
    assert entries[3]["detail"] == "unknown" and entries[3]["target"] is None  # identifiant inconnu : non gardé
    assert entries[4]["target"] == "Camille"
    assert all("mauvais" not in entry["detail"] and "personne" not in entry["detail"] for entry in entries)


def test_audit_log_is_admin_only_and_paged(prod):
    setup_admin(prod)
    conn = db(prod)
    add_user(conn, "dominique", "Dominique", password=PASSWORD)
    for _ in range(120):
        conn.execute("INSERT INTO audit_log (action) VALUES ('logout')")
    first = prod.get("/api/admin/audit").json()
    assert len(first["entries"]) == 100 and first["more"] is True
    second = prod.get(f"/api/admin/audit?before={first['entries'][-1]['id']}").json()
    assert second["more"] is False and len(second["entries"]) == 122 - 100
    prod.post("/auth/logout")
    login(prod, "dominique")
    assert prod.get("/api/admin/audit").status_code == 403


def test_audit_log_keeps_one_year(prod):
    setup_admin(prod)
    conn = db(prod)
    conn.execute("INSERT INTO audit_log (action, at) VALUES ('logout', ?)", (stamp(days=400),))
    prod.post("/auth/logout")
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE at < ?", (stamp(days=365),)).fetchone()[0] == 0


def test_every_audit_action_has_a_label():
    import json
    from pathlib import Path

    from app import audit

    for lang in ("fr", "en"):
        messages = json.loads((Path(__file__).parent.parent / "web" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
        assert {action for action in audit.ACTIONS if f"admin.audit.action.{action}" not in messages} == set()


def test_push_device_follows_its_session(tmp_path):
    from tests.test_notifications import device

    app = create_app(prod_settings(tmp_path))
    with BrowserClient(app) as first, BrowserClient(app) as second:
        setup_admin(first)
        login(second)
        for client, name in ((first, "un"), (second, "deux")):
            _, sub = device()
            body = {"endpoint": f"https://fcm.googleapis.com/fcm/send/{name}", "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}}
            assert client.post("/api/notifications/devices", json=body).json()["devices"] >= 1
        conn = db(first)
        assert conn.execute("SELECT COUNT(*) FROM push_subscriptions WHERE session_id IS NOT NULL").fetchone()[0] == 2
        # Fermer les autres sessions arrête aussi les notifications de l'autre appareil.
        first.post("/api/me/sessions/close-others")
        assert [r[0] for r in conn.execute("SELECT endpoint FROM push_subscriptions")] == ["https://fcm.googleapis.com/fcm/send/un"]
        # La déconnexion arrête celles de cet appareil.
        first.post("/auth/logout")
        assert conn.execute("SELECT COUNT(*) FROM push_subscriptions").fetchone()[0] == 0
