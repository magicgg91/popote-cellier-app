"""Mode cuisine : ingrédients cités dans chaque étape.

Une recette ne dit pas quels ingrédients sert chaque étape ; on les retrouve
dans le texte. L'ingrédient est reconnu par son mot principal (« poireaux »
pour « poireaux émincés », « citron » pour « jus de citron »), au singulier
comme au pluriel, sans tenir compte des accents ni des majuscules.
"""

from __future__ import annotations

import re

from .units import fold

# Petits mots qui ne désignent jamais l'ingrédient.
STOP_WORDS = {
    "a", "au", "aux", "avec", "d", "de", "des", "du", "en", "et", "l", "la", "le", "les",
    "ou", "par", "pour", "sans", "sur", "un", "une",
}
# Mots qui précèdent souvent l'ingrédient sans le désigner : on prend le suivant.
CONTAINERS = {
    "bouquet", "branche", "brin", "cube", "feuille", "filet", "gousse", "jus", "morceau",
    "noisette", "noix", "pincee", "tranche", "zeste",
}
_WORD = re.compile(r"[a-z0-9]+")


def _stem(word: str) -> str:
    """Singulier approximatif : « poireaux » → « poireau », « oignons » → « oignon »."""
    if len(word) > 3 and word[-1] in "sx":
        return word[:-1]
    return word


def _words(text: str) -> list[str]:
    return _WORD.findall(fold(text))


def key_word(name: str) -> str | None:
    """Mot principal d'un nom d'ingrédient, au singulier ; None s'il n'y en a pas."""
    words = [w for w in _words(name) if w not in STOP_WORDS and len(w) >= 2]
    for index, word in enumerate(words):
        if word in CONTAINERS and index + 1 < len(words):
            continue
        return _stem(word)
    return None


def step_ingredients(text: str, names: list[str]) -> list[int]:
    """Positions (à partir de 0) des ingrédients, donnés par leur nom, cités dans le texte d'une étape."""
    present = {_stem(w) for w in _words(text)}
    return [index for index, name in enumerate(names) if (key := key_word(name or "")) and key in present]
