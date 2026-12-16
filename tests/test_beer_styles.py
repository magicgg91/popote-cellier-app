"""Couleur et style d'une bière : rapprochement d'un texte, validation, normalisation des anciennes fiches."""

import json

import pytest

from app import beer_styles, cellar, households
from app.db import connect, migrate
from tests.conftest import add_user


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Belgian Tripel", (None, "tripel")),
        ("Blonde - Triple", ("blond", "tripel")),
        ("IPA - New England / Hazy", (None, "neipa")),
        ("IPA - Triple", (None, "double_ipa")),
        ("IPA - Session", (None, "session_ipa")),
        ("Stout - Imperial / Double", (None, "imperial_stout")),
        ("Belgian Dubbel", (None, "dubbel")),
        ("Witbier", ("white", "witbier")),
        ("Sour - Fruited", (None, "fruit")),
        ("Lager - Helles", (None, "lager")),
        ("Bière de Noël", (None, "christmas")),
        ("Blonde Ale", ("blond", None)),
        ("Bière ambrée", ("amber", None)),
        ("Rauchbier", (None, "Rauchbier")),
        ("tripel", (None, "tripel")),
        ("", (None, None)),
    ],
)
def test_read(text, expected):
    assert beer_styles.read(text) == expected


def test_apply_keeps_a_chosen_color_and_unknown_styles():
    assert beer_styles.apply({"beer_color": "amber", "style": "Blonde - Triple"}) == {"beer_color": "amber", "style": "tripel"}
    assert beer_styles.apply({"style": "Rauchbier"}) == {"style": "Rauchbier"}
    assert beer_styles.apply({"style": "Blonde"}) == {"beer_color": "blond"}
    assert beer_styles.apply({"style": "stout"}) == {"style": "stout"}
    # Les codes ne se chevauchent pas, et chaque famille a ses styles.
    assert len(set(beer_styles.STYLES)) == len(beer_styles.STYLES) and all(beer_styles.GROUPS.values())


def test_clean_details_checks_the_beer_color():
    assert cellar.clean_details("beer", {"beer_color": "red", "style": "Bière fumée"}) == {"beer_color": "red", "style": "Bière fumée"}
    with pytest.raises(cellar.CellarError):
        cellar.clean_details("beer", {"beer_color": "rose"})
    with pytest.raises(cellar.CellarError):
        cellar.clean_details("wine", {"beer_color": "blond"})


def test_normalize_runs_once(tmp_path):
    conn = connect(tmp_path / "popote.db")
    migrate(conn)
    user = add_user(conn, "camille", "Camille")
    household = households.create(conn, user, "Maison")
    now = "2026-12-16T00:00:00Z"
    for name, details in [("Triple d'essai", {"style": "Blonde - Triple"}), ("Fumée d'essai", {"style": "Rauchbier"}), ("Vin d'essai", {"style": "x"})]:
        kind = "wine" if name.startswith("Vin") else "beer"
        conn.execute(
            "INSERT INTO cellar_items (household_id, type, name, details, created_by, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (household, kind, name, json.dumps(details), user, now, now),
        )
    assert beer_styles.normalize(conn) == 1
    rows = {r["name"]: json.loads(r["details"]) for r in conn.execute("SELECT name, details FROM cellar_items")}
    assert rows == {"Triple d'essai": {"style": "tripel", "beer_color": "blond"}, "Fumée d'essai": {"style": "Rauchbier"}, "Vin d'essai": {"style": "x"}}
    # Une seule fois : un « Autre… » saisi ensuite n'est plus touché.
    conn.execute("UPDATE cellar_items SET details = ? WHERE name = 'Fumée d''essai'", (json.dumps({"style": "Triple fumée"}),))
    assert beer_styles.normalize(conn) == 0
    assert json.loads(conn.execute("SELECT details FROM cellar_items WHERE name = 'Fumée d''essai'").fetchone()[0]) == {"style": "Triple fumée"}
