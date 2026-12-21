// Liste des recettes : recherche, filtres et tri dans la feuille « Filtres ».
import { listRecipes, searchCellar, searchStock } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { getLocale, t, tn } from "../i18n.js";
import { formatMinutes } from "../quantities.js";
import { chip, loadMeta, recipePhoto, seasonChip, setSplitWanted, sheet, sourceLabel, servingsText, splitWanted, todayIso } from "../recipe-ui.js";
import { recipeTabs } from "../recipe-tabs.js";
import { activeChip, activeRow, filterButton, filterChip, filterSection } from "../filters.js";

// Filtres gardés tant que l'application est ouverte : on les retrouve en revenant d'une fiche.
// show : toutes, avec mon stock ou favorites ; category et tag : vides pour toutes ;
// equipment : « with » ou « without » par appareil ; canMake : seulement ce que je peux faire chez moi.
const filters = { q: "", show: "all", category: "", sort: "title", tag: "", equipment: {}, canMake: false };
const SORTS = ["title", "recent", "rating"];

const kcalFormat = new Map();
// « ≈ 190 kcal » en gras, puis « /pers. » : seulement si la nutrition est affichée et comptée.
function kcalText(kcal) {
  if (kcal?.per_person == null) return null;
  const locale = getLocale();
  if (!kcalFormat.has(locale)) kcalFormat.set(locale, new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }));
  const [before, after] = t("recipes.kcal", { n: "\u0000" }).split("\u0000");
  return [" · ", h("span", { class: "recipe-card__kcal" }, before, kcalFormat.get(locale).format(kcal.per_person)), after];
}

// Tri « Plus léger d'abord » : les recettes sans calories comptées, à la fin, sous un intertitre.
function cards(items, lightSort) {
  const first = lightSort ? items.findIndex((recipe) => recipe.kcal?.per_person == null) : -1;
  if (first < 0) return items.map(card);
  const rest = items.length - first;
  return [...items.slice(0, first).map(card), h("h2", { class: "group-name" }, tn("recipes.kcal.none", rest, { n: rest })), ...items.slice(first).map(card)];
}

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
      h("span", { class: "muted small" }, details.join(" · "), kcalText(recipe.kcal), source && [" · ", h("span", { class: "source" }, source)]),
      h(
        "span",
        { class: "chips" },
        recipe.in_season && seasonChip(),
        recipe.category && chip(t(`category.${recipe.category}`)),
        recipe.tags.slice(0, 2).map((tag) => chip(tag)),
      ),
    ),
    // Feuille sur la photo : repère visuel ; la pastille « De saison » porte le texte.
    recipe.in_season && h("span", { class: "recipe-card__season", "aria-hidden": "true" }, icon("leaf")),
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
// Recherche de la saisie sur les sites de recettes : carte quand rien ne correspond, lien discret sous les résultats.
function onlineLink(q, big) {
  const href = `#/importer?chercher=${encodeURIComponent(q)}`;
  if (!big) return h("a", { class: "tile__more online-link", href }, icon("search", "icon--sm"), t("recipes.online", { query: q }), icon("chev-r", "icon--sm"));
  return h(
    "a",
    { class: "card online-card", href },
    icon("search"),
    h("span", { class: "online-card__text" }, h("strong", {}, t("recipes.online", { query: q })), h("span", { class: "muted small" }, t("recipes.online.sites"))),
    icon("chev-r", "icon--sm"),
  );
}

// search : onglet Chercher, qui cherche aussi dans le stock quand le module est actif.
export async function recipesView({ search = false, query, pane = false, profile, toast, rerender }) {
  const stockEnabled = profile.modules.some((module) => module.id === "stock" && module.enabled);
  const withStock = search && stockEnabled;
  const withCellar = search && profile.modules.some((module) => module.id === "cellar" && module.enabled);
  // Arrivée depuis l'accueil : recherche ou filtre passés dans l'adresse.
  if (query.has("q")) filters.q = query.get("q");
  if (query.get("filtre") === "favorites") filters.show = "favorites";
  if (query.get("filtre") === "stock") filters.show = "stock";
  if (query.get("filtre") === "season") filters.show = "season";
  const meta = await loadMeta({ refresh: true });
  const results = h("div", { class: "stack stack--sm recipe-results", "aria-live": "polite" });
  const count = h("span", { class: "muted count" });
  let timer;
  let latest = 0;

  // « Avec mon stock » : seulement avec le module Stock, et pas dans la recherche globale.
  const shows = ["all", stockEnabled && !search && "stock", "favorites", "season"].filter(Boolean);
  const categories = meta.categories.filter((c) => meta.category_counts[c]);
  if (!shows.includes(filters.show)) filters.show = "all";
  if (filters.category && !categories.includes(filters.category)) filters.category = "";
  if (filters.tag && !meta.tags.some(({ tag }) => tag === filters.tag)) filters.tag = "";
  if (meta.my_equipment == null) filters.canMake = false;
  // Tri « Plus léger d'abord » : seulement quand la nutrition est affichée.
  const nutrition = Boolean(profile.settings.show_nutrition);
  const sorts = nutrition ? [...SORTS, "light"] : SORTS;
  if (!sorts.includes(filters.sort)) filters.sort = "title";
  const equipmentName = (key) => t(`equipment.${key}`);
  // « Sans four », « Without oven » : le nom en minuscule initiale après « Sans ».
  const withoutName = (key) => t("recipes.filter.without", { name: equipmentName(key).charAt(0).toLowerCase() + equipmentName(key).slice(1) });
  const equipmentLabel = (key) => (filters.equipment[key] === "without" ? withoutName(key) : equipmentName(key));
  const showIcons = { stock: "basket", season: "leaf" };
  const showLabel = (show) => (showIcons[show] ? [icon(showIcons[show], "icon--sm"), " ", t(`recipes.filter.${show}`)] : t(`recipes.filter.${show}`));
  const chipsBox = h("div");
  const filtersBtn = filterButton(() => openFilters());
  let sheetBody = null;
  // Nombre de recettes affichées, pour « Voir n recettes » (inconnu avec « Avec mon stock »).
  let shownCount = null;

  // Le tri « Plus léger d'abord » se montre comme un filtre : on voit pourquoi l'ordre change.
  const light = () => filters.sort === "light" && filters.show !== "stock";
  const activeCount = () => [filters.show !== "all", filters.category, filters.tag, filters.canMake, light()].filter(Boolean).length + Object.keys(filters.equipment).length;
  const cleared = () => ({ show: "all", category: "", tag: "", equipment: {}, canMake: false, sort: filters.sort === "light" ? "title" : filters.sort });

  function change(next) {
    Object.assign(filters, next);
    drawFilters();
    refresh();
  }

  // Sous la recherche : les filtres choisis, chacun retiré par sa croix.
  function activeChips() {
    const one = (label, text, next, key) => activeChip(label, text, () => {
      change(next);
      filtersBtn.focus();
    }, `active:${key}`);
    return activeRow([
      filters.show !== "all" && one(showLabel(filters.show), t(`recipes.filter.${filters.show}`), { show: "all" }, "show"),
      filters.category && one(t(`category.${filters.category}.plural`), t(`category.${filters.category}.plural`), { category: "" }, "category"),
      filters.tag && one(filters.tag, filters.tag, { tag: "" }, "tag"),
      filters.canMake && one(t("recipes.filter.can_make"), t("recipes.filter.can_make"), { canMake: false }, "can_make"),
      light() && one(t("recipes.sort.light"), t("recipes.sort.light"), { sort: "title" }, "sort"),
      ...Object.keys(filters.equipment).map((key) => {
        const rest = { ...filters.equipment };
        delete rest[key];
        return one(equipmentLabel(key), equipmentLabel(key), { equipment: rest }, `equipment:${key}`);
      }),
    ]);
  }

  // Feuille « Filtres » : quoi afficher, puis, hors « Avec mon stock », catégorie, tri et étiquette.
  function sheetContent() {
    const chip = (label, pressed, onClick, key) => filterChip(label, pressed, onClick, `sheet:${key}`);
    const lists = filters.show !== "stock";
    return [
      filterSection(t("recipes.filters.show"), shows.map((show) => chip(showLabel(show), filters.show === show, () => change({ show }), `show:${show}`))),
      lists && filterSection(t("recipes.filters.category"), categories.map((c) => chip(`${t(`category.${c}.plural`)} · ${meta.category_counts[c]}`, filters.category === c, () => change({ category: filters.category === c ? "" : c }), `category:${c}`))),
      lists && filterSection(t("recipes.sort.label"), sorts.map((sort) => chip(t(`recipes.sort.${sort}`), filters.sort === sort, () => change({ sort }), `sort:${sort}`))),
      lists && equipmentSection(),
      lists && filterSection(t("recipes.tags"), meta.tags.map(({ tag, count: n }) => chip(`${tag} · ${n}`, filters.tag === tag, () => change({ tag: filters.tag === tag ? "" : tag }), `tag:${tag}`))),
      h("div", { class: "sheet__actions" },
        activeCount() > 0 && h("button", { type: "button", class: "btn btn--secondary", onClick: () => change(cleared()) }, t("cellar.filters.clear")),
        h("button", { type: "button", class: "btn btn--primary", onClick: () => sheetBody?.closest("dialog")?.close() },
          shownCount == null ? t("recipes.filters.done") : tn("recipes.filters.see", shownCount, { n: shownCount }))),
    ];
  }

  // Équipement : 1er appui « avec », 2e « sans », 3e retiré ; et, si un de mes foyers a
  // indiqué son équipement, « Seulement ce que je peux faire chez moi ».
  function equipmentSection() {
    const keys = meta.equipment.filter((key) => meta.equipment_counts[key] || filters.equipment[key]);
    if (!keys.length && meta.my_equipment == null) return null;
    const cycle = (key) => {
      const next = { ...filters.equipment };
      if (!next[key]) next[key] = "with";
      else if (next[key] === "with") next[key] = "without";
      else delete next[key];
      change({ equipment: next });
    };
    const chips = keys.map((key) => {
      const state = filters.equipment[key];
      return h("button", {
        type: "button",
        class: `filter-chip filter-chip--tap${state === "without" ? " filter-chip--without" : ""}`,
        "aria-pressed": String(Boolean(state)),
        "aria-describedby": "f-equipment-help",
        "data-focus-key": `sheet:equipment:${key}`,
        onClick: () => cycle(key),
      }, state === "without" ? [icon("minus", "icon--sm"), withoutName(key)] : `${equipmentName(key)} · ${meta.equipment_counts[key] ?? 0}`);
    });
    return h("div", { class: "stack stack--xs" },
      h("p", { class: "label", id: "f-equipment" }, t("recipes.filters.equipment")),
      meta.my_equipment != null && h("div", { class: "row row--plain" },
        h("span", { class: "row__main row__main--col" },
          h("span", { class: "row__title", id: "f-can-make" }, t("recipes.filters.can_make")),
          h("span", { class: "muted small" }, t("recipes.filters.can_make.hint"))),
        h("button", {
          type: "button", role: "switch", class: "switch", "aria-checked": String(filters.canMake), "aria-labelledby": "f-can-make",
          "data-focus-key": "sheet:can_make", onClick: () => change({ canMake: !filters.canMake }),
        })),
      chips.length > 0 && h("div", { class: "filter-row filter-row--wrap", role: "group", "aria-labelledby": "f-equipment" }, chips),
      chips.length > 0 && h("p", { class: "muted small", id: "f-equipment-help" }, t("recipes.filters.equipment.help")));
  }

  function openFilters() {
    sheetBody = h("div", { class: "stack" }, sheetContent());
    const dialog = sheet(t("filters.title"), sheetBody);
    dialog.addEventListener("close", () => {
      sheetBody = null;
      filtersBtn.focus();
    });
  }

  function drawFilters() {
    const focused = document.activeElement?.dataset?.focusKey;
    replaceChildren(chipsBox, activeChips());
    if (sheetBody) replaceChildren(sheetBody, sheetContent());
    filtersBtn.setCount(activeCount());
    if (focused) document.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }

  async function refresh() {
    if (filters.show === "stock") return refreshStock();
    const params = {
      q: filters.q,
      sort: filters.sort,
      tag: filters.tag,
      favorite: filters.show === "favorites",
      season: filters.show === "season",
      category: filters.category,
      with: Object.keys(filters.equipment).filter((key) => filters.equipment[key] === "with").join(","),
      without: Object.keys(filters.equipment).filter((key) => filters.equipment[key] === "without").join(","),
      can_make: filters.canMake,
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
    shownCount = data.items.length;
    drawFilters();
    const filtered = filters.q || activeCount() > 0;
    const summary = filters.q && data.items.length > 0 && h("p", { class: "muted small" }, tn("recipes.found", data.items.length, { n: data.items.length, q: filters.q }));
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
          h("a", { class: "btn btn--primary", href: "#/recettes/ajouter" }, icon("plus"), t("recipes.add")),
        ),
        filters.q && onlineLink(filters.q, true),
      );
      return;
    }
    replaceChildren(
      results,
      products,
      bottles,
      (products || bottles) && h("h2", { class: "group-name" }, t("search.recipes")),
      summary,
      data.items.length ? cards(data.items, data.nutrition && filters.sort === "light") : h("p", { class: "card empty" }, t(filtered ? "recipes.nomatch" : "recipes.empty")),
      filters.q && onlineLink(filters.q, !data.items.length),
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
    shownCount = null;
    drawFilters();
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

  const tabs = recipeTabs(profile, "recipes");
  drawFilters();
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
      h("a", { class: "icon-btn icon-btn--accent recipes-head-add", href: "#/recettes/ajouter", "aria-label": t("recipes.add") }, icon("plus")),
    ),
    // Onglets « Semaine » et « Repas » (pas dans la recherche globale).
    !search && tabs,
    h("div", { class: "stack stack--sm list-head" }, h("div", { class: "search-row" }, h("label", { class: "search" }, icon("search", "icon--sm"), searchInput), filtersBtn), chipsBox),
    results,
    !pane && h("a", { class: "fab recipes-fab", href: "#/recettes/ajouter", "aria-label": t("recipes.add") }, icon("plus")),
  ];
}
