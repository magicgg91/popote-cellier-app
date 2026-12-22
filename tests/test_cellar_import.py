"""Import d'une cave depuis un tableur : lecture (CSV, Excel), colonnes proposées, valeurs,
aperçu, import, droits. Données inventées."""

import io
import zipfile

import pytest

from app import cellar, cellar_import, households
from app.cellar import CellarError
from app.db import connect, migrate
from tests.conftest import add_user

CSV = (
    "Vin;Domaine;Millésime;Couleur;Quantité;Contenance;Prix (€);Date d'achat;À boire dès;À boire jusqu'à;Note;Commentaire\n"
    "Les Terrasses;Domaine des Trois Chênes;2019;Rouge;6;75 cl;14,50;12/03/2022;2022;2028;17;Parfait avec l'agneau\n"
    "Cuvée Silex;Clos de la Fontaine;2020;Blanc;3;750ml;22;2023-05-01;;;;\n"
    ";Sans nom;2018;Rouge;1;;;;;;;\n"
    "Les Terrasses;Domaine des Trois Chênes;2019;Rouge;2;Magnum;30;;;;;\n"
    "Brut Réserve;Maison Lafargue;NV;Champagne;1;;;;;;;\n"
    "Vieille Prune;Distillerie du Verger;;Eau-de-vie;0;70cl;;;;;;\n"
)


def household(client, name="Chez nous"):
    return client.post("/api/households", json={"name": name}).json()["id"]


def xlsx(rows: list[list]) -> bytes:
    """Classeur minimal : chaînes partagées, nombres, une cellule absente, une ligne vide sautée."""
    strings: list[str] = []
    cells = []
    for r, row in enumerate(rows, start=1):
        if row is None:
            continue
        parts = []
        for c, value in enumerate(row):
            if value is None:
                continue
            ref = f"{chr(65 + c)}{r}"
            if isinstance(value, str):
                strings.append(value)
                parts.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
            else:
                parts.append(f'<c r="{ref}"><v>{value}</v></c>')
        cells.append(f'<row r="{r}">{"".join(parts)}</row>')
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as book:
        book.writestr("xl/workbook.xml", f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets><sheet name="Cave" sheetId="1" r:id="rId1"/></sheets></workbook>')
        book.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/cave.xml" Type="x"/></Relationships>',
        )
        book.writestr("xl/sharedStrings.xml", f'<sst xmlns="{main}">' + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
        book.writestr("xl/worksheets/cave.xml", f'<worksheet xmlns="{main}"><sheetData>{"".join(cells)}</sheetData></worksheet>')
    return out.getvalue()


# --- Lecture


def test_read_csv_semicolon_and_guess():
    found = cellar_import.read(CSV.encode())
    assert found["columns"][:3] == ["Vin", "Domaine", "Millésime"]
    assert len(found["rows"]) == 6 and found["lines"][0] == 2
    mapping = found["mapping"]
    assert mapping["name"] == 0 and mapping["producer"] == 1 and mapping["vintage"] == 2 and mapping["color"] == 3
    assert mapping["quantity"] == 4 and mapping["volume"] == 5 and mapping["price"] == 6 and mapping["purchased_on"] == 7
    assert mapping["drink_from"] == 8 and mapping["drink_until"] == 9 and mapping["rating"] == 10 and mapping["comment"] == 11
    assert mapping["grapes"] is None and mapping["barcode"] is None


def test_read_english_export_comma_cp1252():
    text = "iWine,Type,Producer,Wine,Vintage,Quantity,Size,Price,BeginConsume,EndConsume,Varietal,Country\n"
    text += "100231,Red,Château Belle-Croix,Grande Réserve,2016,12,750ml,\"22.00\",2020,2030,Merlot,France\n"
    found = cellar_import.read(text.encode("cp1252"))
    assert found["rows"][0][2] == "Château Belle-Croix"
    mapping = found["mapping"]
    assert mapping["name"] == 3 and mapping["producer"] == 2 and mapping["type"] == 1 and mapping["grapes"] == 10
    assert mapping["drink_from"] == 8 and mapping["drink_until"] == 9 and mapping["volume"] == 6


def test_read_tab_and_blank_lines():
    found = cellar_import.read("Nom\tQuantité\n\nRhum Ambré\t2\n\t\nGin des Bois\t1\n".encode())
    assert found["rows"] == [["Rhum Ambré", "2"], ["Gin des Bois", "1"]]
    assert found["lines"] == [3, 5]


def test_read_xlsx_first_sheet():
    content = xlsx([["Nom", "Millésime", "Qté", "Date d'achat"], ["Les Terrasses", 2019, 6, 44634], None, ["Pinot Noir", None, 2]])
    found = cellar_import.read(content)
    assert found["columns"] == ["Nom", "Millésime", "Qté", "Date d'achat"]
    assert found["rows"] == [["Les Terrasses", "2019", "6", "44634"], ["Pinot Noir", "", "2", ""]]
    assert found["lines"] == [2, 4]
    assert found["mapping"]["quantity"] == 2


@pytest.mark.parametrize(("content", "code"), [
    (b"", "import_empty"),
    (b"Nom\n", "import_empty"),
    (b"PK\x03\x04pas un classeur", "import_unreadable"),
    (b"Nom\x00\nx\x00\n", "import_unreadable"),
])
def test_read_refusals(content, code):
    with pytest.raises(CellarError) as error:
        cellar_import.read(content)
    assert error.value.code == code


def test_read_limits(monkeypatch):
    monkeypatch.setattr(cellar_import, "MAX_ROWS", 3)
    with pytest.raises(CellarError) as error:
        cellar_import.read(("Nom\n" + "Vin\n" * 5).encode())
    assert error.value.code == "import_too_many_rows"
    monkeypatch.setattr(cellar_import, "MAX_BYTES", 10)
    with pytest.raises(CellarError) as error:
        cellar_import.read(b"Nom\nUn vin assez long\n")
    assert error.value.code == "import_too_big"


# --- Valeurs


@pytest.mark.parametrize(("text", "ml"), [
    ("75 cl", 750), ("750ml", 750), ("0,75 L", 750), ("1.5L", 1500), ("Magnum", 1500), ("Demi-bouteille", 375),
    ("70", 700), ("1,5", 1500), ("", None), ("grand", None),
])
def test_volume(text, ml):
    assert cellar_import._volume(text) == ml


@pytest.mark.parametrize(("text", "value"), [("14,50", 14.5), ("1 234,50 €", 1234.5), ("1,234.50", 1234.5), ("$22", 22), ("", None), ("-", None)])
def test_number(text, value):
    assert cellar_import._number(text) == value


@pytest.mark.parametrize(("text", "iso"), [
    ("2022-03-12", "2022-03-12"), ("12/03/2022", "2022-03-12"), ("03/25/2022", "2022-03-25"), ("12.03.22", "2022-03-12"),
    ("44634", "2022-03-14"), ("hier", None), ("31/02/2022", None),
])
def test_date(text, iso):
    assert cellar_import._date(text) == iso


@pytest.mark.parametrize(("text", "stars"), [("4", 4), ("3.5", 3.5), ("8", 4), ("17", 4.5), ("92", 4.5), ("0", None), ("150", None)])
def test_rating(text, stars):
    assert cellar_import._rating(text) == stars


def test_type_and_color():
    assert cellar_import._type_and_color("Red", "", "beer") == ("wine", "red", "")
    assert cellar_import._type_and_color("Vin", "Rosé", "beer") == ("wine", "rose", "")
    assert cellar_import._type_and_color("", "Champagne", "whisky") == ("wine", "sparkling", "")
    assert cellar_import._type_and_color("Bière", "Blonde", "wine") == ("beer", None, "")
    assert cellar_import._type_and_color("Single Malt", "", "wine") == ("whisky", None, "")
    assert cellar_import._type_and_color("Cognac", "", "wine") == ("other_spirit", None, "Cognac")
    assert cellar_import._type_and_color("", "", "rum") == ("rum", None, "")


def test_vintage_notes():
    notes: set = set()
    assert cellar_import._vintage("NV", notes) is None and notes == {"no_vintage"}
    assert cellar_import._vintage("vers 1990", notes) is None and "vintage_ignored" in notes
    assert cellar_import._vintage("2019.0", notes) == 2019


# --- Aperçu et import (API)


def _setup(c):
    hid = household(c)
    place = c.post("/api/cellar/places", json={"household_id": hid, "room": "Sous-sol", "name": "Casier A", "kind": "grid", "rows": 2, "cols": 2}).json()["id"]
    return hid, place


def _payload(c, hid, place, content=CSV.encode(), **extra):
    found = c.post("/api/cellar/import/read", content=content, headers={"Content-Type": "text/csv"}).json()
    return {"household_id": hid, "rows": found["rows"], "lines": found["lines"], "mapping": found["mapping"], "default_type": "wine", "place_id": place, **extra}


def test_preview_and_import(logged_client, settings):
    c = logged_client
    hid, place = _setup(c)
    existing = c.post("/api/cellar/items", json={
        "household_id": hid, "type": "wine", "name": "Cuvée Silex", "producer": "Clos de la Fontaine", "vintage": 2020,
        "details": {"color": "white"}, "bottles": [{"place_id": place}],
    }).json()["id"]
    c.put(f"/api/cellar/items/{existing}/review", json={"rating": 3, "comment": "Mon avis"})
    payload = _payload(c, hid, place)
    preview = c.post("/api/cellar/import/preview", json=payload).json()
    names = {e["name"]: e for e in preview["entries"]}
    # Les deux lignes « Les Terrasses » ne font qu'une fiche ; la ligne sans nom et la quantité 0 sont écartées.
    assert names["Les Terrasses"]["count"] == 8 and names["Les Terrasses"]["lines"] == [2, 5]
    assert names["Cuvée Silex"]["existing_id"] == existing
    assert names["Brut Réserve"]["color"] == "sparkling" and names["Brut Réserve"]["vintage"] is None
    assert preview["items"] == 2 and preview["bottles"] == 12
    assert preview["skipped"] == [{"line": 4, "reason": "no_name"}, {"line": 7, "reason": "quantity_zero"}]
    assert {"code": "no_vintage", "count": 1} in preview["notes"]
    # Rien n'est écrit par l'aperçu.
    assert len(c.get("/api/cellar").json()["items"]) == 1

    brut = names["Brut Réserve"]["key"]
    done = c.post("/api/cellar/import", json={**payload, "exclude": [brut]})
    assert done.status_code == 200, done.text
    result = done.json()
    assert result["items"] == 1 and result["bottles"] == 11
    terrasses = c.get(f"/api/cellar/items/{result['item_ids'][0]}").json()
    assert terrasses["count"] == 8 and terrasses["vintage"] == 2019 and terrasses["details"]["color"] == "red"
    assert terrasses["details"]["drink_from"] == 2022 and terrasses["details"]["drink_until"] == 2028
    mine = next(r for r in terrasses["reviews"] if r["mine"])
    assert mine["rating"] == 4.5 and mine["comment"] == "Parfait avec l'agneau"
    assert terrasses["provenance"]["name"]["source"] == "spreadsheet"
    volumes = sorted(b["volume_ml"] for b in terrasses["bottles"])
    assert volumes == [750] * 6 + [1500] * 2
    assert {b["price"] for b in terrasses["bottles"]} == {14.5, 30}
    assert all(b["place_id"] == place and b["slot_row"] is None for b in terrasses["bottles"])
    assert sorted(b["purchased_on"] or "" for b in terrasses["bottles"])[-1] == "2022-03-12"
    silex = c.get(f"/api/cellar/items/{existing}").json()
    # Bouteilles ajoutées à la fiche existante ; l'avis déjà donné reste.
    assert silex["count"] == 4 and next(r for r in silex["reviews"] if r["mine"])["comment"] == "Mon avis"
    assert not any(i["name"] == "Brut Réserve" for i in c.get("/api/cellar").json()["items"])
    # « À compléter » : la fiche venue du tableur, pas celle saisie à la main.
    summary = {i["name"]: i for i in c.get("/api/cellar").json()["items"]}
    assert summary["Les Terrasses"]["to_complete"] is True and summary["Cuvée Silex"]["to_complete"] is False
    assert terrasses["to_complete"] is True
    # Reliée à un site : plus à compléter.
    details = {**terrasses["details"], "source_url": "https://www.vandb.fr/vin-essai"}
    fields = {k: terrasses[k] for k in ("subtype", "name", "producer", "country", "region", "vintage", "abv")}
    assert c.put(f"/api/cellar/items/{terrasses['id']}", json={**fields, "details": details}).status_code == 200
    assert c.get(f"/api/cellar/items/{terrasses['id']}").json()["to_complete"] is False


def test_import_refusals(logged_client, settings):
    c = logged_client
    hid, place = _setup(c)
    payload = _payload(c, hid, place)
    no_name = c.post("/api/cellar/import/preview", json={**payload, "mapping": {**payload["mapping"], "name": None}})
    assert no_name.json()["detail"]["code"] == "import_name_required"
    bad = c.post("/api/cellar/import/preview", json={**payload, "mapping": {**payload["mapping"], "name": 99}})
    assert bad.json()["detail"]["code"] == "import_mapping_invalid"
    unknown = c.post("/api/cellar/import/preview", json={**payload, "mapping": {"secret": 1}})
    assert unknown.status_code == 422
    everything = list(range(10))
    assert c.post("/api/cellar/import", json={**payload, "exclude": everything}).json()["detail"]["code"] == "import_nothing"
    other = household(c, "Ailleurs")
    other_place = c.post("/api/cellar/places", json={"household_id": other, "room": "Cave", "name": "Étagère", "kind": "shelf"}).json()["id"]
    assert c.post("/api/cellar/import/preview", json={**payload, "place_id": other_place}).json()["detail"]["code"] == "place_invalid"
    assert c.post("/api/cellar/import/read", content=b"").json()["detail"]["code"] == "import_empty"
    assert c.post("/api/cellar/import/preview", content=b"{pas du json").json()["detail"]["code"] == "import_invalid"


def test_import_access(tmp_path):
    """Lecture seule : refus ; accès limité à certains emplacements : l'un d'eux est obligatoire."""
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    people = {name: add_user(conn, name.lower(), name) for name in ("Alix", "Basile", "Capucine")}
    hid = households.create(conn, people["Alix"], "Chez nous")
    salon = cellar.add_place(conn, hid, people["Alix"], {"room": "Salon", "name": "Bar", "kind": "shelf"})
    cave = cellar.add_place(conn, hid, people["Alix"], {"room": "Cave", "name": "Casier", "kind": "shelf"})
    for name in ("Basile", "Capucine"):
        households.request_join(conn, hid, people[name])
    households.accept(conn, hid, people["Alix"], people["Basile"], {"stock": "read", "cellar": "read"})
    households.accept(conn, hid, people["Alix"], people["Capucine"], {"stock": "read", "cellar": "write"})
    households.update_member(conn, hid, people["Alix"], people["Capucine"], {"stock": "read", "cellar": "write", "cellar_places": [salon]})
    found = cellar_import.read(CSV.encode())
    args = (found["rows"], found["lines"], found["mapping"], "wine")

    def code(user, place):
        with pytest.raises(CellarError) as error:
            cellar_import.preview(conn, people[user], hid, *args, place)
        return error.value.code

    assert code("Basile", salon) == "read_only"
    assert code("Capucine", None) == "place_required"
    assert code("Capucine", cave) == "place_invalid"
    assert cellar_import.preview(conn, people["Capucine"], hid, *args, salon)["bottles"] == 12
    result = cellar_import.run(conn, people["Capucine"], hid, *args, salon, [])
    assert result["items"] == 3


def test_import_type_column_and_default(logged_client, settings):
    c = logged_client
    hid, place = _setup(c)
    content = "Nom;Type;Degré\nRhum Ambré;Rhum;40 %\nGin des Bois;;43,5\nCalva du Pays;Calvados;42\n".encode()
    payload = _payload(c, hid, place, content, default_type="gin")
    entries = {e["name"]: e for e in c.post("/api/cellar/import/preview", json=payload).json()["entries"]}
    assert entries["Rhum Ambré"]["type"] == "rum" and entries["Gin des Bois"]["type"] == "gin"
    assert entries["Calva du Pays"]["type"] == "other_spirit" and entries["Calva du Pays"]["subtype"] == "Calvados"
    result = c.post("/api/cellar/import", json=payload).json()
    assert result["items"] == 3 and result["bottles"] == 3
    gin = next(i for i in c.get("/api/cellar").json()["items"] if i["name"] == "Gin des Bois")
    assert c.get(f"/api/cellar/items/{gin['id']}").json()["abv"] == 43.5
