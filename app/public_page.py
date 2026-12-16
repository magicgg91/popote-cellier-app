"""Pages publiques (/p/<jeton>) : HTML construit par le serveur, sans script.

Tout texte venant de la base est échappé. Les − / + des portions sont de simples liens
(?portions=N) : la page fonctionne sans JavaScript, sous une politique de sécurité stricte.
"""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from html import escape
from pathlib import Path

from . import beer_styles
from .units import UNITS

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
# Icônes reprises du sprite de l'application.
ICONS = ("book", "bottle", "pot", "minus", "plus", "ext-link", "users", "check", "copy", "pencil", "basket")
UP = {"mg": ("g", 1000), "g": ("kg", 1000), "ml": ("l", 1000), "cl": ("l", 100), "dl": ("l", 10), "tsp": ("tbsp", 3)}
DOWN = {"kg": "g", "l": "cl", "dl": "cl", "cl": "ml", "tbsp": "tsp"}
FRACTIONS = ((0, ""), (1 / 8, "1/8"), (1 / 4, "1/4"), (1 / 3, "1/3"), (1 / 2, "1/2"), (2 / 3, "2/3"), (3 / 4, "3/4"), (1, ""))
WHOLE = {"pinch", "dash", "drop", "knob", "handful"}


# --- Textes


@lru_cache(maxsize=4)
def _messages(language: str) -> dict:
    return json.loads((WEB_DIR / "i18n" / f"{language}.json").read_text(encoding="utf-8"))


class Texts:
    def __init__(self, language: str):
        self.language = language if language in ("fr", "en") else "fr"
        self.messages = _messages(self.language)
        self.fallback = _messages("fr")

    def __call__(self, key: str, **params) -> str:
        text = self.messages.get(key) or self.fallback.get(key) or key
        for name, value in params.items():
            text = text.replace("{" + name + "}", str(value))
        return text

    def number(self, value: float, digits: int = 2) -> str:
        text = f"{round(value, digits):.{digits}f}".rstrip("0").rstrip(".")
        return text.replace(".", ",") if self.language == "fr" else text

    def one(self, value: float) -> bool:
        return 0 <= value < 2 if self.language == "fr" else value == 1

    def minutes(self, minutes: int | None) -> str:
        if not minutes:
            return ""
        hours, rest = divmod(minutes, 60)
        if not hours:
            return self("time.minutes", m=rest)
        return self("time.hours.minutes", h=hours, m=f"{rest:02d}") if rest else self("time.hours", h=hours)


# --- Quantités (même calcul que web/js/quantities.js)


def _convert(value: float, source: str, target: str) -> float:
    return value * UNITS[source][1] / UNITS[target][1]


def _readable_unit(value: float, unit: str) -> str:
    current = unit
    for _ in range(4):
        up = UP.get(current)
        clean = current != "tsp" or (_convert(value, unit, "tbsp") * 2) % 1 < 0.01
        if up and clean and up[0] in UNITS and _convert(value, unit, current) >= up[1]:
            current = up[0]
            continue
        down = DOWN.get(current)
        if down and down in UNITS and _convert(value, unit, current) < 1:
            current = down
            continue
        break
    return current


def _round_metric(value: float) -> float:
    if value < 10:
        return round(value * 10) / 10
    if value < 100:
        return round(value)
    if value < 1000:
        return round(value / 5) * 5
    return round(value / 10) * 10


def _round_fraction(value: float, t: Texts) -> tuple[float, str]:
    if value >= 10:
        return round(value), t.number(round(value))
    whole = math.floor(value)
    best, label = min(FRACTIONS, key=lambda f: abs(f[0] - (value - whole)))
    if best == 1:
        whole, best, label = whole + 1, 0, ""
    if whole == 0 and best == 0:
        best, label = FRACTIONS[1]
    return whole + best, " ".join(part for part in (t.number(whole) if whole else "", label) if part)


def _rounded(value: float, unit: str, t: Texts) -> tuple[float, str]:
    if unit in WHOLE:
        whole = max(1, round(value))
        return whole, t.number(whole)
    if UNITS.get(unit, ("count",))[0] not in ("mass", "volume"):
        return _round_fraction(value, t)
    result = _round_metric(value)
    return result, t.number(result, 1)


def unit_label(unit: str | None, value: float, t: Texts) -> str:
    if not unit:
        return ""
    if unit not in UNITS:
        return unit
    return t(f"unit.{unit}") if t.one(value) else t(f"unit.{unit}.other")


def scaled_quantity(ingredient: dict, factor: float, t: Texts) -> str:
    """Texte de la quantité d'un ingrédient mis à l'échelle (« 1 1/2 c. à s. », « 150 g »)."""
    quantity, high, unit = ingredient.get("quantity"), ingredient.get("quantity_max"), ingredient.get("unit") or ""
    if quantity is None:
        return unit_label(unit, 1, t)
    low = quantity * factor
    high = None if high is None else high * factor
    target = unit
    if unit in UNITS and UNITS[unit][0] != "count":
        target = _readable_unit(low, unit)
        low = _convert(low, unit, target)
        if high is not None:
            high = _convert(high, unit, target)
    a = _rounded(low, target, t)
    b = None if high is None else _rounded(high, target, t)
    amount = t("quantity.range", min=a[1], max=b[1]) if b and b[0] > a[0] else a[1]
    label = unit_label(target, (b or a)[0], t)
    return f"{amount} {label}" if label else amount


# --- HTML


@lru_cache(maxsize=1)
def sprite() -> str:
    """Les quelques icônes de la page, reprises du sprite de index.html."""
    page = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    symbols = [m.group(0) for name in ICONS for m in [re.search(rf'<symbol id="i-{name}".*?</symbol>', page, re.S)] if m]
    return '<svg xmlns="http://www.w3.org/2000/svg" hidden>' + "".join(symbols) + "</svg>"


def icon(name: str, extra: str = "") -> str:
    return f'<svg class="icon {extra}" aria-hidden="true"><use href="#i-{name}"/></svg>'


def _document(
    t: Texts, title: str, body: str, meta: str = "", brand: tuple[str, str] | None = None, script: str = "", referrer: str = "no-referrer"
) -> str:
    """Page publique complète. « referrer » : « same-origin » pour une page à formulaire, que le
    navigateur posterait sinon avec « Origin: null »."""
    brand_icon, brand_text = brand or ("book", t("public.brand"))
    return (
        f'<!doctype html><html lang="{t.language}" data-theme="auto" data-accent="terracotta"><head>'
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
        f'<meta name="robots" content="noindex, nofollow"><meta name="referrer" content="{referrer}">'
        '<meta name="theme-color" content="#F7F3EE" media="(prefers-color-scheme: light)">'
        '<meta name="theme-color" content="#16110E" media="(prefers-color-scheme: dark)">'
        f"<title>{escape(title)}</title>{meta}"
        '<link rel="icon" href="/icons/icon.svg" type="image/svg+xml"><link rel="stylesheet" href="/css/popote.css">'
        + (f'<script src="{escape(script)}" defer></script>' if script else "")
        + f'</head><body class="pub-body">{sprite()}<main class="pub">'
        f'<p class="pub__brand">{icon(brand_icon, "icon--sm")}<span>{escape(brand_text)}</span></p>{body}</main></body></html>'
    )


def _open_graph(title: str, description: str, image: str | None, url: str) -> str:
    tags = [("og:type", "article"), ("og:title", title), ("og:description", description), ("og:url", url)]
    if image:
        tags.append(("og:image", image))
    meta = "".join(f'<meta property="{name}" content="{escape(value)}">' for name, value in tags)
    return meta + f'<meta name="description" content="{escape(description)}">'


def _photo(url: str | None, fallback: str) -> str:
    if url:
        return f'<img class="pub__photo" src="{escape(url)}" alt="">'
    return f'<div class="pub__photo pub__photo--empty">{icon(fallback)}</div>'


def _source(label: str, url: str) -> str:
    if not url.startswith(("https://", "http://")):
        return ""
    return (
        f'<p class="pub__source muted small">{escape(label)} : '
        f'<a href="{escape(url)}" rel="noopener noreferrer nofollow" target="_blank">{escape(url.split("/")[2])}</a></p>'
    )


def gone(t: Texts) -> str:
    body = f'<div class="pub__gone"><h1 class="title">{escape(t("public.gone.title"))}</h1><p class="muted">{escape(t("public.gone.text"))}</p></div>'
    return _document(t, t("public.gone.title"), body)


def busy(t: Texts) -> str:
    body = f'<div class="pub__gone"><h1 class="title">{escape(t("public.busy.title"))}</h1><p class="muted">{escape(t("public.busy.text"))}</p></div>'
    return _document(t, t("public.busy.title"), body)


def recipe(t: Texts, view: dict, portions: int, url: str, photo_url: str | None, absolute_photo: str | None) -> str:
    factor = portions / view["servings"] if view["servings"] else 1
    facts = [t(f"category.{view['category']}")] if view["category"] else []
    for key, minutes in (("prep", view["prep_minutes"]), ("cook", view["cook_minutes"]), ("rest", view["rest_minutes"])):
        if minutes:
            facts.append(f"{t(f'recipe.time.{key}')} {t.minutes(minutes)}")
    subtitle = " · ".join(facts)
    less = max(portions - 1, 1)
    disabled = ' aria-disabled="true"' if portions <= 1 else ""
    stepper = (
        '<div class="stepper">'
        f'<a class="stepper__btn" href="?portions={less}" aria-label="{escape(t("recipe.servings.less"))}"{disabled}>{icon("minus")}</a>'
        f'<span class="stepper__value">{escape(t("recipe.servings.count", n=portions))}</span>'
        f'<a class="stepper__btn" href="?portions={min(portions + 1, 100)}" aria-label="{escape(t("recipe.servings.more"))}">{icon("plus")}</a></div>'
    )
    rows, group = [], None
    for ingredient in view["ingredients"]:
        if ingredient["group_name"] and ingredient["group_name"] != group:
            group = ingredient["group_name"]
            rows.append(f'<li class="pub-ing__group">{escape(group)}</li>')
        name = escape(ingredient["name"]) + (f' <span class="muted">({escape(ingredient["note"])})</span>' if ingredient["note"] else "")
        rows.append(f'<li class="pub-ing"><b>{escape(scaled_quantity(ingredient, factor, t))}</b><span>{name}</span></li>')
    steps = "".join(f'<li class="pub-step"><span class="pub-step__n">{n}</span><p>{escape(text)}</p></li>' for n, text in enumerate(view["steps"], 1))
    body = (
        _photo(photo_url, "pot")
        + f'<h1 class="title">{escape(view["title"])}</h1>'
        + (f'<p class="muted">{escape(subtitle)}</p>' if subtitle else "")
        + '<section class="card pub__block"><div class="pub__head">'
        + f'<h2 class="section-title">{escape(t("recipe.ingredients"))}</h2>{stepper}</div>'
        + (f'<ul class="pub-list">{"".join(rows)}</ul>' if rows else f'<p class="muted">{escape(t("recipe.ingredients.none"))}</p>')
        + "</section>"
        + (f'<section class="card pub__block"><h2 class="section-title">{escape(t("recipe.steps"))}</h2><ol class="pub-list">{steps}</ol></section>' if steps else "")
        + _source(t("public.recipe.source"), view["source"])
    )
    meta = _open_graph(view["title"], subtitle or t("public.brand"), absolute_photo, url)
    return _document(t, view["title"], body, meta)


def _detail_value(t: Texts, item_type: str, key: str, value) -> str:
    if key == "category":
        return t(f"cellar.category.{item_type}.{value}")
    if key == "color":
        return t(f"cellar.color.{value}")
    if key == "beer_color":
        return t(f"cellar.beer_color.{value}")
    if key == "style" and item_type == "beer" and value in beer_styles.STYLES:
        return t(f"cellar.beer_style.{value}")
    if key == "peat":
        return t(f"cellar.peat.long.{value}")
    if key == "age":
        return t("public.age", n=value)
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value)


def bottle(t: Texts, view: dict, url: str, photo_url: str | None, absolute_photo: str | None) -> str:
    kind = view["details"].get("color") and t(f"cellar.color.{view['details']['color']}") or view["subtype"] or t(f"cellar.type.{view['type']}")
    name = view["name"] + (f" {view['vintage']}" if view["vintage"] else "")
    place = " · ".join(part for part in (view["producer"], view["region"], view["country"], f"{t.number(view['abv'], 1)} %" if view["abv"] else "") if part)
    details = view["details"]
    rows = []
    for key, value in details.items():
        if key in ("color", "description"):
            continue
        field = "cask.finish" if key == "cask" else key
        rows.append(f'<div class="pub-detail"><dt>{escape(t(f"cellar.field.{field}"))}</dt><dd>{escape(_detail_value(t, view["type"], key, value))}</dd></div>')
    body = (
        _photo(photo_url, "bottle")
        + f'<p class="muted">{escape(kind)}</p><h1 class="title">{escape(name)}</h1>'
        + (f'<p class="muted">{escape(place)}</p>' if place else "")
        + (f'<section class="card pub__block"><p>{escape(details["description"])}</p></section>' if details.get("description") else "")
        + (f'<section class="card pub__block"><h2 class="section-title">{escape(t("cellar.details.title"))}</h2><dl class="pub-details">{"".join(rows)}</dl></section>' if rows else "")
        + _source(t("public.bottle.source"), view["source"])
    )
    meta = _open_graph(name, " · ".join(p for p in (kind, view["producer"]) if p), absolute_photo, url)
    return _document(t, name, body, meta)


# --- Invitation à un repas partagé (formulaires sans script)


def meal_when(t: Texts, day: str, time: str) -> str:
    """« Samedi 19 décembre, 19 h 30 » (ou « Saturday 19 December, 19:30 »)."""
    from datetime import date

    value = date.fromisoformat(day)
    text = t("public.meal.date", weekday=t(f"public.weekday.{value.isoweekday()}"), day=value.day, month=t(f"public.month.{value.month}"))
    if time:
        hours, minutes = time.split(":")
        clock = t("public.meal.time", h=int(hours), m=minutes) if minutes != "00" else t("public.meal.time.hour", h=int(hours))
        text = t("public.meal.date.time", date=text, time=clock)
    return text[:1].upper() + text[1:]


def _meal_head(t: Texts, view: dict) -> str:
    where = f' · {escape(view["place"])}' if view["place"] else ""
    head = (
        f'<p class="muted">{escape(t("public.meal.host", name=view["host_name"]))}</p>'
        f'<h1 class="title">{escape(view["title"])}</h1>'
        f'<p><b>{escape(meal_when(t, view["day"], view["time"]))}</b>{where}</p>'
    )
    if view["cancelled"]:
        head += f'<p class="pub-alert" role="status">{escape(t("public.meal.cancelled"))}</p>'
    elif view["moved_at"]:
        head += f'<p class="pub-note small">{escape(t("public.meal.moved"))}</p>'
    if view["note"]:
        head += f'<section class="card pub__block"><p class="pub-pre">{escape(view["note"])}</p></section>'
    return head


def _status_label(t: Texts, status: str) -> str:
    return t(f"meals.status.{status}")


def _who_comes(t: Texts, view: dict) -> str:
    counts = view["counts"]
    parts = []
    if counts["yes"]:
        parts.append(t("meals.count.people.one" if counts["yes_people"] == 1 else "meals.count.people.other", n=counts["yes_people"]))
    if counts["maybe"]:
        parts.append(t("meals.count.maybe", n=counts["maybe"]))
    rows = ""
    for r in view["responses"]:
        people = "" if r["status"] == "no" else " · " + t("meals.people.one" if r["people"] == 1 else "meals.people.other", n=r["people"])
        rows += (
            f'<li class="row"><span class="row__main row__main--col"><span class="row__title">{escape(r["name"])}</span>'
            f'<span class="small muted">{escape(_status_label(t, r["status"]) + people)}</span></span></li>'
        )
    summary = escape(" · ".join(parts)) if parts else escape(t("meals.count.none"))
    return (
        f'<section class="pub__block"><h2 class="section-title">{escape(t("public.meal.responses"))} · {summary}</h2>'
        + (f'<ul class="group pub-list">{rows}</ul>' if rows else "")
        + "</section>"
    )


# --- Qui apporte quoi


def need_name(t: Texts, need: dict | None) -> str:
    if need is None:
        return t("meals.need.other")
    return need["label"] if need["kind"] == "custom" else t(f"meals.need.kind.{need['kind']}")


def _plural(t: Texts, key: str, n: int, **params) -> str:
    return t(f"{key}.{'one' if t.one(n) else 'other'}", n=n, **params)


def missing_text(t: Texts, missing: list[dict]) -> str:
    """« Il manque encore : 1 dessert, 1 boisson. »"""
    parts = [
        t("meals.need.missing.custom", label=m["label"], n=m["n"]) if m["kind"] == "custom" else _plural(t, f"meals.need.missing.{m['kind']}", m["n"])
        for m in missing
    ]
    return t("meals.need.missing", list=", ".join(parts)) if parts else ""


def counter_text(t: Texts, need: dict) -> str:
    """« 1 / 2 », « 3 / 2 · 1 en plus » ; seul le compteur dit le dépassement."""
    if not need["wanted"]:
        return ""
    text = f"{need['count']} / {need['wanted']}"
    return text + " · " + t("meals.need.extra", n=need["extra"]) if need["extra"] else text


def contribution_title(t: Texts, c: dict) -> str:
    if c.get("bottles") and c["bottles"] > 1:
        return f'{c["text"]} · {_plural(t, "meals.contrib.bottles", c["bottles"])}'
    return c["text"]


def contribution_details(t: Texts, c: dict) -> str:
    """« Paul · pour 10 », « Les hôtes », « Léa et Tom · acheté », « un invité »."""
    parts = []
    if c["by_hosts"]:
        parts.append(t("meals.contrib.hosts"))
    elif c["who"] is not None:
        parts.append(c["who"] or t("meals.contrib.someone"))
    if c["origin"] != "any":
        parts.append(t(f"meals.origin.short.{c['origin']}"))
    if c["people"]:
        parts.append(t("meals.contrib.for", n=c["people"]))
    return " · ".join(parts)


def _contribution_row(t: Texts, c: dict, personal_url: str | None) -> str:
    icon_name = "bottle" if c.get("bottles") else "basket" if c["origin"] == "bought" else "pot"
    link = (
        f'<a class="small" href="{escape(c["recipe_url"])}" rel="noopener noreferrer nofollow" target="_blank">'
        f'{escape(t("meals.contrib.recipe"))}</a>'
        if c["recipe_url"].startswith(("https://", "http://")) else ""
    )
    actions = ""
    if personal_url and c["mine"]:
        actions = (
            f'<span class="bring-actions"><a class="btn btn--ghost btn--compact" href="{escape(personal_url)}?apport={c["id"]}#apport">'
            f'{escape(t("public.meal.edit"))}</a>'
            f'<form method="post" action="{escape(personal_url)}"><input type="hidden" name="id" value="{c["id"]}">'
            f'<button class="btn btn--ghost btn--compact" name="action" value="contribution_delete">{escape(t("meals.contrib.remove"))}</button></form></span>'
        )
    details = contribution_details(t, c)
    return (
        f'<li class="row">{icon(icon_name, "muted")}<span class="row__main row__main--col">'
        f'<span class="row__title">{escape(contribution_title(t, c))}</span>'
        + (f'<span class="small muted">{escape(details)}</span>' if details else "")
        + link + f"{actions}</span></li>"
    )


def _who_brings(t: Texts, view: dict, personal_url: str | None = None) -> str:
    """Par type, le compteur et les apports ; « Autre » à la fin ; puis ce qui manque."""
    by_need: dict = {}
    for c in view["contributions"]:
        by_need.setdefault(c["need_id"], []).append(c)
    groups = []
    for need in view["needs"]:
        items = by_need.pop(need["id"], [])
        if not items and not need["wanted"]:
            continue
        groups.append((need_name(t, need), counter_text(t, need), "ok" if need["wanted"] and not need["missing"] and not need["extra"]
                       else "extra" if need["extra"] else "short" if need["missing"] else "", items))
    others = [c for items in by_need.values() for c in items]
    if others:
        groups.append((need_name(t, None), "", "", others))
    if not groups:
        return ""
    body = ""
    for name, counter, state, items in groups:
        mark = icon("check", "icon--sm") if state == "ok" else ""
        body += (
            f'<li class="bring-group"><p class="bring-group__head"><b>{escape(name)}</b>'
            + (f'<span class="bring-count bring-count--{state}">{escape(counter)}{mark}</span>' if counter else "")
            + "</p>"
            + (f'<ul class="pub-list">{"".join(_contribution_row(t, c, personal_url) for c in items)}</ul>' if items else "")
            + "</li>"
        )
    missing = missing_text(t, view["missing"])
    return (
        f'<section class="pub__block"><h2 class="section-title">{escape(t("meals.contrib.section"))}</h2>'
        f'<ul class="group pub-list">{body}</ul>'
        + (f'<p class="small bring-missing">{escape(missing)}</p>' if missing else "")
        + "</section>"
    )


def _need_choice(t: Texts, need: dict | None, chosen: str) -> str:
    value = "other" if need is None else str(need["id"])
    hint = ""
    if need is not None and need["wanted"]:
        hint = (f' · {t("meals.need.left", n=need["missing"])}' if need["missing"]
                else f' · ✓ {need["count"]} / {need["wanted"]}')
    return (
        f'<label class="pub-choice pub-choice--chip"><input type="radio" name="need_id" value="{value}" required'
        f'{" checked" if chosen == value else ""}><span>{icon("check", "icon--sm")}{escape(need_name(t, need) + hint)}</span></label>'
    )


def _contribution_form(t: Texts, view: dict, values: dict, error: str, editing: int | None, personal_url: str) -> str:
    chosen = str(values.get("need_id") or "")
    chips = "".join(_need_choice(t, n, chosen) for n in view["needs"]) + _need_choice(t, None, chosen)
    full = any(n["wanted"] and not n["missing"] for n in view["needs"])
    origin = values.get("origin") or "any"
    origins = "".join(
        f'<label class="pub-choice"><input type="radio" name="origin" value="{o}"{" checked" if origin == o else ""}>'
        f'<span>{escape(t(f"meals.origin.{o}"))}</span></label>'
        for o in ("made", "bought", "any")
    )
    alert = f'<p class="pub-alert" role="alert">{escape(error)}</p>' if error else ""
    hidden = f'<input type="hidden" name="id" value="{editing}">' if editing else ""
    people = values.get("people") or ""
    form = (
        f'<form method="post" action="{escape(personal_url)}" class="pub-form" autocomplete="off">{alert}{hidden}'
        f'<fieldset class="fieldset"><legend class="label">{escape(t("meals.contrib.what"))}</legend><div class="pub-chips">{chips}</div></fieldset>'
        + (f'<p class="muted small">{escape(t("meals.need.full.note"))}</p>' if full else "")
        + f'<label><span class="label">{escape(t("meals.contrib.text"))}</span>'
        f'<input class="field" name="text" maxlength="80" required value="{escape(values.get("text", ""))}" placeholder="{escape(t("meals.contrib.text.example"))}"></label>'
        f'<fieldset class="fieldset"><legend class="label">{escape(t("meals.contrib.origin"))}</legend><div class="pub-choices">{origins}</div></fieldset>'
        f'<label><span class="label">{escape(t("meals.contrib.people"))}</span>'
        f'<input class="field field--small" type="number" name="people" min="1" max="100" inputmode="numeric" value="{escape(str(people))}"></label>'
        f'<label><span class="label">{escape(t("meals.contrib.url"))}</span>'
        f'<input class="field" type="url" name="recipe_url" maxlength="500" placeholder="https://…" value="{escape(values.get("recipe_url", ""))}"></label>'
        f'<button class="btn btn--primary btn--block" name="action" value="{"contribution_save" if editing else "contribution_add"}">'
        f'{escape(t("meals.contrib.save" if editing else "meals.contrib.add"))}</button>'
        + (f'<a class="btn btn--ghost btn--block" href="{escape(personal_url)}">{escape(t("common.cancel"))}</a>' if editing else "")
        + "</form>"
    )
    title = t("meals.contrib.edit.title" if editing else "meals.contrib.title")
    opened = " open" if editing or error or values else ""
    return (
        f'<details class="card pub__block pub-bring" id="apport"{opened}>'
        f'<summary class="btn btn--primary btn--block">{icon("plus")}<span>{escape(t("meals.contrib.open"))}</span></summary>'
        f'<h2 class="section-title">{escape(title)}</h2>{form}</details>'
    )


def _response_form(t: Texts, view: dict, values: dict, error: str, editing: bool) -> str:
    status = values.get("status", "")
    choices = "".join(
        f'<label class="pub-choice"><input type="radio" name="status" value="{s}" required{" checked" if status == s else ""}>'
        f'<span>{icon("check", "icon--sm")}{escape(_status_label(t, s))}</span></label>'
        for s in ("yes", "maybe", "no")
    )
    people = values.get("people") or 1
    privacy = t("public.meal.privacy.all" if view["show_responses"] else "public.meal.privacy.hosts")
    alert = f'<p class="pub-alert" role="alert">{escape(error)}</p>' if error else ""
    remove = (
        f'<button class="btn btn--ghost btn--block" name="action" value="delete" formnovalidate>{escape(t("public.meal.withdraw"))}</button>'
        if editing else ""
    )
    return (
        f'<form method="post" class="pub-form card pub__block" autocomplete="off">{alert}'
        f'<fieldset class="fieldset"><legend class="label">{escape(t("public.meal.coming"))}</legend><div class="pub-choices">{choices}</div></fieldset>'
        f'<label><span class="label">{escape(t("public.meal.name"))}</span>'
        f'<input class="field" name="name" maxlength="40" required autocomplete="given-name" value="{escape(values.get("name", ""))}"'
        f' placeholder="{escape(t("public.meal.name.example"))}"></label>'
        f'<label><span class="label">{escape(t("public.meal.people"))}</span>'
        f'<input class="field field--small" type="number" name="people" min="1" max="20" inputmode="numeric" value="{int(people)}"></label>'
        f'<label><span class="label">{escape(t("public.meal.word"))}</span>'
        f'<textarea class="field" name="note" maxlength="280" rows="2">{escape(values.get("note", ""))}</textarea></label>'
        f'<button class="btn btn--primary btn--block" name="action" value="save">{escape(t("public.meal.save" if editing else "public.meal.send"))}</button>'
        f"{remove}"
        f'<p class="muted small">{escape(privacy)}</p></form>'
    )


def meal_invite(t: Texts, view: dict, url: str, values: dict | None = None, error: str = "") -> str:
    """Invitation sans réponse : le repas, puis le formulaire (sauf repas annulé)."""
    body = _meal_head(t, view)
    if not view["cancelled"]:
        body += _response_form(t, view, values or {}, error, editing=False)
    body += _who_brings(t, view)
    if view["responses"]:
        body += _who_comes(t, view)
    meta = _open_graph(view["title"], meal_when(t, view["day"], view["time"]), None, url)
    return _document(t, view["title"], body, meta, brand=("users", t("public.meal.brand")), referrer="same-origin")


def meal_mine(
    t: Texts, view: dict, response, personal_url: str, editing: bool, values: dict | None = None, error: str = "",
    contribution: dict | None = None, bring: dict | None = None, bring_error: str = "",
) -> str:
    """Page d'une personne qui a répondu : sa réponse (ou le formulaire pour la changer), son lien,
    qui apporte quoi et ses propres apports. `contribution` : l'apport en cours de modification ;
    `bring` : les valeurs du formulaire d'apport renvoyé avec une erreur."""
    body = _meal_head(t, view)
    if editing:
        current = values or {"name": response["name"], "status": response["status"], "people": response["people"], "note": response["note"]}
        body += _response_form(t, view, current, error, editing=True)
    else:
        key = {"yes": "public.meal.thanks.yes.one" if response["people"] == 1 else "public.meal.thanks.yes.other",
               "maybe": "public.meal.thanks.maybe", "no": "public.meal.thanks.no"}[response["status"]]
        body += (
            '<section class="card pub__block">'
            f'<p><b>{escape(t(key, name=response["name"], n=response["people"]))}</b></p>'
            f'<p class="muted small">{escape(t("public.meal.keep"))}</p>'
            '<div class="row-actions">'
            + ("" if view["cancelled"] else f'<a class="btn btn--secondary" href="{escape(personal_url)}?modifier=1">{icon("pencil")}<span>{escape(t("public.meal.edit"))}</span></a>')
            + f'<a class="btn btn--secondary" href="{escape(personal_url)}" data-copy data-copied="{escape(t("public.meal.copied"))}">'
            f'{icon("copy")}<span>{escape(t("public.meal.link"))}</span></a>'
            "</div></section>"
        )
    body += _who_brings(t, view, personal_url)
    if not view["cancelled"] and not editing:
        current = bring if bring is not None else (
            {k: contribution[k] or "" for k in ("need_id", "text", "people", "origin", "recipe_url")} if contribution else {}
        )
        if contribution and not current.get("need_id"):
            current["need_id"] = "other"
        body += _contribution_form(t, view, current, bring_error, contribution["id"] if contribution else None, personal_url)
    if view["responses"]:
        body += _who_comes(t, view)
    return _document(t, view["title"], body, brand=("users", t("public.meal.brand")), script="/js/public-invite.js", referrer="same-origin")
