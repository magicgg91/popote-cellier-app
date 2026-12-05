"""Foyers : demandes, accès par module, copropriétaires, transfert de propriété. Données inventées."""

import pytest
from fastapi.testclient import TestClient

from app import households
from app.db import connect, migrate
from app.households import HouseholdError
from app.main import create_app
from tests.conftest import add_user
from tests.test_auth import PASSWORD, db, login, prod_settings, setup_admin

FULL = {"stock": "write", "cellar": "write", "cellar_types": None, "cellar_places": None}
NONE = {"stock": "none", "cellar": "none", "cellar_types": None, "cellar_places": None}
WHISKY_ONLY = {"stock": "none", "cellar": "read", "cellar_types": ["whisky"], "cellar_places": None}


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    return conn


@pytest.fixture
def people(conn):
    return {name: add_user(conn, name.lower(), name) for name in ("Alix", "Basile", "Capucine", "Dorian")}


def join(conn, household_id, owner, person, value):
    households.request_join(conn, household_id, person)
    households.accept(conn, household_id, owner, person, value)


def code(action):
    with pytest.raises(HouseholdError) as error:
        action()
    return error.value.code


# --- Création et lecture


def test_creator_is_owner_with_full_access(conn, people):
    hid = households.create(conn, people["Alix"], "  Chez   nous ")
    detail = households.detail(conn, hid, people["Alix"])
    assert detail["name"] == "Chez nous" and detail["role"] == "owner" and detail["can_manage"]
    assert detail["access"] == FULL
    assert households.access(conn, hid, people["Basile"]) == NONE


def test_name_is_checked(conn, people):
    assert code(lambda: households.create(conn, people["Alix"], "   ")) == "name_invalid"
    assert code(lambda: households.create(conn, people["Alix"], "x" * 61)) == "name_invalid"


def test_others_see_name_and_owner_only(conn, people):
    hid = households.create(conn, people["Alix"], "Chez nous")
    view = households.overview(conn, people["Basile"])
    assert view["mine"] == []
    assert view["others"] == [{"id": hid, "name": "Chez nous", "owner": "Alix", "requested": False}]
    assert code(lambda: households.detail(conn, hid, people["Basile"])) == "not_found"


# --- Demandes


def test_request_then_accept_with_chosen_access(conn, people):
    hid = households.create(conn, people["Alix"], "Chez les parents")
    households.request_join(conn, hid, people["Basile"])
    assert households.overview(conn, people["Basile"])["others"][0]["requested"] is True
    assert households.overview(conn, people["Alix"])["mine"][0]["pending_requests"] == 1
    assert [r["name"] for r in households.detail(conn, hid, people["Alix"])["requests"]] == ["Basile"]
    # Pas encore dans le foyer : aucun accès.
    assert households.access(conn, hid, people["Basile"]) == NONE

    households.accept(conn, hid, people["Alix"], people["Basile"], WHISKY_ONLY)
    assert households.access(conn, hid, people["Basile"]) == WHISKY_ONLY
    assert households.detail(conn, hid, people["Alix"])["requests"] == []
    mine = households.overview(conn, people["Basile"])["mine"]
    assert mine[0]["access"] == WHISKY_ONLY and mine[0]["pending_requests"] == 0


def test_request_rules(conn, people):
    hid = households.create(conn, people["Alix"], "Chez nous")
    assert code(lambda: households.request_join(conn, hid, people["Alix"])) == "already_member"
    assert code(lambda: households.request_join(conn, 999, people["Basile"])) == "not_found"
    # Accepter sans demande, ou demander deux fois.
    assert code(lambda: households.accept(conn, hid, people["Alix"], people["Basile"], FULL)) == "request_not_found"
    households.request_join(conn, hid, people["Basile"])
    households.request_join(conn, hid, people["Basile"])
    assert len(households.detail(conn, hid, people["Alix"])["requests"]) == 1
    # Seul le foyer accepte ou refuse.
    households.request_join(conn, hid, people["Capucine"])
    assert code(lambda: households.accept(conn, hid, people["Capucine"], people["Basile"], FULL)) == "not_found"
    households.refuse(conn, hid, people["Alix"], people["Basile"])
    households.cancel_request(conn, hid, people["Capucine"])
    assert households.detail(conn, hid, people["Alix"])["requests"] == []


def test_access_is_checked(conn, people):
    hid = households.create(conn, people["Alix"], "Chez nous")
    households.request_join(conn, hid, people["Basile"])
    for bad in (
        {"stock": "all", "cellar": "none"},
        {"stock": "read", "cellar": "read", "cellar_types": []},
        {"stock": "read", "cellar": "read", "cellar_types": ["beer"]},
    ):
        assert code(lambda: households.accept(conn, hid, people["Alix"], people["Basile"], bad)) == "access_invalid"
    # Sans accès à la cave, la liste des types ne compte pas.
    households.accept(conn, hid, people["Alix"], people["Basile"], {"stock": "read", "cellar": "none", "cellar_types": ["gin"]})
    assert households.access(conn, hid, people["Basile"]) == {"stock": "read", "cellar": "none", "cellar_types": None, "cellar_places": None}


# --- Personnes, copropriétaires


def test_owner_changes_access_and_members_see_little(conn, people):
    hid = households.create(conn, people["Alix"], "Chez nous")
    join(conn, hid, people["Alix"], people["Basile"], FULL)
    join(conn, hid, people["Alix"], people["Capucine"], WHISKY_ONLY)
    households.update_member(conn, hid, people["Alix"], people["Capucine"], {"stock": "read", "cellar": "write", "cellar_types": ["wine", "gin"], "cellar_places": None})
    assert households.access(conn, hid, people["Capucine"]) == {"stock": "read", "cellar": "write", "cellar_types": ["wine", "gin"], "cellar_places": None}
    # Une personne sans gestion voit qui est là, mais pas les accès des autres ni les demandes.
    view = households.detail(conn, hid, people["Basile"])
    assert not view["can_manage"] and view["requests"] == []
    others = {m["name"]: m["access"] for m in view["members"]}
    assert others["Capucine"] is None and others["Basile"] == FULL
    assert code(lambda: households.update_member(conn, hid, people["Basile"], people["Capucine"], FULL)) == "manager_only"
    assert code(lambda: households.rename(conn, hid, people["Basile"], "Autre")) == "manager_only"


def test_coowner_manages_people_but_not_owners(conn, people):
    hid = households.create(conn, people["Alix"], "Chez nous")
    join(conn, hid, people["Alix"], people["Basile"], NONE)
    join(conn, hid, people["Alix"], people["Capucine"], NONE)
    join(conn, hid, people["Alix"], people["Dorian"], NONE)
    households.update_member(conn, hid, people["Alix"], people["Basile"], coowner=True)
    households.update_member(conn, hid, people["Alix"], people["Dorian"], coowner=True)
    assert households.access(conn, hid, people["Basile"]) == FULL
    # Le copropriétaire règle les autres personnes et les demandes…
    households.update_member(conn, hid, people["Basile"], people["Capucine"], WHISKY_ONLY)
    households.rename(conn, hid, people["Basile"], "Chez nous tous")
    # … mais ni le propriétaire, ni un autre copropriétaire, ni les rôles, ni lui-même.
    assert code(lambda: households.update_member(conn, hid, people["Basile"], people["Alix"], NONE)) == "owner_only"
    assert code(lambda: households.update_member(conn, hid, people["Basile"], people["Dorian"], NONE)) == "owner_only"
    assert code(lambda: households.update_member(conn, hid, people["Basile"], people["Capucine"], coowner=True)) == "owner_only"
    assert code(lambda: households.update_member(conn, hid, people["Basile"], people["Basile"], NONE)) == "self"
    assert code(lambda: households.delete(conn, hid, people["Basile"])) == "owner_only"
    # Redevenu simple membre, il garde tous les accès jusqu'au prochain réglage.
    households.update_member(conn, hid, people["Alix"], people["Basile"], coowner=False)
    assert households.detail(conn, hid, people["Basile"])["role"] == "member"
    assert households.access(conn, hid, people["Basile"]) == FULL


def test_remove_and_leave(conn, people):
    hid = households.create(conn, people["Alix"], "Chez nous")
    join(conn, hid, people["Alix"], people["Basile"], WHISKY_ONLY)
    join(conn, hid, people["Alix"], people["Capucine"], FULL)
    households.remove_member(conn, hid, people["Alix"], people["Basile"])
    assert households.access(conn, hid, people["Basile"]) == NONE
    households.remove_member(conn, hid, people["Capucine"], people["Capucine"])
    assert households.overview(conn, people["Capucine"])["mine"] == []
    assert code(lambda: households.remove_member(conn, hid, people["Alix"], people["Alix"])) == "owner_leaves"


# --- Propriété


def test_transfer_keeps_previous_owner_with_full_access(conn, people):
    hid = households.create(conn, people["Alix"], "Chez nous")
    join(conn, hid, people["Alix"], people["Basile"], WHISKY_ONLY)
    assert code(lambda: households.transfer(conn, hid, people["Alix"], people["Capucine"])) == "member_not_found"
    assert code(lambda: households.transfer(conn, hid, people["Basile"], people["Basile"])) == "manager_only"
    households.transfer(conn, hid, people["Alix"], people["Basile"])
    assert households.detail(conn, hid, people["Basile"])["role"] == "owner"
    alix = households.detail(conn, hid, people["Alix"])
    assert alix["role"] == "member" and alix["access"] == FULL
    # Un seul propriétaire, et l'ancien ne gère plus rien.
    roles = [m["role"] for m in households.detail(conn, hid, people["Basile"])["members"]]
    assert roles.count("owner") == 1
    assert code(lambda: households.transfer(conn, hid, people["Alix"], people["Alix"])) == "manager_only"


def test_delete_removes_everything(conn, people):
    hid = households.create(conn, people["Alix"], "Chez nous")
    join(conn, hid, people["Alix"], people["Basile"], WHISKY_ONLY)
    households.request_join(conn, hid, people["Capucine"])
    households.delete(conn, hid, people["Alix"])
    for table in ("households", "household_members", "household_cellar_types", "household_requests"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


# --- API


@pytest.fixture
def api(tmp_path):
    with TestClient(create_app(prod_settings(tmp_path))) as client:
        setup_admin(client)
        conn = db(client)
        add_user(conn, "basile", "Basile", password=PASSWORD)
        conn.close()
        yield client


def switch(client, username):
    client.post("/auth/logout")
    assert login(client, username).status_code == 200


def test_api_request_accept_and_transfer(api):
    created = api.post("/api/households", json={"name": "Chez nous"})
    assert created.status_code == 201
    hid = created.json()["id"]
    assert created.json()["cellar_types"] == ["wine", "whisky", "rum", "gin", "other_spirit"]

    switch(api, "basile")
    assert api.get(f"/api/households/{hid}").status_code == 404
    others = api.post(f"/api/households/{hid}/request").json()["others"]
    assert others == [{"id": hid, "name": "Chez nous", "owner": "Camille", "requested": True}]

    switch(api, "camille")
    detail = api.get(f"/api/households/{hid}").json()
    basile = detail["requests"][0]["id"]
    refused = api.post(f"/api/households/{hid}/requests/{basile}/accept", json={"access": {"stock": "all", "cellar": "none"}})
    assert refused.status_code == 422
    accepted = api.post(f"/api/households/{hid}/requests/{basile}/accept", json={"access": WHISKY_ONLY}).json()
    assert [m["name"] for m in accepted["members"]] == ["Camille", "Basile"]

    changed = api.patch(f"/api/households/{hid}/members/{basile}", json={"coowner": True}).json()
    assert changed["members"][1]["role"] == "coowner"
    given = api.post(f"/api/households/{hid}/owner", json={"user_id": basile}).json()
    assert given["role"] == "member" and not given["can_manage"]
    refused = api.delete(f"/api/households/{hid}")
    assert refused.status_code == 403 and refused.json()["detail"]["code"] == "manager_only"

    me = given["members"][1]["id"]
    left = api.delete(f"/api/households/{hid}/members/{me}").json()
    assert left["mine"] == [] and left["others"][0]["owner"] == "Basile"
