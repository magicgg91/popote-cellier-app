// Liste des recettes : recherche, filtres rapides, tri.
import { listRecipes, searchCellar, searchStock } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";
import { formatMinutes } from "../quantities.js";
import { chip, loadMeta, recipePhoto, setSplitWanted, sheet, sourceLabel, servingsText, splitWanted, todayIso } from "../recipe-ui.js";
import { recipeTabs } from "../recipe-tabs.js";

// Filtres gardés tant que l'application est ouverte : on les retrouve en revenant d'une fiche.
const filters = { q: "", quick: "all", sort: "title", tag: "" };
const SORTS = ["title", "recent", "rating"];

function card(recipe) {
  const details = [formatMinutes(recipe.total_minutes), servingsText("recipe.servings.count", recipe.servings, recipe.category)].filter(Boolean);
  const source = sourceLabel(recipe.source);
  const href = `#/recettes/${recipe.id}`;
  return h(
    "a",
    // Sur ordinateur, la fiche ouverte à côté de la liste est marquée.
    { class: "recipe-card", href, "aria-current": location.hash.split("?")[0] === href ? "page" : null },
    recipePhoto(recipe.photo_id, { className: "recipe-card__photo" }),
    h(
      "span",
      { class: "recipe-card__main" },
      h("span", { class: "recipe-card__title" }, recipe.title),
      h("span", { class: "muted small" }, details.join(" · "), source && [" · ", h("span", { class: "source" }, source)]),
      h(
        "span",
        { class: "chips" },
        recipe.category && chip(t(`category.${recipe.category}`)),
        recipe.tags.slice(0, 2).map((tag) => chip(tag)),
      ),
    ),
    recipe.favorite && h("span", { class: "recipe-card__fav", role: "img", "aria-label": t("recipe.favorite.on") }, icon("heart", "icon--sm")),
  );
}

// Recherche globale (onglet Chercher) : avec le module Stock, les produits du foyer affiché
// passent avant les recettes. Le code du stock n'est chargé que si le module est actif.
async function stockResults(q) {
  const [data, { productRow }] = await Promise.all([searchStock(q, todayIso()), import("./stock.js")]);
  if (!data.total) return null;
  const more = data.total > data.items.length;
  return h(
    "section",
    { class: "stack stack--sm" },
    h("h2", { class: "group-name" }, t("search.stock", { name: data.household.name })),
    h("div", { class: "group" }, data.items.map(productRow)),
    more && h("a", { class: "small tile__more", href: `#/stock?foyer=${data.household.id}&q=${encodeURIComponent(q)}` }, t("home.more.products", { n: data.total })),
  );
}

// Avec le module Cave : les bouteilles du foyer affiché (code chargé seulement si le module est actif).
async function cellarResults(q) {
  const [data, { itemRow }] = await Promise.all([searchCellar(q, todayIso()), import("../cellar-ui.js")]);
  if (!data.total) return null;
  const more = data.total > data.items.length;
  return h(
    "section",
    { class: "stack stack--sm" },
    h("h2", { class: "group-name" }, t("search.cellar", { name: data.household.name })),
    h("div", { class: "group" }, data.items.map((item) => itemRow(item, { where: item.where, showType: true }))),
    more && h("a", { class: "small tile__more", href: `#/cave?foyer=${data.household.id}&q=${encodeURIComponent(q)}` }, t("home.more", { n: data.total })),
  );
}

// pane : liste affichée à côté d'une fiche (ordinateur). Sur ordinateur, le bouton d'ajout est dans l'en-tête.
// search : onglet Chercher, qui cherche aussi dans le stock quand le module est actif.
export async function recipesView({ search = false, query, pane = false, profile, toast, rerender }) {
  const stockEnabled = profile.modules.some((module) => module.id === "stock" && module.enabled);
  const withStock = search && stockEnabled;
  const withCellar = search && profile.modules.some((module) => module.id === "cellar" && module.enabled);
  // Arrivée depuis l'accueil : recherche ou filtre passés dans l'adresse.
  if (query.has("q")) filters.q = query.get("q");
  if (query.get("filtre") === "favorites") filters.quick = "favorites";
  if (query.get("filtre") === "stock") filters.quick = "stock";
  const meta = await loadMeta({ refresh: true });
  const results = h("div", { class: "stack stack--sm recipe-results", "aria-live": "polite" });
  const count = h("span", { class: "muted count" });
  let timer;
  let latest = 0;

  const quickFilters = [
    { id: "all", label: t("recipes.filter.all") },
    // « Avec mon stock » : seulement avec le module Stock, et pas dans la recherche globale.
    stockEnabled && !search && { id: "stock", label: [icon("basket", "icon--sm"), " ", t("recipes.filter.stock")] },
    { id: "favorites", label: t("recipes.filter.favorites") },
    ...meta.categories.filter((c) => meta.category_counts[c]).map((c) => ({ id: c, label: t(`category.${c}.plural`) })),
  ].filter(Boolean);
  if (!quickFilters.some((f) => f.id === filters.quick)) filters.quick = "all";
  const chipsRow = h("div", { class: "filter-row", role: "group", "aria-label": t("recipes.filter.label") });

  function drawChips() {
    replaceChildren(
      chipsRow,
      quickFilters.map((f) =>
        h("button", {
          type: "button",
          class: "filter-chip",
          "aria-pressed": String(filters.quick === f.id),
          "data-focus-key": `quick:${f.id}`,
          onClick: () => {
            filters.quick = f.id;
            drawChips();
            refresh();
          },
        }, f.label),
      ),
    );
  }

  async function refresh() {
    if (filters.quick === "stock") return refreshStock();
    const params = {
      q: filters.q,
      sort: filters.sort,
      tag: filters.tag,
      favorite: filters.quick === "favorites",
      category: ["all", "favorites"].includes(filters.quick) ? "" : filters.quick,
    };
    const asked = ++latest;
    let data;
    let products = null;
    let bottles = null;
    try {
      // La recherche dans le stock ou la cave n'empêche pas d'afficher les recettes si elle échoue.
      [data, products, bottles] = await Promise.all([
        listRecipes(params),
        withStock && filters.q ? stockResults(filters.q).catch(() => null) : null,
        withCellar && filters.q ? cellarResults(filters.q).catch(() => null) : null,
      ]);
    } catch {
      if (asked === latest) replaceChildren(results, h("p", { class: "card empty", role: "alert" }, t("error.server")));
      return;
    }
    // Une frappe plus récente a déjà lancé sa propre recherche.
    if (asked !== latest) return;
    count.textContent = data.total ? `· ${data.total}` : "";
    const filtered = filters.q || filters.tag || filters.quick !== "all";
    const summary = filters.q
      ? h("p", { class: "muted small" }, tn("recipes.found", data.items.length, { n: data.items.length, q: filters.q }))
      : filters.tag && h("p", { class: "muted small" }, t("recipes.tag.active", { tag: filters.tag }));
    if (!data.total) {
      replaceChildren(
        results,
        products,
        bottles,
        h(
          "div",
          { class: "card empty" },
          icon("book", "icon--lg"),
          h("p", {}, t("recipes.empty")),
          h("a", { class: "btn btn--primary", href: "#/recettes/nouvelle" }, icon("plus"), t("recipes.add")),
          h("a", { class: "btn btn--secondary", href: "#/importer" }, icon("import"), t("import.title")),
        ),
      );
      return;
    }
    replaceChildren(
      results,
      products,
      bottles,
      (products || bottles) && h("h2", { class: "group-name" }, t("search.recipes")),
      summary,
      data.items.length ? data.items.map(card) : h("p", { class: "card empty" }, t(filtered ? "recipes.nomatch" : "recipes.empty")),
    );
  }

  async function refreshStock() {
    const asked = ++latest;
    let nodes;
    try {
      const { stockSuggestions } = await import("./recipes-stock.js");
      nodes = await stockSuggestions({ q: filters.q, profile, toast });
    } catch {
      nodes = h("p", { class: "card empty", role: "alert" }, t("error.server"));
    }
    if (asked !== latest) return;
    count.textContent = "";
    replaceChildren(results, nodes);
  }

  const searchInput = h("input", {
    type: "search",
    class: "search__input",
    value: filters.q,
    placeholder: t(withStock ? "search.placeholder" : "recipes.search.placeholder"),
    "aria-label": t(withStock ? "search.label" : "recipes.search.label"),
    enterkeyhint: "search",
    autofocus: search,
  });
  searchInput.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      filters.q = searchInput.value.trim();
      refresh();
    }, 200);
  });

  function openOptions() {
    const sortGroup = h(
      "div",
      { class: "stack stack--sm", role: "radiogroup", "aria-label": t("recipes.sort.label") },
      SORTS.map((sort) =>
        h(
          "label",
          { class: "option" },
          h("input", {
            type: "radio",
            name: "sort",
            value: sort,
            checked: filters.sort === sort,
            onChange: () => {
              filters.sort = sort;
              refresh();
            },
          }),
          t(`recipes.sort.${sort}`),
        ),
      ),
    );
    const tagButtons = meta.tags.map(({ tag, count: n }) =>
      h("button", {
        type: "button",
        class: "filter-chip",
        "aria-pressed": String(filters.tag === tag),
        onClick: (event) => {
          filters.tag = filters.tag === tag ? "" : tag;
          for (const button of event.currentTarget.parentElement.children) button.setAttribute("aria-pressed", String(button === event.currentTarget && filters.tag === tag));
          refresh();
        },
      }, `${tag} (${n})`),
    );
    sheet(
      t("recipes.options"),
      h("h3", { class: "section-title" }, t("recipes.sort.label")),
      sortGroup,
      meta.tags.length > 0 && [h("h3", { class: "section-title sheet__gap" }, t("recipes.tags")), h("div", { class: "filter-row filter-row--wrap" }, tagButtons)],
    );
  }

  const tabs = recipeTabs(profile, "recipes");
  drawChips();
  await refresh();
  if (search) requestAnimationFrame(() => searchInput.focus());

  return [
    h(
      "header",
      { class: "page-head" },
      h("h1", { class: "title page-head__text" }, t("recipes.title"), " ", count),
      // Ordinateur : fiche à côté de la liste, ou ouverte en grand.
      h("button", {
        type: "button",
        class: "icon-btn split-toggle",
        "aria-pressed": String(splitWanted()),
        "aria-label": t("recipes.split"),
        title: t("recipes.split"),
        "data-focus-key": "recipes:split",
        onClick: () => {
          setSplitWanted(!splitWanted());
          rerender();
        },
      }, icon("columns")),
      h("a", { class: "icon-btn", href: "#/importer", "aria-label": t("import.title") }, icon("import")),
      h("button", { type: "button", class: "icon-btn", "aria-label": t("recipes.options"), onClick: openOptions }, icon("sliders")),
      h("a", { class: "icon-btn icon-btn--accent recipes-head-add", href: "#/recettes/nouvelle", "aria-label": t("recipes.add") }, icon("plus")),
    ),
    // Onglets « Semaine » et « Repas » (pas dans la recherche globale).
    !search && tabs,
    h("div", { class: "stack stack--sm list-head" }, h("label", { class: "search" }, icon("search", "icon--sm"), searchInput), chipsRow),
    results,
    !pane && h("a", { class: "fab recipes-fab", href: "#/recettes/nouvelle", "aria-label": t("recipes.add") }, icon("plus")),
  ];
}
