"""Tests du front dans un vrai navigateur : chaque écran s'affiche sans erreur (console, CSP),
avec un titre, et sans violation d'accessibilité grave ou critique (axe-core).

Il faut Playwright (requirements-dev.txt), son Chromium (python -m playwright install chromium)
et axe-core (POPOTE_AXE : chemin de axe.min.js, par exemple après npm install axe-core).
Sans eux, ces tests sont sautés ; avec POPOTE_FRONT_TESTS=1 (la CI), ils échouent à la place.
"""

import json
import os
import re
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from app import importer
from app.main import create_app
from tests.conftest import make_settings

REQUIRED = os.environ.get("POPOTE_FRONT_TESTS") == "1"
LABELS = json.loads((Path(__file__).parent.parent / "web" / "i18n" / "fr.json").read_text(encoding="utf-8"))


def unavailable(reason):
    if REQUIRED:
        pytest.fail(reason)
    pytest.skip(reason)


# Écrans parcourus ; « {item} », « {place} », « {recipe} », « {product} » et « {household} »
# viennent du jeu d'essai.
ROUTES = [
    "/",
    "/recettes",
    "/recettes/{recipe}",
    "/recettes/{recipe}/cuisine",
    "/recettes/nouvelle",
    "/importer",
    "/chercher",
    "/semaine",
    "/semaine/courses",
    "/repas",
    "/stock",
    "/stock/{product}",
    "/stock/nouveau",
    "/cave",
    "/cave/{item}",
    "/cave/ajouter",
    "/cave/completer",
    "/cave/emplacements",
    "/cave/emplacements/{place}",
    "/statistiques",
    "/notifications",
    "/reglages",
    "/reglages/compte",
    "/reglages/compte/apparence",
    "/reglages/securite",
    "/reglages/modules",
    "/reglages/modules/cave",
    "/reglages/modules/cave/importer",
    "/reglages/connexions",
    "/reglages/foyers",
    "/reglages/foyers/{household}",
    "/reglages/hors-ligne",
    "/reglages/apropos",
    "/reglages/comptes",
    "/reglages/comptes/{account}",
    "/aide",
]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    settings = make_settings(tmp_path_factory.mktemp("front"))
    config = uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning")
    instance = uvicorn.Server(config)
    thread = threading.Thread(target=instance.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not instance.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert instance.started, "le serveur d'essai n'a pas démarré"
    yield f"http://127.0.0.1:{port}"
    instance.should_exit = True
    thread.join(10)


@pytest.fixture(scope="module")
def browser():
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        unavailable("Playwright n'est pas installé")
    with sync_playwright() as playwright:
        try:
            # POPOTE_CHROMIUM : un Chromium déjà présent, à la place de celui de Playwright.
            instance = playwright.chromium.launch(executable_path=os.environ.get("POPOTE_CHROMIUM") or None)
        except Error as error:
            unavailable(f"Chromium indisponible : {error}")
        yield instance
        instance.close()


@pytest.fixture(scope="module")
def axe_source():
    path = os.environ.get("POPOTE_AXE")
    if not path or not Path(path).is_file():
        unavailable("axe-core introuvable (POPOTE_AXE)")
    return Path(path).read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def seeded(browser, server):
    """Session de « Camille » (mode développeur) et un jeu d'essai inventé."""
    # Sans animations : axe mesure les couleurs finales, pas une transition en cours.
    context = browser.new_context(viewport={"width": 393, "height": 852}, locale="fr-FR", reduced_motion="reduce")
    page = context.new_page()
    page.goto(server + "/auth/login")

    def call(method, path, data=None):
        response = page.request.fetch(server + path, method=method, data=data, headers={"Origin": server})
        assert response.ok, (path, response.status, response.text())
        return response.json()

    call("PATCH", "/api/me/settings", {"onboarded": True, "language": "fr"})
    household = call("POST", "/api/households", {"name": "Maison d'essai"})["id"]
    recipe = call("POST", "/api/recipes", {
        "title": "Soupe de potiron",
        "ingredients": [{"quantity": 500, "unit": "g", "name": "potiron"}, {"name": "sel"}],
        "steps": [{"text": "Cuire le potiron."}, {"text": "Mixer.", "timer_minutes": 2}],
    })["id"]
    product = call("POST", "/api/stock/products", {"household_id": household, "name": "Farine", "unit": "g"})["id"]
    place = call("POST", "/api/cellar/places", {"household_id": household, "room": "Cave", "name": "Casier", "kind": "grid", "rows": 3, "cols": 4})["id"]
    item = call("POST", "/api/cellar/items", {
        "household_id": household, "type": "wine", "name": "Cuvée d'essai", "vintage": 2018, "details": {"color": "red"},
        "bottles": [{"place_id": place, "slot_row": 1, "slot_col": 1}],
    })["id"]
    account = call("POST", "/api/admin/accounts", {"username": "dorian", "name": "Dorian"})["account"]["id"]
    ids = {"household": household, "recipe": recipe, "product": product, "place": place, "item": item, "account": account}
    yield {"context": context, "ids": ids}
    context.close()


def watch(page):
    """Erreurs de la page : exceptions, erreurs de console (dont les refus de la CSP)."""
    errors = []
    page.on("pageerror", lambda error: errors.append(f"exception : {error}"))
    page.on("console", lambda message: message.type == "error" and errors.append(f"console : {message.text}"))
    return errors


def show(page, server, route):
    page.goto(f"{server}/#{route}")
    page.wait_for_load_state("networkidle")
    # Un localisateur plutôt qu'une fonction attendue : celle-ci passerait par eval, refusé par la CSP.
    page.locator("#view h1, #view [role=heading]").first.wait_for(timeout=10_000)


def serious_violations(page, axe_source):
    page.evaluate(axe_source)
    result = page.evaluate("axe.run(document, { resultTypes: ['violations'] })")
    return [
        f"{violation['id']} ({violation['impact']}) : {', '.join(node['target'][0] for node in violation['nodes'][:3])}"
        for violation in result["violations"]
        if violation["impact"] in ("serious", "critical")
    ]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_every_screen_renders_without_error(server, seeded, axe_source, theme):
    page = seeded["context"].new_page()
    errors = watch(page)
    page.emulate_media(color_scheme=theme)
    problems = {}
    for template in ROUTES:
        route = template.format(**seeded["ids"])
        errors.clear()
        try:
            show(page, server, route)
        except Exception as error:  # noqa: BLE001 - on rassemble tous les écrans en défaut
            problems[route] = [f"pas de titre : {error}"]
            continue
        found = list(errors) + serious_violations(page, axe_source)
        if found:
            problems[route] = found
    page.close()
    assert not problems, problems


def test_cellar_quantity_button_adds_a_bottle(server, seeded):
    page = seeded["context"].new_page()
    errors = watch(page)
    show(page, server, f"/cave/{seeded['ids']['item']}")
    # On attend la réponse de l'ajout lui-même : « réseau calme » pouvait arriver avant l'envoi.
    with page.expect_response(lambda r: r.request.method == "POST" and "/bottles" in r.url and f"/items/{seeded['ids']['item']}/" in r.url):
        page.get_by_role("button", name=LABELS["cellar.qty.add"], exact=True).click()
    response = page.request.get(f"{server}/api/cellar/items/{seeded['ids']['item']}")
    present = [b for b in response.json()["bottles"] if b["status"] in ("cellar", "opened")]
    assert len(present) == 2
    assert not errors
    page.close()


def test_cellar_add_in_two_steps(server, seeded, axe_source):
    """Ajouter : la fiche, « Continuer », les bouteilles ; le retour garde la saisie, rien n'est créé avant la fin."""
    page = seeded["context"].new_page()
    errors = watch(page)
    show(page, server, f"/cave/ajouter?foyer={seeded['ids']['household']}")
    page.get_by_role("tab", name=LABELS["cellar.add.tab.manual"]).click()
    next_step = page.get_by_role("button", name=LABELS["cellar.step.next"])
    next_step.click()
    # Sans nom, on reste sur la fiche.
    assert page.get_by_role("alert").filter(has_text=LABELS["cellar.error.name_invalid"]).is_visible()
    page.locator("#f-name").fill("Cuvée des deux étapes")
    next_step.click()
    bottles = page.get_by_role("heading", name=LABELS["cellar.form.bottles"])
    bottles.wait_for()
    assert page.locator("#f-name").count() == 0
    assert page.get_by_text("Cuvée des deux étapes").is_visible()
    assert not serious_violations(page, axe_source)
    page.go_back()
    page.locator("#f-name").wait_for()
    assert page.locator("#f-name").input_value() == "Cuvée des deux étapes"
    before = page.request.get(f"{server}/api/cellar?household={seeded['ids']['household']}").json()
    assert not any(i["name"] == "Cuvée des deux étapes" for i in before["items"])
    next_step.click()
    with page.expect_response(lambda r: r.request.method == "POST" and "/api/cellar/items?" in r.url):
        page.get_by_role("button", name=LABELS["cellar.add.confirm"]).click()
    page.wait_for_url(re.compile(r".*#/cave/\d+$"))
    item = int(page.url.rsplit("/", 1)[1])
    created = page.request.get(f"{server}/api/cellar/items/{item}").json()
    assert created["name"] == "Cuvée des deux étapes"
    assert len(created["bottles"]) == 1
    assert not errors
    page.close()


def test_cellar_add_tabs_remember_the_last_one(server, seeded, axe_source):
    """Ajouter une bouteille : quatre onglets en haut ; le dernier choisi est retenu, et quitter
    « À la main » après une saisie se confirme."""
    page = seeded["context"].new_page()
    errors = watch(page)
    url = f"/cave/ajouter?foyer={seeded['ids']['household']}"
    show(page, server, "/cave")
    page.evaluate("localStorage.removeItem('popote.cellar.add.tab')")
    show(page, server, url)
    tabs = page.get_by_role("tab")
    tabs.first.wait_for()
    assert tabs.count() == 4
    # Première fois : Chercher.
    assert page.get_by_role("tab", name=LABELS["cellar.add.tab.search"]).get_attribute("aria-selected") == "true"
    assert page.locator("#lmdw-query").is_visible()
    page.get_by_role("tab", name=LABELS["cellar.add.tab.label"]).click()
    assert page.get_by_role("button", name=LABELS["cellar.add.label.take"]).is_visible()
    assert not serious_violations(page, axe_source)
    page.get_by_role("tab", name=LABELS["cellar.add.tab.manual"]).click()
    page.locator("#f-name").fill("Cuvée des onglets")
    assert not serious_violations(page, axe_source)
    # Changer d'onglet avec une saisie : on confirme, « Annuler » garde la fiche.
    page.get_by_role("tab", name=LABELS["cellar.add.tab.barcode"]).click()
    dialog = page.get_by_role("alertdialog")
    dialog.get_by_role("button", name=LABELS["common.cancel"]).click()
    assert page.locator("#f-name").input_value() == "Cuvée des onglets"
    page.get_by_role("tab", name=LABELS["cellar.add.tab.barcode"]).click()
    page.get_by_role("alertdialog").get_by_role("button", name=LABELS["edit.discard.confirm"]).click()
    page.locator("#cb-code").wait_for()
    # Retenu : la page rouverte s'ouvre sur Code-barres.
    show(page, server, "/cave")
    show(page, server, url)
    page.locator("#cb-code").wait_for()
    assert page.get_by_role("tab", name=LABELS["cellar.add.tab.barcode"]).get_attribute("aria-selected") == "true"
    assert not errors
    page.close()


def test_lookup_sites_are_ticked_in_a_list(server, seeded, axe_source):
    """Chercher en ligne : les sites se cochent dans une liste ; seuls les sites cochés sont interrogés."""
    page = seeded["context"].new_page()
    errors = watch(page)
    sent = []

    def answer(route):
        sent.append(route.request.post_data_json["sites"])
        route.fulfill(json={"query": "kilnaver", "results": [], "errors": {}})

    page.route("**/api/cellar/lookup", answer)
    show(page, server, f"/cave/ajouter?foyer={seeded['ids']['household']}")
    page.get_by_role("tab", name=LABELS["cellar.add.tab.search"]).click()
    picker = page.get_by_role("button", name=f"{LABELS['cellar.lookup.chosen']} {LABELS['cellar.lookup.all']}")
    assert picker.is_visible()
    # Cases : tout est coché d'office ; « Tous les sites » décoche tout, puis deux sites.
    picker.click()
    page.get_by_role("menuitemcheckbox", name=LABELS["cellar.lookup.all"]).click()
    assert page.get_by_role("menuitemcheckbox", checked=True).count() == 0
    page.get_by_role("menuitemcheckbox", name=LABELS["cellar.origin.lmdw"]).click()
    page.get_by_role("menuitemcheckbox", name=LABELS["cellar.origin.wdm"]).click()
    assert page.get_by_role("menuitemcheckbox", name=LABELS["cellar.origin.lmdw"]).get_attribute("aria-checked") == "true"
    assert not serious_violations(page, axe_source)
    page.keyboard.press("Escape")
    assert page.get_by_role("menu").count() == 0
    assert page.get_by_role("button", name=f"{LABELS['cellar.lookup.chosen']} LMDW, WdM").is_visible()
    page.locator("#lmdw-query").fill("kilnaver")
    page.get_by_role("button", name=LABELS["cellar.lmdw.search.action"], exact=True).click()
    page.get_by_role("status").filter(has_text="kilnaver").wait_for()
    assert sent == [["lmdw", "wdm"]]
    assert not errors
    page.close()


ONLINE_PAGE = """<html><head><script type="application/ld+json">{"@type": "Recipe", "name": "Tarte des essais",
"recipeYield": "6", "prepTime": "PT20M", "recipeIngredient": ["4 poires", "1 pâte brisée"],
"recipeInstructions": ["Étaler la pâte.", "Ranger les poires.", "Cuire."]}</script></head></html>"""


def test_recipes_search_online(server, seeded, axe_source):
    """Recettes : rien ne correspond → « Chercher en ligne », résultats, aperçu, puis relecture de l'import."""
    page = seeded["context"].new_page()
    errors = watch(page)
    asked = []
    found = [
        {"site": "marmiton", "url": "https://www.marmiton.org/recettes/recette_tarte-des-essais_1.aspx", "title": "Tarte des essais",
         "image": None, "rating": 4.7, "votes": 12, "minutes": 50},
        {"site": "750g", "url": "https://www.750g.com/soupe-r2.htm", "title": "Soupe de potiron", "image": None,
         "rating": None, "votes": None, "minutes": 30, "recipe_id": seeded["ids"]["recipe"]},
    ]
    draft = importer.from_html(ONLINE_PAGE, found[0]["url"]) | {"duplicate": None}

    def answer(route):
        asked.append(route.request.url)
        route.fulfill(json={"query": "tarte des essais", "results": found, "errors": {"cuisineaz": "cuisineaz_unavailable"}})

    page.route("**/api/import/search?*", answer)
    page.route("**/api/import/url", lambda route: route.fulfill(json=draft))
    show(page, server, "/recettes")
    page.get_by_role("searchbox").first.fill("tarte des essais")
    link = page.get_by_role("link", name=re.compile(re.escape(LABELS["recipes.online"].replace("{query}", "tarte des essais"))))
    link.wait_for()
    link.click()
    page.wait_for_url(re.compile(r".*#/importer\?chercher=tarte"))
    page.get_by_role("heading", name=LABELS["import.online.title"]).wait_for()
    assert page.get_by_role("tablist").count() == 0
    page.get_by_text("Tarte des essais").first.wait_for()
    assert "q=tarte+des+essais" in asked[0] and "sites=marmiton" in asked[0]
    assert page.get_by_text(LABELS["import.online.down"].replace("{sites}", "CuisineAZ")).is_visible()
    # Recette déjà chez soi : un lien vers sa fiche plutôt qu'un aperçu.
    assert page.locator(f'a[href="#/recettes/{seeded["ids"]["recipe"]}"]').is_visible()
    assert not serious_violations(page, axe_source)
    page.get_by_role("button", name=re.compile("Tarte des essais")).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_text("4 poires").wait_for()
    assert dialog.get_by_role("link", name=LABELS["import.online.open"].replace("{site}", "Marmiton")).get_attribute("target") == "_blank"
    dialog.get_by_role("button", name=LABELS["import.online.take"]).click()
    page.wait_for_url(re.compile(r".*#/importer/relecture$"))
    title = page.get_by_label(LABELS["edit.title"], exact=True)
    title.wait_for()
    assert title.input_value() == "Tarte des essais"
    assert not errors
    page.close()


def test_one_add_button_leads_to_the_add_tabs(server, seeded):
    """Recettes : un seul « + », qui ouvre le dernier onglet choisi ; « À la main » est le formulaire vide."""
    page = seeded["context"].new_page()
    errors = watch(page)
    show(page, server, "/recettes")
    page.evaluate("localStorage.removeItem('popote.import.tab')")
    assert page.locator('#view a[href="#/importer"]').count() == 0
    page.locator("#view a[href='#/recettes/ajouter']:visible").first.click()
    page.wait_for_url(re.compile(r".*#/importer$"))
    page.get_by_role("tab", selected=True).wait_for()
    assert page.get_by_role("tab").count() == 4
    assert page.get_by_role("tab", selected=True).inner_text().strip() == LABELS["import.tab.search"]
    page.get_by_role("tab", name=LABELS["import.tab.manual"]).click()
    page.wait_for_url(re.compile(r".*#/recettes/nouvelle$"))
    page.locator("#f-title").wait_for()
    assert page.get_by_role("heading", name=LABELS["edit.title.new"]).is_visible()
    assert page.get_by_role("tab", selected=True).inner_text().strip() == LABELS["import.tab.manual"]
    # Même en-tête que les autres onglets : la flèche de retour, pas de croix.
    assert page.locator("#view .page-head").get_by_role("button", name=LABELS["import.back"]).is_visible()
    assert page.locator("#view .edit-head").count() == 0
    # Retenu : le « + » rouvre le formulaire.
    show(page, server, "/recettes")
    page.locator("#view a[href='#/recettes/ajouter']:visible").first.click()
    page.wait_for_url(re.compile(r".*#/recettes/nouvelle$"))
    # Une saisie commencée est confirmée avant de changer d'onglet.
    page.locator("#f-title").fill("Gratin d'essai")
    page.get_by_role("tab", name=LABELS["import.tab.text"]).click()
    page.get_by_role("button", name=LABELS["edit.discard.confirm"]).click()
    page.wait_for_url(re.compile(r".*#/importer$"))
    page.locator("#import-text").wait_for()
    assert page.get_by_role("tab", selected=True).inner_text().strip() == LABELS["import.tab.text"]
    assert not errors
    page.close()


def test_import_search_reads_a_pasted_link(server, seeded):
    """Importer › Chercher : une adresse collée n'est pas cherchée, la recette de la page est lue."""
    page = seeded["context"].new_page()
    errors = watch(page)
    searched = []
    read = []
    url = "https://www.example.org/recettes/tarte-des-essais"
    draft = importer.from_html(ONLINE_PAGE, url) | {"duplicate": None}
    page.route("**/api/import/search?*", lambda route: (searched.append(1), route.fulfill(json={"results": [], "errors": {}})))
    page.route("**/api/import/url", lambda route: (read.append(route.request.post_data_json["url"]), route.fulfill(json=draft)))
    show(page, server, "/recettes")
    page.evaluate("localStorage.setItem('popote.import.tab', 'search')")
    show(page, server, "/importer")
    page.locator("#import-online-q").fill("www.example.org/recettes/tarte-des-essais")
    page.locator("#import-online-q").press("Enter")
    page.wait_for_url(re.compile(r".*#/importer/relecture$"))
    assert read == [url] and not searched
    assert not errors
    page.close()


def test_import_opens_on_the_search_tab(server, seeded):
    """Importer : l'onglet « Chercher » vient en premier ; seuls les sites cochés sont interrogés."""
    page = seeded["context"].new_page()
    errors = watch(page)
    asked = []

    def answer(route):
        asked.append(route.request.url)
        route.fulfill(json={"query": "gratin", "results": [], "errors": {}})

    page.route("**/api/import/search?*", answer)
    page.add_init_script("localStorage.removeItem('popote.import.tab'); localStorage.removeItem('popote.import.sites');"
                         " localStorage.removeItem('popote.import.sites.off')")
    show(page, server, "/importer")
    assert page.get_by_role("tab", name=LABELS["import.tab.search"]).get_attribute("aria-selected") == "true"
    page.get_by_role("button", name=re.compile(LABELS["import.online.sites"])).click()
    page.get_by_role("menuitemcheckbox", name=LABELS["import.online.all"]).click()
    page.get_by_role("menuitemcheckbox", name="750g").click()
    page.keyboard.press("Escape")
    page.locator("#import-online-q").fill("gratin")
    page.locator("#import-online-q").press("Enter")
    page.get_by_text(LABELS["import.online.nothing"].replace("{query}", "gratin")).wait_for()
    assert len(asked) == 1 and "sites=750g" in asked[0] and "marmiton" not in asked[0]
    assert not errors
    page.close()


def test_import_sites_added_later_are_checked(server, seeded):
    """Ancienne préférence (750g seul parmi les trois premiers sites) : les sites ajoutés depuis sont cochés."""
    page = seeded["context"].new_page()
    errors = watch(page)
    asked = []

    def answer(route):
        asked.append(route.request.url)
        route.fulfill(json={"query": "gratin", "results": [], "errors": {}})

    page.route("**/api/import/search?*", answer)
    page.add_init_script("localStorage.removeItem('popote.import.sites.off'); localStorage.setItem('popote.import.sites', '[\"750g\"]')")
    show(page, server, "/importer?chercher=gratin")
    page.get_by_text(LABELS["import.online.nothing"].replace("{query}", "gratin")).wait_for()
    assert re.findall(r"sites=([a-z0-9]+)", asked[-1]) == ["750g", "ptitchef", "cookomix", "cocktailfr", "1001cocktails"]
    assert not errors
    page.close()


def test_settings_shows_a_dot_when_an_update_is_available(server, seeded):
    """Administrateur : point sur Réglages tant qu'une mise à jour existe ; À propos le retire une fois installée."""
    page = seeded["context"].new_page()
    errors = watch(page)
    status = {"value": "available"}
    page.route("**/api/about/update", lambda route: route.fulfill(json={"status": status["value"], "checked_at": "2026-12-14T10:00:00Z"}))
    show(page, server, "/accueil")
    link = page.locator('#nav a[href="#/reglages"]')
    link.locator(".nav__dot").wait_for()
    assert link.get_attribute("aria-label") == LABELS["nav.settings.update"]
    status["value"] = "up_to_date"
    show(page, server, "/reglages/apropos")
    page.get_by_text(LABELS["about.update.up_to_date"], exact=True).wait_for()
    assert link.locator(".nav__dot").count() == 0
    assert link.get_attribute("aria-label") is None
    assert not errors
    page.close()


def test_changelog_shows_what_is_coming_to_the_admin(server, seeded):
    """Administrateur : « À venir » en tête (dernière image publiée, pas installée) et « Votre version »."""
    page = seeded["context"].new_page()
    errors = watch(page)
    upcoming = {"status": "available", "entries": [{"version": 9999, "date": "2026-12-20", "items": [{"kind": "new", "fr": "Nouveauté d'essai.", "en": "Test feature."}]}]}
    page.route("**/api/changelog/upcoming", lambda route: route.fulfill(json=upcoming))
    show(page, server, "/reglages/apropos/nouveautes")
    page.get_by_role("heading", name=LABELS["changelog.upcoming"]).wait_for()
    sections = page.locator(".stack > .release")
    assert sections.first.get_by_text(LABELS["changelog.upcoming.chip"]).is_visible()
    assert sections.first.get_by_text("Nouveauté d'essai.").is_visible()
    assert sections.nth(1).locator(".kind--mine").inner_text().strip() == LABELS["changelog.mine"]
    assert page.locator(".kind--mine").count() == 1
    # Rien de publié au-delà de la version installée : pas de section « À venir ».
    upcoming["status"] = "none"
    page.reload()
    page.wait_for_load_state("networkidle")
    page.locator(".kind--mine").wait_for()
    page.wait_for_timeout(300)
    assert page.get_by_role("heading", name=LABELS["changelog.upcoming"]).count() == 0
    assert not errors
    page.close()


def test_recipe_search_filters_the_list(server, seeded):
    page = seeded["context"].new_page()
    errors = watch(page)
    show(page, server, "/recettes")
    page.get_by_role("searchbox").first.fill("potiron")
    page.wait_for_timeout(400)
    assert page.get_by_text("Soupe de potiron").first.is_visible()
    page.get_by_role("searchbox").first.fill("introuvable")
    page.wait_for_timeout(400)
    assert not page.get_by_text("Soupe de potiron").first.is_visible()
    assert not errors
    page.close()


def label(key, **values):
    text = LABELS[key]
    for name, value in values.items():
        text = text.replace("{" + name + "}", str(value))
    return text


def test_cellar_filters_are_chosen_in_one_sheet(server, seeded, axe_source):
    """Cave : plus de pastilles qui défilent ; tout se choisit dans « Filtres », le choix est rappelé sous la recherche."""
    page = seeded["context"].new_page()
    errors = watch(page)
    request = lambda path, data: page.request.post(server + path, data=data, headers={"Origin": server}).json()
    household = request("/api/households", {"name": "Cave des filtres"})["id"]
    request("/api/cellar/items", {"household_id": household, "type": "wine", "name": "Vin des filtres", "bottles": [{}]})
    request("/api/cellar/items", {"household_id": household, "type": "beer", "name": "Bière des filtres", "bottles": [{}]})
    show(page, server, f"/cave?foyer={household}")
    page.get_by_text("Vin des filtres").wait_for()
    assert page.locator(".filter-chip").count() == 0
    page.get_by_role("button", name=LABELS["filters.title"], exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name=f"{LABELS['cellar.type.beer']} · 1", exact=True).click()
    assert dialog.get_by_role("button", name=f"{LABELS['cellar.type.beer']} · 1", exact=True).get_attribute("aria-pressed") == "true"
    assert serious_violations(page, axe_source) == []
    dialog.get_by_role("button", name=label("cellar.filters.show.one", n=1), exact=True).click()
    remove = page.get_by_role("button", name=label("filters.remove", name=LABELS["cellar.type.beer"]), exact=True)
    remove.wait_for()
    assert page.get_by_role("button", name=label("filters.button.active", n=1), exact=True).is_visible()
    assert page.get_by_text("Vin des filtres").count() == 0
    remove.click()
    page.get_by_text("Vin des filtres").wait_for()
    assert page.get_by_role("button", name=LABELS["filters.title"], exact=True).is_visible()
    assert not errors
    page.close()


def test_beer_color_and_style(server, seeded, axe_source):
    """Bière : couleur en pastilles, style dans une liste (« Autre… » pour un style libre, repris sous « Vos styles »),
    puis filtres par couleur et par style quand seul le type Bière est choisi."""
    page = seeded["context"].new_page()
    errors = watch(page)
    request = lambda path, data: page.request.post(server + path, data=data, headers={"Origin": server}).json()
    household = request("/api/households", {"name": "Cave des bières"})["id"]
    request("/api/cellar/items", {"household_id": household, "type": "wine", "name": "Vin du foyer", "bottles": [{}]})
    triple = request("/api/cellar/items", {"household_id": household, "type": "beer", "name": "Triple d'essai", "details": {"style": "tripel"}, "bottles": [{}]})["id"]
    other = request("/api/cellar/items", {"household_id": household, "type": "beer", "name": "Bière d'essai", "bottles": [{}]})["id"]
    show(page, server, f"/cave/{triple}/modifier")
    style = page.locator("#f-beer-style")
    style.wait_for()
    assert style.input_value() == "tripel"
    page.get_by_role("radiogroup", name=LABELS["cellar.field.beer_color"]).get_by_role("radio", name=LABELS["cellar.beer_color.blond"]).click()
    assert serious_violations(page, axe_source) == []
    page.locator(".cellar-save").press("Enter")
    page.locator('.detail-cell[data-key="beer_color"]').wait_for()
    assert LABELS["cellar.beer_color.blond"] in page.locator('.detail-cell[data-key="beer_color"]').text_content()
    assert LABELS["cellar.beer_style.tripel"] in page.locator('.detail-cell[data-key="style"]').text_content()
    # Un style libre : « Autre… » ouvre un champ, le style revient ensuite dans la liste.
    show(page, server, f"/cave/{other}/modifier")
    page.locator("#f-beer-style").select_option("__other__")
    page.get_by_role("textbox", name=LABELS["cellar.beer_style.other.label"]).fill("Bière fumée")
    page.locator(".cellar-save").press("Enter")
    page.locator('.detail-cell[data-key="style"]').wait_for()
    assert "Bière fumée" in page.locator('.detail-cell[data-key="style"]').text_content()
    show(page, server, f"/cave/{triple}/modifier")
    page.wait_for_function("() => [...document.querySelectorAll('#f-beer-style optgroup')].some((g) => g.textContent.includes('Bière fumée'))")
    assert page.locator(f'#f-beer-style optgroup[label="{LABELS["cellar.beer_style.group.mine"]}"] option').all_text_contents() == ["Bière fumée"]
    assert page.locator("#f-beer-style").input_value() == "tripel"
    # Filtres : couleur et style n'apparaissent qu'avec le type Bière.
    show(page, server, f"/cave?foyer={household}")
    page.get_by_text("Vin du foyer").wait_for()
    page.get_by_role("button", name=LABELS["filters.title"], exact=True).click()
    dialog = page.get_by_role("dialog")
    assert dialog.get_by_role("group", name=LABELS["cellar.filters.beer_style"], exact=True).count() == 0
    dialog.get_by_role("button", name=f"{LABELS['cellar.type.beer']} · 2", exact=True).click()
    styles = dialog.get_by_role("group", name=LABELS["cellar.filters.beer_style"], exact=True)
    assert styles.get_by_role("button").all_text_contents() == [f"{LABELS['cellar.beer_style.tripel']} · 1", "Bière fumée · 1"]
    styles.get_by_role("button", name="Bière fumée · 1", exact=True).click()
    page.keyboard.press("Escape")
    page.get_by_role("button", name=label("filters.remove", name="Bière fumée"), exact=True).wait_for()
    assert page.get_by_text("Triple d'essai").count() == 0
    assert page.get_by_text("Bière d'essai").first.is_visible()
    assert not errors
    page.close()


def test_recipe_filters_are_chosen_in_one_sheet(server, seeded):
    """Recettes : le tri et les filtres dans la feuille « Filtres », une croix pour retirer un filtre."""
    page = seeded["context"].new_page()
    errors = watch(page)
    page.request.post(server + "/api/recipes", data={"title": "Salade des filtres", "tags": ["filtrée"]}, headers={"Origin": server})
    show(page, server, "/recettes")
    page.get_by_text("Soupe de potiron").first.wait_for()
    page.get_by_role("button", name=LABELS["filters.title"], exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="filtrée · 1", exact=True).click()
    page.keyboard.press("Escape")
    remove = page.get_by_role("button", name=label("filters.remove", name="filtrée"), exact=True)
    remove.wait_for()
    page.get_by_text("Soupe de potiron").first.wait_for(state="detached")
    assert page.get_by_text("Salade des filtres").first.is_visible()
    remove.click()
    page.get_by_text("Soupe de potiron").first.wait_for()
    assert not errors
    page.close()


def test_recipe_equipment_form_sheet_and_filters(server, seeded, axe_source):
    """Équipement : coché dans le formulaire, montré sur la fiche ; filtre avec / sans, et
    « Seulement ce que je peux faire chez moi » d'après l'équipement du foyer."""
    page = seeded["context"].new_page()
    errors = watch(page)
    post = lambda path, data: page.request.post(server + path, data=data, headers={"Origin": server}).json()
    gratin = post("/api/recipes", {"title": "Gratin du four", "equipment": ["oven"]})["id"]
    post("/api/recipes", {"title": "Risotto du robot", "equipment": ["cooker_robot"]})
    show(page, server, f"/recettes/{gratin}/modifier")
    group = page.get_by_role("group", name=LABELS["edit.equipment"], exact=True)
    assert group.get_by_role("button", name=LABELS["equipment.oven"], exact=True).get_attribute("aria-pressed") == "true"
    group.get_by_role("button", name=LABELS["equipment.hob"], exact=True).click()
    assert serious_violations(page, axe_source) == []
    page.locator("form button[type=submit]").first.click()
    page.locator(".recipe-equipment").wait_for()
    assert page.locator(".recipe-equipment").inner_text().endswith(f"{LABELS['equipment.oven']} · {LABELS['equipment.hob']}")

    # Le foyer n'a rien déclaré : pas d'interrupteur, mais le filtre avec / sans.
    show(page, server, "/recettes")
    page.get_by_role("button", name=LABELS["filters.title"], exact=True).click()
    dialog = page.get_by_role("dialog")
    assert dialog.get_by_role("switch").count() == 0
    oven = dialog.locator('[data-focus-key="sheet:equipment:oven"]')
    oven.click()
    page.get_by_text("Risotto du robot").first.wait_for(state="detached")
    oven.click()
    assert "filter-chip--without" in oven.get_attribute("class")
    page.get_by_text("Risotto du robot").first.wait_for()
    assert page.get_by_text("Gratin du four").count() == 0
    oven.click()
    assert oven.get_attribute("aria-pressed") == "false"
    page.keyboard.press("Escape")

    # Le foyer indique son équipement, sans robot cuiseur.
    response = page.request.put(
        server + f"/api/households/{seeded['ids']['household']}/equipment",
        data={"equipment": ["oven", "hob"]}, headers={"Origin": server},
    )
    assert response.ok
    show(page, server, f"/reglages/foyers/{seeded['ids']['household']}")
    kitchen = page.get_by_role("group", name=LABELS["households.equipment"], exact=True)
    assert kitchen.get_by_role("button", name=LABELS["equipment.cooker_robot"], exact=True).get_attribute("aria-pressed") == "false"
    show(page, server, "/recettes")
    page.get_by_role("button", name=LABELS["filters.title"], exact=True).click()
    page.get_by_role("dialog").get_by_role("switch", name=LABELS["recipes.filters.can_make"]).click()
    page.get_by_text("Risotto du robot").first.wait_for(state="detached")
    assert page.get_by_text("Gratin du four").first.is_visible()
    page.request.put(
        server + f"/api/households/{seeded['ids']['household']}/equipment", data={"equipment": None}, headers={"Origin": server},
    )
    assert not errors
    page.close()


def test_compact_chips_keep_a_44px_touch_area(server, seeded):
    """Pastilles compactes : 36 px dessinés, une zone tactile de 44 px au moins, et les zones de
    deux lignes ne se chevauchent pas."""
    page = seeded["context"].new_page()
    errors = watch(page)
    recipe = page.request.post(server + "/api/recipes", data={"title": "Pastilles"}, headers={"Origin": server}).json()["id"]
    show(page, server, f"/recettes/{recipe}/modifier")
    group = page.get_by_role("group", name=LABELS["edit.equipment"], exact=True)
    group.get_by_role("button").first.wait_for()
    boxes = group.evaluate("""(row) => [...row.querySelectorAll(".filter-chip")].map((chip) => {
      const box = chip.getBoundingClientRect(), zone = getComputedStyle(chip, "::before");
      const height = parseFloat(zone.height), width = parseFloat(zone.width);
      return { top: box.top, height: box.height, width: box.width, zoneHeight: height, zoneWidth: width,
               zoneTop: box.top + (box.height - height) / 2 };
    })""")
    assert len(boxes) > 4
    assert all(round(box["height"]) == 36 for box in boxes)
    assert all(box["zoneHeight"] >= 44 and box["zoneWidth"] >= 44 for box in boxes)
    lines = sorted({round(box["top"]) for box in boxes})
    assert len(lines) > 1
    first = [box for box in boxes if round(box["top"]) == lines[0]][0]
    second = [box for box in boxes if round(box["top"]) == lines[1]][0]
    assert first["zoneTop"] + first["zoneHeight"] <= second["zoneTop"] + 0.5
    assert errors == []
    page.close()


def test_cellar_cards_view_on_a_computer(server, seeded):
    """Ordinateur : trois vues (table, cartes, vignettes) ; les cartes reprennent la ligne du téléphone, le choix reste."""
    page = seeded["context"].new_page()
    page.set_viewport_size({"width": 1440, "height": 900})
    errors = watch(page)
    show(page, server, f"/cave?foyer={seeded['ids']['household']}")
    cards = page.get_by_role("button", name=LABELS["cellar.view.choice.cards"], exact=True)
    cards.click()
    page.locator(".cellar-cards .cellar-row").first.wait_for()
    assert cards.get_attribute("aria-pressed") == "true"
    page.reload()
    page.locator(".cellar-cards .cellar-row").first.wait_for()
    page.get_by_role("button", name=LABELS["cellar.view.choice.list"], exact=True).click()
    page.locator(".cellar-table").first.wait_for()
    assert not errors
    page.close()


def test_admin_deletes_an_account_after_typing_its_username(server, seeded):
    page = seeded["context"].new_page()
    errors = watch(page)
    extra = page.request.post(f"{server}/api/admin/accounts", data={"username": "eden", "name": "Eden"}, headers={"Origin": server}).json()
    show(page, server, f"/reglages/comptes/{extra['account']['id']}")
    page.get_by_role("button", name=LABELS["accounts.delete"], exact=True).click()
    dialog = page.get_by_role("dialog")
    confirm = dialog.get_by_role("button", name=LABELS["accounts.delete"], exact=True)
    assert confirm.is_disabled()
    dialog.get_by_role("textbox").fill("Eden")
    assert confirm.is_enabled()
    confirm.click()
    page.wait_for_url("**/#/reglages/comptes")
    page.wait_for_load_state("networkidle")
    names = [a["username"] for a in page.request.get(f"{server}/api/admin/accounts").json()["accounts"]]
    assert "eden" not in names and "dorian" in names
    assert not errors
    page.close()


def test_admin_sets_the_browser_name_from_its_own_browser(server, seeded):
    """Réglages › Sécurité : « Utiliser ce navigateur » recopie son nom, « Nom par défaut » le retire."""
    page = seeded["context"].new_page()
    errors = watch(page)
    show(page, server, "/reglages/comptes?onglet=reglages")
    block = page.locator("#a-browser")
    block.locator("summary").click()
    field = page.get_by_label(LABELS["admin.browser.label"], exact=True)
    assert field.input_value() == "" and field.get_attribute("placeholder").startswith("Mozilla/5.0 (compatible; PopoteCellier")
    field.fill("Nom\u00e9 abîmé")
    block.get_by_role("button", name=LABELS["common.save"], exact=True).click()
    assert block.get_by_role("alert").inner_text().strip() == LABELS["admin.browser.error.browser_name_invalid"]
    block.get_by_role("button", name=LABELS["admin.browser.use"], exact=True).click()
    agent = page.evaluate("navigator.userAgent")
    assert field.input_value() == agent
    block.get_by_role("button", name=LABELS["common.save"], exact=True).click()
    page.wait_for_function("(s) => document.querySelector('#a-browser .fold__state').textContent === s", arg=LABELS["admin.browser.state.custom"])
    assert page.request.get(f"{server}/api/admin/browser-name").json()["user_agent"] == agent
    block.get_by_role("button", name=LABELS["admin.browser.reset"], exact=True).click()
    block.get_by_role("button", name=LABELS["common.save"], exact=True).click()
    page.wait_for_function("(s) => document.querySelector('#a-browser .fold__state').textContent === s", arg=LABELS["admin.browser.state.default"])
    assert page.request.get(f"{server}/api/admin/browser-name").json()["user_agent"] is None
    assert not errors
    page.close()


def test_back_returns_to_the_same_place_in_lists(server, seeded):
    """Retour arrière depuis une fiche : même position dans la liste, même recherche ; un lien neuf part du haut."""
    page = seeded["context"].new_page()
    errors = watch(page)

    def call(method, path, data=None):
        response = page.request.fetch(server + path, method=method, data=data, headers={"Origin": server})
        assert response.ok, (path, response.status, response.text())
        return response.json()

    household = call("POST", "/api/households", {"name": "Cave du retour"})["id"]
    for number in range(30):
        call("POST", "/api/cellar/items", {"household_id": household, "type": "wine", "name": f"Retour {number:02d}", "bottles": [{}]})
    for number in range(25):
        call("POST", "/api/recipes", {"title": f"Plat du retour {number:02d}"})

    def open_and_come_back(route, links, back_label=None):
        show(page, server, route)
        # Comme Safari sur iPhone : le navigateur ne remet pas lui-même la position au retour.
        page.evaluate("history.scrollRestoration = 'manual'")
        page.locator(links).nth(20).wait_for()
        page.evaluate("window.scrollTo(0, 900)")
        before = page.evaluate("window.scrollY")
        assert before > 0
        visible = next(link for link in page.locator(links).all() if 150 < link.bounding_box()["y"] < 700)
        visible.click()
        page.wait_for_url(re.compile(r".*#/(cave|recettes)/\d+$"))
        length = page.evaluate("history.length")
        if back_label:
            # Le « < » de la fiche (le geste habituel sur iPhone) revient en arrière, sans nouvelle entrée.
            page.get_by_role("link", name=back_label, exact=True).first.click()
        else:
            page.go_back()
        page.locator(links).nth(20).wait_for()
        assert page.evaluate("history.length") == length
        # La position doit tenir, pas seulement passer par la bonne valeur.
        page.wait_for_timeout(1_000)
        assert page.evaluate("window.scrollY") == before

    open_and_come_back(f"/cave?foyer={household}", "a[href^='#/cave/']:not([href*='ajouter'])")
    open_and_come_back("/recettes", "a.recipe-card")
    open_and_come_back(f"/cave?foyer={household}", "a[href^='#/cave/']:not([href*='ajouter'])", LABELS["common.back"])
    open_and_come_back("/recettes", "a.recipe-card", LABELS["recipe.back"])

    # La recherche de la cave est retrouvée au retour.
    show(page, server, f"/cave?foyer={household}")
    # Simple changement d'ancre depuis les recettes : attendre que la cave ait remplacé leur champ de recherche.
    page.locator("a[href^='#/cave/']", has_text="Retour 25").wait_for()
    page.get_by_role("searchbox").first.fill("Retour 1")
    page.locator("a[href^='#/cave/']", has_text="Retour 12").click()
    page.wait_for_url(re.compile(r".*#/cave/\d+$"))
    page.go_back()
    page.locator("a[href^='#/cave/']", has_text="Retour 12").wait_for()
    assert page.get_by_role("searchbox").first.input_value() == "Retour 1"
    assert page.locator("a[href^='#/cave/']", has_text="Retour 2").count() == 0

    # Un lien vers une autre page part du haut.
    page.evaluate("window.scrollTo(0, 400)")
    page.evaluate("location.hash = '#/recettes'")
    page.locator("a.recipe-card").first.wait_for()
    assert page.evaluate("window.scrollY") == 0
    assert not errors
    page.close()


def test_translated_recipe_shows_a_discreet_line_and_menu(server, seeded, axe_source):
    """Recette en anglais traduite : titre traduit, une ligne discrète, « Voir l'original »
    au menu ⋯ ; l'original change, la ligne passe à « Traduction à refaire ». Sans
    traduction, « Traduire en français » au menu, et rien d'autre à l'écran."""
    page = seeded["context"].new_page()
    errors = watch(page)
    headers = {"Origin": server}
    english = {"title": "Lemon roast chicken", "lang": "en", "ingredients": [{"quantity": 1, "name": "whole chicken"}],
               "steps": [{"text": "Roast the chicken for an hour."}]}
    recipe = page.request.post(server + "/api/recipes", data=english, headers=headers).json()["id"]
    content = {"title": "Poulet rôti au citron", "ingredients": [{"group": "", "name": "poulet entier", "note": ""}],
               "steps": ["Faites rôtir le poulet une heure."]}
    assert page.request.put(server + f"/api/recipes/{recipe}/translation", data={"lang": "fr", "content": content}, headers=headers).ok
    show(page, server, f"/recettes/{recipe}")
    assert page.locator("h1.display").inner_text() == "Poulet rôti au citron"
    note = page.locator(".translation-note")
    assert LABELS["translation.from.recipe.en"] in note.inner_text()
    assert page.get_by_text("poulet entier").first.is_visible()
    assert serious_violations(page, axe_source) == []
    page.get_by_role("button", name=LABELS["recipe.actions"], exact=True).click()
    entries = page.get_by_role("menuitem").all_inner_texts()
    assert entries[:3] == [LABELS["translation.show.original"], LABELS["translation.edit"], LABELS["translation.redo"]]
    page.keyboard.press("Escape")
    # « Voir l'original » de la ligne : le texte anglais revient.
    note.get_by_role("button", name=LABELS["translation.show.original"]).click()
    page.get_by_role("heading", name="Lemon roast chicken").wait_for()
    page.locator(".translation-note").get_by_role("button", name=LABELS["translation.show.translation"]).click()
    page.get_by_role("heading", name="Poulet rôti au citron").wait_for()
    # Modifier la traduction à la main.
    page.get_by_role("button", name=LABELS["recipe.actions"], exact=True).click()
    page.get_by_role("menuitem", name=LABELS["translation.edit"]).click()
    sheet = page.get_by_role("dialog")
    sheet.get_by_role("textbox", name="Lemon roast chicken").fill("Poulet au citron")
    assert serious_violations(page, axe_source) == []
    sheet.get_by_role("button", name=LABELS["common.save"]).click()
    page.get_by_role("heading", name="Poulet au citron").wait_for()
    # L'original change : la traduction est à refaire.
    assert page.request.put(server + f"/api/recipes/{recipe}", data={**english, "title": "Lemon and thyme roast chicken"}, headers=headers).ok
    page.reload()
    page.locator(".translation-note--stale").wait_for()
    assert LABELS["translation.redo"] in page.locator(".translation-note--stale").inner_text()

    # Une recette anglaise sans traduction : rien à l'écran, l'action est au menu.
    other = page.request.post(server + "/api/recipes", data={**english, "title": "Pancakes"}, headers=headers).json()["id"]
    show(page, server, f"/recettes/{other}")
    assert page.locator(".translation-note").count() == 0
    page.get_by_role("button", name=LABELS["recipe.actions"], exact=True).click()
    assert page.get_by_role("menuitem").first.inner_text() == LABELS["translation.translate.fr"]
    page.keyboard.press("Escape")
    # Le formulaire montre la langue du texte.
    show(page, server, f"/recettes/{other}/modifier")
    language = page.get_by_role("radiogroup", name=LABELS["translation.lang.label"])
    assert language.get_by_role("radio", name=LABELS["translation.lang.en"]).get_attribute("aria-checked") == "true"
    assert not errors
    page.close()


def test_household_auto_translation_and_translate_all(server, seeded, axe_source):
    """Foyer : « Traduire automatiquement », désactivé d'office. Administration : « Tout
    traduire » simule d'abord, avec de simples comptes."""
    page = seeded["context"].new_page()
    errors = watch(page)
    show(page, server, f"/reglages/foyers/{seeded['ids']['household']}")
    switch = page.get_by_role("switch", name=LABELS["households.translation.auto"])
    assert switch.get_attribute("aria-checked") == "false"
    switch.click()
    page.locator('[data-focus-key="hh-auto-translate"][aria-checked="true"]').wait_for()
    page.locator('[data-focus-key="hh-auto-translate"]').click()
    page.locator('[data-focus-key="hh-auto-translate"][aria-checked="false"]').wait_for()

    show(page, server, "/reglages/comptes?onglet=reglages")
    page.locator("#a-translation summary").click()
    page.get_by_role("radio", name=LABELS["admin.translation.target.en"], exact=True).click()
    page.get_by_role("button", name=LABELS["admin.translation.simulate"], exact=True).click()
    page.locator("#a-translation .count-list").wait_for()
    rows = page.locator("#a-translation .count-row").all_inner_texts()
    assert any(row.startswith(LABELS["admin.translation.recipes"]) for row in rows)
    assert page.locator("#a-translation .count-head").count() == 0
    page.get_by_role("radio", name=LABELS["admin.translation.target.all"], exact=True).click()
    page.get_by_role("button", name=LABELS["admin.translation.simulate"], exact=True).click()
    page.locator("#a-translation .count-head").first.wait_for()
    assert page.locator("#a-translation .count-head").all_inner_texts() == [LABELS["admin.translation.to.en"], LABELS["admin.translation.to.fr"]]
    assert serious_violations(page, axe_source) == []
    assert not errors
    page.close()


def test_recipe_nutrition_card(server, seeded, axe_source):
    """Nutrition : masquée par défaut ; une fois affichée, la carte, les détails, le calcul et le choix d'un aliment."""
    page = seeded["context"].new_page()
    errors = watch(page)
    recipe = page.request.post(f"{server}/api/recipes", headers={"Origin": server}, data={
        "title": "Gratin d'essai",
        "ingredients": [{"quantity": 500, "unit": "g", "name": "potiron"}, {"quantity": 2, "unit": "", "name": "zorglub"}],
        "steps": [{"text": "Cuire."}],
    }).json()["id"]
    show(page, server, f"/recettes/{recipe}")
    assert page.locator(".nutrition-card").count() == 0
    show(page, server, "/reglages/modules")
    page.get_by_role("switch", name=LABELS["settings.modules.nutrition"]).click()
    page.wait_for_load_state("networkidle")
    try:
        show(page, server, f"/recettes/{recipe}")
        card = page.locator(".nutrition-card")
        card.get_by_text("≈", exact=False).wait_for()
        assert not serious_violations(page, axe_source)
        card.get_by_role("button", name=LABELS["nutrition.details"]).click()
        page.get_by_role("radio", name=LABELS["nutrition.mode.all"]).click()
        assert page.get_by_role("radio", name=LABELS["nutrition.mode.all"]).get_attribute("aria-checked") == "true"
        assert not serious_violations(page, axe_source)
        page.get_by_role("button", name=LABELS["nutrition.calc.open"]).click()
        page.get_by_role("button", name=LABELS["nutrition.calc.change"].replace("{name}", "zorglub")).click()
        page.locator("#n-search").fill("potiron")
        page.get_by_role("radio").first.wait_for()
        assert not serious_violations(page, axe_source)
        page.get_by_role("radio").first.click()
        # « 2 zorglub », sans unité : il faut le poids d'une pièce.
        page.locator("#n-piece").fill("300")
        with page.expect_response(lambda r: r.request.method == "PUT" and r.url.endswith("/nutrition/link")):
            page.get_by_role("button", name=LABELS["common.save"]).click()
        data = page.request.get(f"{server}/api/recipes/{recipe}/nutrition").json()
        assert data["counted"] == 2
        assert not errors
    finally:
        page.request.patch(f"{server}/api/me/settings", headers={"Origin": server}, data={"show_nutrition": False})
        page.close()


def test_recipe_print_sheet_and_page(server, seeded, axe_source):
    """Imprimer : menu ⋯, feuille de choix (notes absentes par défaut), page imprimée seule,
    au nombre de personnes affiché, avec les notes choisies, retirée en quittant la recette."""
    page = seeded["context"].new_page()
    errors = watch(page)
    recipe = page.request.post(f"{server}/api/recipes", headers={"Origin": server}, data={
        "title": "Tarte d'essai", "servings": 4,
        "ingredients": [{"quantity": 200, "unit": "g", "name": "farine"}, {"quantity": 3, "unit": "", "name": "pommes"}],
        "steps": [{"text": "Étaler la pâte."}, {"text": "Cuire 30 minutes.", "timer_minutes": 30}],
    }).json()["id"]
    page.request.patch(f"{server}/api/recipes/{recipe}/me", headers={"Origin": server}, data={"rating": 4, "comment": "Avec de la cannelle."})
    try:
        show(page, server, f"/recettes/{recipe}")
        # Fonction (et non expression) : Playwright appellerait la fonction renvoyée.
        page.evaluate("() => { window.print = () => { window.__printed = (window.__printed || 0) + 1; }; }")
        page.get_by_role("button", name=LABELS["recipe.servings.more"]).click()
        page.get_by_role("button", name=LABELS["recipe.actions"]).click()
        page.get_by_role("menuitem", name=LABELS["print.menu"]).click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_text(LABELS["print.servings"].replace("{n}", "5")).wait_for()
        notes = dialog.get_by_role("switch", name=LABELS["print.notes"])
        assert notes.get_attribute("aria-checked") == "false"
        # Pas de photo sur cette recette : pas d'interrupteur Photo.
        assert dialog.get_by_role("switch", name=LABELS["print.photo"]).count() == 0
        assert not serious_violations(page, axe_source)
        notes.click()
        dialog.get_by_role("button", name=LABELS["print.button"]).click()
        sheet = page.locator(".print-recipe")
        sheet.wait_for(state="attached")
        assert page.evaluate("window.__printed") == 1
        assert sheet.count() == 1 and not sheet.is_visible()
        page.emulate_media(media="print")
        assert sheet.is_visible() and not page.locator("#view").is_visible()
        text = sheet.inner_text()
        assert "Tarte d'essai" in text and "250 g" in text and "Avec de la cannelle." in text
        assert sheet.locator("ol li").count() == 2
        page.emulate_media(media="screen")
        page.evaluate("location.hash = '#/recettes'")
        sheet.wait_for(state="detached")
        assert not errors
    finally:
        page.close()


def test_recipe_season(server, seeded, axe_source):
    """De saison : pastille et feuille sur la carte, filtre « De saison », ligne sur la fiche.
    Les ingrédients sont pris dans le calendrier selon le mois en cours."""
    from datetime import date

    from app import seasons

    month = date.today().month
    fresh = [item["fr"] for item in seasons.produce().values() if month in item["months"]][:3]
    out = [item["fr"] for item in seasons.produce().values() if month not in item["months"]][:3]
    page = seeded["context"].new_page()
    errors = watch(page)

    def add(title, names):
        return page.request.post(f"{server}/api/recipes", headers={"Origin": server}, data={
            "title": title, "servings": 4, "ingredients": [{"name": name} for name in names]}).json()["id"]

    inside = add("Poêlée de saison d'essai", fresh)
    add("Poêlée hors saison d'essai", out)
    try:
        show(page, server, "/recettes")
        card = page.locator(".recipe-card", has_text="Poêlée de saison d'essai")
        assert card.locator(".chip--season").inner_text().strip() == LABELS["season.chip"]
        assert card.locator(".recipe-card__season").count() == 1
        assert page.locator(".recipe-card", has_text="Poêlée hors saison d'essai").locator(".chip--season").count() == 0
        page.locator(".search-row button").last.click()
        page.get_by_role("dialog").get_by_role("button", name=LABELS["recipes.filter.season"]).click()
        page.keyboard.press("Escape")
        page.locator(".recipe-card", has_text="Poêlée hors saison d'essai").wait_for(state="detached")
        assert page.locator(".recipe-card", has_text="Poêlée de saison d'essai").count() == 1
        assert not serious_violations(page, axe_source)
        show(page, server, f"/recettes/{inside}")
        line = page.locator(".season-line")
        assert fresh[0] in line.inner_text()
        assert not errors
    finally:
        page.close()


def test_planning_kcal(server, seeded, axe_source):
    """Calories prévues : rien sans le réglage ; avec, la valeur de chaque repas, le total du
    jour et sa feuille (repas libre non compté), sur téléphone puis sur ordinateur."""
    page = seeded["context"].new_page()
    errors = watch(page)

    def call(method, path, data=None):
        response = page.request.fetch(server + path, method=method, data=data, headers={"Origin": server})
        assert response.ok, (path, response.status, response.text())
        return response.json() if response.status != 204 else None

    show(page, server, "/semaine")
    today = page.evaluate("new Date().toLocaleDateString('sv-SE')")
    recipe = call("POST", "/api/recipes", {
        "title": "Velouté chiffré", "servings": 4, "nutrition": {"kcal": 200},
        "provenance": {"source": "https://recettes.example/veloute", "fields": {"nutrition": {"method": "page", "confidence": "high"}}},
    })["id"]
    household = seeded["ids"]["household"]
    meals = [
        call("POST", "/api/planning/meals", {"household_id": household, "day": today, "moment": "lunch", "recipe_id": recipe, "servings": 3})["id"],
        call("POST", "/api/planning/meals", {"household_id": household, "day": today, "moment": "dinner", "label": "Pique-nique"})["id"],
    ]
    def week():
        # Rechargée : la semaine lue avant les ajouts reste sinon en mémoire.
        show(page, server, "/semaine")
        page.reload()
        page.locator(".plan-day").first.wait_for()

    try:
        week()
        page.get_by_text("Pique-nique").first.wait_for()
        assert page.locator(".plan-kcal").count() == 0
        assert not serious_violations(page, axe_source)
        call("PATCH", "/api/me/settings", {"show_nutrition": True})
        week()
        page.get_by_text("≈ 200 kcal/pers.").first.wait_for()
        assert not serious_violations(page, axe_source)
        page.locator(".plan-kcal").first.click()
        sheet = page.locator("dialog.sheet")
        sheet.get_by_text("Pique-nique", exact=False).first.wait_for()
        assert "600" in sheet.locator("tfoot").text_content()
        assert not serious_violations(page, axe_source)
        page.keyboard.press("Escape")
        page.set_viewport_size({"width": 1280, "height": 900})
        page.locator(".week-kcal").first.click()
        sheet.locator("tfoot").wait_for()
        page.keyboard.press("Escape")
        assert not serious_violations(page, axe_source)
        assert not errors
    finally:
        page.set_viewport_size({"width": 393, "height": 852})
        for meal in meals:
            page.request.delete(f"{server}/api/planning/meals/{meal}", headers={"Origin": server})
        page.request.patch(f"{server}/api/me/settings", headers={"Origin": server}, data={"show_nutrition": False})
        page.close()


def test_recipes_lightest_first(server, seeded, axe_source):
    """Liste des recettes : calories par personne sur chaque recette et tri « Plus léger
    d'abord » seulement avec le réglage ; les recettes non comptées viennent à la fin."""
    page = seeded["context"].new_page()
    errors = watch(page)
    made = []

    def add(title, kcal=None):
        values = {"nutrition": {"kcal": kcal}, "provenance": {
            "source": "https://recettes.example/r", "fields": {"nutrition": {"method": "page", "confidence": "high"}},
        }} if kcal else {}
        response = page.request.post(f"{server}/api/recipes", headers={"Origin": server}, data={"title": title, "servings": 4, **values})
        made.append(response.json()["id"])

    try:
        add("Velouté léger", 150)
        add("Gratin copieux", 2900)
        add("Abricots nature")
        show(page, server, "/recettes")
        page.reload()
        page.get_by_text("Gratin copieux").wait_for()
        assert page.locator(".recipe-card__kcal").count() == 0
        page.locator(".filter-btn").click()
        assert page.locator("dialog.sheet").get_by_role("button", name="Plus léger d'abord").count() == 0
        page.keyboard.press("Escape")
        page.request.patch(f"{server}/api/me/settings", headers={"Origin": server}, data={"show_nutrition": True})
        show(page, server, "/recettes")
        page.reload()
        page.get_by_text("≈ 2 900 kcal/pers.").wait_for()
        page.locator(".filter-btn").click()
        page.locator("dialog.sheet").get_by_role("button", name="Plus léger d'abord").click()
        page.keyboard.press("Escape")
        page.get_by_text("Calories non comptées", exact=False).wait_for()
        titles = page.locator(".recipe-card__title").all_text_contents()
        assert titles.index("Velouté léger") < titles.index("Gratin copieux") < titles.index("Abricots nature")
        assert page.get_by_role("button", name="Plus léger d'abord", exact=False).count() >= 1
        assert not serious_violations(page, axe_source)
        assert not errors
    finally:
        for recipe in made:
            page.request.delete(f"{server}/api/recipes/{recipe}", headers={"Origin": server})
        page.request.patch(f"{server}/api/me/settings", headers={"Origin": server}, data={"show_nutrition": False})
        page.close()


def test_home_add_menu_and_nothing_to_report(server, seeded, axe_source):
    """Accueil : les tuiles d'action deviennent le menu « Ajouter », les tuiles vides la carte
    « Rien à signaler » ; sur ordinateur, les tuiles se rangent en colonnes."""
    page = seeded["context"].new_page()
    errors = watch(page)

    def call(method, path, data=None):
        response = page.request.fetch(server + path, method=method, data=data, headers={"Origin": server})
        assert response.ok, (path, response.status, response.text())
        return response.json()

    tiles = [{"id": tile, "width": "half", "content": ""} for tile in ("add_recipe", "scan_product", "add_bottle")]
    tiles += [{"id": "favorites", "width": "full", "content": "3"}, {"id": "recent", "width": "full", "content": "3"}]
    call("PUT", "/api/me/tiles", {"tiles": tiles})
    try:
        show(page, server, "/")
        page.locator(".tiles").wait_for()
        # Aucune tuile d'action dans la grille ; le menu les propose dans l'ordre des tuiles.
        assert page.locator(".tiles a[href='#/recettes/ajouter']").count() == 0
        add = page.get_by_role("button", name=LABELS["home.add"], exact=True)
        add.click()
        entries = page.locator(".action-menu [role=menuitem]")
        assert entries.all_text_contents() == [LABELS["recipes.add"], LABELS["stock.scan.title"], LABELS["cellar.add"]]
        assert serious_violations(page, axe_source) == []
        page.keyboard.press("Escape")
        assert add.get_attribute("aria-expanded") == "false"
        # Favorites vides : nommées dans « Rien à signaler » ; récentes (une recette ajoutée) : une carte.
        calm = page.get_by_role("region", name=LABELS["home.calm"])
        assert calm.locator(".home-calm__item").all_text_contents() == [LABELS["home.tile.favorites"]]
        assert page.get_by_role("region", name=LABELS["home.tile.recent"]).count() == 1
        assert page.get_by_role("region", name=LABELS["home.tile.favorites"]).count() == 0
        # Ordinateur : le libellé « Ajouter » est visible, les tuiles sont en colonnes.
        page.set_viewport_size({"width": 1440, "height": 900})
        assert page.locator(".home-add__label").is_visible()
        assert page.evaluate("getComputedStyle(document.querySelector('.tiles')).columnCount") == "2"
        assert not errors
    finally:
        call("DELETE", "/api/me/tiles")
        page.close()


def test_cellar_complete_imported_entries(server, seeded, axe_source):
    """Fiche venue d'un tableur : filtre « À compléter », bandeau, puis la file (Passer, fin)."""
    page = seeded["context"].new_page()
    errors = watch(page)
    household = seeded["ids"]["household"]

    def call(method, path, data=None, **extra):
        response = page.request.fetch(server + path, method=method, data=data, headers={"Origin": server, **extra.pop("headers", {})}, **extra)
        assert response.ok, (path, response.status, response.text())
        return response.json() if response.text() else None

    found = call("POST", "/api/cellar/import/read", data="Nom;Quantité\nCuvée du Tableur;2\n", headers={"Content-Type": "text/csv"})
    created = call("POST", "/api/cellar/import", {
        "household_id": household, "rows": found["rows"], "lines": found["lines"], "mapping": found["mapping"],
        "default_type": "wine", "place_id": seeded["ids"]["place"],
    })["item_ids"][0]
    # Recherche en ligne simulée : aucun site n'est appelé.
    page.route("**/api/cellar/lookup", lambda route: route.fulfill(json={"query": "Cuvée du Tableur", "results": [], "errors": {}}))
    try:
        show(page, server, f"/cave?foyer={household}&filtre=completer")
        band = page.locator(".complete-band")
        band.wait_for()
        assert page.locator(".cellar-row").count() == 1
        band.get_by_role("link", name=LABELS["cellar.todo.start"]).click()
        page.locator(".complete-item").wait_for()
        assert page.locator("#complete-position").text_content() == "Fiche 1 sur 1"
        assert page.locator(".complete-item__name").text_content() == "Cuvée du Tableur"
        assert serious_violations(page, axe_source) == []
        page.get_by_role("button", name=LABELS["cellar.todo.skip"]).click()
        page.get_by_role("heading", name=LABELS["cellar.todo.end.title"]).wait_for()
        assert "1 passée" in page.locator(".complete-run").text_content()
        assert not errors
    finally:
        call("DELETE", f"/api/cellar/items/{created}")
        page.close()
