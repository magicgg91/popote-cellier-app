"""Recherche de recettes sur les sites sources : lecture des pages de résultats, recherche
sur plusieurs sites, miniatures, API.

Toutes les pages de résultats sont inventées, réduites aux balises que lit Popote ; aucun
appel réseau réel.
"""

import io
import json

import httpx
import pytest
from PIL import Image

from app import importer, recipe_search

MARMITON = "https://www.marmiton.org/recettes/recherche.aspx?aqt=tarte+aux+pommes"
G750 = "https://www.750g.com/recherche/?q=tarte+aux+pommes"
CUISINEAZ = "https://www.cuisineaz.com/recettes/recherche_terme.aspx?recherche=tarte-aux-pommes"


def marmiton_page(*items):
    listed = {"@context": "https://schema.org", "@graph": [{"@type": "ItemList", "itemListElement": [
        {"@type": "ListItem", "url": f"https://www.marmiton.org/recettes/recette_{slug}_{n}.aspx", "name": title,
         "image": f"https://assets.afcdn.com/recipe/{n}.webp"} for slug, n, title, *_ in items]}]}
    cards = "".join(
        f'<li class="search-list__item"><div class="card-content"><a href="/recettes/recette_{slug}_{n}.aspx" target="_self" '
        f'class="card-content__title line-clamp"> {title} </a><div class="rating"><div class="rating__rating"> {rating}/5 </div>'
        f'<div class="rating__nbreviews"> {votes} avis </div></div></div></li>'
        for slug, n, title, rating, votes in items
    )
    return f'<html><head><script type="application/ld+json">{json.dumps(listed)}</script></head><body><ul>{cards}</ul></body></html>'


def g750_page(*items):
    cards = "".join(
        f'<article class="news-card news-card-row"><figure><img class="thumb-img" src="https://static.750g.com/images/{n}.jpg" alt=""></figure>'
        f'<div class="news-card-title"><a href="https://www.750g.com/{slug}-r{n}.htm" class="news-card-link" aria-label="{title}">{title}</a></div>'
        f'<div class="rating"><span class="rating-votes">({votes} notes)</span></div></article>'
        for slug, n, title, votes in items
    )
    return f"<html><body>{cards}</body></html>"


def cuisineaz_page(*items):
    cards = "".join(
        f'<article id="result" class="tile searchResult"><div class="tile_thumbnail"><img alt="" src="https://img.cuisineaz.com/{n}.jpg"></div>'
        f'<h2 class="search_tile_title"><a href="/recettes/{slug}-{n}.aspx">Recette : {title}</a></h2>'
        f'<div class="cazStars"><span class="value">{rating}/5</span> <span class="count">({votes} votes)</span></div>'
        f'<div class="information_container" title="Temps de préparation"><p> {prep} </p></div>'
        f'<div class="information_container" title="Temps de cuisson"><p> {cook} </p></div></article>'
        for slug, n, title, rating, votes, prep, cook in items
    )
    return f"<html><body>{cards}</body></html>"


PTITCHEF = "https://www.ptitchef.com/index.php?obj=feed&action=list&q=tarte+aux+pommes"
COOKOMIX = "https://www.cookomix.com/recherche/?q=tarte+aux+pommes"
COCKTAILFR = "https://www.cocktail.fr/?s=tarte+aux+pommes&type=recettes"
COCKTAILS1001 = "https://www.1001cocktails.com/recettes/recherche.aspx?aqt=tarte+aux+pommes"


def ptitchef_page(*items):
    listed = {"@context": "https://schema.org", "@type": ["ItemList", "CollectionPage"], "itemListElement": [
        {"@type": "ListItem", "position": i, "item": {"@type": "Recipe", "@id": f"https://www.ptitchef.com/recettes/{kind}/{slug}-fid-{n}#recipe",
         "url": f"https://www.ptitchef.com/recettes/{kind}/{slug}-fid-{n}", "name": title, "image": f"https://www.ptitchef.com/imgupl/feed-data/{n}.webp",
         "aggregateRating": {"@type": "AggregateRating", "ratingValue": rating, "bestRating": "5", "ratingCount": votes}}}
        for i, (kind, slug, n, title, rating, votes) in enumerate(items, 1)]}
    return f'<html><head><script type="application/ld+json">{json.dumps(listed)}</script></head><body></body></html>'


def cocktailfr_page(*items):
    cards = "".join(
        f'<li><article class="cf-card cf-card--cocktail cf-card--cf-card"> <a class="cf-card__link" href="https://www.cocktail.fr/recettes/{slug}/">'
        f'<span class="cf-card__media"><picture><img width="600" height="750" src="https://www.cocktail.fr/wp-content/uploads/2026/{slug}-600x750.jpg" alt=""></picture></span>'
        f'<h3 class="cf-card__title">{title}</h3> </a>'
        + (f'<span class="cf-rating"><span class="screen-reader-text">Note : {rating} sur 5, {votes} avis</span></span>' if rating else "")
        + "</article></li>"
        for slug, title, rating, votes in items
    )
    return f'<html><body><ul class="cf-grid">{cards}</ul></body></html>'


def cocktails1001_card(slug, n, title, votes, photo=True):
    image = (f"https://www.1001cocktails.com/wp-content/uploads/2026/{slug}_origin.jpg" if photo
             else "https://www.1001cocktails.com/wp-content/themes/1001cocktails/static/recipe_default_img_blurred_2.png")
    return (f'<article class="recipe-card"><a href="https://www.1001cocktails.com/recettes/recette_{slug}_{n}.aspx" class="recipe-card__link">'
            f'<img class="recipe-card__img" src="{image}" alt=""><h3 class="recipe-card__title">{title}</h3></a>'
            f'<div class="recipe-card__rating"><span class="number-reviews">{votes} avis</span></div></article>')


def cocktails1001_page(*items):
    cards = "".join(cocktails1001_card(*item) for item in items)
    popular = cocktails1001_card("mojito-populaire", 9, "Mojito populaire", "1 301")
    return (f'<html><body><h3 class="cocktails-search__count">{len(items)} recettes trouvées</h3>{cards}'
            f'<section class="post-most-popular"><h2>Nos recettes les plus populaires</h2>{popular}</section></body></html>')


def cookomix_page(*items):
    cards = "".join(
        f'<div class="cx-recette entry recipe-item" id="{n}"><a class="cx-recette__lien" href="https://www.cookomix.com/recettes/{slug}-thermomix/">'
        f'<img class="cx-recette__photo" src="data:image/svg+xml,%3Csvg%3E%3C/svg%3E" data-lazy-src="https://www.cookomix.com/wp-content/uploads/{n}.jpg" alt="">'
        f'<span class="cx-recette__corps"><h2 class="cx-recette__titre">{title}</h2>'
        f'<span class="cx-recette__note"><span class="cx-etoiles" role="img" aria-label="{rating} sur 5"></span>{votes} notes</span>'
        f'<span class="cx-recette__infos"><span class="cx-recette__duree" title="Temps total">{total}</span></span></span></a></div>'
        for slug, n, title, rating, votes, total in items
    )
    return f'<html><body><a href="/recettes/categories/patisseries/">Pâtisseries</a>{cards}</body></html>'


def html(text):
    return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=text.encode())


def png():
    buffer = io.BytesIO()
    Image.new("RGB", (300, 200), (180, 120, 40)).save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture
def web(monkeypatch):
    """Faux internet : chaque adresse renvoie la réponse rangée dans `routes`."""
    routes: dict[str, httpx.Response] = {}
    seen: list[str] = []

    def handler(request):
        seen.append(str(request.url))
        return routes.get(str(request.url), httpx.Response(404))

    monkeypatch.setattr(importer, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(importer, "_resolve", lambda host, port: ["93.184.215.14"])
    recipe_search._thumb_cache.clear()
    routes["seen"] = seen
    return routes


def all_sites(web):
    web[MARMITON] = html(marmiton_page(("tarte-aux-pommes-d-essai", 101, "Tarte aux pommes d'essai", "4.8", "1 240"),
                                       ("tarte-fine-d-essai", 102, "Tarte fine d&#39;essai", "4,5", "12")))
    web[G750] = html(g750_page(("tarte-normande-d-essai", 201, "Tarte normande d'essai", 17)))
    web[CUISINEAZ] = html(cuisineaz_page(("tarte-tatin-d-essai", 301, "Tarte Tatin d'essai", "4,9", 183, "20 min", "1 h 15")))
    web[PTITCHEF] = html(ptitchef_page(("dessert", "tarte-d-essai", 401, "Tarte Ptitchef d'essai", "4.4", "52")))
    web[COOKOMIX] = html(cookomix_page(("tarte-cookomix-d-essai", 501, "Tarte Cookomix d'essai", "4,5", "20", "45m")))
    web[COCKTAILFR] = html(cocktailfr_page(("pommes-d-essai", "Cocktail pommes d'essai", "4,2", "9")))
    web[COCKTAILS1001] = html(cocktails1001_page(("pomme-d-essai", 601, "Pomme d'essai", "3")))


# --- Lecture des pages de résultats.


def test_reads_ptitchef_and_cookomix(web):
    web[PTITCHEF] = html(ptitchef_page(("dessert", "tarte-d-essai", 401, "Tarte d&#39;essai", "4.4", "52"),
                                       ("plat", "ailleurs", 402, "Pas une recette", "4", "1")).replace(
        "https://www.ptitchef.com/recettes/plat/ailleurs-fid-402\"", "https://www.ptitchef.com/forum/ailleurs\""))
    web[COOKOMIX] = html(cookomix_page(("tarte-pommes-d-essai", 501, "Tarte aux pommes d'essai", "4,46", "2 207", "1h 40m")))
    found = recipe_search.search("tarte aux pommes", ["ptitchef", "cookomix", "papilles"])
    # Papilles et Pupilles est retiré : un ancien écran qui le demande encore est ignoré.
    assert found["errors"] == {}
    ptitchef, cookomix = found["results"]
    assert ptitchef == {
        "site": "ptitchef", "url": "https://www.ptitchef.com/recettes/dessert/tarte-d-essai-fid-401", "title": "Tarte d'essai",
        "image": "https://www.ptitchef.com/imgupl/feed-data/401.webp", "rating": 4.4, "votes": 52, "minutes": None,
    }
    assert cookomix == {
        "site": "cookomix", "url": "https://www.cookomix.com/recettes/tarte-pommes-d-essai-thermomix/", "title": "Tarte aux pommes d'essai",
        "image": "https://www.cookomix.com/wp-content/uploads/501.jpg", "rating": 4.46, "votes": 2207, "minutes": 100,
    }
    assert len(found["results"]) == 2
    assert "papilles" not in recipe_search.SITES
    assert recipe_search._short_minutes("43m") == 43
    assert recipe_search._short_minutes("2h") == 120
    assert recipe_search._short_minutes("Facile") is None


def test_reads_cocktailfr(web):
    page = cocktailfr_page(("mojito-d-essai", "Mojito d&#039;essai", "4,6", "87"), ("spritz-d-essai", "Spritz d'essai", None, None))
    # Un article du magazine glissé dans la liste n'est pas une recette.
    page = page.replace("</ul>", '<li><article class="cf-card cf-card--cocktail"><a class="cf-card__link" href="https://www.cocktail.fr/magazine/un-article/">'
                        '<h3 class="cf-card__title">Un article</h3></a></article></li></ul>')
    web[COCKTAILFR.replace("tarte+aux+pommes", "mojito")] = html(page)
    found = recipe_search.search("mojito", ["cocktailfr"])
    assert found["errors"] == {}
    assert found["results"] == [
        {"site": "cocktailfr", "url": "https://www.cocktail.fr/recettes/mojito-d-essai/", "title": "Mojito d'essai",
         "image": "https://www.cocktail.fr/wp-content/uploads/2026/mojito-d-essai-600x750.jpg", "rating": 4.6, "votes": 87, "minutes": None},
        {"site": "cocktailfr", "url": "https://www.cocktail.fr/recettes/spritz-d-essai/", "title": "Spritz d'essai",
         "image": "https://www.cocktail.fr/wp-content/uploads/2026/spritz-d-essai-600x750.jpg", "rating": None, "votes": None, "minutes": None},
    ]
    assert recipe_search._image_url("https://www.cocktail.fr/wp-content/uploads/2026/x.jpg")


def test_reads_1001cocktails(web):
    page = cocktails1001_page(("gin-fizz-d-essai", 701, "Gin fizz d&#039;essai", "1 240"), ("sans-photo", 702, "Sans photo", "2", False))
    web[COCKTAILS1001.replace("tarte+aux+pommes", "gin")] = html(page)
    found = recipe_search.search("gin", ["1001cocktails"])
    assert found["errors"] == {}
    # Le bloc « plus populaires » qui suit les résultats est écarté, comme la vignette floue générique.
    assert found["results"] == [
        {"site": "1001cocktails", "url": "https://www.1001cocktails.com/recettes/recette_gin-fizz-d-essai_701.aspx", "title": "Gin fizz d'essai",
         "image": "https://www.1001cocktails.com/wp-content/uploads/2026/gin-fizz-d-essai_origin.jpg", "rating": None, "votes": 1240, "minutes": None},
        {"site": "1001cocktails", "url": "https://www.1001cocktails.com/recettes/recette_sans-photo_702.aspx", "title": "Sans photo",
         "image": "", "rating": None, "votes": 2, "minutes": None},
    ]
    # Aucun résultat : seul le bloc des populaires reste, rien n'est proposé.
    web[COCKTAILS1001.replace("tarte+aux+pommes", "introuvable")] = html(cocktails1001_page())
    assert recipe_search.search("introuvable", ["1001cocktails"])["results"] == []


def test_reads_each_site(web):
    all_sites(web)
    found = recipe_search.search(" tarte  aux pommes ")
    assert found["query"] == "tarte aux pommes"
    assert found["errors"] == {}
    # Les sites alternent, chacun dans son ordre.
    assert [(r["site"], r["title"]) for r in found["results"]] == [
        ("marmiton", "Tarte aux pommes d'essai"), ("750g", "Tarte normande d'essai"), ("cuisineaz", "Tarte Tatin d'essai"),
        ("ptitchef", "Tarte Ptitchef d'essai"), ("cookomix", "Tarte Cookomix d'essai"), ("cocktailfr", "Cocktail pommes d'essai"),
        ("1001cocktails", "Pomme d'essai"), ("marmiton", "Tarte fine d'essai"),
    ]
    marmiton, g750, cuisineaz = found["results"][:3]
    assert marmiton == {
        "site": "marmiton", "url": "https://www.marmiton.org/recettes/recette_tarte-aux-pommes-d-essai_101.aspx",
        "title": "Tarte aux pommes d'essai", "image": "https://assets.afcdn.com/recipe/101.webp", "rating": 4.8, "votes": 1240, "minutes": None,
    }
    assert g750 == {
        "site": "750g", "url": "https://www.750g.com/tarte-normande-d-essai-r201.htm", "title": "Tarte normande d'essai",
        "image": "https://static.750g.com/images/201.jpg", "rating": None, "votes": 17, "minutes": None,
    }
    assert cuisineaz == {
        "site": "cuisineaz", "url": "https://www.cuisineaz.com/recettes/tarte-tatin-d-essai-301.aspx", "title": "Tarte Tatin d'essai",
        "image": "https://img.cuisineaz.com/301.jpg", "rating": 4.9, "votes": 183, "minutes": 95,
    }
    assert found["results"][7]["rating"] == 4.5


def test_only_chosen_sites_and_recipe_links(web):
    web[G750] = html(g750_page(("tarte-d-essai", 1, "Tarte d'essai", 3)) + g750_page(("ailleurs", 2, "Pas une recette", 1)).replace(
        "https://www.750g.com/ailleurs-r2.htm", "https://pub.example/ailleurs-r2.htm"))
    found = recipe_search.search("tarte aux pommes", ["750g", "inconnu"])
    assert [r["title"] for r in found["results"]] == ["Tarte d'essai"]
    assert web["seen"] == [G750]


def test_one_site_down(web):
    all_sites(web)
    web[G750] = httpx.Response(403)
    found = recipe_search.search("tarte aux pommes")
    assert found["errors"] == {"750g": "750g_unavailable"}
    assert {r["site"] for r in found["results"]} == {"marmiton", "cuisineaz", "ptitchef", "cookomix", "cocktailfr", "1001cocktails"}


def test_search_errors(web):
    with pytest.raises(recipe_search.SearchError) as error:
        recipe_search.search(" t ")
    assert error.value.code == "search_short"
    with pytest.raises(recipe_search.SearchError) as error:
        recipe_search.search("tarte", ["inconnu"])
    assert error.value.code == "search_sites"
    with pytest.raises(recipe_search.SearchError) as error:
        recipe_search.search("tarte aux pommes")
    assert (error.value.code, error.value.status) == ("search_unavailable", 503)


def test_search_urls():
    assert recipe_search._cuisineaz_search_url("Crème  brûlée !") == "https://www.cuisineaz.com/recettes/recherche_terme.aspx?recherche=creme-brulee"
    assert recipe_search._marmiton_search_url("crème brûlée") == "https://www.marmiton.org/recettes/recherche.aspx?aqt=cr%C3%A8me+br%C3%BBl%C3%A9e"
    assert recipe_search._minutes("1 h") == 60
    assert recipe_search._minutes("45 min") == 45
    assert recipe_search._minutes("Facile") is None


def test_thumbnail(web):
    web["https://img.cuisineaz.com/301.jpg"] = httpx.Response(200, headers={"content-type": "image/png"}, content=png())
    data = recipe_search.thumbnail("https://img.cuisineaz.com/301.jpg")
    assert data[:2] == b"\xff\xd8"
    with Image.open(io.BytesIO(data)) as image:
        assert max(image.size) == 160
    # Gardée en mémoire : pas de seconde lecture.
    recipe_search.thumbnail("https://img.cuisineaz.com/301.jpg")
    assert web["seen"].count("https://img.cuisineaz.com/301.jpg") == 1
    for url in ("https://cuisine.example/photo.jpg", "http://img.cuisineaz.com/301.jpg", "https://img.cuisineaz.com:8443/301.jpg"):
        with pytest.raises(recipe_search.SearchError):
            recipe_search.thumbnail(url)
    with pytest.raises(recipe_search.SearchError):
        recipe_search.thumbnail("https://img.cuisineaz.com/absente.jpg")
    # Les photos des nouveaux sites viennent de leur propre domaine.
    for url in ("https://www.ptitchef.com/imgupl/feed-data/1.webp", "https://www.cookomix.com/wp-content/uploads/1.jpg"):
        assert recipe_search._image_url(url) == url


# --- API.


def test_search_api(logged_client, web):
    all_sites(web)
    url = "https://www.750g.com/tarte-normande-d-essai-r201.htm"
    created = logged_client.post("/api/recipes", json={"title": "Tarte normande", "servings": 6, "source": url, "ingredients": [], "steps": []})
    assert created.status_code == 201
    response = logged_client.get("/api/import/search", params={"q": "tarte aux pommes"})
    assert response.status_code == 200
    by_site = {r["site"]: r for r in response.json()["results"]}
    assert by_site["750g"]["recipe_id"] == created.json()["id"]
    assert by_site["cuisineaz"]["recipe_id"] is None

    only = logged_client.get("/api/import/search", params=[("q", "tarte aux pommes"), ("sites", "cuisineaz")]).json()
    assert [r["site"] for r in only["results"]] == ["cuisineaz"]
    # Un ancien écran en cache demande encore les six sites d'avant, Papilles et Pupilles compris.
    old = [("q", "tarte aux pommes")] + [("sites", n) for n in ("marmiton", "750g", "cuisineaz", "ptitchef", "cookomix", "papilles")]
    assert {r["site"] for r in logged_client.get("/api/import/search", params=old).json()["results"]} == {"marmiton", "750g", "cuisineaz", "ptitchef", "cookomix"}

    assert logged_client.get("/api/import/search", params={"q": "t"}).json()["detail"]["code"] == "search_short"
    web.clear()
    web["seen"] = []
    down = logged_client.get("/api/import/search", params={"q": "tarte aux pommes"})
    assert down.status_code == 503 and down.json()["detail"]["code"] == "search_unavailable"


def test_thumb_api(logged_client, web):
    web["https://static.750g.com/images/201.jpg"] = httpx.Response(200, headers={"content-type": "image/png"}, content=png())
    response = logged_client.get("/api/import/thumb", params={"url": "https://static.750g.com/images/201.jpg"})
    assert response.status_code == 200 and response.headers["content-type"] == "image/jpeg"
    assert logged_client.get("/api/import/thumb", params={"url": "https://cuisine.example/x.jpg"}).status_code == 404


def test_search_requires_login(client):
    assert client.get("/api/import/search", params={"q": "tarte"}).status_code == 401
    assert client.get("/api/import/thumb", params={"url": "https://img.cuisineaz.com/1.jpg"}).status_code == 401
