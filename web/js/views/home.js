// Accueil : tuiles choisies par chaque personne.
import { ApiError, getHome, listoQueue, listoTile, notificationCount } from "../api.js";
import { changelogNews, rememberChangelog } from "../changelog.js";
import { h, icon } from "../dom.js";
import { attachMenu } from "../menu.js";
import { getLocale, t, tn } from "../i18n.js";
import { listoAvailable } from "../listo.js";
import { formatMinutes } from "../quantities.js";
import { formatDay, loadMeta, recipePhoto, servingsText, todayIso } from "../recipe-ui.js";
import { dayText, quantityText } from "../stock-text.js";
import { itemDot, itemTitle, number, typeText, windowBadge } from "../cellar-ui.js";

export const TILE_ICONS = {
  search: "search", recipe_of_day: "meal", add_recipe: "plus", import_recipe: "import", favorites: "heart", recent: "history",
  stock_soon: "clock", stock_below: "basket", stock_recipes: "book", scan_product: "barcode", cellar_now: "wine", cellar_rebuy: "wine", cellar_tastings: "star", add_bottle: "bottle",
  planning_menu: "calendar", shopping_1: "basket", shopping_2: "basket", shopping_3: "basket",
};
// Heure (locale) à partir de laquelle un repas du jour est passé : la tuile « Au menu » montre la suite.
const MEAL_PASSED_AT = { breakfast: 10, lunch: 14, snack: 17, dinner: 24 };

function details(recipe) {
  return [formatMinutes(recipe.total_minutes), servingsText("recipe.servings.count", recipe.servings, recipe.category), recipe.category && t(`category.${recipe.category}`)].filter(Boolean);
}

// Tuile sans contenu : elle ne prend pas de place, son nom va dans la carte « Rien à signaler ».
function emptyTile(tile, title) {
  return { empty: true, id: tile.id, title };
}

function tileClass(tile, extra = "") {
  return `tile tile--${tile.width} ${extra}`.trim();
}

// withStock : la recherche couvre aussi les produits du stock.
function searchTile(tile, withStock, withCellar) {
  const input = h("input", {
    type: "search", class: "search__input", name: "q", enterkeyhint: "search",
    placeholder: t(withCellar ? "home.search.placeholder.cellar" : withStock ? "home.search.placeholder.stock" : "home.search.placeholder"),
    "aria-label": t(withStock || withCellar ? "search.label" : "recipes.search.label"),
  });
  return h(
    "form",
    {
      class: tileClass(tile, "search"),
      role: "search",
      onSubmit: (event) => {
        event.preventDefault();
        location.hash = `#/chercher?q=${encodeURIComponent(input.value.trim())}`;
      },
    },
    icon("search", "icon--sm"),
    input,
  );
}

function recipeOfDayTile(tile, recipe) {
  const label = h("p", { class: "tile__eyebrow" }, t("home.tile.recipe_of_day"));
  if (!recipe) return emptyTile(tile, t("home.tile.recipe_of_day"));
  if (tile.content === "photo") {
    return h(
      "a",
      { class: tileClass(tile, "tile--card tile--hero"), href: `#/recettes/${recipe.id}` },
      recipePhoto(recipe.photo_id, { size: "full", className: "tile__photo" }),
      h("div", { class: "tile__text" }, label, h("p", { class: "tile__title" }, recipe.title), h("p", { class: "muted small tile__meta" }, details(recipe).map((d) => h("span", {}, d)))),
    );
  }
  // Compacte : en pleine largeur, une vignette et les détails ; en moitié, le titre seul.
  const full = tile.width === "full";
  return h(
    "a",
    { class: tileClass(tile, "tile--card tile--row"), href: `#/recettes/${recipe.id}` },
    full && recipePhoto(recipe.photo_id, { className: "tile__thumb" }),
    h("div", { class: "tile__text" }, label, h("p", { class: "tile__title tile__title--sm" }, recipe.title), full && h("p", { class: "muted small" }, details(recipe).join(" · "))),
  );
}

// Tuiles d'action : rassemblées dans le menu « Ajouter » de l'en-tête, dans l'ordre choisi.
export const ACTIONS = {
  add_recipe: { icon: "plus", text: "recipes.add", href: "#/recettes/ajouter" },
  import_recipe: { icon: "import", text: "import.title", href: "#/importer" },
  scan_product: { icon: "barcode", text: "stock.scan.title", href: "#/stock/scanner" },
  add_bottle: { icon: "bottle", text: "cellar.add", href: "#/cave/ajouter" },
};

function addButton(tiles) {
  const items = tiles.filter((tile) => ACTIONS[tile.id]).map((tile) => ({ icon: ACTIONS[tile.id].icon, text: t(ACTIONS[tile.id].text), href: ACTIONS[tile.id].href }));
  if (!items.length) return null;
  // Téléphone : un rond « + » ; ordinateur : « + Ajouter ».
  const trigger = h("button", { type: "button", class: "icon-btn icon-btn--accent home-add", "aria-label": t("home.add") }, icon("plus"), h("span", { class: "home-add__label", "aria-hidden": "true" }, t("home.add")));
  return attachMenu(trigger, { label: t("home.add"), items });
}

// Carte « Rien à signaler » : les tuiles sans contenu, nommées en pastilles.
function calmTile(empties) {
  if (!empties.length) return null;
  return h(
    "section",
    { class: "tile tile--full tile--card tile--section home-calm", "aria-label": t("home.calm") },
    h("h2", { class: "tile__heading" }, h("span", { class: "spacer" }, t("home.calm"))),
    h("ul", { class: "home-calm__list" }, empties.map((empty) => h("li", { class: "home-calm__item" }, icon(TILE_ICONS[empty.id], "icon--sm"), h("span", {}, empty.title)))),
  );
}

function sectionTile(tile, title, body, more) {
  return h(
    "section",
    { class: tileClass(tile, "tile--card tile--section"), "aria-label": title },
    h("h2", { class: "tile__heading" }, icon(TILE_ICONS[tile.id], "icon--sm"), h("span", { class: "spacer" }, title), more),
    body,
  );
}

function favoritesTile(tile, data) {
  const more = data.total > data.items.length && h("a", { class: "small tile__more", href: "#/recettes?filtre=favorites" }, t("home.more", { n: data.total }));
  const body = data.items.length
    ? h(
        "ul",
        { class: "mini-grid" },
        data.items.map((recipe) =>
          h("li", {}, h("a", { class: "mini-card", href: `#/recettes/${recipe.id}` }, recipePhoto(recipe.photo_id, { className: "mini-card__photo" }), h("span", { class: "mini-card__title" }, recipe.title))),
        ),
      )
    : null;
  return body ? sectionTile(tile, t("home.tile.favorites"), body, more) : emptyTile(tile, t("home.tile.favorites"));
}

function recentTile(tile, items) {
  const body = items.length
    ? h(
        "ul",
        { class: "mini-list" },
        items.map((recipe) =>
          h(
            "li",
            {},
            h(
              "a",
              { class: "mini-row", href: `#/recettes/${recipe.id}` },
              recipePhoto(recipe.photo_id, { className: "mini-row__photo" }),
              h("span", { class: "row__main" }, h("span", { class: "mini-row__title" }, recipe.title), h("span", { class: "muted small" }, eventText(recipe))),
            ),
          ),
        ),
      )
    : null;
  return body ? sectionTile(tile, t("home.tile.recent"), body) : emptyTile(tile, t("home.tile.recent"));
}

// « Au menu » : les trois prochains repas du planning du foyer (ce midi, ce soir, demain…).
function planningMenuTile(tile, data, profile) {
  const more = h("a", { class: "small tile__more", href: "#/semaine" }, t("home.planning.week"));
  if (!data.household) return sectionTile(tile, t("home.tile.planning_menu"), h("p", { class: "muted small" }, t("planning.no.household")), more);
  const today = todayIso();
  const hour = new Date().getHours();
  const slots = data.slots.filter((slot) => slot.day !== today || hour < MEAL_PASSED_AT[slot.moment]).slice(0, 3);
  const withRecipes = profile.modules.some((module) => module.id === "recipes" && module.enabled);
  const body = h("ul", { class: "mini-list menu-list" }, slots.map((slot) => {
    const when = t(`home.planning.${slot.day === today ? "today" : "tomorrow"}.${slot.moment}`);
    const meal = slot.meal;
    if (!meal) {
      return h("li", {}, h("a", { class: "mini-row menu-row", href: "#/semaine" },
        h("span", { class: "menu-row__empty", "aria-hidden": "true" }, icon("plus", "icon--sm")),
        h("span", { class: "row__main" }, h("span", { class: "muted small" }, when), h("span", { class: "mini-row__title" }, t("home.planning.nothing"))),
        h("span", { class: "small tile__more" }, t("planning.add.short"))));
    }
    const title = meal.recipe ? meal.recipe.title : meal.label;
    const href = meal.recipe && withRecipes ? `#/recettes/${meal.recipe.id}` : "#/semaine";
    return h("li", {}, h("a", { class: "mini-row menu-row", href },
      meal.recipe ? recipePhoto(meal.recipe.photo_id, { className: "mini-row__photo" }) : h("span", { class: "menu-row__free", "aria-hidden": "true" }, icon("meal", "icon--sm")),
      h("span", { class: "row__main" }, h("span", { class: "muted small" }, when), h("span", { class: "mini-row__title" }, title)),
      meal.cooked_on && h("span", { class: "plan-done" }, icon("check", "icon--sm"), t("planning.cooked"))));
  }));
  return sectionTile(tile, t("home.tile.planning_menu"), body, more);
}

// Tuiles du stock : produits du foyer affiché, bientôt périmés ou sous le seuil.
function stockTile(tile, data) {
  const kind = tile.id === "stock_soon" ? "soon" : "below";
  const title = data.several ? `${t(`home.tile.${tile.id}`)} · ${data.household.name}` : t(`home.tile.${tile.id}`);
  const query = data.household ? `?foyer=${data.household.id}&filtre=${kind}` : "";
  const more = data.total > data.items.length && h("a", { class: "small tile__more", href: `#/stock${query}` }, t("home.more.products", { n: data.total }));
  if (!data.household) {
    return sectionTile(tile, title, h("p", { class: "muted small" }, h("a", { href: "#/stock" }, t("home.stock.no_household"))));
  }
  const hint = (product) => {
    if (kind === "below") {
      return `${quantityText(product.quantity, product.unit)} · ${t("stock.threshold.short", { quantity: quantityText(product.threshold, product.unit) })}`;
    }
    return t(product.expired ? "stock.expired" : "stock.before", { date: dayText(product.next_date) });
  };
  const body = data.items.length
    ? h(
        "ul",
        { class: "mini-list" },
        data.items.map((product) =>
          h(
            "li",
            {},
            h(
              "a",
              { class: "mini-row", href: `#/stock/${product.id}` },
              h("span", { class: "row__main" }, h("span", { class: "mini-row__title" }, product.name), h("span", { class: product.expired ? "small text-danger" : "muted small" }, hint(product))),
            ),
          ),
        ),
      )
    : null;
  return body ? sectionTile(tile, title, body, more) : emptyTile(tile, title);
}

// Tuile « Avec mon stock » : recettes faisables avec le stock du foyer, puis presque.
function stockRecipesTile(tile, data) {
  const title = data.several ? `${t("home.tile.stock_recipes")} · ${data.household.name}` : t("home.tile.stock_recipes");
  if (!data.household) {
    return sectionTile(tile, title, h("p", { class: "muted small" }, h("a", { href: "#/stock" }, t("home.stock.no_household"))));
  }
  const more = data.total > data.items.length && h("a", { class: "small tile__more", href: "#/recettes?filtre=stock" }, t("home.more", { n: data.total }));
  const hint = (recipe) => (recipe.missing.length
    ? t("stock.suggest.missing", { list: recipe.missing.map((name) => name.charAt(0).toLocaleLowerCase() + name.slice(1)).join(", ") })
    : t("home.stock_recipes.ready"));
  const body = data.items.length
    ? h(
        "ul",
        { class: "mini-list" },
        data.items.map((recipe) =>
          h(
            "li",
            {},
            h(
              "a",
              { class: "mini-row", href: `#/recettes/${recipe.id}` },
              recipePhoto(recipe.photo_id, { className: "mini-row__photo" }),
              h("span", { class: "row__main" }, h("span", { class: "mini-row__title" }, recipe.title), h("span", { class: "muted small" }, hint(recipe))),
            ),
          ),
        ),
      )
    : null;
  return body ? sectionTile(tile, title, body, more) : emptyTile(tile, title);
}

// Tuiles de la cave : à boire maintenant (fenêtre ouverte, passée ou bientôt finie), dernières dégustations.
function cellarNowTile(tile, data) {
  const title = data.several && data.household ? `${t("home.tile.cellar_now")} · ${data.household.name}` : t("home.tile.cellar_now");
  if (!data.household) return sectionTile(tile, title, h("p", { class: "muted small" }, h("a", { href: "#/cave" }, t("home.cellar.no_household"))));
  const more = data.total > data.items.length && h("a", { class: "small tile__more", href: `#/cave?foyer=${data.household.id}&fenetre=now` }, t("home.more", { n: data.total }));
  const body = data.items.length
    ? h("ul", { class: "mini-list" }, data.items.map((item) =>
        h("li", {}, h("a", { class: "mini-row", href: `#/cave/${item.id}` },
          itemDot(item),
          h("span", { class: "row__main" }, h("span", { class: "mini-row__title" }, itemTitle(item)), h("span", { class: "muted small" }, [typeText(item), item.count > 1 && t("cellar.count.other", { n: item.count })].filter(Boolean).join(" · "))),
          windowBadge(item.window, item.type)))))
    : null;
  return body ? sectionTile(tile, title, body, more) : emptyTile(tile, title);
}

// « À racheter » : les fiches marquées du foyer, avec le dernier lieu d'achat (sinon le producteur).
function cellarRebuyTile(tile, data) {
  const title = data.several && data.household ? `${t("home.tile.cellar_rebuy")} · ${data.household.name}` : t("home.tile.cellar_rebuy");
  if (!data.household) return sectionTile(tile, title, h("p", { class: "muted small" }, h("a", { href: "#/cave" }, t("home.cellar.no_household"))));
  const more = data.total > data.items.length && h("a", { class: "small tile__more", href: `#/cave?foyer=${data.household.id}&filtre=racheter` }, t("home.more", { n: data.total }));
  const body = data.items.length
    ? h("ul", { class: "mini-list" }, data.items.map((item) =>
        h("li", {}, h("a", { class: "mini-row", href: `#/cave/${item.id}` },
          h("span", { class: "row__main" }, h("span", { class: "mini-row__title" }, itemTitle(item)), h("span", { class: "muted small" }, item.bought_at || item.producer || typeText(item)))))))
    : null;
  return body ? sectionTile(tile, title, body, more) : emptyTile(tile, title);
}

function cellarTastingsTile(tile, data) {
  if (!data.household) return sectionTile(tile, t("home.tile.cellar_tastings"), h("p", { class: "muted small" }, h("a", { href: "#/cave" }, t("home.cellar.no_household"))));
  const body = data.items.length
    ? h("ul", { class: "mini-list" }, data.items.map((tasting) =>
        h("li", {}, h("a", { class: "mini-row", href: `#/cave/${tasting.item_id}` },
          h("span", { class: "row__main" },
            h("span", { class: "mini-row__title" }, tasting.vintage ? `${tasting.item_name} ${tasting.vintage}` : tasting.item_name),
            h("span", { class: "muted small" }, [formatDay(tasting.tasted_on, { day: "numeric", month: "short" }), tasting.name, tasting.rating != null && t("rating.value", { value: number(tasting.rating) })].filter(Boolean).join(" · ")))))))
    : null;
  return body ? sectionTile(tile, t("home.tile.cellar_tastings"), body) : emptyTile(tile, t("home.tile.cellar_tastings"));
}

function eventText(recipe) {
  const today = todayIso();
  const yesterday = (() => {
    const d = new Date();
    d.setDate(d.getDate() - 1);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  })();
  const when = recipe.date === today ? "today" : recipe.date === yesterday ? "yesterday" : "date";
  return t(`home.recent.${recipe.event}.${when}`, { date: formatDay(recipe.date, { day: "numeric", month: "long" }) });
}

// Envois à Listo gardés (Listo ne répondait pas) : seulement pour la personne qui les a faits.
// Cloche : le nombre de notifications non lues arrive après l'accueil, sans le retarder.
function bell() {
  const count = h("span", { class: "bell__count", "aria-hidden": "true", hidden: true });
  const link = h("a", { class: "icon-btn icon-btn--soft bell", href: "#/notifications", "aria-label": t("notif.title") }, icon("bell"), count);
  notificationCount().then(({ unread }) => {
    if (!unread) return;
    count.textContent = unread > 99 ? "99+" : String(unread);
    count.hidden = false;
    link.setAttribute("aria-label", tn("notif.bell.label", unread, { n: unread }));
  }).catch(() => {});
  return link;
}

function listoBanner(queue) {
  const waiting = queue?.waiting.length ?? 0;
  const abandoned = queue?.abandoned.length ?? 0;
  if (!waiting && !abandoned) return null;
  const text = waiting ? tn("listo.wait.banner", waiting, { n: waiting }) : tn("listo.wait.banner.abandoned", abandoned, { n: abandoned });
  return h("a", { class: "notice notice--warn home-banner", href: "#/reglages/connexions?listo" }, icon("clock"), h("span", { class: "spacer" }, text), icon("chev-r"));
}

// Tuile « Courses » : nombre d'articles à acheter dans une liste de Listo, lu à chaque ouverture.
// Toute la tuile ouvre la liste dans Listo. En pleine largeur, deux colonnes : le nombre, puis les
// premiers articles. Noms de listes et d'articles venus de Listo : affichés en texte.
function shoppingTile(tile) {
  const count = h("b", { class: "shopping-tile__count" }, "…");
  const unit = h("span", {}, t("home.shopping.to_buy"));
  const name = h("span", { class: "muted small shopping-tile__name" });
  const items = h("ul", { class: "shopping-tile__items" });
  const body = h("div", { class: "shopping-tile__body" }, h("div", { class: "shopping-tile__main" }, h("p", { class: "shopping-tile__number" }, count, unit), name), tile.width === "full" && items);
  const link = h(
    "a",
    { class: tileClass(tile, "tile--card tile--section shopping-tile"), href: "#/reglages/accueil", "aria-busy": "true" },
    h("h2", { class: "tile__heading" }, icon("basket", "icon--sm"), h("span", { class: "spacer" }, t("home.tile.shopping")), icon("ext-link", "icon--xs muted")),
    body,
  );
  const problem = (text, href) => {
    count.textContent = "—";
    name.textContent = text;
    link.setAttribute("href", href);
    link.removeAttribute("target");
    items.remove();
  };
  listoTile(tile.content)
    .then((data) => {
      if (!data.list) {
        problem(t(data.missing ? "home.shopping.missing" : "home.shopping.none"), "#/reglages/accueil");
        return;
      }
      count.textContent = number(data.to_buy);
      name.textContent = data.list.name;
      link.href = data.url;
      link.target = "_blank";
      link.rel = "noopener";
      link.setAttribute("aria-label", t("home.shopping.open", { name: data.list.name, n: data.to_buy }));
      items.replaceChildren(
        ...(data.items.length
          ? data.items.map((item) => h("li", {}, h("span", { class: "shopping-tile__dot", "aria-hidden": "true" }), h("span", { class: "shopping-tile__item" }, item.name, item.quantity && [" · ", h("span", { class: "nowrap" }, item.quantity)])))
          : [h("li", { class: "muted small" }, t("home.shopping.nothing"))]),
      );
    })
    .catch((error) => {
      const code = error instanceof ApiError && error.detail && typeof error.detail === "object" ? error.detail.code : error?.detail;
      problem(t(code === "lost" || code === "not_connected" ? "home.shopping.lost" : "home.shopping.unreachable"), "#/reglages/connexions?listo");
    })
    .finally(() => link.removeAttribute("aria-busy"));
  return link;
}

// Bandeau « Popote a été mis à jour » : tout en haut, sans prendre le focus ; le ✕ le ferme pour ce numéro.
function newsBanner(profile) {
  if (!changelogNews(profile.changelog).banner) return null;
  const latest = profile.changelog.latest;
  const banner = h(
    "div",
    { class: "news-banner" },
    icon("sparkle"),
    // Tout le texte est le lien : une cible tactile assez grande.
    h(
      "a",
      { class: "news-banner__text", href: "#/reglages/apropos/nouveautes" },
      h("span", { class: "news-banner__title" }, t("changelog.banner.title")),
      h("span", { class: "news-banner__link" }, t("changelog.banner.link")),
    ),
    h(
      "button",
      {
        type: "button",
        class: "icon-btn icon-btn--flat",
        "aria-label": t("changelog.banner.close"),
        onClick: () => {
          banner.remove();
          rememberChangelog(profile, { dismissed: latest });
        },
      },
      icon("close"),
    ),
  );
  return banner;
}

export async function homeView({ profile }) {
  const [data, , queue] = await Promise.all([
    getHome(todayIso()), loadMeta(), listoAvailable(profile) ? listoQueue().catch(() => null) : null,
  ]);
  const today = new Intl.DateTimeFormat(getLocale(), { weekday: "long", day: "numeric", month: "long" }).format(new Date());
  const built = data.tiles.map((tile) => {
    switch (tile.id) {
      case "search":
        return searchTile(tile, profile.modules.some((module) => module.id === "stock" && module.enabled), profile.modules.some((module) => module.id === "cellar" && module.enabled));
      case "recipe_of_day":
        return recipeOfDayTile(tile, data.data.recipe_of_day);
      case "add_recipe":
      case "import_recipe":
      case "scan_product":
      case "add_bottle":
        return null;
      case "favorites":
        return favoritesTile(tile, data.data.favorites);
      case "recent":
        return recentTile(tile, data.data.recent);
      case "stock_soon":
      case "stock_below":
        return stockTile(tile, data.data[tile.id]);
      case "stock_recipes":
        return stockRecipesTile(tile, data.data.stock_recipes);
      case "cellar_now":
        return cellarNowTile(tile, data.data.cellar_now);
      case "cellar_rebuy":
        return cellarRebuyTile(tile, data.data.cellar_rebuy);
      case "cellar_tastings":
        return cellarTastingsTile(tile, data.data.cellar_tastings);
      case "shopping_1":
      case "shopping_2":
      case "shopping_3":
        return shoppingTile(tile);
      case "planning_menu":
        return planningMenuTile(tile, data.data.planning_menu, profile);
      default:
        return null;
    }
  });
  const empties = built.filter((tile) => tile?.empty);
  const tiles = [...built.filter((tile) => tile && !tile.empty), calmTile(empties)].filter(Boolean);
  return [
    newsBanner(profile),
    h(
      "header",
      { class: "page-head" },
      h(
        "div",
        { class: "page-head__text" },
        h("p", { class: "muted small" }, today.charAt(0).toUpperCase() + today.slice(1)),
        h("h1", { class: "display" }, t("home.hello", { name: profile.user.name })),
      ),
      h(
        "div",
        { class: "home-actions" },
        addButton(data.tiles),
        bell(),
        // Barre du bas sans « Chercher » sur téléphone : la loupe y mène.
        profile.modules.some((module) => module.id === "recipes" && module.enabled) &&
          h("a", { class: "icon-btn icon-btn--soft home-search", href: "#/chercher", "aria-label": t("nav.search") }, icon("search")),
      ),
    ),
    listoBanner(queue),
    tiles.length
      ? h("div", { class: "tiles" }, tiles)
      // Seules des tuiles d'action : tout est dans « Ajouter ».
      : !data.tiles.length && h("div", { class: "card empty" }, icon("home", "icon--lg"), h("p", {}, t("home.empty")), h("a", { class: "btn btn--secondary", href: "#/reglages/accueil" }, t("home.edit"))),
  ];
}
