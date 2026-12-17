"""Import de recettes : lecture schema.org, texte collé, garde réseau, API.

Toutes les pages et recettes sont inventées ; aucun appel réseau réel.
"""

import io
import json

import httpx
import pytest
from PIL import Image

from app import importer

SITE = "https://cuisine.example"

RECIPE = {
    "@context": "https://schema.org",
    "@type": "Recipe",
    "name": "Clafoutis d'essai aux cerises : la meilleure recette",
    "recipeYield": ["6", "6 parts"],
    "recipeCategory": "Dessert",
    "prepTime": "PT15M",
    "cookTime": "PT40M",
    "totalTime": "PT1H15M",
    "image": [{"@type": "ImageObject", "url": "/img/clafoutis.png"}],
    "recipeIngredient": [
        "500 g de cerises",
        "3 oeufs",
        "1 c. à soupe Sucre(s) vanillé(s)",
        "2 pincée(s) Sel",
        "Kirsch",
    ],
    "recipeInstructions": [
        {"@type": "HowToSection", "name": "Pâte", "itemListElement": [
            {"@type": "HowToStep", "text": "Battre les oeufs &amp; le sucre."},
            {"@type": "HowToStep", "text": "Laisser reposer 1 heure et demie."},
        ]},
        {"@type": "HowToStep", "text": "Cuire 40 min à 180 °C."},
    ],
}


def page(recipe=RECIPE, wrap=lambda r: r, extra=""):
    data = json.dumps(wrap(recipe), ensure_ascii=False)
    return f"""<!doctype html><html><head><title>x</title>
    <meta property="og:image" content="{SITE}/og.png">
    <script type="application/ld+json">{{"@type": "WebSite", "name": "Essai"}}</script>
    <script type="application/ld+json">{data}</script>{extra}</head><body></body></html>"""


def png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 30, 40)).save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture
def web(monkeypatch):
    """Faux internet : chaque adresse renvoie la réponse rangée dans `routes`."""
    routes: dict[str, httpx.Response] = {}
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if str(request.url) in routes:
            return routes[str(request.url)]
        return httpx.Response(404)

    monkeypatch.setattr(importer, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(importer, "_resolve", lambda host, port: ["10.0.0.8"] if host.endswith(".lan") else ["93.184.215.14"])
    routes["seen"] = seen
    return routes


def html_response(text: str) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=text.encode())


# --- Lecture des données de la page.


def test_reads_schema_org_recipe():
    draft = importer.from_html(page(), f"{SITE}/clafoutis#avis")
    assert draft["title"] == "Clafoutis d'essai aux cerises"
    assert draft["servings"] == 6
    assert draft["category"] == "dessert"
    assert (draft["prep_minutes"], draft["cook_minutes"], draft["rest_minutes"]) == (15, 40, 20)
    assert draft["source"] == f"{SITE}/clafoutis"
    assert draft["image_url"] == f"{SITE}/img/clafoutis.png"
    assert [s["text"] for s in draft["steps"]] == ["Battre les oeufs & le sucre.", "Laisser reposer 1 heure et demie.", "Cuire 40 min à 180 °C."]
    assert [s["timer_minutes"] for s in draft["steps"]] == [None, 90, 40]
    names = [(i["quantity"], i["unit"], i["name"], i["doubt"]) for i in draft["ingredients"]]
    assert names == [
        (500, "g", "cerises", False),
        (3, "", "oeufs", False),
        (1, "tbsp", "sucre vanillé", False),
        (2, "pinch", "sel", False),
        (None, "", "kirsch", True),
    ]
    assert draft["ingredients"][4]["raw"] == "Kirsch"
    provenance = draft["provenance"]
    assert provenance["title"] == {"method": "page", "confidence": "high"}
    assert provenance["category"] == {"method": "page", "confidence": "medium"}
    assert provenance["rest_minutes"] == {"method": "derived", "confidence": "low"}
    assert provenance["ingredients"]["confidence"] == "medium"  # un ingrédient à vérifier
    assert draft["warnings"] == []


@pytest.mark.parametrize(
    "wrap",
    [
        lambda r: [{"@type": "Organization"}, r],
        lambda r: {"@context": "https://schema.org", "@graph": [{"@type": "WebPage"}, r]},
        lambda r: {"@type": "WebPage", "mainEntity": r},
        lambda r: {**r, "@type": ["Recipe", "NewsArticle"]},
    ],
)
def test_finds_recipe_in_any_shape(wrap):
    assert importer.from_html(page(wrap=wrap), SITE)["title"] == "Clafoutis d'essai aux cerises"


def test_category_from_keywords_and_missing_yield():
    recipe = {**RECIPE, "recipeCategory": "Gâteaux", "keywords": "cerise, desserts de saison", "recipeYield": None}
    draft = importer.from_html(page(recipe), SITE)
    assert draft["category"] == "dessert"
    assert draft["provenance"]["category"] == {"method": "derived", "confidence": "low"}
    assert draft["servings"] is None and draft["warnings"] == ["servings"]


def test_text_instructions_and_og_image():
    recipe = {**RECIPE, "image": None, "recipeInstructions": "1. Mélanger.<br>2. Cuire 25 minutes."}
    draft = importer.from_html(page(recipe), SITE)
    assert [s["text"] for s in draft["steps"]] == ["Mélanger.", "Cuire 25 minutes."]
    assert draft["image_url"] == f"{SITE}/og.png"


def test_page_without_recipe():
    with pytest.raises(importer.ImportFailed, match="copier-coller"):
        importer.from_html("<html><body>Bonjour</body></html>", SITE)
    with pytest.raises(importer.ImportFailed, match="incomplète"):
        importer.from_html(page({"@type": "Recipe", "name": "Vide"}), SITE)


# Page inventée sans JSON-LD, en microdonnées schema.org : lue par le repli recipe-scrapers.
MICRODATA = """<!doctype html><html><head><title>Tarte d'essai</title></head><body>
<article itemscope itemtype="https://schema.org/Recipe">
  <h1 itemprop="name">Tarte d'essai aux poireaux</h1>
  <span itemprop="recipeYield">4 personnes</span>
  <meta itemprop="prepTime" content="PT20M"><meta itemprop="cookTime" content="PT35M">
  <img itemprop="image" src="https://cuisine.example/img/tarte.png" alt="">
  <ul><li itemprop="recipeIngredient">3 poireaux</li><li itemprop="recipeIngredient">20 cl de crème</li>
  <li itemprop="recipeIngredient">1 pâte brisée</li></ul>
  <ol><li itemprop="recipeInstructions">Émincer les poireaux et les faire fondre 10 min.</li>
  <li itemprop="recipeInstructions">Garnir la pâte et cuire 35 min à 200 °C.</li></ol>
</article></body></html>"""


def test_fallback_reads_microdata(monkeypatch):
    # Le repli ne touche jamais au réseau : il lit la page déjà téléchargée.
    def no_network(*args, **kwargs):
        raise AssertionError("appel réseau inattendu")

    monkeypatch.setattr("socket.socket.connect", no_network)
    draft = importer.from_html(MICRODATA, SITE + "/tarte")
    assert draft["title"] == "Tarte d'essai aux poireaux"
    assert draft["servings"] == 4
    assert (draft["prep_minutes"], draft["cook_minutes"]) == (20, 35)
    assert [i["name"] for i in draft["ingredients"]] == ["poireaux", "crème", "pâte brisée"]
    assert [s["timer_minutes"] for s in draft["steps"]] == [10, 35]
    assert draft["image_url"] == "https://cuisine.example/img/tarte.png"
    assert draft["origin"] == {"kind": "url", "site": "cuisine.example", "reader": "recipe-scrapers"}
    # Lu par un lecteur de secours : confiance moyenne, la page reste la provenance.
    assert draft["provenance"]["title"] == {"method": "page", "confidence": "medium"}
    assert draft["provenance"]["source"] == {"method": "page", "confidence": "high"}


def test_fallback_after_incomplete_json_ld():
    incomplete = MICRODATA.replace("<body>", '<body><script type="application/ld+json">{"@type": "Recipe", "name": "Vide"}</script>')
    draft = importer.from_html(incomplete, SITE)
    assert draft["origin"]["reader"] == "recipe-scrapers"
    assert len(draft["ingredients"]) == 3


def test_complete_json_ld_does_not_use_fallback(monkeypatch):
    monkeypatch.setattr(importer, "_scraped", lambda *args: pytest.fail("repli inutile"))
    draft = importer.from_html(page(), SITE)
    assert "reader" not in draft["origin"]
    assert draft["provenance"]["title"]["confidence"] == "high"


def test_name_first_ingredient_lines():
    # « Nom - quantité unité » (Cookomix) : la quantité est lue après le tiret.
    item = importer.ingredient("Farine d'essai - 250 grammes")
    assert (item["quantity"], item["unit"], item["name"], item["doubt"]) == (250.0, "g", "farine d'essai", False)
    assert item["raw"] == "Farine d'essai - 250 grammes"
    assert importer.ingredient("Oeufs - 3 ")["quantity"] == 3.0
    # Un tiret sans quantité derrière ne change rien.
    assert importer.ingredient("Sel - poivre")["name"] == "sel - poivre"


def test_cookomix_grouped_steps_and_title():
    recipe = {**RECIPE, "name": "Velouté d'essai au thermomix", "recipeInstructions": [
        {"@type": "HowToStep", "name": "Ajout d'ingrédient", "text": "Mettre les légumes."},
        {"@type": "HowToStep", "name": "Ajout du couvercle", "text": "Ajoutez le couvercle"},
        {"@type": "HowToStep", "name": "Programmation du Thermomix", "text": "Mixer 10 sec/vitesse 5."},
    ]}
    steps = (
        '<section class="cx-fiche__etapes"><ol>'
        '<li class="cx-fiche__etape"><span class="cx-fiche__numero" aria-hidden="true">1</span><div>Mettre les légumes et mixer '
        '<span><b>10 sec</b>/<b><svg aria-hidden="true" viewBox="0 0 1 1"><path d="M0 0"/></svg></b>/<b>vitesse 5</b></span>.</div></li>'
        '<li class="cx-fiche__etape"><span class="cx-fiche__numero" aria-hidden="true">2</span><div>Cuire <span><b>20 min</b>/<b>100°C</b>/<b>vitesse 1</b></span>.</div></li>'
        "</ol></section>"
    )
    draft = importer.from_html(page(recipe, extra="").replace("<body></body>", f"<body>{steps}</body>"), "https://www.cookomix.com/recettes/veloute-d-essai-thermomix/")
    assert draft["title"] == "Velouté d'essai"
    assert [s["text"] for s in draft["steps"]] == ["Mettre les légumes et mixer 10 sec/vitesse 5.", "Cuire 20 min/100°C/vitesse 1."]
    assert draft["steps"][1]["timer_minutes"] == 20
    # Sans les étapes de la page, celles du JSON-LD restent.
    draft = importer.from_html(page(recipe), "https://www.cookomix.com/recettes/veloute-d-essai-thermomix/")
    assert len(draft["steps"]) == 3
    # Ailleurs, la même page ne change pas.
    other = importer.from_html(page(recipe).replace("<body></body>", f"<body>{steps}</body>"), SITE)
    assert other["title"] == "Velouté d'essai au thermomix" and len(other["steps"]) == 3


def test_fallback_keeps_first_error():
    # Repli sans résultat : l'erreur expliquée reste celle de la lecture d'origine.
    with pytest.raises(importer.ImportFailed) as error:
        importer.from_html(page({"@type": "Recipe", "name": "Vide"}), SITE)
    assert error.value.code == "incomplete"
    broken = MICRODATA.replace('itemprop="recipeIngredient"', "").replace('itemprop="recipeInstructions"', "")
    with pytest.raises(importer.ImportFailed) as error:
        importer.from_html(broken, SITE)
    assert error.value.code == "no_recipe"


def test_lenient_json():
    broken = page(extra='<script type="application/ld+json">{"@type": "Recipe", "name": "Autre", "recipeIngredient": ["1 pomme",],}</script>')
    assert importer.from_html(broken, SITE)["title"] == "Clafoutis d'essai aux cerises"
    only = '<script type="application/ld+json">{"@type": "Recipe", "name": "Tarte", "recipeIngredient": ["1 pomme",],}</script>'
    assert importer.from_html(only, SITE)["title"] == "Tarte"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Cuire 10 min.", [10]),
        ("1 h 30 au four", [90]),
        ("1h15", [75]),
        ("2 heures et demie", [150]),
        ("une heure et quart", []),
        ("pendant une demi-heure", [30]),
        ("mariner 12 à 24 heures", [720]),
        ("4 à 5 minutes", [4]),
        ("180 °C, 6 personnes", []),
    ],
)
def test_durations(text, expected):
    assert importer.durations(text) == expected


def test_iso_minutes_and_title():
    assert importer.iso_minutes("PT1H30M") == 90
    assert importer.iso_minutes("P0DT0H0M") is None
    assert importer.iso_minutes("30 min") is None
    assert importer.title_of("Gratin d'essai : recette facile : la meilleure recette") == "Gratin d'essai"


# --- Texte collé.

PASTED = """Gâteau d'essai au yaourt

Pour 6 personnes
Préparation : 10 min
Cuisson : 35 min

Ingrédients
- 1 pot de yaourt nature
- 3 oeufs
Pour le glaçage :
- 100 g de sucre glace
- sel

Préparation
Étape 1
Préchauffer le four à 180 °C.
Étape 2
Mélanger le yaourt
et les oeufs.
3. Cuire 35 minutes.
"""


def test_reads_pasted_text():
    draft = importer.from_text(PASTED)
    assert draft["title"] == "Gâteau d'essai au yaourt"
    assert (draft["servings"], draft["prep_minutes"], draft["cook_minutes"]) == (6, 10, 35)
    assert [s["text"] for s in draft["steps"]] == ["Préchauffer le four à 180 °C.", "Mélanger le yaourt et les oeufs.", "Cuire 35 minutes."]
    assert draft["steps"][2]["timer_minutes"] == 35
    assert [(i["group"], i["name"]) for i in draft["ingredients"]] == [
        ("", "yaourt nature"), ("", "oeufs"), ("Pour le glaçage", "sucre glace"), ("Pour le glaçage", "sel"),
    ]
    assert draft["ingredients"][0]["unit"] == "jar"
    assert not any(i["doubt"] for i in draft["ingredients"])
    assert draft["provenance"]["steps"] == {"method": "text", "confidence": "high"}
    assert draft["origin"] == {"kind": "text"}


ENGLISH = """Test banana bread
Serves 8
Prep time: 15 mins
Cook time: 1 hour 10 minutes

Ingredients
3 ripe bananas
2 cups flour
1 tsp baking soda
For the topping:
1 heaped tbsp brown sugar

Method
1. Preheat the oven to 180 °C.
2. Mash the bananas, mix and bake for 1 hr.
"""


def test_reads_pasted_english_text():
    draft = importer.from_text(ENGLISH)
    assert draft["title"] == "Test banana bread"
    assert (draft["servings"], draft["prep_minutes"], draft["cook_minutes"]) == (8, 15, 70)
    assert [(i["group"], i["quantity"], i["unit"], i["name"]) for i in draft["ingredients"]] == [
        ("", 3, "", "ripe bananas"), ("", 2, "cup", "flour"), ("", 1, "tsp", "baking soda"), ("For the topping", 1, "tbsp", "brown sugar"),
    ]
    assert [s["timer_minutes"] for s in draft["steps"]] == [None, 60]
    assert draft["provenance"]["steps"]["confidence"] == "high"


@pytest.mark.parametrize("text, expected", [("Serves 6", 6), ("Servings: 4", 4), ("Makes 12", 12), ("Yield: 2", 2), ("for 4 people", 4)])
def test_english_servings(text, expected):
    draft = importer.from_text(f"Test\n{text}\n\nIngredients\n1 egg\n\nMethod\nBeat the egg.\n")
    assert draft["servings"] == expected


def test_english_durations():
    assert importer.durations("bake for 45 mins") == [45]
    assert importer.durations("2 hours") == [120]
    assert importer.durations("rest for half an hour") == [30]


def test_pasted_text_without_headers_is_low_confidence():
    draft = importer.from_text("Salade d'essai\n200 g de tomates\n1 oignon\nCouper les tomates et l'oignon en dés.\n")
    assert draft["title"] == "Salade d'essai"
    assert [i["name"] for i in draft["ingredients"]] == ["tomates", "oignon"]
    assert [s["text"] for s in draft["steps"]] == ["Couper les tomates et l'oignon en dés."]
    assert draft["provenance"]["ingredients"]["confidence"] == "low"
    assert draft["warnings"] == ["servings"]


def test_pasted_text_errors():
    with pytest.raises(importer.ImportFailed):
        importer.from_text("  \n ")
    with pytest.raises(importer.ImportFailed, match="intertitres"):
        importer.from_text("Juste un titre")


# --- Garde réseau.


@pytest.mark.parametrize(
    "url",
    ["ftp://cuisine.example/x", "cuisine.example/recette", "https://cuisine.example:8443/x", "http://box.lan/admin", "javascript:alert(1)"],
)
def test_check_url_refuses(web, url):
    with pytest.raises(importer.ImportFailed):
        importer.check_url(url)


@pytest.mark.parametrize("address", ["127.0.0.1", "192.168.1.10", "::1", "169.254.169.254", "fd00::1"])
def test_check_url_refuses_private_addresses(monkeypatch, address):
    monkeypatch.setattr(importer, "_resolve", lambda host, port: [address])
    with pytest.raises(importer.ImportFailed, match="publics"):
        importer.check_url("https://cuisine.example/")


def test_fetch_follows_checked_redirects(web):
    web[f"{SITE}/court"] = httpx.Response(301, headers={"location": "/clafoutis"})
    web[f"{SITE}/clafoutis"] = html_response(page())
    draft = importer.from_url(f"{SITE}/court")
    assert draft["source"] == f"{SITE}/clafoutis"
    web[f"{SITE}/piege"] = httpx.Response(302, headers={"location": "http://box.lan/admin"})
    with pytest.raises(importer.ImportFailed, match="publics"):
        importer.from_url(f"{SITE}/piege")
    assert "http://box.lan/admin" not in web["seen"]


def test_fetch_errors(web, monkeypatch):
    web[f"{SITE}/refus"] = httpx.Response(403)
    with pytest.raises(importer.ImportFailed, match="refuse"):
        importer.from_url(f"{SITE}/refus")
    with pytest.raises(importer.ImportFailed, match="404"):
        importer.from_url(f"{SITE}/absente")
    web[f"{SITE}/image"] = httpx.Response(200, headers={"content-type": "image/png"}, content=png())
    with pytest.raises(importer.ImportFailed, match="page web"):
        importer.from_url(f"{SITE}/image")
    monkeypatch.setattr(importer, "MAX_PAGE_BYTES", 100)
    web[f"{SITE}/lourde"] = html_response(page())
    with pytest.raises(importer.ImportFailed, match="lourde"):
        importer.from_url(f"{SITE}/lourde")
    web[f"{SITE}/boucle"] = httpx.Response(302, headers={"location": f"{SITE}/boucle"})
    with pytest.raises(importer.ImportFailed, match="trop d'adresses"):
        importer.from_url(f"{SITE}/boucle")


# --- API.


def test_import_url_api(logged_client, web):
    web[f"{SITE}/clafoutis"] = html_response(page())
    web[f"{SITE}/img/clafoutis.png"] = httpx.Response(200, headers={"content-type": "image/png"}, content=png())
    response = logged_client.post("/api/import/url", json={"url": f"{SITE}/clafoutis"})
    assert response.status_code == 200
    draft = response.json()
    assert draft["title"] == "Clafoutis d'essai aux cerises"
    assert draft["photo_id"] and draft["provenance"]["photo"]["method"] == "page"
    assert draft["provenance_source"] == f"{SITE}/clafoutis"
    assert draft["duplicate"] is None
    assert logged_client.get(f"/api/photos/{draft['photo_id']}").status_code == 200

    # Enregistrement : provenance des champs laissés tels quels.
    fields = {k: v for k, v in draft["provenance"].items() if k != "servings"}
    body = {
        "title": draft["title"],
        "servings": 8,
        "category": draft["category"],
        "source": draft["source"],
        "photo_id": draft["photo_id"],
        "ingredients": [{k: i[k] for k in ("group", "quantity", "quantity_max", "unit", "name", "note")} for i in draft["ingredients"]],
        "steps": [{"text": s["text"], "timer_minutes": s["timer_minutes"]} for s in draft["steps"]],
        "provenance": {"source": draft["provenance_source"], "fields": fields},
    }
    created = logged_client.post("/api/recipes", json=body)
    assert created.status_code == 201
    recipe = created.json()
    assert recipe["provenance"]["title"]["source"] == f"{SITE}/clafoutis"
    assert recipe["provenance"]["title"]["imported_at"].endswith("Z")
    assert "servings" not in recipe["provenance"]

    # Même page une seconde fois : la recette existante est signalée.
    web[f"{SITE}/clafoutis/"] = html_response(page())
    again = logged_client.post("/api/import/url", json={"url": f"{SITE}/clafoutis/"}).json()
    assert again["duplicate"] == {"id": recipe["id"], "title": draft["title"]}

    # Modifier un champ efface sa provenance, et seulement la sienne.
    body.pop("provenance")
    body["title"] = "Clafoutis de mamie"
    updated = logged_client.put(f"/api/recipes/{recipe['id']}", json=body).json()
    assert "title" not in updated["provenance"]
    assert updated["provenance"]["ingredients"]["method"] == "page"
    assert logged_client.get(f"/api/recipes/{recipe['id']}").json()["provenance"] == updated["provenance"]

    recent = logged_client.get("/api/import/recent").json()["items"]
    assert [(r["id"], r["source"]) for r in recent] == [(recipe["id"], f"{SITE}/clafoutis")]


def test_import_url_api_errors(logged_client, web):
    web[f"{SITE}/vide"] = html_response("<html><body>rien</body></html>")
    response = logged_client.post("/api/import/url", json={"url": f"{SITE}/vide"})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "no_recipe"
    assert "copier-coller" in response.json()["detail"]["message"]
    assert logged_client.post("/api/import/url", json={"url": "http://box.lan/"}).json()["detail"]["code"] == "private"
    assert logged_client.post("/api/import/url", json={}).status_code == 422


def test_import_url_api_without_photo(logged_client, web):
    web[f"{SITE}/clafoutis"] = html_response(page())
    web[f"{SITE}/img/clafoutis.png"] = httpx.Response(200, headers={"content-type": "image/png"}, content=b"pas une image")
    draft = logged_client.post("/api/import/url", json={"url": f"{SITE}/clafoutis"}).json()
    assert draft["photo_id"] is None and "photo" in draft["warnings"]
    assert "photo" not in draft["provenance"]


def test_import_text_api(logged_client):
    draft = logged_client.post("/api/import/text", json={"text": PASTED}).json()
    assert draft["title"] == "Gâteau d'essai au yaourt"
    assert draft["provenance_source"] == "paste"
    assert draft["duplicate"] is None
    logged_client.post("/api/recipes", json={"title": "gateau d'essai au YAOURT"})
    again = logged_client.post("/api/import/text", json={"text": PASTED}).json()
    assert again["duplicate"]["title"] == "gateau d'essai au YAOURT"
    assert logged_client.post("/api/import/text", json={"text": "Titre seul"}).status_code == 422


def test_provenance_is_validated(logged_client):
    def create(fields, source="paste"):
        return logged_client.post("/api/recipes", json={"title": "Essai", "provenance": {"source": source, "fields": fields}})

    assert create({"title": {"method": "page", "confidence": "high"}}).status_code == 201
    assert create({"couleur": {"method": "page", "confidence": "high"}}).status_code == 422
    assert create({"title": {"method": "magie", "confidence": "high"}}).status_code == 422
    assert create({}, source="").status_code == 422


def test_import_requires_login(client):
    assert client.post("/api/import/text", json={"text": PASTED}).status_code == 401
    assert client.get("/api/import/recent").status_code == 401


def test_cocktail_page():
    """Fiche de cocktail inventée, comme celles de cocktail.fr : un verre, des centilitres, une fourchette,
    des ingrédients sans quantité qu'il est normal de laisser ainsi."""
    recipe = {
        "@context": "https://schema.org", "@type": "Recipe", "name": "Mojito d'essai", "recipeYield": "1",
        "recipeCategory": "Cocktail Classique", "prepTime": "PT4M",
        "recipeIngredient": ["entre 5 et 7 cl de rhum blanc (marque au choix)", "6 à 7 feuilles de menthe fraîche", "1/2 citron vert",
                             "de l’eau gazeuse", "2 cuillères à café de sucre roux", "des glaçons", "3 traits d’angostura"],
        "recipeInstructions": [{"@type": "HowToStep", "text": "Écraser le citron et le sucre."}, {"@type": "HowToStep", "text": "Ajouter le reste."}],
    }
    draft = importer.from_html(page(recipe), "https://www.cocktail.fr/recettes/mojito-d-essai/")
    assert draft["servings"] == 1 and draft["category"] == "drink" and draft["prep_minutes"] == 4
    lines = [(i["quantity"], i["quantity_max"], i["unit"], i["name"], i["doubt"]) for i in draft["ingredients"]]
    assert lines[0] == (5, 7, "cl", "rhum blanc", False)
    assert lines[3] == (None, None, "", "eau gazeuse", False)
    assert lines[5] == (None, None, "", "glaçons", False)
    assert lines[6][:3] == (3, None, "dash")
    assert draft["provenance"]["ingredients"]["confidence"] == "high"


def test_1001cocktails_page():
    """Fiche inventée au format de 1001cocktails : temps à zéro et image du site écartés, boisson d'office."""
    recipe = {
        "@context": "https://schema.org", "@type": "Recipe", "name": "Cocktail d'essai", "recipeYield": "1 personne", "recipeCategory": "",
        "prepTime": "PT0M", "cookTime": "PT0M", "totalTime": "PT0M",
        "image": ["https://www.1001cocktails.com/wp-content/themes/1001cocktails/static/1001-cocktails-richcard.jpg"],
        "recipeIngredient": ["4 cl de gin", "eau gazeuse"],
        "recipeInstructions": [{"@type": "HowToStep", "text": "Réaliser la recette directement dans le verre."}],
    }
    url = "https://www.1001cocktails.com/recettes/recette_cocktail-d-essai_1.aspx"
    draft = importer.from_html(page(recipe).replace(f'<meta property="og:image" content="{SITE}/og.png">', ""), url)
    assert draft["servings"] == 1 and draft["category"] == "drink"
    assert (draft["prep_minutes"], draft["cook_minutes"], draft["rest_minutes"]) == (None, None, None)
    assert "prep_minutes" not in draft["provenance"] and draft["image_url"] is None
    # Une vraie photo est gardée.
    recipe["image"] = ["https://www.1001cocktails.com/wp-content/uploads/2018/06/essai.jpg"]
    assert importer.from_html(page(recipe), url)["image_url"].endswith("/essai.jpg")
