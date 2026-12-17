"""Réduit la table Ciqual de l'ANSES aux valeurs dont Popote a besoin.

Source : « Anses. 2025. Table de composition nutritionnelle des aliments Ciqual »
(https://ciqual.anses.fr, Licence Ouverte). Les deux classeurs, français et anglais,
se téléchargent depuis la page « Téléchargement » du site.

    python scripts/ciqual.py Table_Ciqual_2025_FR.xlsx Table_Ciqual_2025_ENG.xlsx > app/data/ciqual.csv

Les valeurs sont recopiées telles quelles (pour 100 g de partie comestible) ; seules les
colonnes utiles sont gardées. Sans dépendance : le classeur est lu comme une archive XML.
"""

from __future__ import annotations

import csv
import re
import sys
import zipfile
from xml.etree import ElementTree  # noqa: S405 — fichier officiel téléchargé à la main

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
# Colonne du classeur français (libellé aux blancs réduits) → nom dans ciqual.csv.
COLUMNS = {
    "kcal": "Energie, Règlement UE N° 1169 2011 (kcal 100 g)",
    "protein": "Protéines, N x facteur de Jones (g 100 g)",
    "carbs": "Glucides (g 100 g)",
    "sugars": "Sucres (g 100 g)",
    "fat": "Lipides (g 100 g)",
    "sat_fat": "AG saturés (g 100 g)",
    "fibre": "Fibres alimentaires (g 100 g)",
    "salt": "Sel chlorure de sodium (g 100 g)",
}


def _column(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - 64
    return number - 1


def rows(path: str) -> list[list[str]]:
    with zipfile.ZipFile(path) as book:
        shared = []
        if "xl/sharedStrings.xml" in book.namelist():
            for item in ElementTree.fromstring(book.read("xl/sharedStrings.xml")).findall("m:si", NS):  # noqa: S314
                shared.append("".join(t.text or "" for t in item.iter(f"{{{NS['m']}}}t")))
        sheet = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))  # noqa: S314
    result = []
    for row in sheet.iter(f"{{{NS['m']}}}row"):
        cells: dict[int, str] = {}
        for cell in row.findall("m:c", NS):
            value = cell.find("m:v", NS)
            inline = cell.find("m:is", NS)
            if value is not None:
                text = shared[int(value.text)] if cell.get("t") == "s" else value.text or ""
            elif inline is not None:
                text = "".join(t.text or "" for t in inline.iter(f"{{{NS['m']}}}t"))
            else:
                continue
            cells[_column(cell.get("r"))] = text.strip()
        if cells:
            result.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return result


def _find(header: list[str], label: str) -> int:
    for index, title in enumerate(header):
        if re.sub(r"\s+", " ", title) == label:
            return index
    raise SystemExit(f"Colonne introuvable : {label}")


def main(french: str, english: str) -> None:
    fr, en = rows(french), rows(english)
    header_fr, header_en = fr[0], en[0]
    code_fr, name_fr = _find(header_fr, "alim_code"), _find(header_fr, "alim_nom_fr")
    code_en, name_en = _find(header_en, "alim_code"), _find(header_en, "alim_nom_eng")
    names_en = {row[code_en]: row[name_en] for row in en[1:] if len(row) > name_en}
    values = {key: _find(header_fr, label) for key, label in COLUMNS.items()}
    out = csv.writer(sys.stdout, delimiter=";", lineterminator="\n")
    out.writerow(["code", "name_fr", "name_en", *COLUMNS])
    for row in sorted(fr[1:], key=lambda r: int(r[code_fr]) if r[code_fr].isdigit() else 0):
        row = row + [""] * (max(values.values()) + 1 - len(row))
        if not row[code_fr] or not row[name_fr]:
            continue
        out.writerow([row[code_fr], row[name_fr], names_en.get(row[code_fr], ""), *(row[i] for i in values.values())])


if __name__ == "__main__":
    main(*sys.argv[1:3])
