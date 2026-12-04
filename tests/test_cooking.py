"""Mode cuisine : ingrédients cités dans chaque étape. Jeux d'essai inventés."""

import pytest

from app.cooking import key_word, step_ingredients


@pytest.mark.parametrize(
    "name, expected",
    [
        ("poireaux", "poireau"),
        ("Oignons rouges", "oignon"),
        ("huile d'olive", "huile"),
        ("jus de citron", "citron"),
        ("gousse d'ail", "ail"),
        ("Crème fraîche épaisse", "creme"),
        ("œufs", "oeuf"),
        ("jus", "jus"),
        ("de la", None),
        ("", None),
    ],
)
def test_key_word(name, expected):
    assert key_word(name) == expected


def test_step_ingredients():
    names = ["poireaux", "beurre", "pâte brisée", "jus de citron", "sel", "Œufs", "lait"]
    assert step_ingredients("Faire fondre les poireaux avec une noix de beurre.", names) == [0, 1]
    assert step_ingredients("Étaler la PÂTE dans le moule, saler.", names) == [2]
    assert step_ingredients("Ajouter le citron et le sel.", names) == [3, 4]
    assert step_ingredients("Battre l'œuf avec le lait.", names) == [5, 6]
    assert step_ingredients("Enfourner 30 minutes.", names) == []
    # Un mot seulement commencé ne compte pas : « laitue » n'est pas du lait.
    assert step_ingredients("Laver la laitue.", names) == []


def test_recipe_steps_list_their_ingredients(logged_client):
    recipe = logged_client.post(
        "/api/recipes",
        json={
            "title": "Poêlée d'essai",
            "ingredients": [{"quantity": 2, "name": "courgettes"}, {"quantity": 1, "unit": "c. à s.", "name": "huile d'olive"}],
            "steps": [{"text": "Couper les courgettes."}, {"text": "Chauffer l'huile, ajouter la courgette."}, {"text": "Servir."}],
        },
    ).json()
    assert [s["ingredients"] for s in recipe["steps"]] == [[0], [0, 1], []]
