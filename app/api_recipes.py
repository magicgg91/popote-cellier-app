"""API des recettes et des photos."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import cellar, equipment, households, nutrition, photos, planning, provenance, recipes, seasons, translation, units, users, vision
from .auth import current_user_id, module_user, refuse
from .db import get_db

# Module Recettes : refusé à un compte que l'admin n'y autorise pas.
router = APIRouter(prefix="/api", dependencies=[Depends(module_user("recipes"))])
# Photos : servent aux recettes comme au stock.
photo_router = APIRouter(prefix="/api")

Category = Literal["starter", "main", "side", "dessert", "sauce", "drink", "other"]
PhotoId = Field(None, pattern=photos.ID_PATTERN)
Equipment = Literal[equipment.KEYS]  # type: ignore[valid-type]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class IngredientIn(Strict):
    group: str = Field("", max_length=100)
    quantity: float | None = Field(None, ge=0, le=1_000_000)
    quantity_max: float | None = Field(None, ge=0, le=1_000_000)
    unit: str = Field("", max_length=30)
    name: str = Field(min_length=1, max_length=200)
    note: str = Field("", max_length=300)


class StepIn(Strict):
    text: str = Field(min_length=1, max_length=5000)
    photo_id: str | None = PhotoId
    timer_minutes: int | None = Field(None, ge=1, le=24 * 60)


class FieldOriginIn(Strict):
    method: Literal[provenance.METHODS]  # type: ignore[valid-type]
    confidence: Literal["high", "medium", "low"]


class ProvenanceIn(Strict):
    """Provenance d'une recette importée, envoyée à la création seulement :
    les champs que la personne a laissés tels qu'ils ont été lus."""

    source: str = Field(min_length=1, max_length=500)
    fields: dict[Literal[provenance.FIELDS], FieldOriginIn] = Field(default_factory=dict)  # type: ignore[valid-type]


class NutritionValuesIn(Strict):
    """Valeurs par personne données par le site d'une recette importée."""

    kcal: float = Field(ge=0, le=100_000)
    protein: float | None = Field(None, ge=0, le=100_000)
    carbs: float | None = Field(None, ge=0, le=100_000)
    sugars: float | None = Field(None, ge=0, le=100_000)
    fat: float | None = Field(None, ge=0, le=100_000)
    sat_fat: float | None = Field(None, ge=0, le=100_000)
    fibre: float | None = Field(None, ge=0, le=100_000)
    salt: float | None = Field(None, ge=0, le=100_000)


class RecipeIn(Strict):
    title: str = Field(min_length=1, max_length=200)
    category: Category | None = None
    servings: int = Field(4, ge=1, le=100)
    prep_minutes: int | None = Field(None, ge=0, le=100_000)
    cook_minutes: int | None = Field(None, ge=0, le=100_000)
    rest_minutes: int | None = Field(None, ge=0, le=100_000)
    source: str = Field("", max_length=500)
    photo_id: str | None = PhotoId
    parent_id: int | None = None
    tags: list[str] = Field(default_factory=list, max_length=30)
    equipment: list[Equipment] = Field(default_factory=list, max_length=len(equipment.KEYS))
    ingredients: list[IngredientIn] = Field(default_factory=list, max_length=300)
    steps: list[StepIn] = Field(default_factory=list, max_length=200)
    provenance: ProvenanceIn | None = None
    # Valeurs nutritionnelles du site, envoyées à la création d'une recette importée seulement.
    nutrition: NutritionValuesIn | None = None
    # Langue du texte ; absente : déduite du texte, sinon celle de la personne.
    lang: Literal["fr", "en"] | None = None

    @field_validator("tags")
    @classmethod
    def short_tags(cls, value: list[str]) -> list[str]:
        if any(len(tag) > 40 for tag in value):
            raise ValueError("Étiquette trop longue (40 caractères au plus)")
        return value


class PersonalIn(Strict):
    favorite: bool | None = None
    rating: float | None = Field(None, ge=0, le=5)
    comment: str | None = Field(None, max_length=5000)


class CookedIn(Strict):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")

    @field_validator("date")
    @classmethod
    def real_date(cls, value: str) -> str:
        day = date.fromisoformat(value)
        if day > date.today() + timedelta(days=1):
            raise ValueError("Date dans le futur")
        return value


class TranslateIn(Strict):
    lang: Literal["fr", "en"]


class TranslationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lang: Literal["fr", "en"]
    # Même forme que la traduction rendue : titre, ingrédients (groupe, nom, précision), étapes.
    content: dict


class ParseIn(Strict):
    text: str = Field(max_length=50_000)


def _found(conn, user_id: int, recipe_id: int) -> dict:
    recipe = recipes.get_recipe(conn, user_id, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Recette introuvable")
    return recipe


def _translated(conn, recipe: dict) -> dict:
    """Recette avec la langue de son texte et sa traduction vers l'autre langue, s'il y en a une."""
    return translation.with_view(conn, "recipe", recipe)


def _settle(conn, user_id: int, recipe_id: int, lang: str | None, request: Request) -> None:
    """Langue du texte enregistrée, puis traduction automatique si un foyer la demande."""
    translation.settle_language(conn, "recipe", recipe_id, lang, user_id)
    state = request.app.state
    translation.auto_translate(conn, state.settings, state.sealer, user_id, "recipe", recipe_id)


def _require(conn, recipe_id: int) -> None:
    if not recipes.exists(conn, recipe_id):
        raise HTTPException(status_code=404, detail="Recette introuvable")


def _data(recipe: RecipeIn) -> dict:
    data = recipe.model_dump(exclude={"provenance", "nutrition"})
    data["ingredients"] = [
        {**i, "unit": units.normalize_unit(i["unit"]), "quantity_max": i["quantity_max"] if i["quantity"] is not None else None}
        for i in data["ingredients"]
    ]
    return data


@router.get("/recipes")
def list_recipes(
    q: str = Query("", max_length=200),
    category: Category | None = None,
    tag: str | None = Query(None, max_length=40),
    favorite: bool = False,
    sort: Literal["title", "recent", "rating", "light"] = "title",
    equipment_with: str = Query("", alias="with", max_length=200),
    equipment_without: str = Query("", alias="without", max_length=200),
    can_make: bool = False,
    season: bool = False,
    month: int | None = Query(None, ge=1, le=12),
    user_id: int = Depends(current_user_id),
    conn=Depends(get_db),
) -> dict:
    """`with` et `without` : clés d'équipement séparées par des virgules ; `can_make` :
    seulement les recettes faisables avec l'équipement déclaré de mes foyers. Nutrition
    affichée : chaque recette porte `kcal` (par personne), et `light` trie de la plus
    légère à la plus riche ; sinon `light` revient au tri par titre. Chaque recette porte
    `in_season` (fruits et légumes de saison ce mois-ci, `month` par défaut le mois en cours) ;
    `season` ne garde que celles-là."""
    shown = planning.show_nutrition(conn, user_id)
    items = recipes.list_recipes(
        conn, user_id, q=q, category=category, tag=tag, favorite=favorite, sort="title" if sort == "light" else sort,
        with_equipment=equipment_with.split(","), without_equipment=equipment_without.split(","),
        owned_equipment=equipment.mine(conn, user_id) if can_make else None,
    )
    fresh = seasons.in_season_ids(conn, month or seasons.this_month())
    for item in items:
        item["in_season"] = item["id"] in fresh
    if season:
        items = [item for item in items if item["in_season"]]
    if shown:
        nutrition.add_list_kcal(conn, items)
        if sort == "light":
            items = nutrition.lightest_first(items)
    return {"items": items, "total": recipes.count(conn), "nutrition": shown}


@router.get("/recipes/meta")
def recipes_meta(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Ce dont les écrans ont besoin : catégories, étiquettes connues, unités."""
    return {
        "categories": list(recipes.CATEGORIES),
        "category_counts": recipes.category_counts(conn),
        "tags": recipes.tags(conn),
        "equipment": list(equipment.KEYS),
        "equipment_counts": equipment.counts(conn),
        # Équipement réuni des foyers qui l'ont indiqué ; None : rien de déclaré.
        "my_equipment": equipment.mine(conn, user_id),
        "units": [{"key": key, "family": family, "factor": factor} for key, (family, factor) in units.UNITS.items()],
    }


@router.post("/recipes/parse-ingredients")
def parse_ingredients(body: ParseIn, user_id: int = Depends(current_user_id)) -> dict:
    return {"items": units.parse_list(body.text)}


@router.post("/recipes", status_code=201)
def create_recipe(recipe: RecipeIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    try:
        recipe_id = recipes.save_recipe(conn, user_id, _data(recipe))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if recipe.provenance:
        origin = recipe.provenance.model_dump()
        provenance.record(conn, recipe_id, origin["source"], origin["fields"])
    if recipe.nutrition:
        nutrition.save_site(conn, recipe_id, recipe.nutrition.model_dump())
    _settle(conn, user_id, recipe_id, recipe.lang, request)
    return _translated(conn, recipes.get_recipe(conn, user_id, recipe_id))


@router.get("/recipes/{recipe_id}")
def get_recipe(
    recipe_id: int, request: Request, month: int | None = Query(None, ge=1, le=12),
    user_id: int = Depends(current_user_id), conn=Depends(get_db),
) -> dict:
    """`season` : la recette est-elle de saison ce mois-ci (`month`, par défaut le mois en cours),
    avec ses fruits et légumes de saison et hors saison, dans la langue de la personne."""
    recipe = _translated(conn, _found(conn, user_id, recipe_id))
    lang = users.language(conn, user_id, request.headers.get("accept-language", ""))
    recipe["season"] = seasons.of_recipe(conn, recipe_id, month or seasons.this_month(), lang)
    return recipe


@router.post("/recipes/{recipe_id}/translation")
def translate_recipe(recipe_id: int, body: TranslateIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Traduit la recette avec l'IA de la lecture (geste de la personne) ; remplace la traduction
    existante (« Retraduire »)."""
    _require(conn, recipe_id)
    state = request.app.state
    try:
        translation.translate(conn, state.settings, state.sealer, user_id, "recipe", recipe_id, body.lang)
    except translation.TranslationError as error:
        refuse(error.code, error.status)
    except vision.VisionError as error:
        refuse(error.code, error.status, **error.values)
    return _translated(conn, _found(conn, user_id, recipe_id))


@router.put("/recipes/{recipe_id}/translation")
def edit_recipe_translation(recipe_id: int, body: TranslationIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Traduction modifiée à la main : gardée telle quelle, jamais remplacée d'office."""
    _require(conn, recipe_id)
    try:
        translation.save_manual(conn, user_id, "recipe", recipe_id, body.lang, body.content)
    except translation.TranslationError as error:
        refuse(error.code, error.status)
    return _translated(conn, _found(conn, user_id, recipe_id))


@router.put("/recipes/{recipe_id}")
def update_recipe(recipe_id: int, recipe: RecipeIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    before = _found(conn, user_id, recipe_id)
    try:
        recipes.save_recipe(conn, user_id, _data(recipe), recipe_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail="Recette introuvable") from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    photos.collect_garbage(conn, request.app.state.settings.data_dir)
    after = recipes.get_recipe(conn, user_id, recipe_id)
    # Un champ modifié à la main n'est plus « importé » : sa provenance disparaît.
    provenance.forget_changed(conn, recipe_id, before, after)
    after["provenance"] = provenance.of(conn, recipe_id)
    _settle(conn, user_id, recipe_id, recipe.lang, request)
    return _translated(conn, after)


@router.delete("/recipes/{recipe_id}", status_code=204)
def delete_recipe(recipe_id: int, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> Response:
    _require(conn, recipe_id)
    if not recipes.can_delete(conn, user_id, recipe_id):
        raise HTTPException(status_code=403, detail="Seuls l'auteur de la recette et les administrateurs peuvent la supprimer")
    recipes.delete_recipe(conn, recipe_id)
    photos.collect_garbage(conn, request.app.state.settings.data_dir)
    return Response(status_code=204)


@router.patch("/recipes/{recipe_id}/me")
def update_personal(recipe_id: int, change: PersonalIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _require(conn, recipe_id)
    try:
        recipes.update_personal(conn, user_id, recipe_id, {k: getattr(change, k) for k in change.model_fields_set})
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return recipes.personal(conn, user_id, recipe_id)


@router.post("/recipes/{recipe_id}/cooked", status_code=201)
def add_cooked(recipe_id: int, body: CookedIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _require(conn, recipe_id)
    entry = recipes.add_cooked(conn, user_id, recipe_id, body.date)
    # Le repas prévu ce jour-là avec cette recette est marqué cuisiné (si le planning est actif).
    planning.recipe_cooked(conn, user_id, recipe_id, body.date, entry)
    return recipes.personal(conn, user_id, recipe_id)


@router.delete("/recipes/{recipe_id}/cooked/{entry_id}")
def delete_cooked(recipe_id: int, entry_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    if not recipes.delete_cooked(conn, user_id, recipe_id, entry_id):
        raise HTTPException(status_code=404, detail="Entrée introuvable")
    return recipes.personal(conn, user_id, recipe_id)


# --- Photos : le corps de la requête est l'image elle-même (image/jpeg, image/png…).


@photo_router.post("/photos", status_code=201)
async def upload_photo(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    if not request.headers.get("content-type", "").startswith("image/"):
        raise HTTPException(status_code=415, detail="Envoyez une image")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > photos.MAX_BYTES:
        raise HTTPException(status_code=413, detail="Image trop lourde")
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > photos.MAX_BYTES:
            raise HTTPException(status_code=413, detail="Image trop lourde")
    try:
        return photos.store(conn, request.app.state.settings.data_dir, bytes(content), user_id)
    except photos.InvalidImage as error:
        raise HTTPException(status_code=415, detail=str(error)) from error


def can_view_photo(conn, photo_id: str, user_id: int) -> bool:
    """Photo envoyée par la personne, ou photo d'une recette, d'un produit du stock ou d'une
    fiche de cave qu'elle voit. Les pages publiques passent par /p/<jeton>/photo."""
    row = conn.execute("SELECT created_by FROM photos WHERE id = ?", (photo_id,)).fetchone()
    if row is None:
        return False
    if row["created_by"] == user_id:
        return True
    in_recipes = conn.execute(
        "SELECT 1 FROM recipes WHERE photo_id = ? UNION SELECT 1 FROM recipe_steps WHERE photo_id = ?", (photo_id, photo_id)
    ).fetchone()
    if in_recipes and users.module_allowed(conn, user_id, "recipes"):
        return True
    for product in conn.execute("SELECT household_id FROM stock_products WHERE photo_id = ?", (photo_id,)):
        if users.module_allowed(conn, user_id, "stock") and households.access(conn, product["household_id"], user_id)["stock"] != "none":
            return True
    if users.module_allowed(conn, user_id, "cellar"):
        for item in conn.execute("SELECT id FROM cellar_items WHERE photo_id = ?", (photo_id,)):
            try:
                cellar._item_access(conn, item["id"], user_id)
                return True
            except cellar.CellarError:
                continue
    return False


@photo_router.get("/photos/{photo_id}")
def get_photo(
    photo_id: str,
    request: Request,
    size: Literal["full", "thumb"] = "full",
    user_id: int = Depends(current_user_id),
    conn=Depends(get_db),
) -> FileResponse:
    path = photos.file_path(request.app.state.settings.data_dir, photo_id, size)
    if not re.fullmatch(photos.ID_PATTERN, photo_id) or not can_view_photo(conn, photo_id, user_id) or not path.exists():
        raise HTTPException(status_code=404, detail="Photo introuvable")
    # Une photo ne change jamais : le navigateur la garde.
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})
