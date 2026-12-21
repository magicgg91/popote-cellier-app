"""API de la cave : cave du foyer affiché, fiches, bouteilles, avis, dégustations,
emplacements, lecture d'étiquette et code-barres, réglages."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from . import cellar, cellar_import, grapeminds, importer, openfoodfacts, pairing, photos, recipe_cellar, sites, sources, translation, users, vision
from .auth import current_user_id, module_user, refuse
from .cellar import CellarError
from .db import get_db
from .vision import VisionError

router = APIRouter(prefix="/api/cellar", dependencies=[Depends(module_user("cellar"))])
# Clé GrapeMinds de la personne (Réglages › Connexions) : toujours gérable, même sans la cave.
keys_router = APIRouter(prefix="/api/me/grapeminds")
ai_router = APIRouter(prefix="/api/me/ai")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BottleIn(Strict):
    place_id: int | None = None
    slot_row: int | None = None
    slot_col: int | None = None
    volume_ml: int | None = None
    price: float | None = None
    purchased_on: str | None = Field(default=None, max_length=10)
    best_before: str | None = Field(default=None, max_length=10)
    purchased_at: str = Field(default="", max_length=500)
    gift: bool = False
    gift_from: str = Field(default="", max_length=500)
    barcode: str | None = Field(default=None, max_length=20)


class ItemIn(Strict):
    subtype: str = Field(default="", max_length=500)
    name: str = Field(max_length=500)
    producer: str = Field(default="", max_length=500)
    country: str = Field(default="", max_length=500)
    region: str = Field(default="", max_length=500)
    vintage: int | None = None
    abv: float | None = None
    details: dict = Field(default_factory=dict)
    photo_id: str | None = Field(default=None, max_length=64)
    # Langue du texte (description, notes) ; absente : déduite du texte, sinon celle de la personne.
    lang: Literal["fr", "en"] | None = None


class TranslateIn(Strict):
    lang: Literal["fr", "en"]


class TranslationIn(Strict):
    lang: Literal["fr", "en"]
    # Même forme que la traduction rendue : {"details": {clé: texte ou liste}}.
    content: dict


class OriginIn(Strict):
    source: Literal[cellar.SOURCES]  # type: ignore[valid-type]
    method: Literal[cellar.METHODS] = "read"  # type: ignore[valid-type]
    confidence: Literal[cellar.CONFIDENCES]  # type: ignore[valid-type]
    reader: str = Field(default="", max_length=60)


class TastingIn(Strict):
    tasted_on: str | None = Field(default=None, max_length=10)
    rating: float | None = None
    comment: str = Field(default="", max_length=5000)
    place: str = Field(default="", max_length=cellar.TASTING_PLACE_MAX)
    guests: list[str] = Field(default_factory=list, max_length=cellar.MAX_GUESTS)


class NewItemIn(ItemIn):
    household_id: int
    type: Literal[cellar.TYPES]  # type: ignore[valid-type]
    bottles: list[BottleIn] = Field(default_factory=list, max_length=cellar.MAX_BOTTLES)
    # Provenance des champs lus sur une étiquette ou une base, envoyée à la création seulement.
    origin: dict[str, OriginIn] = Field(default_factory=dict, max_length=40)
    # « Goûté ailleurs » : fiche sans bouteille, avec sa première dégustation.
    tasting: TastingIn | None = None
    rebuy: bool = False


class BottlesIn(Strict):
    bottles: list[BottleIn] = Field(min_length=1, max_length=cellar.MAX_BOTTLES)


class OutIn(Strict):
    status: Literal[cellar.OUT]  # type: ignore[valid-type]
    tasting: TastingIn | None = None
    rebuy: bool = False


class RebuyIn(Strict):
    on: bool


class RestoreIn(Strict):
    slot_row: int | None = None
    slot_col: int | None = None


class LevelIn(Strict):
    level: int | None = None


class SwapIn(Strict):
    other_id: int


class ReviewIn(Strict):
    rating: float | None = None
    comment: str = Field(default="", max_length=5000)


class PlaceIn(Strict):
    room: str = Field(max_length=200)
    name: str = Field(max_length=200)
    kind: Literal[cellar.PLACE_KINDS]  # type: ignore[valid-type]
    rows: int | None = None
    cols: int | None = None
    position: int = 0


class NewPlaceIn(PlaceIn):
    household_id: int


class SettingsIn(Strict):
    hidden_types: list[Literal[cellar.TYPES]] | None = Field(default=None, max_length=10)  # type: ignore[valid-type]
    alert_months: int | None = None
    # Colonnes de la table par type (seuls les types donnés changent).
    table_columns: dict[str, list[Annotated[str, StringConstraints(max_length=20)]]] | None = Field(default=None, max_length=10)


class LmdwIn(Strict):
    household_id: int
    url: str = Field(max_length=1000)


class LmdwSearchIn(Strict):
    household_id: int
    query: str = Field(default="", max_length=200)
    producer: str = Field(default="", max_length=200)
    name: str = Field(default="", max_length=200)
    type: str = Field(default="", max_length=20)


class LabelIn(Strict):
    household_id: int
    photo_id: str = Field(max_length=64)


def _run(action):
    try:
        return action()
    except CellarError as error:
        refuse(error.code, error.status)


def _day(day: str | None) -> date:
    """Jour de l'appareil (fenêtres de dégustation, date d'une sortie), sinon le jour UTC."""
    if day:
        try:
            return date.fromisoformat(day)
        except ValueError:
            refuse("date_invalid", 422)
    return datetime.now(UTC).date()


DAY = Query(default=None, max_length=10)


def _item(conn, item_id: int, user_id: int, day: str | None = None) -> dict:
    """Fiche vue par la personne, avec la langue de son texte et sa traduction vers l'autre langue."""
    return translation.with_view(conn, "cellar", _run(lambda: cellar.item(conn, item_id, user_id, _day(day))))


def _settle(conn, user_id: int, item_id: int, lang: str | None, request: Request) -> None:
    """Langue du texte enregistrée, puis traduction automatique si le foyer la demande."""
    translation.settle_language(conn, "cellar", item_id, lang, user_id)
    state = request.app.state
    translation.auto_translate(conn, state.settings, state.sealer, user_id, "cellar", item_id)


def _item_fields(body: ItemIn) -> dict:
    return body.model_dump(include={"subtype", "name", "producer", "country", "region", "vintage", "abv", "details", "photo_id"})


# --- Lecture


@router.get("")
def overview(household: int | None = None, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: cellar.overview(conn, user_id, household, _day(day)))


@router.get("/search")
def search(
    q: str = Query(default="", max_length=200), limit: int = Query(default=5, ge=1, le=50), day: str | None = DAY,
    user_id: int = Depends(current_user_id), conn=Depends(get_db),
) -> dict:
    return _run(lambda: cellar.search(conn, user_id, q, _day(day), limit))


@router.get("/items/{item_id}")
def get_item(item_id: int, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _item(conn, item_id, user_id, day)


# --- Fiches


@router.post("/items", status_code=201)
def create_item(body: NewItemIn, request: Request, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    data = {**_item_fields(body), "type": body.type}
    origin = {field: value.model_dump() for field, value in body.origin.items()}
    tasting = body.tasting.model_dump() if body.tasting else None
    item_id = _run(lambda: cellar.create_item(
        conn, user_id, body.household_id, data, [b.model_dump() for b in body.bottles], origin, tasting, body.rebuy, _day(day),
    ))
    _settle(conn, user_id, item_id, body.lang, request)
    return _item(conn, item_id, user_id, day)


@router.put("/items/{item_id}")
def update_item(item_id: int, body: ItemIn, request: Request, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: cellar.update_item(conn, item_id, user_id, _item_fields(body)))
    _settle(conn, user_id, item_id, body.lang, request)
    return _item(conn, item_id, user_id, day)


@router.post("/items/{item_id}/translation")
def translate_item(item_id: int, body: TranslateIn, request: Request, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Traduit la description et les notes de la fiche avec l'IA de la lecture (geste de la
    personne) ; remplace la traduction existante (« Retraduire »). Les noms ne sont pas traduits."""
    _run(lambda: cellar._item_access(conn, item_id, user_id))
    state = request.app.state
    try:
        translation.translate(conn, state.settings, state.sealer, user_id, "cellar", item_id, body.lang)
    except translation.TranslationError as error:
        refuse(error.code, error.status)
    except VisionError as error:
        refuse(error.code, error.status, **error.values)
    return _item(conn, item_id, user_id, day)


@router.put("/items/{item_id}/translation")
def edit_item_translation(item_id: int, body: TranslationIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Traduction modifiée à la main (accès en écriture) : gardée, jamais remplacée d'office."""
    _run(lambda: cellar._item_access(conn, item_id, user_id, write=True))
    try:
        translation.save_manual(conn, user_id, "cellar", item_id, body.lang, body.content)
    except translation.TranslationError as error:
        refuse(error.code, error.status)
    return _item(conn, item_id, user_id, day)


@router.delete("/items/{item_id}", status_code=204)
def delete_item(item_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> None:
    _run(lambda: cellar.delete_item(conn, item_id, user_id))


@router.put("/items/{item_id}/rebuy")
def rebuy(item_id: int, body: RebuyIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: cellar.set_rebuy(conn, item_id, user_id, body.on))
    return _item(conn, item_id, user_id, day)


@router.put("/items/{item_id}/review")
def review(item_id: int, body: ReviewIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: cellar.set_review(conn, item_id, user_id, body.rating, body.comment))
    return _item(conn, item_id, user_id, day)


@router.post("/items/{item_id}/tastings", status_code=201)
def add_tasting(item_id: int, body: TastingIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: cellar.add_tasting(conn, item_id, user_id, body.model_dump(), _day(day)))
    return _item(conn, item_id, user_id, day)


@router.put("/tastings/{tasting_id}")
def update_tasting(tasting_id: int, body: TastingIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    item_id = _run(lambda: cellar.update_tasting(conn, tasting_id, user_id, body.model_dump(), _day(day)))
    return _item(conn, item_id, user_id, day)


@router.delete("/tastings/{tasting_id}")
def delete_tasting(tasting_id: int, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    item_id = _run(lambda: cellar.delete_tasting(conn, tasting_id, user_id))
    return _item(conn, item_id, user_id, day)


# --- Bouteilles : chaque réponse renvoie la fiche à jour.


@router.post("/items/{item_id}/bottles", status_code=201)
def add_bottles(item_id: int, body: BottlesIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: cellar.add_bottles(conn, item_id, user_id, [b.model_dump() for b in body.bottles]))
    return _item(conn, item_id, user_id, day)


@router.put("/bottles/{bottle_id}")
def update_bottle(bottle_id: int, body: BottleIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    item_id = _run(lambda: cellar.update_bottle(conn, bottle_id, user_id, body.model_dump()))
    return _item(conn, item_id, user_id, day)


@router.post("/bottles/{bottle_id}/swap", status_code=204)
def swap(bottle_id: int, body: SwapIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> None:
    _run(lambda: cellar.swap_bottles(conn, bottle_id, body.other_id, user_id))


@router.post("/bottles/{bottle_id}/open")
def open_bottle(bottle_id: int, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    item_id = _run(lambda: cellar.open_bottle(conn, bottle_id, user_id, _day(day)))
    return _item(conn, item_id, user_id, day)


@router.put("/bottles/{bottle_id}/level")
def set_level(bottle_id: int, body: LevelIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    item_id = _run(lambda: cellar.set_level(conn, bottle_id, user_id, body.level, _day(day)))
    return _item(conn, item_id, user_id, day)


@router.post("/bottles/{bottle_id}/out")
def take_out(bottle_id: int, body: OutIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    tasting = body.tasting.model_dump() if body.tasting else None
    item_id = _run(lambda: cellar.take_out(conn, bottle_id, user_id, body.status, _day(day), tasting, body.rebuy))
    return _item(conn, item_id, user_id, day)


@router.post("/bottles/{bottle_id}/restore")
def restore(bottle_id: int, body: RestoreIn | None = None, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    slot = body or RestoreIn()
    item_id = _run(lambda: cellar.restore(conn, bottle_id, user_id, slot.slot_row, slot.slot_col))
    return _item(conn, item_id, user_id, day)


@router.delete("/bottles/{bottle_id}")
def delete_bottle(bottle_id: int, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    item_id = _run(lambda: cellar.delete_bottle(conn, bottle_id, user_id))
    return _item(conn, item_id, user_id, day)


# --- Emplacements : chaque changement renvoie la liste à jour du foyer.


@router.get("/places")
def list_places(household: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: cellar.places(conn, household, user_id))


@router.get("/places/{place_id}")
def get_place(place_id: int, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: cellar.place(conn, place_id, user_id, _day(day)))


@router.post("/places", status_code=201)
def add_place(body: NewPlaceIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    data = body.model_dump(exclude={"household_id"})
    place_id = _run(lambda: cellar.add_place(conn, body.household_id, user_id, data))
    return {**cellar.places(conn, body.household_id, user_id), "id": place_id}


@router.put("/places/{place_id}")
def update_place(place_id: int, body: PlaceIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    household_id = _run(lambda: cellar.update_place(conn, place_id, user_id, body.model_dump()))
    return cellar.places(conn, household_id, user_id)


@router.delete("/places/{place_id}")
def delete_place(place_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    household_id = _run(lambda: cellar.delete_place(conn, place_id, user_id))
    return cellar.places(conn, household_id, user_id)


# --- Réglages de la personne


@router.get("/settings")
def get_settings(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    state = request.app.state
    return {**cellar.settings(conn, user_id), "vision": vision.available(conn, state.settings, state.sealer, user_id)}


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _run(lambda: cellar.update_settings(conn, user_id, body.hidden_types, body.alert_months, body.table_columns))
    return get_settings(request, user_id, conn)


# --- Ajout d'une bouteille : photo de l'étiquette ou code-barres. Rien n'est enregistré
# ici ; la page montre le brouillon à relire avant de créer la fiche.


@router.post("/label")
def read_label(body: LabelIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Lit l'étiquette d'une photo déjà envoyée (POST /api/photos). La photo devient celle de la fiche."""
    _run(lambda: cellar.require(conn, body.household_id, user_id, write=True))
    state = request.app.state
    path = photos.file_path(state.settings.data_dir, body.photo_id, "full")
    if not photos.exists(conn, body.photo_id) or not path.exists():
        refuse("photo_invalid", 422)
    try:
        result = vision.read(conn, state.settings, state.sealer, user_id, path.read_bytes())
    except VisionError as error:
        refuse(error.code, error.status, **error.values)
    fields = result["fields"]
    fields["photo_id"] = body.photo_id
    result["origin"]["photo"] = {"source": "label", "method": "read", "confidence": "high", "reader": result["reader"]}
    result["matches"] = cellar.matches(
        conn, body.household_id, user_id, fields["type"], fields.get("name", ""), fields.get("producer", ""), fields.get("vintage"),
    )
    return result


@router.get("/barcode/{code}")
def barcode(code: str, household: int, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Bouteille déjà connue du foyer par son code-barres, sinon brouillon lu sur Open Food Facts."""
    _run(lambda: cellar.require(conn, household, user_id, write=True))
    if not openfoodfacts.valid_barcode(code):
        refuse("barcode_invalid", 422)
    known = cellar.find_by_barcode(conn, household, user_id, code)
    if known is not None:
        return {"barcode": code, "item_id": known}
    try:
        found = openfoodfacts.lookup(code, users.language(conn, user_id, request.headers.get("accept-language", "")))
    except openfoodfacts.Unavailable:
        return {"barcode": code, "item_id": None, "found": False, "unavailable": True}
    if found is None:
        return {"barcode": code, "item_id": None, "found": False}
    source = found["fields"]
    fields: dict = {"name": source.get("name", ""), "producer": source.get("brand", ""), "photo_id": None, "details": {}}
    origin = {}
    for ours, theirs in (("name", "name"), ("producer", "brand")):
        if fields[ours] and theirs in found["provenance"]:
            origin[ours] = {"source": "openfoodfacts", "method": "read", "confidence": found["provenance"][theirs], "reader": ""}
    photo_url = source.get("photo_url")
    if photo_url:
        # La photo est gardée tout de suite ; sans fiche enregistrée, elle part avec les photos orphelines.
        try:
            _, _, content = importer.fetch(photo_url, photos.MAX_BYTES, accept="image/avif,image/webp,image/*;q=0.8", user_agent=openfoodfacts.USER_AGENT)
            fields["photo_id"] = photos.store(conn, request.app.state.settings.data_dir, content, user_id)["id"]
            origin["photo"] = {"source": "openfoodfacts", "method": "read", "confidence": "high", "reader": ""}
        except (importer.ImportFailed, photos.InvalidImage):
            pass
    return {"barcode": code, "item_id": None, "found": True, "fields": fields, "origin": origin}


# --- Sites où chercher et lire la fiche d'une bouteille : whisky.fr (spiritueux) et Untappd
# (bières). Mêmes routes pour chacun, sous /api/cellar/<site>.

SITES = sites.SITES


class LmdwCheckIn(Strict):
    url: str | None = Field(default=None, max_length=1000)


class LmdwApplyIn(Strict):
    fields: list[str] = Field(max_length=40)
    photo_id: str | None = Field(default=None, max_length=64)
    # Fiche choisie après une recherche : elle est reliée à la bouteille.
    url: str | None = Field(default=None, max_length=1000)


def _site_photo(conn, site, url: str, data_dir, user_id: int) -> str:
    """Photo de la fiche du site, gardée tout de suite (orpheline si rien n'est enregistré)."""
    _, _, content = importer.fetch(url, photos.MAX_BYTES, accept="image/avif,image/webp,image/*;q=0.8", user_agent=site.USER_AGENT)
    return photos.store(conn, data_dir, content, user_id)["id"]


def _draft(conn, request: Request, household_id: int, user_id: int, found: dict, site) -> dict:
    """Brouillon d'une fiche lue sur un site, photo gardée ; bouteille déjà connue du foyer (même
    code-barres) : son numéro, pour y ajouter des bouteilles."""
    code = found["barcode"]
    known = cellar.find_by_barcode(conn, household_id, user_id, code) if code else None
    if known is not None:
        return {"barcode": code, "item_id": known}
    fields = {**found["fields"], "photo_id": None}
    origin = found["origin"]
    if found["photo_url"]:
        try:
            fields["photo_id"] = _site_photo(conn, site, found["photo_url"], request.app.state.settings.data_dir, user_id)
            origin["photo"] = {"source": site.SOURCE, "method": "read", "confidence": "high", "reader": ""}
        except (importer.ImportFailed, photos.InvalidImage):
            pass
    matches = cellar.matches(conn, household_id, user_id, fields["type"], fields.get("name", ""), fields.get("producer", ""), fields.get("vintage"))
    return {"barcode": code, "item_id": None, "fields": fields, "origin": origin, "bottle": found["bottle"], "url": found["url"], "matches": matches}


def _site_routes(name: str, site) -> None:
    def read_site(body: LmdwIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
        """Brouillon tiré d'une fiche du site dont la personne a collé (ou choisi) l'adresse.
        Bouteille déjà connue du foyer (même code-barres) : son numéro, pour y ajouter des bouteilles."""
        _run(lambda: cellar.require(conn, body.household_id, user_id, write=True))
        try:
            found = site.read(body.url)
        except sources.SourceError as error:
            refuse(error.code, error.status)
        return _draft(conn, request, body.household_id, user_id, found, site)

    def search_site(body: LmdwSearchIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
        """Fiches trouvées par le nom tapé, ou par la marque et le nom d'une fiche (puis l'un
        ou l'autre seul). Rien n'est enregistré."""
        _run(lambda: cellar.require(conn, body.household_id, user_id, write=True))
        try:
            return site.find(body.query, body.producer, body.name, body.type)
        except sources.SourceError as error:
            refuse(error.code, error.status)

    def site_thumb(url: str = Query(max_length=1000), user_id: int = Depends(current_user_id)) -> Response:
        """Miniature d'un résultat, récupérée par le serveur : le navigateur ne contacte pas le site."""
        try:
            content = site.thumbnail(url)
        except sources.SourceError:
            raise HTTPException(status_code=404) from None
        return Response(content, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    def source(conn, item_id: int, user_id: int, day: str | None, url: str | None = None) -> tuple[dict, dict]:
        """Fiche (accès en écriture) et fiche du site relue (cache d'un jour) : celle d'où vient
        la bouteille, ou celle choisie après une recherche."""
        _run(lambda: cellar._item_access(conn, item_id, user_id, write=True))
        item = _item(conn, item_id, user_id, day)
        try:
            found = site.read(site.check_url(url if url is not None else item["details"].get("source_url") or ""))
        except sources.SourceError as error:
            refuse(error.code, error.status)
        return item, found

    def check_site(item_id: int, request: Request, body: LmdwCheckIn | None = None, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
        """Relit la fiche du site d'où vient la bouteille (ou celle choisie) et propose les champs
        qui diffèrent ; rien n'est modifié. Une photo n'est proposée que si la fiche n'en a pas."""
        item, found = source(conn, item_id, user_id, day, body.url if body else None)
        result = site.changes(item, found)
        if not item["photo_id"] and found["photo_url"]:
            try:
                photo_id = _site_photo(conn, site, found["photo_url"], request.app.state.settings.data_dir, user_id)
                result["changes"].append({"field": "photo", "value": photo_id, "current": None, "status": "new"})
            except (importer.ImportFailed, photos.InvalidImage):
                pass
        return result

    def apply_site(item_id: int, body: LmdwApplyIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
        """Reprend les champs cochés par la personne, avec la provenance du site. Avec `url`
        (fiche choisie après une recherche), la fiche est aussi reliée, même sans champ coché."""
        invalid = f"{name}_fields_invalid"
        if not body.fields and body.url is None:
            refuse(invalid, 422)
        item, found = source(conn, item_id, user_id, day, body.url)
        fields = [f for f in body.fields if f != "photo"]
        try:
            data, origin = site.updated_values(item, found, fields)
        except sources.SourceError as error:
            refuse(error.code, error.status)
        if body.url is not None:
            data["details"]["source_url"] = found["url"]
        if "photo" in body.fields:
            if item["photo_id"] or not body.photo_id:
                refuse(invalid, 422)
            data["photo_id"] = body.photo_id
            origin["photo"] = {"source": site.SOURCE, "method": "read", "confidence": "high", "reader": ""}
        _run(lambda: cellar.apply_import(conn, item_id, user_id, data, origin))
        return _item(conn, item_id, user_id, day)

    router.add_api_route(f"/{name}", read_site, methods=["POST"])
    router.add_api_route(f"/{name}/search", search_site, methods=["POST"])
    router.add_api_route(f"/{name}/thumb", site_thumb, methods=["GET"])
    router.add_api_route(f"/items/{{item_id}}/{name}/check", check_site, methods=["POST"])
    router.add_api_route(f"/items/{{item_id}}/{name}/apply", apply_site, methods=["POST"])


for _name, _site in SITES.items():
    _site_routes(_name, _site)


# --- Chercher en ligne : tous les sites du type à la fois, fiches d'une même bouteille fusionnées.


class LookupIn(LmdwSearchIn):
    sites: list[str] = Field(default_factory=list, max_length=len(sites.SITES))


class LookupReadIn(Strict):
    household_id: int
    urls: list[Annotated[str, Field(max_length=1000)]] = Field(min_length=1, max_length=len(sites.SITES))


@router.post("/lookup")
def lookup_sites(body: LookupIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Résultats de chaque site (en parallèle), une bouteille vue sur plusieurs sites regroupée ;
    `errors` : les sites qui n'ont pas répondu. Rien n'est enregistré."""
    _run(lambda: cellar.require(conn, body.household_id, user_id, write=True))
    if any(name not in sites.SITES for name in body.sites):
        refuse("lookup_sites_invalid")
    try:
        return sites.lookup(body.query, body.producer, body.name, body.type, body.sites or None)
    except sources.SourceError as error:
        refuse(error.code, error.status)


@router.post("/lookup/read")
def lookup_read(body: LookupReadIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Brouillon tiré des fiches d'une même bouteille sur un ou plusieurs sites, fusionnées ; par
    champ, les autres valeurs trouvées (`alternatives`)."""
    _run(lambda: cellar.require(conn, body.household_id, user_id, write=True))
    try:
        found = sites.read_many(body.urls)
    except sources.SourceError as error:
        refuse(error.code, error.status)
    draft = _draft(conn, request, body.household_id, user_id, found, SITES[found.get("photo_site") or sites.of_url(found["url"])])
    return draft if draft["item_id"] is not None else {**draft, "sources": found["sources"], "alternatives": found["alternatives"]}


# --- Compléter depuis… : une fiche déjà enregistrée, complétée par les fiches d'une même
# bouteille sur un ou plusieurs sites (fusionnées comme pour un ajout).


class LookupUrlsIn(Strict):
    urls: list[Annotated[str, Field(max_length=1000)]] = Field(min_length=1, max_length=len(sites.SITES))


class LookupApplyIn(LookupUrlsIn):
    fields: list[str] = Field(max_length=40)
    photo_id: str | None = Field(default=None, max_length=64)


def _lookup_source(conn, item_id: int, user_id: int, day: str | None, urls: list[str]) -> tuple[dict, dict]:
    """Fiche (accès en écriture) et fiches des sites relues puis fusionnées (cache d'un jour)."""
    _run(lambda: cellar._item_access(conn, item_id, user_id, write=True))
    item = _item(conn, item_id, user_id, day)
    try:
        found = sites.read_many(urls)
    except sources.SourceError as error:
        refuse(error.code, error.status)
    return item, found


@router.post("/items/{item_id}/lookup/check")
def lookup_check(item_id: int, body: LookupUrlsIn, request: Request, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Champs des fiches trouvées qui diffèrent de la fiche, avec le site de chaque valeur ;
    rien n'est modifié. La photo du site est proposée même si la fiche en a une (décochée)."""
    item, found = _lookup_source(conn, item_id, user_id, day, body.urls)
    result = sources.changes(item, found)
    if found["photo_url"]:
        site = SITES[found.get("photo_site") or sites.of_url(found["url"])]
        try:
            photo_id = _site_photo(conn, site, found["photo_url"], request.app.state.settings.data_dir, user_id)
            result["changes"].append({
                "field": "photo", "value": photo_id, "current": item["photo_id"], "status": "edited" if item["photo_id"] else "new",
                "source": site.SOURCE, "current_source": (item["provenance"].get("photo") or {}).get("source", "") if item["photo_id"] else "",
            })
        except (importer.ImportFailed, photos.InvalidImage):
            pass
    return {**result, "url": found["url"], "name": found["fields"].get("name", ""), "sources": found["sources"]}


@router.post("/items/{item_id}/lookup/apply")
def lookup_apply(item_id: int, body: LookupApplyIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Reprend les champs cochés, chacun avec la provenance de sa fiche. Une fiche sans lien
    vers un site est reliée à la fiche principale (« Mettre à jour depuis… » la relira), même
    sans champ coché."""
    item, found = _lookup_source(conn, item_id, user_id, day, body.urls)
    linked = sites.of_url(item["details"].get("source_url") or "")
    # Sans champ coché, seulement relier une fiche qui n'a pas encore de lien.
    if not body.fields and linked:
        refuse("lookup_fields_invalid", 422)
    fields = [f for f in body.fields if f != "photo"]
    try:
        data, origin = sources.updated_values(item, found, fields)
    except sources.SourceError as error:
        refuse(error.code, error.status)
    if not linked:
        data["details"]["source_url"] = found["url"]
    if "photo" in body.fields:
        if not body.photo_id or not found["photo_url"]:
            refuse("lookup_fields_invalid", 422)
        data["photo_id"] = body.photo_id
        origin["photo"] = {"source": SITES[found.get("photo_site") or sites.of_url(found["url"])].SOURCE, "method": "read", "confidence": "high", "reader": ""}
    _run(lambda: cellar.apply_import(conn, item_id, user_id, data, origin))
    return _item(conn, item_id, user_id, day)


# --- GrapeMinds : clé personnelle, recherche d'un vin, choix du candidat, application à une fiche.


class KeyIn(Strict):
    api_key: str = Field(max_length=300)


class WineRefIn(Strict):
    household_id: int
    producer: str = Field(default="", max_length=500)
    name: str = Field(max_length=500)


class WineFetchIn(WineRefIn):
    wine_id: int
    period: bool = True


class ApplyIn(Strict):
    fields: list[Literal[grapeminds.APPLICABLE]] = Field(min_length=1, max_length=20)  # type: ignore[valid-type]


def _gm(action):
    try:
        return action()
    except grapeminds.GrapeMindsError as error:
        detail = {"code": error.code}
        if error.retry_after:
            detail["retry_after"] = error.retry_after
        raise HTTPException(status_code=error.status, detail=detail) from error


@keys_router.get("")
def key_status(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return grapeminds.key_status(conn, user_id)


@keys_router.put("")
def save_key(body: KeyIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _gm(lambda: grapeminds.save_key(conn, request.app.state.sealer, user_id, body.api_key))


@keys_router.delete("")
def delete_key(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return grapeminds.delete_key(conn, user_id)


@keys_router.post("/test")
def check_key(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _gm(lambda: grapeminds.check_key(conn, request.app.state.sealer, user_id))


@router.get("/grapeminds/reference")
def wine_reference(
    household: int, name: str = Query(max_length=500), producer: str = Query(default="", max_length=500),
    vintage: int | None = None, user_id: int = Depends(current_user_id), conn=Depends(get_db),
) -> dict:
    """Référence déjà connue du foyer pour ce vin (sans requête), ce qu'elle propose, et la clé de la personne."""
    _run(lambda: cellar.require(conn, household, user_id))
    ref = grapeminds.reference(conn, household, producer, name)
    return {"reference": ref, "proposal": grapeminds.proposal(ref, vintage), "key": grapeminds.key_status(conn, user_id)}


@router.post("/grapeminds/search")
def wine_search(body: WineRefIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    result = _gm(lambda: grapeminds.search(conn, request.app.state.sealer, user_id, body.household_id, body.producer, body.name))
    return {**result, "key": grapeminds.key_status(conn, user_id)}


@router.post("/grapeminds/fetch")
def wine_fetch(body: WineFetchIn, request: Request, vintage: int | None = None, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    result = _gm(lambda: grapeminds.fetch(conn, request.app.state.sealer, user_id, body.household_id, body.producer, body.name, body.wine_id, body.period))
    return {**result, "proposal": grapeminds.proposal(result["reference"], vintage), "key": grapeminds.key_status(conn, user_id)}


@router.post("/grapeminds/period")
def wine_period(body: WineRefIn, request: Request, vintage: int | None = None, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    result = _gm(lambda: grapeminds.fetch_period(conn, request.app.state.sealer, user_id, body.household_id, body.producer, body.name))
    return {**result, "proposal": grapeminds.proposal(result["reference"], vintage), "key": grapeminds.key_status(conn, user_id)}


@router.post("/items/{item_id}/grapeminds")
def apply_grapeminds(item_id: int, body: ApplyIn, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    _gm(lambda: grapeminds.apply(conn, item_id, user_id, list(body.fields)))
    return _item(conn, item_id, user_id, day)


# --- Service d'IA de la personne, pour lire les étiquettes : la clé n'est jamais renvoyée.


class AiIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # "" retire le service ; absent, il ne change pas.
    provider: str | None = Field(default=None, max_length=20)
    base_url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=120)
    # "" retire la clé ; absente, la clé ne change pas.
    api_key: str | None = Field(default=None, max_length=300)
    mode: str | None = Field(default=None, max_length=20)
    limit: int | None = None


def _vision(action):
    try:
        return action()
    except VisionError as error:
        refuse(error.code, error.status, **error.values)


@ai_router.get("")
def ai_status(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    state = request.app.state
    return vision.status(conn, state.settings, state.sealer, user_id)


@ai_router.put("")
def ai_update(body: AiIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    state = request.app.state
    _vision(lambda: vision.update(conn, state.sealer, user_id, body.model_dump(exclude_none=True)))
    return vision.status(conn, state.settings, state.sealer, user_id)


@ai_router.post("/test")
def ai_check(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    state = request.app.state
    result = _vision(lambda: vision.check(conn, state.sealer, user_id))
    return {**vision.status(conn, state.settings, state.sealer, user_id), "model_found": result["model_found"]}



# --- Accords recette ↔ vin : il faut à la fois la cave et les recettes.

pairing_router = APIRouter(prefix="/api", dependencies=[Depends(module_user("cellar")), Depends(module_user("recipes"))])


def _pairing(action):
    try:
        return action()
    except CellarError as error:
        refuse(error.code, error.status)
    except pairing.PairingError as error:
        refuse(error.code, error.status)


@pairing_router.get("/cellar/pairing/recipe/{recipe_id}")
def wines_for_recipe(
    recipe_id: int, limit: int = Query(default=3, ge=1, le=200), day: str | None = DAY,
    user_id: int = Depends(current_user_id), conn=Depends(get_db),
) -> dict:
    return _pairing(lambda: pairing.wines_for_recipe(conn, user_id, recipe_id, _day(day), limit))


@pairing_router.get("/cellar/items/{item_id}/recipes")
def recipes_for_wine(
    item_id: int, limit: int = Query(default=5, ge=1, le=50), day: str | None = DAY,
    user_id: int = Depends(current_user_id), conn=Depends(get_db),
) -> dict:
    return _pairing(lambda: pairing.recipes_for_wine(conn, user_id, item_id, _day(day), limit))


class FamiliesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Absent ou nul : revenir aux familles déduites de la recette.
    families: list[str] | None = Field(default=None, max_length=len(pairing.FAMILIES))


@pairing_router.get("/recipes/{recipe_id}/families")
def get_families(recipe_id: int, conn=Depends(get_db)) -> dict:
    return _pairing(lambda: pairing.recipe_families(conn, recipe_id))


@pairing_router.put("/recipes/{recipe_id}/families")
def put_families(recipe_id: int, body: FamiliesIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _pairing(lambda: pairing.set_recipe_families(conn, user_id, recipe_id, body.families))


# --- Recettes ↔ cave : vin et spiritueux des recettes.


class CellarLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    household_id: int
    ingredient: str = Field(min_length=1, max_length=500)
    # Absent ou nul : « pas dans la cave » pour cet ingrédient.
    item_id: int | None = None


@pairing_router.get("/cellar/items/{item_id}/uses")
def bottle_uses(item_id: int, day: str | None = DAY, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Recettes qui peuvent prendre cette bouteille : cocktails pour un spiritueux, plats pour un vin."""
    return _pairing(lambda: recipe_cellar.uses(conn, user_id, item_id, _day(day)))


@pairing_router.get("/cellar/ingredient")
def ingredient_bottles(
    household: int, name: str = Query(min_length=1, max_length=500), quantity: float | None = Query(default=None, ge=0, le=1_000_000),
    unit: str = Query(default="", max_length=30), all: bool = False, day: str | None = DAY,
    user_id: int = Depends(current_user_id), conn=Depends(get_db),
) -> dict:
    """Bouteilles proposées pour un ingrédient : entamées, en cave, à garder."""
    return _pairing(lambda: recipe_cellar.options(conn, user_id, household, name, quantity, unit, _day(day), all))


@pairing_router.put("/cellar/links", status_code=204)
def remember_bottle(body: CellarLinkIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> None:
    _pairing(lambda: recipe_cellar.remember(conn, user_id, body.household_id, body.ingredient, body.item_id))


@pairing_router.delete("/cellar/links", status_code=204)
def forget_bottle(household: int, ingredient: str = Query(min_length=1, max_length=500), user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> None:
    _pairing(lambda: recipe_cellar.forget(conn, user_id, household, ingredient))


# --- Import d'un tableur (CSV ou Excel) : lu, vérifié, puis enregistré sur confirmation.


class ImportIn(Strict):
    household_id: int
    rows: list[Annotated[list[Annotated[str, StringConstraints(max_length=cellar_import.MAX_CELL)]], Field(max_length=cellar_import.MAX_COLUMNS)]] = Field(
        min_length=1, max_length=cellar_import.MAX_ROWS,
    )
    lines: list[int] = Field(max_length=cellar_import.MAX_ROWS)
    mapping: dict[str, int | None] = Field(max_length=len(cellar_import.FIELDS))
    default_type: Literal[cellar.TYPES]  # type: ignore[valid-type]
    place_id: int | None = None
    # Entrées de l'aperçu que la personne a décochées.
    exclude: list[int] = Field(default_factory=list, max_length=cellar_import.MAX_ROWS)


async def _body(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        refuse("import_too_big", 413)
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > limit:
            refuse("import_too_big", 413)
    return bytes(content)


async def _import_body(request: Request) -> ImportIn:
    raw = await _body(request, cellar_import.MAX_BYTES * 3)
    try:
        return ImportIn.model_validate_json(raw)
    except ValueError:
        refuse("import_invalid", 422)


@router.post("/import/read")
async def import_read(request: Request, user_id: int = Depends(current_user_id)) -> dict:
    """Fichier envoyé tel quel (CSV ou .xlsx), lu en mémoire et jamais gardé."""
    content = await _body(request, cellar_import.MAX_BYTES)
    return await run_in_threadpool(_run, lambda: cellar_import.read(content))


@router.post("/import/preview")
async def import_preview(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    body = await _import_body(request)
    return await run_in_threadpool(_run, lambda: cellar_import.preview(
        conn, user_id, body.household_id, body.rows, body.lines, body.mapping, body.default_type, body.place_id,
    ))


@router.post("/import")
async def import_run(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    body = await _import_body(request)
    return await run_in_threadpool(_run, lambda: cellar_import.run(
        conn, user_id, body.household_id, body.rows, body.lines, body.mapping, body.default_type, body.place_id, body.exclude,
    ))
