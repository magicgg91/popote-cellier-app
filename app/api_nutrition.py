"""API de la nutrition des recettes : calcul, aliments de la table, choix retenus."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from . import nutrition, recipes, users
from .auth import current_user_id, module_user
from .db import get_db

router = APIRouter(prefix="/api", dependencies=[Depends(module_user("recipes"))])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LinkIn(Strict):
    ingredient_id: int
    # Code de l'aliment ; absent : « ne pas compter » cet ingrédient.
    food_code: str | None = Field(None, min_length=1, max_length=12)
    piece_grams: float | None = Field(None, gt=0, le=100_000)


class UseIn(Strict):
    computed: bool


def _lang(conn, user_id: int, request: Request) -> str:
    return users.language(conn, user_id, request.headers.get("accept-language", ""))


def _fail(error: nutrition.NutritionError) -> HTTPException:
    return HTTPException(status_code=error.status, detail=error.code)


def _recipe(conn, recipe_id: int) -> None:
    if not recipes.exists(conn, recipe_id):
        raise HTTPException(status_code=404, detail="Recette introuvable")


@router.get("/recipes/{recipe_id}/nutrition")
def recipe_nutrition(recipe_id: int, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _recipe(conn, recipe_id)
    return nutrition.of_recipe(conn, recipe_id, _lang(conn, user_id, request))


@router.put("/recipes/{recipe_id}/nutrition/link")
def link_ingredient(recipe_id: int, body: LinkIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Retient l'aliment (ou « ne pas compter ») d'un ingrédient de la recette, pour toute la maison."""
    _recipe(conn, recipe_id)
    try:
        name = nutrition.ingredient_name(conn, recipe_id, body.ingredient_id)
        nutrition.link(conn, user_id, name, body.food_code, body.piece_grams)
    except nutrition.NutritionError as error:
        raise _fail(error) from error
    return nutrition.of_recipe(conn, recipe_id, _lang(conn, user_id, request))


@router.delete("/recipes/{recipe_id}/nutrition/link/{ingredient_id}")
def unlink_ingredient(recipe_id: int, ingredient_id: int, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Oublie le choix retenu : l'aliment est de nouveau deviné d'après le nom."""
    _recipe(conn, recipe_id)
    try:
        nutrition.unlink(conn, nutrition.ingredient_name(conn, recipe_id, ingredient_id))
    except nutrition.NutritionError as error:
        raise _fail(error) from error
    return nutrition.of_recipe(conn, recipe_id, _lang(conn, user_id, request))


@router.put("/recipes/{recipe_id}/nutrition/use")
def choose_values(recipe_id: int, body: UseIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Valeurs du site ou calcul de Popote, pour une recette importée qui en donne."""
    _recipe(conn, recipe_id)
    try:
        nutrition.use_computed(conn, recipe_id, body.computed)
    except nutrition.NutritionError as error:
        raise _fail(error) from error
    return nutrition.of_recipe(conn, recipe_id, _lang(conn, user_id, request))


@router.get("/nutrition/foods")
def search_foods(request: Request, q: str = Query("", max_length=100), user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return {"items": nutrition.search(q, _lang(conn, user_id, request))}
