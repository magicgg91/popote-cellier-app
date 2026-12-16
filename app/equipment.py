"""Équipement : ce qu'il faut pour faire une recette (four, mixeur, robot cuiseur…)
et ce que chaque foyer a dans sa cuisine.

La liste est fixe ; l'interface traduit chaque clé. Une recette sans équipement indiqué
n'est jamais écartée par « Seulement ce que je peux faire chez moi », et un foyer
qui n'a rien déclaré est censé tout avoir.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable

from .units import fold

KEYS = (
    "oven", "hob", "microwave", "blender", "stand_mixer", "cooker_robot", "air_fryer", "pressure_cooker", "grill",
)

# Indices lus dans les étapes (texte sans accents, en minuscules). Une déduction reste
# « à vérifier » : la personne coche ou décoche avant d'enregistrer.
_CLUES = {
    "oven": r"\benfourn|\bprechauff|\b(?:au|le|du|un|votre|ton) four\b|\bfour (?:a|chaud|traditionnel)\b|\bth(?:ermostat)?\.? ?\d\b|\boven\b|\bbake[ds]?\b|\bbaking\b",
    "hob": r"\bpoele\b|\bcasserole\b|\bsauteuse\b|\bwok\b|\bfaites? (?:revenir|dorer|sauter|bouillir|chauffer)|\bfaire (?:revenir|dorer|sauter|bouillir|chauffer)"
    r"|\ba feu (?:doux|moyen|vif)|\bportez? a ebullition|\bporter a ebullition|\bfrying pan\b|\bsaucepan\b|\bskillet\b|\bover (?:low|medium|high) heat|\bbring to (?:a )?boil",
    "microwave": r"\bmicro[- ]?ondes?\b|\bmicrowave",
    "blender": r"\bmix(?:ez|er|e|eur)\b|\bmixeur plongeant|\bblender\b|\bblend\b|\bpuree?z? au mixeur",
    "stand_mixer": r"\brobot (?:patissier|menager)|\bkitchenaid\b|\bstand mixer\b|\bcrochet (?:petrisseur|du robot)|\bfouet du robot",
    "cooker_robot": r"\bthermomix\b|\bmonsieur cuisine\b|\bcompanion\b|\bvitesse \d+\b.*\bsec\b|\bsens inverse\b|\bvaroma\b",
    "air_fryer": r"\bair ?fryer\b|\bfriteuse (?:sans huile|a air)",
    "pressure_cooker": r"\bautocuiseur\b|\bcocotte[- ]minute\b|\bpressure cooker\b|\binstant pot\b|\bcookeo\b",
    "grill": r"\bbarbecue\b|\bplancha\b|\bbbq\b",
}
_PATTERNS = {key: re.compile(pattern) for key, pattern in _CLUES.items()}


def clean(values: Iterable[str] | None) -> list[str]:
    """Clés connues seulement, sans doublon, dans l'ordre de la liste."""
    chosen = {value for value in values or [] if isinstance(value, str)}
    return [key for key in KEYS if key in chosen]


def guess(texts: Iterable[str]) -> list[str]:
    """Équipement deviné d'après les étapes d'une recette (et son titre)."""
    folded = [fold(text) for text in texts if text]
    return [key for key in KEYS if any(_PATTERNS[key].search(text) for text in folded)]


# --- Recettes


def of_recipes(conn: sqlite3.Connection, ids: list[int]) -> dict[int, list[str]]:
    found: dict[int, set[str]] = {i: set() for i in ids}
    if ids:
        marks = ",".join("?" * len(ids))
        for row in conn.execute(f"SELECT recipe_id, equipment FROM recipe_equipment WHERE recipe_id IN ({marks})", ids):
            found[row["recipe_id"]].add(row["equipment"])
    return {i: clean(keys) for i, keys in found.items()}


def write(conn: sqlite3.Connection, recipe_id: int, values: Iterable[str] | None) -> None:
    """Remplace l'équipement d'une recette (dans la transaction de l'appelant)."""
    conn.execute("DELETE FROM recipe_equipment WHERE recipe_id = ?", (recipe_id,))
    conn.executemany(
        "INSERT INTO recipe_equipment (recipe_id, equipment) VALUES (?, ?)", [(recipe_id, key) for key in clean(values)]
    )


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute("SELECT equipment, count(*) FROM recipe_equipment GROUP BY equipment")
    return {row[0]: row[1] for row in rows if row[0] in KEYS}


# --- Foyers


def _parse(value: str | None) -> list[str] | None:
    return None if value is None else clean(value.split(","))


def of_household(conn: sqlite3.Connection, household_id: int) -> list[str] | None:
    row = conn.execute("SELECT equipment FROM households WHERE id = ?", (household_id,)).fetchone()
    return _parse(row["equipment"]) if row else None


def set_household(conn: sqlite3.Connection, household_id: int, values: Iterable[str] | None) -> None:
    """None : rien de déclaré (tout est censé être là)."""
    stored = None if values is None else ",".join(clean(values))
    conn.execute("UPDATE households SET equipment = ? WHERE id = ?", (stored, household_id))


def mine(conn: sqlite3.Connection, user_id: int) -> list[str] | None:
    """Ce que la personne a sous la main : l'équipement réuni de ses foyers. None si aucun
    de ses foyers n'a rien déclaré (le filtre n'a alors pas lieu d'être)."""
    declared = [
        _parse(row["equipment"])
        for row in conn.execute(
            "SELECT h.equipment FROM households h JOIN household_members m ON m.household_id = h.id"
            " WHERE m.user_id = ? AND h.equipment IS NOT NULL",
            (user_id,),
        )
    ]
    if not declared:
        return None
    return clean(key for keys in declared for key in keys)
