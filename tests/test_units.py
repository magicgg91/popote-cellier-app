import pytest

from app.units import fold, normalize_unit, parse_line, parse_list


def test_fold_ignores_accents_and_case():
    assert fold("Crème BRÛLÉE") == "creme brulee"
    assert fold("Œufs") == "oeufs"


@pytest.mark.parametrize(
    "line, expected",
    [
        ("250 g de farine", (250, None, "g", "farine", "")),
        ("250g farine", (250, None, "g", "farine", "")),
        ("125 g de beurre froid, en dés", (125, None, "g", "beurre froid", "en dés")),
        ("20 cl de crème fraîche", (20, None, "cl", "crème fraîche", "")),
        ("1 cl d'huile", (1, None, "cl", "huile", "")),
        ("1 pincée de sel", (1, None, "pinch", "sel", "")),
        ("3 poireaux, émincés", (3, None, "", "poireaux", "émincés")),
        ("2 à 3 œufs", (2, 3, "", "œufs", "")),
        ("1-2 c. à s. de miel", (1, 2, "tbsp", "miel", "")),
        ("1½ c. à s. d'huile d’olive", (1.5, None, "tbsp", "huile d’olive", "")),
        ("½ citron", (0.5, None, "", "citron", "")),
        ("1/4 c. à c. de muscade", (0.25, None, "tsp", "muscade", "")),
        ("1,5 kg de pommes de terre", (1.5, None, "kg", "pommes de terre", "")),
        ("2 cuillères à soupe rases de sucre", (2, None, "tbsp", "sucre", "rases")),
        ("1 gousse d'ail", (1, None, "clove", "ail", "")),
        ("2 noix", (2, None, "", "noix", "")),
        ("1 noix de beurre", (1, None, "knob", "beurre", "")),
        ("1 boîte de tomates pelées (400 g)", (1, None, "can", "tomates pelées", "400 g")),
        ("env. 1 l d'eau", (1, None, "l", "eau", "")),
        ("- 2 tasses de riz", (2, None, "cup", "riz", "")),
        ("Poivre", (None, None, "", "Poivre", "")),
    ],
)
def test_parse_line(line, expected):
    item = parse_line(line)
    assert (item["quantity"], item["quantity_max"], item["unit"], item["name"], item["note"]) == expected


def test_parse_list_groups_and_headers():
    text = "Ingrédients :\n\nPour la pâte :\n- 200 g de farine\n• 1 pincée de sel\nPour la garniture\n2 œufs\n"
    items = parse_list(text)
    assert [(i["group"], i["name"]) for i in items] == [
        ("Pour la pâte", "farine"),
        ("Pour la pâte", "sel"),
        ("Pour la garniture", "œufs"),
    ]


def test_normalize_unit():
    assert normalize_unit("c. à s.") == "tbsp"
    assert normalize_unit("Grammes") == "g"
    assert normalize_unit("barquette") == "barquette"
    assert normalize_unit("") == ""


def test_french_unit_labels_round_trip():
    """Chaque unité a son libellé (singulier et pluriel), et le libellé
    affiché dans le formulaire est relu comme la même unité."""
    import json
    from pathlib import Path

    from app.recipes import CATEGORIES
    from app.units import UNITS

    messages = json.loads((Path(__file__).parent.parent / "web" / "i18n" / "fr.json").read_text(encoding="utf-8"))
    for key in UNITS:
        for suffix in ("", ".other"):
            label = messages[f"unit.{key}{suffix}"]
            assert normalize_unit(label) == key, (key, label)
    for category in CATEGORIES:
        assert f"category.{category}" in messages and f"category.{category}.plural" in messages


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        # Préparation sans virgule : dans la note, pour que la liste de courses dise « oignon ».
        ("1 oignon émincé", ("oignon", "émincé")),
        ("2 oignons pelés et émincés", ("oignons", "pelés et émincés")),
        ("1 bouquet de persil finement haché", ("persil", "finement haché")),
        ("125 g de beurre en dés", ("beurre", "en dés")),
        ("1 courgette coupée en petits dés", ("courgette", "coupée en petits dés")),
        ("50 g de beurre à température ambiante", ("beurre", "à température ambiante")),
        ("2 gousses d'ail écrasées", ("ail", "écrasées")),
        ("1 piment épépiné et haché finement", ("piment", "épépiné et haché finement")),
        ("1 oignon émincé (gros)", ("oignon", "émincé, gros")),
        # Produits achetés tels quels : le nom reste entier.
        ("100 g de gruyère râpé", ("gruyère râpé", "")),
        ("1 boîte de tomates pelées (400 g)", ("tomates pelées", "400 g")),
        ("100 g d'amandes effilées", ("amandes effilées", "")),
        ("500 g de viande hachée", ("viande hachée", "")),
        ("300 g de bœuf haché", ("bœuf haché", "")),
        ("Haché", ("Haché", "")),
    ],
)
def test_preparation_goes_to_note(line, expected):
    item = parse_line(line)
    assert (item["name"], item["note"]) == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("400 g Champignon(s) de paris", (400, "g", "Champignon de paris", "")),
        ("3 Blanc(s) de poireau(x)", (3, "", "Blanc de poireau", "")),
        ("3 gousse(s) Ail", (3, "clove", "Ail", "")),
        ("3 c. à soupe Crème fraîche", (3, "tbsp", "Crème fraîche", "")),
        ("1 Bouquet(s) garni(s) (persil, thym)", (1, "", "Bouquet garni", "persil, thym")),
        ("2 noix", (2, "", "noix", "")),
    ],
)
def test_site_style_lines(line, expected):
    item = parse_line(line)
    assert (item["quantity"], item["unit"], item["name"], item["note"]) == expected


@pytest.mark.parametrize(
    "line, expected",
    [
        ("1 pinch of salt", (1, None, "pinch", "salt", "")),
        ("2 cups flour", (2, None, "cup", "flour", "")),
        ("2 cups (250 g) flour", (2, None, "cup", "flour", "250 g")),
        ("3 cloves garlic, minced", (3, None, "clove", "garlic", "minced")),
        ("1 onion finely chopped", (1, None, "", "onion", "finely chopped")),
        ("1 heaped tbsp sugar", (1, None, "tbsp", "sugar", "heaped")),
        ("2 to 3 tablespoons olive oil", (2, 3, "tbsp", "olive oil", "")),
        ("about 200 g butter", (200, None, "g", "butter", "")),
        ("1 tin of chickpeas, drained", (1, None, "can", "chickpeas", "drained")),
        ("1 1/2 cups milk", (1.5, None, "cup", "milk", "")),
        ("8 oz cream cheese", (8, None, "oz", "cream cheese", "")),
        ("1 lb potatoes", (1, None, "lb", "potatoes", "")),
        ("2 fl oz milk", (2, None, "floz", "milk", "")),
        ("500 g minced beef", (500, None, "g", "minced beef", "")),
        ("4 slices", (4, None, "", "slices", "")),
        ("4 eggs", (4, None, "", "eggs", "")),
    ],
)
def test_parse_english_line(line, expected):
    item = parse_line(line)
    assert (item["quantity"], item["quantity_max"], item["unit"], item["name"], item["note"]) == expected


def test_english_units_convert_with_metric():
    """Onces et livres comptent comme des grammes, fl oz comme des millilitres."""
    from app.units import UNITS

    assert UNITS["oz"][0] == UNITS["lb"][0] == "mass"
    assert UNITS["floz"][0] == "volume"
    assert round(UNITS["lb"][1] / UNITS["oz"][1]) == 16


def test_english_unit_labels_round_trip():
    import json
    from pathlib import Path

    from app.units import UNITS

    messages = json.loads((Path(__file__).parent.parent / "web" / "i18n" / "en.json").read_text(encoding="utf-8"))
    for key in UNITS:
        for suffix in ("", ".other"):
            assert normalize_unit(messages[f"unit.{key}{suffix}"]) == key, (key, suffix)


def test_parse_english_list_groups():
    items = parse_list("Ingredients\nFor the dough:\n200 g flour\nFor the topping\n1 tbsp brown sugar\n")
    assert [(i["group"], i["name"]) for i in items] == [("For the dough", "flour"), ("For the topping", "brown sugar")]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        # Lignes de cocktails inventées : fourchette « entre … et … », article sans quantité.
        ("entre 5 et 7 cl de rhum blanc (marque au choix)", (5, 7, "cl", "rhum blanc", "marque au choix")),
        ("between 2 and 3 cups flour", (2, 3, "cup", "flour", "")),
        ("des glaçons", (None, None, "", "glaçons", "")),
        ("de l’eau gazeuse", (None, None, "", "eau gazeuse", "")),
        ("Du sel", (None, None, "", "sel", "")),
        ("De la crème fraîche", (None, None, "", "crème fraîche", "")),
        # Un nom qui commence comme un article reste entier.
        ("Desserts variés", (None, None, "", "Desserts variés", "")),
        ("Duo de fromages", (None, None, "", "Duo de fromages", "")),
    ],
)
def test_cocktail_lines(line, expected):
    item = parse_line(line)
    assert (item["quantity"], item["quantity_max"], item["unit"], item["name"], item["note"]) == expected
