// Cave du foyer : liste filtrée (lignes, vignettes, cartes ou table), À racheter.
import { getCellar, saveCellarSettings } from "../api.js";
import { listLevelSheet } from "../cellar-level.js";
import { BEER_COLORS, BEER_STYLES, beerColorDot, beerColorText, cellarErrorText, columnLabel, styleText, itemRow, itemTable, itemTile, itemTitle, TABLE_COLUMNS } from "../cellar-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";
import { sheet, todayIso } from "../recipe-ui.js";
import { activeChip, activeRow, filterButton, filterChip, filterSection } from "../filters.js";
import { copyButton } from "../shopping.js";
import { head, householdButton, noHousehold, savedView, saveView } from "./cellar-common.js";

const WINDOW_FILTERS = ["now", "ending", "early", "past"];
// « ready » (prêtes, sans celles à boire vite) : seulement par l'adresse, depuis les statistiques.
const LINK_WINDOWS = [...WINDOW_FILTERS, "ready"];
const fold = (text) => String(text ?? "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

// Ordinateur : la liste devient une table aux colonnes alignées.
const DESKTOP = matchMedia("(min-width: 1024px)");

// Tri de la table de chaque type, gardé sur l'appareil : { type: { key, dir } }.
const SORT_KEY = "popote.cellar.sort";
function savedSorts() {
  try {
    return JSON.parse(localStorage.getItem(SORT_KEY)) ?? {};
  } catch {
    return {};
  }
}
function saveSorts(sorts) {
  try {
    localStorage.setItem(SORT_KEY, JSON.stringify(sorts));
  } catch {
    // Sans stockage, la table revient dans l'ordre des noms à la prochaine visite.
  }
}

export async function cellarView({ query, profile, toast, rerender, onLeave, remembered = null, remember = () => {} }) {
  const data = await getCellar({ household: query.get("foyer"), day: todayIso() });
  if (!data.household) return [head(t("cellar.title")), noHousehold(data, profile, toast, rerender)];
  const { household, places } = data;
  const canWrite = household.access === "write";
  const hidden = new Set(data.hidden_types);
  const items = data.items.filter((item) => !hidden.has(item.type));
  const inCellar = items.filter((item) => item.count > 0);
  const types = data.types.filter((type) => !hidden.has(type) && (!household.types || household.types.includes(type)));
  const presentTypes = types.filter((type) => inCellar.some((item) => item.type === type));
  const askedType = query.get("type");
  const askedWindow = query.get("fenetre");
  const state = {
    type: presentTypes.includes(askedType) ? askedType : "all",
    color: null,
    beerColor: null,
    beerStyle: null,
    window: LINK_WINDOWS.includes(askedWindow) ? askedWindow : null,
    place: null,
    q: (query.get("q") ?? "").trim(),
    out: false,
    opened: query.get("entamees") === "1",
    rebuy: query.get("filtre") === "racheter",
    elsewhere: query.get("filtre") === "ailleurs",
    todo: query.get("filtre") === "completer",
    view: savedView(),
  };
  // Retour arrière : filtres et recherche tels qu'on les avait laissés.
  const FILTER_KEYS = ["type", "color", "beerColor", "beerStyle", "window", "place", "q", "out", "opened", "rebuy", "elsewhere", "todo"];
  if (remembered) {
    for (const key of FILTER_KEYS) if (Object.hasOwn(remembered, key)) state[key] = remembered[key];
    if (state.type !== "all" && !presentTypes.includes(state.type)) state.type = "all";
    if (state.place && !places.some((place) => place.id === state.place)) state.place = null;
  }
  const keep = () => remember(Object.fromEntries(FILTER_KEYS.map((key) => [key, state[key]])));
  const base = "#/cave";
  const results = h("div", { class: "stack stack--lg", "aria-live": "polite" });
  const chipsBox = h("div");
  const filtersBtn = filterButton(() => openFilters());
  let sheetBody = null;

  const windowOf = (item, filter) => (filter === "now" ? ["ready", "ending"].includes(item.window) : item.window === filter);
  function matches(item, { ignore = null } = {}) {
    // « À acheter » : en cave, plus en cave ou goûtées ailleurs, seulement les fiches marquées.
    // « Goûtés ailleurs » : les fiches qui n'ont jamais eu de bouteille, à part partout ailleurs.
    if (state.rebuy) {
      if (!item.rebuy_at) return false;
    } else if (state.elsewhere) {
      if (!item.elsewhere) return false;
    } else if (item.elsewhere || (state.out ? item.count > 0 : item.count === 0)) return false;
    if (ignore !== "type" && state.type !== "all" && item.type !== state.type) return false;
    if (ignore !== "color" && state.color && item.color !== state.color) return false;
    if (ignore !== "beerColor" && state.beerColor && item.beer_color !== state.beerColor) return false;
    if (ignore !== "beerStyle" && state.beerStyle && item.style !== state.beerStyle) return false;
    if (ignore !== "window" && state.window && !windowOf(item, state.window)) return false;
    if (ignore !== "place" && state.place && !item.places.includes(state.place)) return false;
    if (ignore !== "opened" && state.opened && !item.opened) return false;
    // « À compléter » : fiches venues d'un tableur, encore sans photo ni lien vers un site.
    if (ignore !== "todo" && state.todo && !item.to_complete) return false;
    if (!state.q) return true;
    return fold(`${item.name} ${item.producer} ${item.region} ${item.appellation} ${item.vintage ?? ""} ${item.subtype}`).includes(fold(state.q));
  }

  // Tout ce que les filtres proposent, compté selon les autres filtres choisis.
  function options() {
    const colors = ["all", "wine"].includes(state.type)
      ? data.colors.map((color) => ({ color, n: items.filter((item) => item.color === color && matches(item, { ignore: "color" })).length })).filter((o) => o.n > 0)
      : [];
    // Bière : couleur et style seulement quand on ne regarde que les bières, et parmi les valeurs présentes.
    const beers = state.type === "beer" ? items.filter((item) => item.type === "beer") : [];
    const present = (key, ignore, order) => {
      const values = [...new Set(beers.map((item) => item[key]).filter(Boolean))]
        .sort((a, b) => (order.includes(a) ? order.indexOf(a) : order.length) - (order.includes(b) ? order.indexOf(b) : order.length) || a.localeCompare(b));
      return values.map((value) => ({ value, n: beers.filter((item) => item[key] === value && matches(item, { ignore })).length })).filter((o) => o.n > 0 || state[ignore] === o.value);
    };
    const beerColors = present("beer_color", "beerColor", BEER_COLORS);
    const beerStyles = present("style", "beerStyle", BEER_STYLES);
    return {
      colors: colors.length > 1 || state.color ? colors : [],
      beerColors: beerColors.length > 1 || state.beerColor ? beerColors : [],
      beerStyles: beerStyles.length > 1 || state.beerStyle ? beerStyles : [],
      windows: LINK_WINDOWS
        .filter((filter) => filter !== "ready" || state.window === "ready")
        .map((filter) => ({ filter, n: items.filter((item) => windowOf(item, filter) && matches(item, { ignore: "window" })).length }))
        .filter((o) => o.n > 0 || state.window === o.filter),
      places: places.length > 1 ? places.filter((place) => place.bottles > 0) : [],
      out: items.filter((item) => item.count === 0 && !item.elsewhere).length,
      rebuy: items.filter((item) => item.rebuy_at).length,
      elsewhere: items.filter((item) => item.elsewhere).length,
      todo: items.filter((item) => item.to_complete && matches(item, { ignore: "todo" })).length,
      opened: items.filter((item) => matches(item, { ignore: "opened" })).reduce((sum, item) => sum + item.opened, 0),
    };
  }

  const toggle = {
    type: (type) => ({
      type, color: type === "wine" || type === "all" ? state.color : null,
      beerColor: type === "beer" ? state.beerColor : null, beerStyle: type === "beer" ? state.beerStyle : null,
    }),
    beerColor: (color) => ({ beerColor: state.beerColor === color ? null : color }),
    beerStyle: (style) => ({ beerStyle: state.beerStyle === style ? null : style }),
    color: (color) => ({ color: state.color === color ? null : color }),
    window: (filter) => ({ window: state.window === filter ? null : filter }),
    place: (id) => ({ place: state.place === id ? null : id }),
    out: () => ({ out: !state.out, rebuy: false, elsewhere: false }),
    rebuy: () => ({ rebuy: !state.rebuy, out: false, elsewhere: false }),
    elsewhere: () => ({ elsewhere: !state.elsewhere, out: false, rebuy: false, opened: false }),
    opened: () => ({ opened: !state.opened }),
    todo: () => ({ todo: !state.todo }),
  };
  // Filtres en cours, type compris : leur nombre est porté par le bouton « Filtres ».
  const activeCount = () => [state.type !== "all", state.opened, state.todo, state.elsewhere, state.rebuy, state.window, state.color, state.beerColor, state.beerStyle, state.place, state.out].filter(Boolean).length;
  const beerColorLabel = (color) => [beerColorDot(color), beerColorText(color) || color];
  const colorLabel = (color) => [h("span", { class: `wine-dot wine-dot--${color}`, "aria-hidden": "true" }), t(`cellar.color.short.${color}`)];
  const placeName = (id) => places.find((place) => place.id === id)?.name ?? "";

  // Sous la recherche : les filtres choisis, chacun retiré par sa croix.
  function activeChips() {
    const one = (text, next, key, label = text) => activeChip(label, text, () => {
      change(next);
      filtersBtn.focus();
    }, `active:${key}`);
    return activeRow([
      state.type !== "all" && one(t(`cellar.type.${state.type}`), toggle.type("all"), "type"),
      state.opened && one(t("cellar.filters.opened"), { opened: false }, "opened"),
      state.todo && one(t("cellar.filters.todo"), { todo: false }, "todo"),
      state.elsewhere && one(t("cellar.filters.elsewhere"), { elsewhere: false }, "elsewhere"),
      state.rebuy && one(t("cellar.filters.rebuy"), { rebuy: false }, "rebuy"),
      state.window && one(t(`cellar.filter.window.${state.window}`), { window: null }, "window"),
      state.color && one(t(`cellar.color.short.${state.color}`), { color: null }, "color", colorLabel(state.color)),
      state.beerColor && one(beerColorText(state.beerColor) || state.beerColor, { beerColor: null }, "beerColor", beerColorLabel(state.beerColor)),
      state.beerStyle && one(styleText(state.beerStyle), { beerStyle: null }, "beerStyle"),
      state.place && one(placeName(state.place), { place: null }, "place"),
      state.out && one(t("cellar.filters.out"), { out: false }, "out"),
    ]);
  }

  // Feuille « Filtres » : le type et l'état d'abord, puis la garde, la couleur, l'emplacement.
  function sections(o) {
    const chip = (label, pressed, onClick, key) => filterChip(label, pressed, onClick, `sheet:${key}`);
    return [
      presentTypes.length > 1 && filterSection(t("cellar.filters.type"), [
        chip(t("cellar.filter.all"), state.type === "all", () => change(toggle.type("all")), "type:all"),
        ...presentTypes.map((type) => chip(`${t(`cellar.type.${type}`)} · ${data.counts[type]}`, state.type === type, () => change(toggle.type(type)), `type:${type}`)),
      ]),
      filterSection(t("cellar.filters.beer_color"), o.beerColors.map(({ value, n }) => chip([...beerColorLabel(value), ` · ${n}`], state.beerColor === value, () => change(toggle.beerColor(value)), `beerColor:${value}`))),
      filterSection(t("cellar.filters.beer_style"), o.beerStyles.map(({ value, n }) => chip(`${styleText(value)} · ${n}`, state.beerStyle === value, () => change(toggle.beerStyle(value)), `beerStyle:${value}`))),
      filterSection(t("cellar.filters.state"), [
        (o.opened > 0 || state.opened) && chip(t("cellar.filter.opened", { n: o.opened }), state.opened, () => change(toggle.opened()), "opened"),
        (o.elsewhere > 0 || state.elsewhere) && chip(t("cellar.filter.elsewhere", { n: o.elsewhere }), state.elsewhere, () => change(toggle.elsewhere()), "elsewhere"),
        (o.rebuy > 0 || state.rebuy) && chip(t("cellar.filter.rebuy", { n: o.rebuy }), state.rebuy, () => change(toggle.rebuy()), "rebuy"),
        (o.todo > 0 || state.todo) && chip(t("cellar.filter.todo", { n: o.todo }), state.todo, () => change(toggle.todo()), "todo"),
      ]),
      filterSection(t("cellar.filters.window"), o.windows.map(({ filter }) => chip(t(`cellar.filter.window.${filter}`), state.window === filter, () => change(toggle.window(filter)), `window:${filter}`))),
      filterSection(t("cellar.filters.color"), o.colors.map(({ color }) => chip(colorLabel(color), state.color === color, () => change(toggle.color(color)), `color:${color}`))),
      filterSection(t("cellar.filter.place"), o.places.map((place) => chip(`${place.name} · ${place.bottles}`, state.place === place.id, () => change(toggle.place(place.id)), `place:${place.id}`))),
      filterSection(t("cellar.filters.other"), [o.out > 0 && chip(t("cellar.filter.out", { n: o.out }), state.out, () => change(toggle.out()), "out")]),
    ].filter(Boolean);
  }

  function sheetContent(o) {
    const shown = items.filter((item) => matches(item)).length;
    const list = sections(o);
    return [
      list.length ? list : h("p", { class: "muted" }, t("cellar.filters.none")),
      h("div", { class: "sheet__actions" },
        activeCount() > 0 && h("button", { type: "button", class: "btn btn--secondary", onClick: () => change({ type: "all", window: null, color: null, beerColor: null, beerStyle: null, place: null, out: false, opened: false, rebuy: false, elsewhere: false, todo: false }) }, t("cellar.filters.clear")),
        h("button", { type: "button", class: "btn btn--primary", onClick: () => sheetBody?.closest("dialog")?.close() }, tn("cellar.filters.show", shown, { n: shown }))),
    ];
  }

  function openFilters() {
    sheetBody = h("div", { class: "stack" }, sheetContent(options()));
    const dialog = sheet(t("cellar.filters.title"), sheetBody);
    dialog.addEventListener("close", () => {
      sheetBody = null;
      filtersBtn.focus();
    });
  }

  function drawFilters() {
    const focused = document.activeElement?.dataset?.focusKey;
    const o = options();
    replaceChildren(chipsBox, activeChips());
    if (sheetBody) replaceChildren(sheetBody, sheetContent(o));
    filtersBtn.hidden = sections(o).length === 0;
    filtersBtn.setCount(activeCount());
    if (focused) document.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }

  function change(next) {
    Object.assign(state, next);
    keep();
    drawFilters();
    draw();
  }


  // Table (ordinateur) : colonnes choisies par type (réglage du compte), tri gardé sur l'appareil.
  const placeMap = new Map(places.map((place) => [place.id, place]));
  const sorts = savedSorts();
  let columns = data.table_columns;
  function columnSettings(type) {
    const chosen = new Set(columns[type]);
    const keys = TABLE_COLUMNS.map((c) => c.key).filter((key) => data.column_types[key].includes(type));
    const save = async (next) => {
      try {
        columns = (await saveCellarSettings({ table_columns: { [type]: next } })).table_columns;
      } catch (error) {
        toast(cellarErrorText(error));
      }
      replaceChildren(boxes, drawBoxes());
      draw();
    };
    const boxes = h("div", { class: "col-picker__boxes" });
    const drawBoxes = () => {
      const now = new Set(columns[type]);
      return keys.map((key) => {
        const input = h("input", { type: "checkbox", checked: now.has(key) });
        input.addEventListener("change", () => {
          if (input.checked) chosen.add(key);
          else chosen.delete(key);
          save(keys.filter((k) => chosen.has(k)));
        });
        return h("label", { class: "check" }, input, h("span", {}, columnLabel(key, type)));
      });
    };
    replaceChildren(boxes, drawBoxes());
    const reset = h("button", { type: "button", class: "btn btn--ghost col-picker__reset" }, t("cellar.col.reset"));
    reset.addEventListener("click", () => {
      chosen.clear();
      data.default_columns[type].forEach((key) => chosen.add(key));
      save([...data.default_columns[type]]);
    });
    // Fenêtre centrée et compacte : les cases sur deux colonnes, tout visible sans défiler.
    const dialog = sheet(t("cellar.col.title", { type: t(`cellar.group.${type}`) }), boxes, reset);
    dialog.classList.add("col-picker");
  }
  // Jauge touchée : le niveau se règle sur place, puis la liste se redessine.
  const onGauge = canWrite ? (item, gauge) => listLevelSheet(item, gauge, { toast, onChanged: rerender }) : null;
  const listOf = (list, type) => {
    if (state.view === "grid") return h("div", { class: "cellar-grid" }, list.map((item) => itemTile(item, { onGauge })));
    if (!DESKTOP.matches) return h("div", { class: "group cellar-list" }, list.map((item) => itemRow(item, { onGauge })));
    if (state.view === "cards") return h("div", { class: "cellar-cards" }, list.map((item) => itemRow(item, { onGauge })));
    return itemTable(list, {
      onGauge,
      keys: columns[type] ?? [],
      sort: sorts[type] ?? null,
      places: placeMap,
      id: type,
      onSort: (key, dir) => {
        sorts[type] = { key, dir };
        saveSorts(sorts);
        draw();
        results.querySelector(`[data-focus-key="sort:${type}:${key}"]`)?.focus();
      },
      onSettings: () => columnSettings(type),
    });
  };

  function draw() {
    if (!items.length) {
      replaceChildren(
        results,
        h(
          "div",
          { class: "card empty" },
          icon("wine", "icon--lg"),
          h("p", {}, t("cellar.empty")),
          canWrite && h("a", { class: "btn btn--primary", href: `#/cave/ajouter?foyer=${household.id}` }, icon("plus"), t("cellar.add")),
          canWrite && !household.places_limited && places.length === 0 && h("a", { class: "btn btn--secondary", href: `#/cave/emplacements?foyer=${household.id}` }, t("cellar.places.first")),
          canWrite && h("a", { class: "btn btn--ghost", href: `#/reglages/modules/cave/importer?foyer=${household.id}` }, icon("import"), t("cellar.import.title")),
        ),
      );
      return;
    }
    const shown = items.filter((item) => matches(item));
    if (!shown.length) {
      replaceChildren(results, h("p", { class: "card empty" }, t("cellar.nomatch")));
      return;
    }
    if (state.rebuy) {
      replaceChildren(results, rebuyGroups(shown, toast));
      return;
    }
    const groups = types.map((type) => ({ type, items: shown.filter((item) => item.type === type) })).filter((group) => group.items.length);
    // « À compléter » : un bandeau mène à la file qui les complète une par une.
    const todo = state.todo && canWrite && h("div", { class: "complete-band" }, icon("search"),
      h("span", {}, tn("cellar.todo.band", shown.length, { n: shown.length })),
      h("a", { class: "btn btn--soft btn--fit", href: `#/cave/completer?foyer=${household.id}` }, t("cellar.todo.start")));
    replaceChildren(
      results,
      todo,
      groups.map((group) =>
        h("section", { class: "stack stack--sm" },
          groups.length > 1 && h("h2", { class: "group-name" }, t(`cellar.group.${group.type}`)),
          listOf(group.items, group.type))),
    );
  }

  // Téléphone : un bouton passe de la liste aux vignettes. Ordinateur : trois choix,
  // la table, les cartes (la ligne du téléphone sur plusieurs colonnes) et les vignettes.
  const viewButton = h("button", { type: "button", class: "icon-btn cellar-view-toggle" });
  const VIEWS = [["list", "list"], ["cards", "columns"], ["grid", "grid"]];
  const viewChoice = h("div", { class: "view-choice", role: "group", "aria-label": t("cellar.view.label") },
    VIEWS.map(([view, name]) => h("button", { type: "button", "data-view": view, "aria-label": t(`cellar.view.choice.${view}`), title: t(`cellar.view.choice.${view}`), onClick: () => setView(view) }, icon(name))));
  function drawViewButton() {
    const next = state.view === "grid" ? "list" : "grid";
    replaceChildren(viewButton, icon(next));
    viewButton.setAttribute("aria-label", t(`cellar.view.${next}`));
    for (const button of viewChoice.children) button.setAttribute("aria-pressed", String(button.dataset.view === state.view));
  }
  function setView(view) {
    state.view = view;
    saveView(view);
    drawViewButton();
    draw();
  }
  viewButton.addEventListener("click", () => setView(state.view === "grid" ? "list" : "grid"));
  drawViewButton();

  const searchInput = h("input", { type: "search", class: "search__input", placeholder: t("cellar.search"), "aria-label": t("cellar.search"), enterkeyhint: "search", value: state.q });
  searchInput.addEventListener("input", () => {
    state.q = searchInput.value.trim();
    keep();
    drawFilters();
    draw();
  });
  const onWidth = () => draw();
  DESKTOP.addEventListener("change", onWidth);
  onLeave?.(() => DESKTOP.removeEventListener("change", onWidth));
  drawFilters();
  draw();
  const total = inCellar.reduce((sum, item) => sum + item.count, 0);

  return [
    h(
      "header",
      { class: "page-head cellar-head" },
      h("div", { class: "page-head__text" },
        householdButton(data, household, base, "kicker"),
        h("h1", { class: "title" }, t("cellar.title"), total > 0 && [" ", h("span", { class: "muted small cellar-head__total" }, t(total === 1 ? "cellar.total.one" : "cellar.total.other", { n: total }))])),
      canWrite && h("a", { class: "btn btn--primary cellar-head__add", href: `#/cave/ajouter?foyer=${household.id}` }, icon("plus"), t("cellar.add")),
      items.length > 0 && [viewButton, viewChoice],
      h("a", { class: "icon-btn", href: `#/cave/emplacements?foyer=${household.id}`, "aria-label": t("cellar.places.title") }, icon("layers")),
    ),
    h(
      "div",
      { class: "stack stack--sm list-head" },
      !canWrite && h("p", { class: "notice", role: "status" }, h("span", {}, h("strong", {}, t("stock.read_only")), " ", t("cellar.read_only.text"))),
      items.length > 0 && [h("div", { class: "cellar-search" }, h("label", { class: "search" }, icon("search", "icon--sm"), searchInput), filtersBtn), chipsBox],
    ),
    results,
    canWrite && items.length > 0 && h("div", { class: "fab-space cellar-fab-space", "aria-hidden": "true" }),
    canWrite && items.length > 0 && h("a", { class: "fab cellar-fab", href: `#/cave/ajouter?foyer=${household.id}`, "aria-label": t("cellar.add") }, icon("plus")),
  ];
}

// « À racheter » : groupé par dernier lieu d'achat, sinon par producteur ; « Copier la liste ».
// Jamais envoyé à Listo : on rachète chez un caviste, un producteur…
function rebuyGroups(items, toast) {
  const groups = new Map();
  for (const item of items) {
    const kind = item.bought_at ? "bought" : item.producer ? "producer" : "none";
    const name = item.bought_at || item.producer || "";
    const key = `${kind}:${fold(name)}`;
    if (!groups.has(key)) groups.set(key, { kind, name, items: [] });
    groups.get(key).items.push(item);
  }
  const order = { bought: 0, producer: 1, none: 2 };
  const sorted = [...groups.values()].sort((a, b) => order[a.kind] - order[b.kind] || fold(a.name).localeCompare(fold(b.name)));
  const title = (group) => (group.kind === "none" ? t("cellar.rebuy.group.none") : group.name);
  const lines = () => sorted.flatMap((group) => [title(group), ...group.items.map((item) => `- ${itemTitle(item)}`)]);
  return [
    sorted.map((group) =>
      h("section", { class: "stack stack--sm" },
        h("h2", { class: "group-name" }, title(group)),
        group.kind !== "none" && h("p", { class: "muted small" }, t(`cellar.rebuy.group.${group.kind}`)),
        h("div", { class: "group" }, group.items.map((item) => itemRow(item))))),
    copyButton(lines, toast, "btn--secondary", "cellar.rebuy.copy", "\n", "cellar.rebuy.copied"),
  ];
}
