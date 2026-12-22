"""Import d'une cave depuis un tableur : un CSV ou un classeur Excel (.xlsx), tenu à la main ou
exporté d'une autre application de cave.

Trois temps, sans rien garder entre eux côté serveur :
- `read` lit le fichier (en mémoire, jamais gardé) et propose une colonne pour chaque champ ;
- `preview` applique le choix des colonnes : fiches à créer, vins déjà en cave, lignes écartées ;
- `run` enregistre, en une seule transaction, ce que la personne a gardé.

Une ligne donne une fiche et ses bouteilles (sa quantité, une par défaut) ; les lignes d'un même
vin (même type, nom, producteur et millésime) se regroupent. Toutes les bouteilles vont dans
l'emplacement choisi, sans case. Les champs remplis gardent leur provenance (« tableur »)."""

from __future__ import annotations

import csv
import io
import json
import math
import re
import sqlite3
import zipfile
from datetime import date, timedelta
from xml.etree import ElementTree  # nosec B405

from . import cellar
from .cellar import CellarError
from .units import fold

MAX_BYTES = 5 * 1024 * 1024
# Taille décompressée d'une partie d'un classeur (protège d'une archive piégée).
MAX_PART = 40 * 1024 * 1024
MAX_ROWS = 3000
MAX_COLUMNS = 60
MAX_CELL = 1000
# Bouteilles d'une seule ligne (une colonne « Quantité » aberrante ne remplit pas la cave).
MAX_QUANTITY = 500
SOURCE = "spreadsheet"

# Champs proposés, dans l'ordre de l'écran.
FIELDS = (
    "name", "producer", "vintage", "type", "color", "country", "region", "appellation", "grapes", "abv",
    "quantity", "volume", "price", "purchased_on", "purchased_at", "drink_from", "drink_until", "rating", "comment", "barcode",
)

# En-têtes reconnus (forme repliée : minuscules, sans accents ni ponctuation), en français et en
# anglais, avec les noms habituels des exports d'applications de cave.
HEADERS = {
    "name": (
        "nom", "vin", "cuvee", "nomduvin", "nomdelacuvee", "designation", "libelle", "produit", "bouteille", "intitule",
        "wine", "winename", "name", "label", "cuvee name", "product", "spirit", "beer", "biere",
    ),
    "producer": (
        "producteur", "domaine", "chateau", "maison", "proprietaire", "vigneron", "distillerie", "brasserie", "marque",
        "producer", "winery", "estate", "maker", "distillery", "brewery", "brand",
    ),
    "vintage": ("millesime", "annee", "vintage", "year"),
    "type": ("type", "typedevin", "typedeboisson", "categorie", "category", "winetype", "kind", "boisson"),
    "color": ("couleur", "color", "colour", "robe"),
    "country": ("pays", "country", "origine", "paysdorigine"),
    "region": ("region", "regionviticole", "vignoble", "region wine", "subregion"),
    "appellation": ("appellation", "aoc", "aop", "denomination", "appellationdorigine"),
    "grapes": ("cepage", "cepages", "varietal", "varietals", "grape", "grapes", "mastervarietal", "grapevarieties", "assemblage"),
    "abv": ("degre", "degres", "alcool", "tav", "titrealcoolique", "abv", "alcohol", "alc", "vol"),
    "quantity": (
        "quantite", "qte", "qty", "nombre", "nb", "nbre", "nombredebouteilles", "nbbouteilles", "bouteilles", "stock",
        "quantity", "count", "bottles", "bottlecount", "instock", "enstock", "encave",
    ),
    "volume": ("contenance", "volume", "taille", "format", "size", "bottlesize", "capacite", "cl", "ml"),
    "price": ("prix", "prixdachat", "prixunitaire", "cout", "tarif", "price", "cost", "unitprice", "purchaseprice", "pricepaid"),
    "purchased_on": ("datedachat", "achatle", "achetele", "dateachat", "purchasedate", "purchased", "purchasedon", "dateacquired", "acquired", "date"),
    "purchased_at": (
        "lieudachat", "fournisseur", "caviste", "magasin", "vendeur", "achatchez", "achetechez", "provenance",
        "store", "shop", "vendor", "supplier", "retailer", "merchant", "purchasedat", "purchasedfrom",
    ),
    "drink_from": ("aboiredes", "boiredes", "boireapartirde", "gardedebut", "apogeedebut", "debutgarde", "beginconsume", "drinkfrom", "drinkafter", "readyfrom"),
    "drink_until": (
        "aboirejusqua", "boirejusqua", "boireavant", "aboireavant", "gardejusqua", "gardefin", "apogeefin", "fingarde",
        "endconsume", "drinkuntil", "drinkby", "drinkbefore", "readyuntil",
    ),
    "rating": ("note", "manote", "notesur5", "notesur10", "notesur20", "notesur100", "rating", "myrating", "yourrating", "score", "myscore"),
    "comment": ("commentaire", "commentaires", "notes", "remarque", "remarques", "avis", "comment", "comments", "review", "myreview", "yourreview", "tastingnote", "tastingnotes"),
    "barcode": ("codebarre", "codebarres", "ean", "ean13", "gtin", "upc", "barcode"),
}
_HEADER_FIELD = {fold(re.sub(r"[^\w]", "", h)): field for field, names in HEADERS.items() for h in names}

COLORS = {
    "red": ("rouge", "red", "rot", "tinto", "rosso"),
    "white": ("blanc", "white", "weiss", "blanco", "bianco"),
    "rose": ("rose", "rosado", "rosato", "pink", "blush"),
    "sparkling": ("effervescent", "petillant", "mousseux", "champagne", "cremant", "sparkling", "prosecco", "cava", "spumante", "bulles"),
    "sweet": ("liquoreux", "moelleux", "doux", "sweet", "dessert", "vindoux", "sauternes"),
    "orange": ("orange", "maceration"),
}
_COLOR = {word: code for code, words in COLORS.items() for word in words}
TYPE_WORDS = {
    "wine": ("vin", "vins", "wine", "wines", "vino"),
    "beer": ("biere", "bieres", "beer", "beers", "ale", "ipa", "lager", "stout", "porter", "pils", "pilsner", "saison", "cidre", "cider"),
    "whisky": ("whisky", "whiskey", "whiskies", "scotch", "bourbon", "malt", "singlemalt"),
    "rum": ("rhum", "rhums", "rum", "rums", "ron"),
    "gin": ("gin", "gins"),
}
_TYPE = {word: code for code, words in TYPE_WORDS.items() for word in words}
# Autres spiritueux : le mot du fichier devient le sous-type (« Cognac »).
OTHER_SPIRITS = (
    "cognac", "armagnac", "calvados", "vodka", "tequila", "mezcal", "liqueur", "eaudevie", "brandy", "grappa", "marc",
    "pastis", "absinthe", "porto", "port", "sake", "spiritueux", "spirit", "spirits", "aperitif", "digestif", "pisco",
)
NO_VINTAGE = ("nv", "sa", "nm", "nonvintage", "sansannee", "sansmillesime", "nonmillesime", "nonmillesimee", "na", "0")
# Contenances nommées (millilitres).
NAMED_VOLUMES = {
    "piccolo": 187, "quart": 187, "demi": 375, "demibouteille": 375, "fillette": 375, "half": 375, "halfbottle": 375, "split": 187,
    "clavelin": 620, "bouteille": 750, "standard": 750, "bottle": 750, "magnum": 1500, "jeroboam": 3000, "doublemagnum": 3000,
    "rehoboam": 4500, "mathusalem": 6000, "methuselah": 6000, "imperiale": 6000, "salmanazar": 9000, "balthazar": 12000,
    "nabuchodonosor": 15000, "nebuchadnezzar": 15000,
}


def _key(text: str) -> str:
    return fold(re.sub(r"[^\w]", "", str(text)))


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", fold(text))


# --- Lecture du fichier


def _xml(data: bytes):
    """XML d'un classeur. ElementTree ne résout pas les entités externes et l'expat livré avec
    Python 3.12 limite l'expansion des entités ; la taille de chaque partie est bornée avant."""
    return ElementTree.fromstring(data)  # noqa: S314  # nosec B314


def _part(book: zipfile.ZipFile, name: str) -> bytes:
    info = book.getinfo(name)
    if info.file_size > MAX_PART:
        raise CellarError("import_too_big", 413)
    with book.open(info) as stream:
        data = stream.read(MAX_PART + 1)
    if len(data) > MAX_PART:
        raise CellarError("import_too_big", 413)
    return data


def _column_index(ref: str) -> int:
    index = 0
    for char in ref:
        if not char.isalpha():
            break
        index = index * 26 + ord(char.upper()) - 64
    return index - 1


def _xlsx_rows(content: bytes) -> list[list[str]]:
    """Première feuille d'un classeur : valeurs affichées brutes (une date est un nombre de jours)."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as book:
            names = set(book.namelist())
            sheet = "xl/worksheets/sheet1.xml"
            if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
                first = _xml(_part(book, "xl/workbook.xml")).find("m:sheets/m:sheet", ns)
                links = _xml(_part(book, "xl/_rels/workbook.xml.rels"))
                for link in links:
                    if first is not None and link.get("Id") == first.get(rel):
                        target = link.get("Target", "").lstrip("/")
                        sheet = target if target.startswith("xl/") else f"xl/{target}"
            if sheet not in names:
                raise CellarError("import_unreadable")
            shared = []
            if "xl/sharedStrings.xml" in names:
                for item in _xml(_part(book, "xl/sharedStrings.xml")).findall("m:si", ns):
                    shared.append("".join(t.text or "" for t in item.iter(f"{{{ns['m']}}}t")))
            rows = []
            for row in _xml(_part(book, sheet)).iter(f"{{{ns['m']}}}row"):
                number = row.get("r", "")
                if number.isdigit():
                    # Lignes vides absentes du fichier : les numéros restent ceux du tableur.
                    rows += [[] for _ in range(min(int(number), MAX_ROWS + 2) - 1 - len(rows))]
                values: dict[int, str] = {}
                for position, cell in enumerate(row.findall("m:c", ns)):
                    index = _column_index(cell.get("r", "")) if cell.get("r") else position
                    if not 0 <= index < MAX_COLUMNS:
                        continue
                    kind = cell.get("t")
                    if kind == "inlineStr":
                        text = "".join(t.text or "" for t in cell.iter(f"{{{ns['m']}}}t"))
                    else:
                        found = cell.find("m:v", ns)
                        text = found.text or "" if found is not None else ""
                        if kind == "s" and text.isdigit():
                            text = shared[int(text)] if int(text) < len(shared) else ""
                        elif kind == "b":
                            text = "1" if text == "1" else ""
                    values[index] = text
                rows.append([values.get(i, "") for i in range(max(values) + 1)] if values else [])
                if len(rows) > MAX_ROWS + 1:
                    raise CellarError("import_too_many_rows")
            return rows
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as error:
        raise CellarError("import_unreadable") from error


def _text_of(content: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("latin-1")


def _csv_rows(content: bytes) -> list[list[str]]:
    text = _text_of(content)
    if "\x00" in text:
        raise CellarError("import_unreadable")
    sample = "\n".join(text.splitlines()[:20])
    # Séparateur : celui qui donne le plus de colonnes, le même sur les premières lignes.
    best, best_score = ",", -1
    for delimiter in (";", ",", "\t", "|"):
        counts = [len(r) for r in csv.reader(io.StringIO(sample), delimiter=delimiter) if any(c.strip() for c in r)]
        if counts and counts[0] > 1:
            score = counts[0] * 10 + sum(c == counts[0] for c in counts)
            if score > best_score:
                best, best_score = delimiter, score
    rows = []
    for row in csv.reader(io.StringIO(text), delimiter=best):
        rows.append(row[:MAX_COLUMNS])
        if len(rows) > MAX_ROWS + 1:
            raise CellarError("import_too_many_rows")
    return rows


def guess(columns: list[str]) -> dict[str, int | None]:
    """Colonne proposée pour chaque champ : en-tête reconnu, la première venue."""
    mapping: dict[str, int | None] = dict.fromkeys(FIELDS)
    for index, title in enumerate(columns):
        field = _HEADER_FIELD.get(_key(title))
        if field is None:
            # « Prix (€) », « Contenance (cl) », « Note /20 » : le début suffit.
            words = _words(title)
            for size in range(len(words), 0, -1):
                field = _HEADER_FIELD.get("".join(words[:size]))
                if field:
                    break
        if field and mapping[field] is None:
            mapping[field] = index
    return mapping


def read(content: bytes) -> dict:
    """Colonnes, lignes (texte des cellules, numéro de ligne dans le fichier) et colonnes proposées."""
    if not content.strip():
        raise CellarError("import_empty")
    if len(content) > MAX_BYTES:
        raise CellarError("import_too_big", 413)
    raw = _xlsx_rows(content) if content[:4] == b"PK\x03\x04" else _csv_rows(content)
    numbered = [(n, [" ".join(str(c).split())[:MAX_CELL] for c in row]) for n, row in enumerate(raw, start=1)]
    numbered = [(n, row) for n, row in numbered if any(row)]
    if len(numbered) < 2:
        raise CellarError("import_empty")
    header = numbered[0][1]
    width = min(MAX_COLUMNS, max(len(row) for _, row in numbered))
    columns = []
    for index in range(width):
        title = header[index] if index < len(header) else ""
        columns.append(title or f"#{index + 1}")
    body = numbered[1:]
    if len(body) > MAX_ROWS:
        raise CellarError("import_too_many_rows")
    rows = [row[:width] + [""] * (width - len(row)) for _, row in body]
    return {"columns": columns, "rows": rows, "lines": [n for n, _ in body], "mapping": guess(columns)}


# --- Valeurs d'une ligne


def _number(text: str) -> float | None:
    text = re.sub(r"[^\d,.\-]", "", text.replace("\u00a0", "").replace(" ", ""))
    if not text or text in "-.,":
        return None
    if "," in text and "." in text:
        # « 1.234,50 » ou « 1,234.50 » : le dernier séparateur est la décimale.
        decimal = "," if text.rfind(",") > text.rfind(".") else "."
        text = text.replace("." if decimal == "," else ",", "").replace(",", ".")
    elif text.count(",") == 1:
        text = text.replace(",", ".")
    else:
        text = text.replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def _vintage(text: str, notes: set) -> int | None:
    if not text:
        return None
    if _key(text) in NO_VINTAGE:
        notes.add("no_vintage")
        return None
    found = re.fullmatch(r"\s*(\d{4})(?:[.,]0+)?\s*", text)
    if found and 1800 <= int(found.group(1)) <= 2200:
        return int(found.group(1))
    notes.add("vintage_ignored")
    return None


def _year(text: str) -> int | None:
    """Année d'une garde : « 2028 », « 2028-01-01 », « 01/2028 »."""
    found = re.search(r"(?<!\d)(1[89]\d\d|2[0-2]\d\d)(?!\d)", text or "")
    return int(found.group(1)) if found else None


def _date(text: str) -> str | None:
    """Date d'achat : ISO, jj/mm/aaaa (mm/jj/aaaa si le jour ne peut pas être le premier), ou
    numéro de série d'un classeur Excel."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        if re.fullmatch(r"\d{5}(\.\d+)?", text) and 20000 <= float(text) <= 80000:
            return (date(1899, 12, 30) + timedelta(days=int(float(text)))).isoformat()
        found = re.match(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
        if found:
            return date(int(found.group(1)), int(found.group(2)), int(found.group(3))).isoformat()
        found = re.match(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", text)
        if found:
            first, second, year = (int(g) for g in found.groups())
            year += 2000 if year < 100 else 0
            day, month = (second, first) if second > 12 >= first else (first, second)
            return date(year, month, day).isoformat()
    except ValueError:
        return None
    return None


def _volume(text: str) -> int | None:
    if not text:
        return None
    named = NAMED_VOLUMES.get(_key(text))
    if named:
        return named
    value = _number(text)
    if value is None or value <= 0:
        return None
    unit = fold(text)
    if re.search(r"\bml\b|ml$", unit):
        ml = value
    elif re.search(r"\bcl\b|cl$", unit):
        ml = value * 10
    elif re.search(r"\bl\b|l$|litre|liter", unit):
        ml = value * 1000
    else:
        # Sans unité : litres jusqu'à 5, centilitres jusqu'à 300, sinon millilitres.
        ml = value * 1000 if value <= 5 else value * 10 if value <= 300 else value
    ml = round(ml)
    return ml if 1 <= ml <= 30000 else None


def _rating(text: str) -> float | None:
    """Note ramenée sur 5 par demi-points ; l'échelle se lit dans la valeur (sur 5, 10, 20 ou 100)."""
    value = _number(text)
    if value is None or value <= 0:
        return None
    scale = 5 if value <= 5 else 10 if value <= 10 else 20 if value <= 20 else 100 if value <= 100 else None
    if scale is None:
        return None
    return max(0.5, math.floor(value / scale * 10 + 0.5) / 2)


def _type_and_color(type_text: str, color_text: str, default: str) -> tuple[str, str | None, str]:
    """Type, couleur (vin) et sous-type (autre spiritueux) d'après les colonnes Type et Couleur."""
    item_type, color, subtype = None, None, ""
    for text in (type_text, color_text):
        words = _words(text)
        joined = "".join(words)
        for word in [joined, *words]:
            if color is None and word in _COLOR:
                color = _COLOR[word]
            if item_type is None and word in _TYPE:
                item_type = _TYPE[word]
            if item_type is None and word in OTHER_SPIRITS:
                item_type, subtype = "other_spirit", text.strip()[:60]
    if color and item_type in (None, "wine"):
        item_type = "wine"
    elif item_type != "wine":
        color = None
    return item_type or default, color, subtype


def _cell(row: list[str], mapping: dict, field: str) -> str:
    index = mapping.get(field)
    return row[index].strip() if index is not None and 0 <= index < len(row) else ""


def _parse_row(row: list[str], mapping: dict, default_type: str, notes: set) -> dict | None:
    name = _cell(row, mapping, "name")
    if not name:
        return None
    item_type, color, subtype = _type_and_color(_cell(row, mapping, "type"), _cell(row, mapping, "color"), default_type)
    vintage = None if item_type == "beer" else _vintage(_cell(row, mapping, "vintage"), notes)
    abv = _number(_cell(row, mapping, "abv"))
    if abv is not None and 0 < abv < 1 and "%" not in _cell(row, mapping, "abv"):
        abv *= 100  # 0,135 : une proportion
    details: dict = {}
    if item_type == "wine":
        if color:
            details["color"] = color
        if appellation := _cell(row, mapping, "appellation")[:120]:
            details["appellation"] = appellation
        grapes = [g.strip()[:60] for g in re.split(r"[,;/+]", _cell(row, mapping, "grapes")) if g.strip()]
        if grapes:
            details["grapes"] = list(dict.fromkeys(grapes))[:30]
        start, end = _year(_cell(row, mapping, "drink_from")), _year(_cell(row, mapping, "drink_until"))
        if start and end and start > end:
            start, end = end, start
        if start:
            details["drink_from"] = start
        if end:
            details["drink_until"] = end
    quantity_text = _cell(row, mapping, "quantity")
    quantity = 1
    if mapping.get("quantity") is not None:
        value = _number(quantity_text)
        if value is None:
            quantity = 1 if not quantity_text else 0
        else:
            quantity = int(value)
        if quantity <= 0:
            return {"skip": "quantity_zero"}
        if quantity > MAX_QUANTITY:
            return {"skip": "quantity_invalid"}
    price = _number(_cell(row, mapping, "price"))
    barcode = re.sub(r"\D", "", _cell(row, mapping, "barcode"))
    rating = _rating(_cell(row, mapping, "rating"))
    return {
        "item": {
            "type": item_type,
            "subtype": subtype if item_type == "other_spirit" else "",
            "name": name[:120],
            "producer": _cell(row, mapping, "producer")[:120],
            "country": _cell(row, mapping, "country")[:60],
            "region": _cell(row, mapping, "region")[:80],
            "vintage": vintage,
            "abv": round(abv, 2) if abv is not None and 0 <= abv <= 100 else None,
            "details": details,
        },
        "quantity": quantity,
        "bottle": {
            "volume_ml": _volume(_cell(row, mapping, "volume")),
            "price": round(price, 2) if price is not None and 0 <= price < 1_000_000 else None,
            "purchased_on": _date(_cell(row, mapping, "purchased_on")),
            "purchased_at": _cell(row, mapping, "purchased_at")[:120],
            "barcode": barcode if len(barcode) in (8, 12, 13, 14) else None,
        },
        "rating": rating,
        "comment": _cell(row, mapping, "comment")[:5000],
    }


def _identity(item: dict) -> tuple:
    return (item["type"], fold(item["name"]), fold(item["producer"]), item["vintage"])


# --- Aperçu et import


def _clean_mapping(mapping: dict, width: int) -> dict:
    if set(mapping) - set(FIELDS):
        raise CellarError("import_mapping_invalid")
    clean = {}
    for field in FIELDS:
        index = mapping.get(field)
        if index is not None and (isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < width):
            raise CellarError("import_mapping_invalid")
        clean[field] = index
    if clean["name"] is None:
        raise CellarError("import_name_required")
    return clean


def _plan(conn: sqlite3.Connection, user_id: int, household_id: int, rows: list[list[str]], lines: list[int], mapping: dict, default_type: str, place_id: int | None) -> dict:
    """Entrées regroupées (une par vin), lignes écartées et remarques ; rien n'est écrit."""
    access = cellar.require(conn, household_id, user_id, write=True)
    if default_type not in cellar.TYPES or not cellar._type_allowed(access, default_type):
        raise CellarError("type_invalid")
    if place_id is not None:
        cellar._place_of(conn, household_id, place_id)
    if not cellar._place_allowed(access, place_id):
        raise CellarError("place_required" if place_id is None else "place_invalid")
    if len(rows) > MAX_ROWS or len(lines) != len(rows):
        raise CellarError("import_too_many_rows")
    width = max((len(r) for r in rows), default=0)
    mapping = _clean_mapping(mapping, width)
    existing = {}
    for item in cellar._visible_items(conn, household_id, access, user_id, date.today()):
        existing.setdefault((item["type"], fold(item["name"]), fold(item["producer"]), item["vintage"]), item["id"])
    entries: dict[tuple, dict] = {}
    skipped, notes = [], {}
    for line, row in zip(lines, rows, strict=True):
        seen: set = set()
        parsed = _parse_row([str(c)[:MAX_CELL] for c in row], mapping, default_type, seen)
        for code in seen:
            notes[code] = notes.get(code, 0) + 1
        if parsed is None or "skip" in parsed:
            skipped.append({"line": line, "reason": "no_name" if parsed is None else parsed["skip"]})
            continue
        item = parsed["item"]
        if not cellar._type_allowed(access, item["type"]):
            skipped.append({"line": line, "reason": "type_not_allowed"})
            continue
        key = _identity(item)
        entry = entries.get(key)
        if entry is None:
            entry = entries[key] = {
                "key": len(entries), "item": item, "existing_id": existing.get(key), "lines": [], "bottles": [],
                "rating": None, "comment": "",
            }
        else:
            # Champs vides de la première ligne complétés par les suivantes.
            for field in ("country", "region", "abv", "subtype"):
                entry["item"][field] = entry["item"][field] or item[field]
            entry["item"]["details"] = {**item["details"], **entry["item"]["details"]}
        entry["lines"].append(line)
        entry["bottles"] += [dict(parsed["bottle"])] * parsed["quantity"]
        entry["rating"] = entry["rating"] or parsed["rating"]
        entry["comment"] = entry["comment"] or parsed["comment"]
    return {"entries": list(entries.values()), "skipped": skipped, "notes": notes, "access": access}


def _summary(entry: dict) -> dict:
    item = entry["item"]
    return {
        "key": entry["key"], "type": item["type"], "subtype": item["subtype"], "name": item["name"], "producer": item["producer"],
        "vintage": item["vintage"], "color": item["details"].get("color"), "count": len(entry["bottles"]),
        "existing_id": entry["existing_id"], "lines": entry["lines"],
    }


def preview(conn: sqlite3.Connection, user_id: int, household_id: int, rows: list, lines: list, mapping: dict, default_type: str, place_id: int | None) -> dict:
    plan = _plan(conn, user_id, household_id, rows, lines, mapping, default_type, place_id)
    entries = [_summary(e) for e in plan["entries"]]
    return {
        "entries": entries,
        "items": sum(e["existing_id"] is None for e in entries),
        "bottles": sum(e["count"] for e in entries),
        "skipped": plan["skipped"],
        "notes": [{"code": code, "count": count} for code, count in sorted(plan["notes"].items())],
    }


def _origin(item: dict) -> dict:
    fields = [f for f in ("subtype", "name", "producer", "country", "region", "vintage", "abv") if item[f] not in ("", None)]
    fields += list(item["details"])
    return {f: {"source": SOURCE, "method": "read", "confidence": "high", "reader": ""} for f in fields}


def run(conn: sqlite3.Connection, user_id: int, household_id: int, rows: list, lines: list, mapping: dict, default_type: str, place_id: int | None, exclude: list[int]) -> dict:
    """Enregistre les entrées gardées, en une transaction : tout ou rien."""
    plan = _plan(conn, user_id, household_id, rows, lines, mapping, default_type, place_id)
    access = plan["access"]
    kept = [e for e in plan["entries"] if e["key"] not in set(exclude)]
    if not kept:
        raise CellarError("import_nothing")
    created, added = [], 0
    with cellar.transaction(conn):
        for entry in kept:
            bottles = [
                cellar.clean_bottle(conn, household_id, access, {**b, "place_id": place_id})
                for b in entry["bottles"]
            ]
            item_id = entry["existing_id"]
            if item_id is None:
                values = cellar.clean_item(entry["item"])
                cursor = conn.execute(
                    "INSERT INTO cellar_items (household_id, type, subtype, name, producer, country, region, vintage, abv, details, created_by)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        household_id, values["type"], values["subtype"], values["name"], values["producer"], values["country"],
                        values["region"], values["vintage"], values["abv"], json.dumps(values["details"], ensure_ascii=False), user_id,
                    ),
                )
                item_id = cursor.lastrowid
                created.append(item_id)
                cellar._store_origin(conn, item_id, cellar.clean_origin(_origin(values)))
            else:
                cellar._touch(conn, item_id)
            cellar._insert_bottles(conn, item_id, bottles)
            added += len(bottles)
            rating = cellar.rating_in(entry["rating"])
            if rating is not None or entry["comment"]:
                # Un avis déjà donné dans Popote n'est jamais remplacé.
                conn.execute(
                    "INSERT INTO cellar_reviews (item_id, user_id, rating, comment) VALUES (?, ?, ?, ?)"
                    " ON CONFLICT (item_id, user_id) DO NOTHING",
                    (item_id, user_id, rating, entry["comment"]),
                )
    return {"items": len(created), "bottles": added, "item_ids": created}
