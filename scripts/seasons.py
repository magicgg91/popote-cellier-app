"""Construit app/data/seasons.csv : les mois de saison des fruits et légumes.

Source : ADEME, Impact CO2 (https://impactco2.fr), calendrier des fruits et légumes de
saison en France métropolitaine. Les fichiers JSON se lisent par mois et par langue :

    https://impactco2.fr/api/v1/fruitsetlegumes?month=1&language=fr  (… month=12, language=en)

    python scripts/seasons.py dossier_des_json > app/data/seasons.csv

Le dossier contient fr-1.json … fr-12.json et en-1.json … en-12.json. Les mois et les noms
sont recopiés tels quels ; les autres noms courants (« butternut », « potimarron »,
« zucchini ») sont ajoutés ici pour reconnaître les ingrédients. Un produit présent toute
l'année (fruits importés), sec ou servant de condiment n'est pas compté : il ne dit rien
de la saison d'une recette.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

# Jamais comptés : disponibles toute l'année, fruits secs, condiments.
SKIPPED = {
    "ananas", "avocat", "banane", "fruitdelapassion", "mangue", "manguebateau", "champignonmorille", "cresson",
    "noix", "noisette", "noixdecoco", "datte", "mais", "ail", "oignon", "echalote", "citron",
}
# Nom affiché (le nom de l'ADEME, sans précision entre parenthèses) quand il diffère.
NAMES = {
    "haricotvert": ("haricot vert", "green bean"),
    "reineclaude": ("reine-claude", "greengage"),
}
# Autres noms d'un même produit, en français puis en anglais.
ALIASES = {
    "abricot": ("", "apricot"),
    "artichaut": ("", "artichoke"),
    "asperge": ("", "asparagus"),
    "aubergine": ("", "eggplant|aubergine"),
    "betterave": ("", "beetroot|beet"),
    "blette": ("bette|blettes|côte de blette", "chard|swiss chard"),
    "brocoli": ("brocolis", "broccoli"),
    "carambole": ("", "starfruit|star fruit"),
    "carotte": ("", "carrot"),
    "cassis": ("", "blackcurrant"),
    "celeri": ("céleri-rave|céleri rave|céleri branche|celeri boule", "celery|celeriac"),
    "cerise": ("", "cherry"),
    "chataigne": ("marron", "chestnut"),
    "chou": ("chou vert|chou blanc|chou rouge|chou frisé|chou kale|kale|chou pointu|chou de milan", "cabbage|red cabbage|savoy cabbage|kale"),
    "choudebruxelles": ("", "brussels sprout"),
    "choufleur": ("chou fleur", "cauliflower"),
    "clementine": ("", "clementine"),
    "coing": ("", "quince"),
    "concombre": ("", "cucumber"),
    "courge": ("butternut|courge butternut|courge musquée|potimarron|courge spaghetti", "squash|butternut squash|butternut"),
    "courgette": ("", "zucchini|courgette"),
    "endive": ("chicon", "endive|chicory"),
    "epinard": ("pousse d'épinard|jeune pousse d'épinard", "spinach|baby spinach"),
    "fenouil": ("", "fennel"),
    "figue": ("", "fig"),
    "fraise": ("", "strawberry"),
    "framboise": ("", "raspberry"),
    "grenade": ("", "pomegranate"),
    "groseille": ("", "redcurrant|red currant"),
    "haricotvert": ("haricot vert", "green bean|french bean"),
    "kaki": ("", "persimmon|kaki"),
    "kiwi": ("", "kiwi|kiwi fruit"),
    "laitue": ("salade verte|batavia|feuille de chêne|romaine", "lettuce|romaine"),
    "mache": ("", "lamb's lettuce|corn salad"),
    "mandarine": ("", "mandarin|tangerine"),
    "melon": ("", "melon|cantaloupe"),
    "mure": ("", "blackberry"),
    "myrtille": ("", "blueberry|bilberry"),
    "navet": ("", "turnip"),
    "nectarine": ("brugnon", "nectarine"),
    "orange": ("", "orange"),
    "pamplemousse": ("pomelo", "grapefruit"),
    "panais": ("", "parsnip"),
    "pasteque": ("", "watermelon"),
    "peche": ("", "peach"),
    "petitpois": ("petits pois", "pea|garden pea"),
    "poire": ("", "pear"),
    "poireau": ("blanc de poireau", "leek"),
    "poivron": ("", "bell pepper|red pepper|green pepper|yellow pepper|sweet pepper|capsicum"),
    "pomme": ("", "apple"),
    "potiron": ("citrouille", "pumpkin"),
    "prune": ("quetsche|mirabelle", "plum"),
    "radis": ("", "radish"),
    "raisin": ("raisin blanc|raisin noir", "grape"),
    "reineclaude": ("reine claude", "greengage"),
    "rhubarbe": ("", "rhubarb"),
    "salsifis": ("", "salsify"),
    "tomate": ("tomate cerise", "tomato|cherry tomato"),
    "topinambour": ("", "jerusalem artichoke|sunchoke"),
}


def main(folder: str) -> None:
    rows: dict[str, dict] = {}
    for lang in ("fr", "en"):
        for month in range(1, 13):
            for item in json.loads((Path(folder) / f"{lang}-{month}.json").read_text(encoding="utf-8"))["data"]:
                row = rows.setdefault(item["slug"], {"slug": item["slug"], "months": item["months"]})
                row[lang] = item["name"].split(" (")[0].lower()
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["slug", "fr", "en", "months", "aliases_fr", "aliases_en"])
    for slug in sorted(rows):
        if slug in SKIPPED:
            continue
        row = rows[slug]
        fr, en = NAMES.get(slug, (row["fr"], row["en"]))
        aliases_fr, aliases_en = ALIASES.get(slug, ("", ""))
        out.writerow([slug, fr, en, " ".join(str(m) for m in row["months"]), aliases_fr, aliases_en])


if __name__ == "__main__":
    main(sys.argv[1])
