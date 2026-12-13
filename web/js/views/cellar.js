// Cave du foyer : liste filtrée, fiche d'un vin ou d'un spiritueux (bouteilles, sorties,
// avis, dégustations), réglages de la personne.
import {
  addCellarBottles, addCellarTasting, applyWine, createHousehold, deleteCellarBottle, deleteCellarItem, deleteCellarTasting, getCellar, getCellarItem,
  getAiService, getCellarPlace, getCellarSettings, openCellarBottle, restoreCellarBottle, reviewCellarItem, saveCellarSettings, setCellarBottleLevel, setCellarRebuy, takeOutCellarBottle,
  updateCellarBottle, updateCellarTasting,
} from "../api.js";
import {
  attempt, categoryText, itemDot, cellarErrorText, itemRow, itemTable, itemTile, TABLE_COLUMNS, itemTitle, levelGauge, levelText, number, fieldOriginPill, parseNumber, placeText, slotText, sourceLine,
  styleText, typeText, volumeText, windowBadge, windowYears,
} from "../cellar-ui.js";
import { photoButton, pickerField, segmentedChoice } from "../components.js";
import { wasQueued } from "../offline.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";
import { confirmAction, formatDay, sheet, starRating, todayIso } from "../recipe-ui.js";
import { shareControls } from "../share.js";
import { copyButton } from "../shopping.js";
import { grapeMindsSheet } from "./cellar-grapeminds.js";
import { lmdwSearch, lmdwUpdateSheet } from "./cellar-lmdw.js";
import { readingStateText } from "./connections.js";

const WINDOW_FILTERS = ["now", "ending", "early", "past"];
// « ready » (prêtes, sans celles à boire vite) : seulement par l'adresse, depuis les statistiques.
const LINK_WINDOWS = [...WINDOW_FILTERS, "ready"];
const FLAVORS = ["sweetness", "acidity", "tannins", "alcohol", "body", "finish"];
const fold = (text) => String(text ?? "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
const dayText = (iso) => formatDay(iso, { day: "numeric", month: "short", year: "numeric" });
const shortDay = (iso) => formatDay(iso, { day: "numeric", month: "short" });
const FLAGS = ["non_chill_filtered", "natural_color", "limited_edition"];

function head(title, back, kicker, ...actions) {
  return h(
    "header",
    { class: "page-head" },
    back && h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
    h("div", { class: "page-head__text" }, kicker && h("p", { class: "muted small" }, kicker), h("h1", { class: "title" }, title)),
    ...actions,
  );
}

function householdSheet(data, current, base) {
  const dialog = sheet(
    t("stock.household.choose"),
    h(
      "div",
      { class: "group" },
      data.households.map((item) =>
        h(
          "a",
          { class: "row row--link", href: `${base}${base.includes("?") ? "&" : "?"}foyer=${item.id}`, "aria-current": item.id === current.id ? "true" : null, onClick: () => dialog.close() },
          h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, item.name), item.access === "read" && h("span", { class: "muted small" }, t("stock.read_only"))),
          item.id === current.id && icon("check", "accent-text"),
        ),
      ),
    ),
    h("a", { class: "btn btn--ghost btn--block", href: "#/reglages/foyers", onClick: () => dialog.close() }, t("households.title")),
  );
}

// « kicker » : petit, au-dessus du titre de la page.
export function householdButton(data, household, base, variant = null) {
  const kicker = variant === "kicker";
  const size = kicker ? "icon--xs" : "icon--sm";
  if (data.households.length <= 1) {
    return h("span", { class: kicker ? "household-kicker" : "household-switch household-switch--static" }, icon("home", size), household.name);
  }
  return h(
    "button",
    { type: "button", class: kicker ? "household-kicker household-kicker--button" : "household-switch", onClick: () => householdSheet(data, household, base), "aria-label": t("stock.household.current", { name: household.name }) },
    icon("home", size), household.name, icon("chev-d", size),
  );
}

// Aucun foyer lisible : en créer un, ou en rejoindre un.
export function noHousehold(data, profile, toast, rerender) {
  const firstName = (profile.user.name || "").split(" ")[0];
  return h(
    "div",
    { class: "card empty" },
    icon("wine", "icon--lg"),
    h("p", {}, t(data.households.length ? "cellar.no_access" : "cellar.no_household")),
    h("button", { type: "button", class: "btn btn--primary", onClick: async () => {
      if (await attempt(() => createHousehold(t("stock.household.default", { name: firstName || profile.user.name })), toast)) rerender();
    } }, icon("plus"), t("stock.household.create")),
    h("a", { class: "btn btn--secondary", href: "#/reglages/foyers" }, t("stock.household.join")),
  );
}

// --- Liste

// Vue de la liste, gardée sur l'appareil : lignes (avec la photo) ou vignettes.
const VIEW_KEY = "popote.cellar.view";
// Ordinateur : la liste devient une table aux colonnes alignées.
const DESKTOP = matchMedia("(min-width: 1024px)");

export function savedView() {
  try {
    return localStorage.getItem(VIEW_KEY) === "grid" ? "grid" : "list";
  } catch {
    return "list";
  }
}

export function saveView(view) {
  try {
    localStorage.setItem(VIEW_KEY, view);
  } catch {
    // Sans stockage, la vue revient en liste à la prochaine visite.
  }
}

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

export async function cellarView({ query, profile, toast, rerender, onLeave }) {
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
    window: LINK_WINDOWS.includes(askedWindow) ? askedWindow : null,
    place: null,
    q: (query.get("q") ?? "").trim(),
    out: false,
    opened: query.get("entamees") === "1",
    rebuy: query.get("filtre") === "racheter",
    view: savedView(),
  };
  const base = "#/cave";
  const results = h("div", { class: "stack stack--lg", "aria-live": "polite" });
  const chipsBox = h("div");
  const filterCount = h("span", { class: "icon-btn__badge", hidden: true });
  const filterButton = h("button", { type: "button", class: "icon-btn cellar-filter-btn", onClick: () => openFilters() }, icon("sliders"), filterCount);
  let sheetBody = null;

  const windowOf = (item, filter) => (filter === "now" ? ["ready", "ending"].includes(item.window) : item.window === filter);
  function matches(item, { ignore = null } = {}) {
    // « À racheter » : en cave ou plus en cave, seulement les fiches marquées.
    if (state.rebuy) {
      if (!item.rebuy_at) return false;
    } else if (state.out ? item.count > 0 : item.count === 0) return false;
    if (ignore !== "type" && state.type !== "all" && item.type !== state.type) return false;
    if (ignore !== "color" && state.color && item.color !== state.color) return false;
    if (ignore !== "window" && state.window && !windowOf(item, state.window)) return false;
    if (ignore !== "place" && state.place && !item.places.includes(state.place)) return false;
    if (ignore !== "opened" && state.opened && !item.opened) return false;
    if (!state.q) return true;
    return fold(`${item.name} ${item.producer} ${item.region} ${item.appellation} ${item.vintage ?? ""} ${item.subtype}`).includes(fold(state.q));
  }

  // Tout ce que les filtres proposent, compté selon les autres filtres choisis.
  function options() {
    const colors = ["all", "wine"].includes(state.type)
      ? data.colors.map((color) => ({ color, n: items.filter((item) => item.color === color && matches(item, { ignore: "color" })).length })).filter((o) => o.n > 0)
      : [];
    return {
      colors: colors.length > 1 || state.color ? colors : [],
      windows: LINK_WINDOWS
        .filter((filter) => filter !== "ready" || state.window === "ready")
        .map((filter) => ({ filter, n: items.filter((item) => windowOf(item, filter) && matches(item, { ignore: "window" })).length }))
        .filter((o) => o.n > 0 || state.window === o.filter),
      places: places.length > 1 ? places.filter((place) => place.bottles > 0) : [],
      out: items.filter((item) => item.count === 0).length,
      rebuy: items.filter((item) => item.rebuy_at).length,
      opened: items.filter((item) => matches(item, { ignore: "opened" })).reduce((sum, item) => sum + item.opened, 0),
    };
  }

  const toggle = {
    type: (type) => ({ type, color: type === "wine" || type === "all" ? state.color : null }),
    color: (color) => ({ color: state.color === color ? null : color }),
    window: (filter) => ({ window: state.window === filter ? null : filter }),
    place: (id) => ({ place: state.place === id ? null : id }),
    out: () => ({ out: !state.out, rebuy: false }),
    rebuy: () => ({ rebuy: !state.rebuy, out: false }),
    opened: () => ({ opened: !state.opened }),
  };
  // Filtres rangés derrière le bouton (téléphone) : garde, couleur, emplacement, bues.
  const rareCount = () => [state.window, state.color, state.place, state.out].filter(Boolean).length;

  const chip = (label, pressed, onClick, key) =>
    h("button", { type: "button", class: "filter-chip filter-chip--tap", "aria-pressed": String(pressed), "data-focus-key": key, onClick }, label);
  const colorLabel = (color) => [h("span", { class: `wine-dot wine-dot--${color}`, "aria-hidden": "true" }), t(`cellar.color.short.${color}`)];
  const placeName = (id) => places.find((place) => place.id === id)?.name ?? "";

  // Téléphone : une seule ligne défilante ; un filtre rare choisi y apparaît aussi, pour le retirer.
  function chipRow(o) {
    const typeChips = presentTypes.length > 1 && [
      chip(t("cellar.filter.all"), state.type === "all", () => change(toggle.type("all")), "type:all"),
      ...presentTypes.map((type) => chip(`${t(`cellar.type.${type}`)} · ${data.counts[type]}`, state.type === type, () => change(toggle.type(type)), `type:${type}`)),
    ];
    const stateChips = [
      (o.opened > 0 || state.opened) && chip(t("cellar.filter.opened", { n: o.opened }), state.opened, () => change(toggle.opened()), "opened"),
      (o.rebuy > 0 || state.rebuy) && chip(t("cellar.filter.rebuy", { n: o.rebuy }), state.rebuy, () => change(toggle.rebuy()), "rebuy"),
      state.window && chip(t(`cellar.filter.window.${state.window}`), true, () => change({ window: null }), "active:window"),
      state.color && chip(colorLabel(state.color), true, () => change({ color: null }), "active:color"),
      state.place && chip(placeName(state.place), true, () => change({ place: null }), "active:place"),
      state.out && chip(t("cellar.filter.out", { n: o.out }), true, () => change({ out: false }), "active:out"),
    ].filter(Boolean);
    if (!typeChips && !stateChips.length) return null;
    return h("div", { class: "filter-row cellar-chips", role: "group", "aria-label": t("cellar.filter.type") },
      typeChips, typeChips && stateChips.length > 0 && h("span", { class: "cellar-chips__sep", "aria-hidden": "true" }), stateChips);
  }

  // Feuille « Filtres » (téléphone) : les filtres plus rares, appliqués aussitôt.
  function sheetContent(o) {
    const shown = items.filter((item) => matches(item)).length;
    const section = (label, chips) => chips.length > 0 && h("div", { class: "stack stack--xs" }, h("p", { class: "label" }, label), h("div", { class: "filter-row filter-row--wrap", role: "group", "aria-label": label }, chips));
    return [
      section(t("cellar.filters.window"), o.windows.map(({ filter }) => chip(t(`cellar.filter.window.${filter}`), state.window === filter, () => change(toggle.window(filter)), `sheet:window:${filter}`))),
      section(t("cellar.filters.color"), o.colors.map(({ color }) => chip(colorLabel(color), state.color === color, () => change(toggle.color(color)), `sheet:color:${color}`))),
      section(t("cellar.filter.place"), o.places.map((place) => chip(`${place.name} · ${place.bottles}`, state.place === place.id, () => change(toggle.place(place.id)), `sheet:place:${place.id}`))),
      section(t("cellar.filters.other"), o.out > 0 ? [chip(t("cellar.filter.out", { n: o.out }), state.out, () => change(toggle.out()), "sheet:out")] : []),
      !o.windows.length && !o.colors.length && !o.places.length && !o.out && h("p", { class: "muted" }, t("cellar.filters.none")),
      h("div", { class: "sheet__actions" },
        rareCount() > 0 && h("button", { type: "button", class: "btn btn--secondary", onClick: () => change({ window: null, color: null, place: null, out: false }) }, t("cellar.filters.clear")),
        h("button", { type: "button", class: "btn btn--primary", onClick: () => sheetBody?.closest("dialog")?.close() }, tn("cellar.filters.show", shown, { n: shown }))),
    ];
  }

  function openFilters() {
    sheetBody = h("div", { class: "stack" }, sheetContent(options()));
    const dialog = sheet(t("cellar.filters.title"), sheetBody);
    dialog.addEventListener("close", () => {
      sheetBody = null;
      filterButton.focus();
    });
  }

  function drawFilters() {
    const focused = document.activeElement?.dataset?.focusKey;
    const o = options();
    replaceChildren(chipsBox, chipRow(o));
    if (sheetBody) replaceChildren(sheetBody, sheetContent(o));
    const rare = rareCount();
    filterButton.hidden = !o.windows.length && !o.colors.length && !o.places.length && !o.out;
    filterCount.hidden = rare === 0;
    filterCount.textContent = String(rare);
    filterButton.setAttribute("aria-label", rare ? t("cellar.filters.button.active", { n: rare }) : t("cellar.filters.title"));
    if (focused) document.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }

  function change(next) {
    Object.assign(state, next);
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
        return h("label", { class: "check" }, input, h("span", {}, t(`cellar.col.${key}`)));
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
    const dialog = sheet(t("cellar.col.title", { type: t(`cellar.group.${type}`) }), h("p", { class: "muted small col-picker__help" }, t("cellar.col.help")), boxes, reset);
    dialog.classList.add("col-picker");
  }
  const listOf = (list, type) => {
    if (state.view === "grid") return h("div", { class: "cellar-grid" }, list.map((item) => itemTile(item)));
    if (!DESKTOP.matches) return h("div", { class: "group cellar-list" }, list.map((item) => itemRow(item)));
    return itemTable(list, {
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
    replaceChildren(
      results,
      groups.map((group) =>
        h("section", { class: "stack stack--sm" },
          groups.length > 1 && h("h2", { class: "group-name" }, t(`cellar.group.${group.type}`)),
          listOf(group.items, group.type))),
    );
  }

  const viewButton = h("button", { type: "button", class: "icon-btn" });
  function drawViewButton() {
    const next = state.view === "grid" ? "list" : "grid";
    replaceChildren(viewButton, icon(next));
    viewButton.setAttribute("aria-label", t(`cellar.view.${next}`));
  }
  viewButton.addEventListener("click", () => {
    state.view = state.view === "grid" ? "list" : "grid";
    saveView(state.view);
    drawViewButton();
    draw();
  });
  drawViewButton();

  const searchInput = h("input", { type: "search", class: "search__input", placeholder: t("cellar.search"), "aria-label": t("cellar.search"), enterkeyhint: "search", value: state.q });
  searchInput.addEventListener("input", () => {
    state.q = searchInput.value.trim();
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
      items.length > 0 && viewButton,
      h("a", { class: "icon-btn", href: `#/cave/emplacements?foyer=${household.id}`, "aria-label": t("cellar.places.title") }, icon("layers")),
    ),
    h(
      "div",
      { class: "stack stack--sm list-head" },
      !canWrite && h("p", { class: "notice", role: "status" }, h("span", {}, h("strong", {}, t("stock.read_only")), " ", t("cellar.read_only.text"))),
      items.length > 0 && [h("div", { class: "cellar-search" }, h("label", { class: "search" }, icon("search", "icon--sm"), searchInput), filterButton), chipsBox],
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

// --- Bouteilles : ajout, sortie, déplacement

// Premières cases libres d'une grille, ligne par ligne.
export async function freeSlots(placeId, count) {
  const data = await getCellarPlace(placeId);
  const { rows, cols } = data.place;
  const taken = new Set(data.bottles.filter((b) => b.slot_row != null).map((b) => `${b.slot_row}:${b.slot_col}`));
  const free = [];
  for (let row = 1; row <= rows && free.length < count; row += 1) {
    for (let col = 1; col <= cols && free.length < count; col += 1) {
      if (!taken.has(`${row}:${col}`)) free.push([row, col]);
    }
  }
  return free;
}

// Emplacement et nombre de bouteilles, avec achat. Partagé avec l'ajout d'une fiche.
// Renvoie { node, read() } ; read() donne la liste des bouteilles ou un code d'erreur.
export function bottlesEditor(places, { count = 1, volume = null, limited = false } = {}) {
  const value = { count, place: places.length === 1 ? places[0].id : null, volume };
  const counter = h("span", { class: "stepper__value", "aria-live": "polite" });
  const slotsInfo = h("p", { class: "muted small", "aria-live": "polite" });
  const step = (delta) => {
    value.count = Math.max(1, Math.min(120, value.count + delta));
    counter.textContent = String(value.count);
    describe();
  };
  const stepper = h(
    "div",
    { class: "stepper", role: "group", "aria-label": t("cellar.bottles.count") },
    h("button", { type: "button", class: "stepper__btn", "aria-label": t("cellar.bottles.less"), onClick: () => step(-1) }, icon("minus")),
    counter,
    h("button", { type: "button", class: "stepper__btn", "aria-label": t("cellar.bottles.more"), onClick: () => step(1) }, icon("plus")),
  );
  counter.textContent = String(value.count);
  const placeChoice = h("div", { class: "filter-row filter-row--wrap", role: "radiogroup", "aria-label": t("cellar.place") });
  function drawPlaces() {
    replaceChildren(
      placeChoice,
      places.map((place) =>
        h("button", {
          type: "button", role: "radio", class: "filter-chip filter-chip--tap", "aria-checked": String(value.place === place.id),
          onClick: () => {
            value.place = value.place === place.id && !limited ? null : place.id;
            drawPlaces();
            describe();
          },
        }, placeText(place)),
      ),
    );
  }
  const describe = () => {
    const place = places.find((p) => p.id === value.place);
    slotsInfo.textContent = place?.kind === "grid" ? t("cellar.bottles.slots.auto") : "";
  };
  const volumes = [375, 500, 700, 750, 1500];
  const volumeChoice = h("div", { class: "filter-row filter-row--wrap", role: "radiogroup", "aria-label": t("cellar.bottle.volume") });
  function drawVolumes() {
    const list = value.volume && !volumes.includes(value.volume) ? [...volumes, value.volume].sort((a, b) => a - b) : volumes;
    replaceChildren(volumeChoice, list.map((ml) => h("button", {
      type: "button", role: "radio", class: "filter-chip filter-chip--tap", "aria-checked": String(value.volume === ml),
      onClick: () => {
        value.volume = value.volume === ml ? null : ml;
        drawVolumes();
      },
    }, volumeText(ml))));
  }
  const purchase = purchaseFields();
  drawPlaces();
  drawVolumes();
  describe();
  const row = (id, text, control) => h("div", { class: "form-row" }, h("label", { class: "label", for: id }, text), control);
  const node = h(
    "div",
    { class: "stack" },
    h("div", { class: "row row--bare" }, h("span", { class: "row__main row__title" }, t("cellar.bottles.count")), stepper),
    places.length > 0
      ? h("div", { class: "form-row" }, h("p", { class: "label" }, t("cellar.place")), placeChoice, slotsInfo)
      : h("p", { class: "muted small" }, t("cellar.place.none.hint")),
    h("div", { class: "form-row" }, h("p", { class: "label" }, t("cellar.bottle.volume")), volumeChoice),
    purchase.node,
  );

  async function read() {
    const bought = purchase.read();
    if (bought.error) return bought;
    if (limited && !value.place) return { error: "place_required" };
    const place = places.find((p) => p.id === value.place);
    const slots = place?.kind === "grid" ? await freeSlots(place.id, value.count).catch(() => []) : [];
    const bottles = Array.from({ length: value.count }, (_, index) => ({
      place_id: value.place,
      slot_row: slots[index]?.[0] ?? null,
      slot_col: slots[index]?.[1] ?? null,
      volume_ml: value.volume,
      ...bought,
    }));
    return { bottles };
  }
  return { node, read };
}

// Provenance d'une bouteille : achetée (prix, date et lieu d'achat) ou offerte (date de
// réception, « offerte par » facultatif). read() renvoie les champs de l'API, ou { error }.
function purchaseFields(initial = null) {
  let gift = Boolean(initial?.gift);
  const input = (id, attrs) => h("input", { class: "field", id, autocomplete: "off", ...attrs });
  const price = input("b-price", { inputmode: "decimal", placeholder: "0", value: initial?.price != null ? String(initial.price).replace(".", ",") : "" });
  const date = input("b-date", { type: "date", max: todayIso(), value: initial ? initial.purchased_on ?? "" : todayIso() });
  const where = input("b-where", { maxlength: "120", value: initial?.purchased_at ?? "" });
  const from = input("b-from", { maxlength: "120", value: initial?.gift_from ?? "" });
  const row = (id, label, control) => h("div", { class: "form-row" }, h("label", { class: "label", for: id }, label), control);
  const dateLabel = h("label", { class: "label", for: "b-date" });
  const priceRow = row("b-price", t("cellar.bottle.price"), price);
  const dates = h("div", {}, priceRow, h("div", { class: "form-row" }, dateLabel, pickerField(date)));
  const whereRow = row("b-where", t("cellar.bottle.purchased_at"), where);
  const fromRow = row("b-from", t("cellar.bottle.gift_from"), from);
  const choice = h("div", { class: "form-row" });
  function draw() {
    const focused = choice.contains(document.activeElement);
    replaceChildren(choice, h("p", { class: "label" }, t("cellar.bottle.origin")), segmentedChoice(
      t("cellar.bottle.origin"),
      ["bought", "gift"].map((id) => ({ id, content: t(`cellar.bottle.origin.${id}`) })),
      gift ? "gift" : "bought",
      (id) => {
        gift = id === "gift";
        draw();
      },
    ));
    if (focused) choice.querySelector('[aria-checked="true"]')?.focus();
    priceRow.hidden = gift;
    whereRow.hidden = gift;
    fromRow.hidden = !gift;
    dates.className = gift ? "stack" : "grid-2";
    dateLabel.textContent = t(gift ? "cellar.bottle.received_on" : "cellar.bottle.purchased_on");
  }
  draw();
  const node = h("div", { class: "stack" }, choice, dates, whereRow, fromRow);
  function read() {
    if (gift) return { gift: true, gift_from: from.value.trim(), price: null, purchased_on: date.value || null, purchased_at: "" };
    const amount = parseNumber(price.value);
    if (Number.isNaN(amount) || amount < 0) return { error: "price_invalid" };
    return { gift: false, gift_from: "", price: amount, purchased_on: date.value || null, purchased_at: where.value.trim() };
  }
  return { node, read };
}

function bottleLine(bottle) {
  const where = [placeText(bottle.place), slotText(bottle.slot_row, bottle.slot_col)].filter(Boolean).join(" · ");
  const origin = bottle.gift
    ? [bottle.gift_from ? t("cellar.bottle.gift.from", { name: bottle.gift_from }) : t("cellar.bottle.gift"), bottle.purchased_on && t("cellar.bottle.received", { date: dayText(bottle.purchased_on) })]
    : [bottle.price != null && t("cellar.bottle.price.value", { price: number(bottle.price, 2) }), bottle.purchased_on && t("cellar.bottle.bought", { date: dayText(bottle.purchased_on) })];
  const extra = [volumeText(bottle.volume_ml), ...origin].filter(Boolean).join(" · ");
  return { where: bottle.place_id ? where : t("cellar.place.none"), extra };
}

// --- Fiche

export async function cellarItemView({ params, query, profile, toast }) {
  const id = Number(params[0]);
  let item = await getCellarItem(id, todayIso());
  const box = h("div", { class: "item-layout" });
  const back = `#/cave?foyer=${item.household.id}`;
  const titleNode = h("h1", { class: "title" });
  // Onglet Recettes, seulement avec le module Recettes, chargé une fois pour la fiche :
  // un vin, les plats qui le prennent puis « À cuisiner avec » (accords) ; un spiritueux,
  // les cocktails qui le prennent.
  const recipesEnabled = profile.modules.some((module) => module.id === "recipes" && module.enabled);
  const cookBox = h("div", { class: "pairing-box stack stack--lg" });
  let cookTotal = 0;
  if (recipesEnabled) {
    import("./pairing.js").then(({ bottleUsesSection, wineRecipesSection }) => {
      const loaded = (total) => {
        cookTotal += total;
        if (total) draw();
      };
      replaceChildren(cookBox, bottleUsesSection(id, { onLoad: loaded }), item.type === "wine" && wineRecipesSection(id, { title: true, onLoad: loaded }));
    }).catch(() => {});
  }

  const refresh = (next) => {
    item = next;
    draw();
  };
  const act = async (action, message) => {
    const next = await attempt(action, toast);
    if (next) {
      // Sans réseau : la modification est notée sur le téléphone et partira plus tard.
      if (wasQueued(next)) toast(t("offline.queued"));
      else if (message) toast(message);
      refresh(next);
    }
    return next;
  };

  function outSheet(bottle, { finished = false } = {}) {
    let status = "drunk";
    let rating = null;
    const box2 = h("div", { class: "stack" });
    const comment = h("textarea", { class: "field", id: "out-comment", rows: "3", maxlength: "5000" });
    const guests = h("input", { class: "field", id: "out-guests", autocomplete: "off", maxlength: "600" });
    const date = h("input", { class: "field", id: "out-date", type: "date", value: todayIso(), max: todayIso() });
    const tasting = h(
      "section",
      { class: "stack stack--sm", "aria-labelledby": "out-tasting" },
      h("h3", { class: "card-title", id: "out-tasting" }, t("cellar.tasting.optional")),
      h("div", { class: "form-row" }, h("p", { class: "label" }, t("cellar.tasting.rating")), starRating(null, (value) => (rating = value), { label: t("cellar.tasting.rating") })),
      h("div", { class: "form-row" }, h("label", { class: "label", for: "out-comment" }, t("cellar.tasting.comment")), comment),
      h("div", { class: "form-row" }, h("label", { class: "label", for: "out-guests" }, t("cellar.tasting.guests")), guests, h("p", { class: "muted small field-hint" }, t("cellar.tasting.guests.hint"))),
      h("div", { class: "form-row" }, h("label", { class: "label", for: "out-date" }, t("cellar.tasting.date")), pickerField(date)),
    );
    const save = h("button", { type: "button", class: "btn btn--primary btn--block" }, t(finished ? "cellar.finished.confirm" : "cellar.out.confirm"));
    // Dernière bouteille de la fiche : « À racheter » proposé, décoché (un choix de la personne).
    const last = !item.rebuy_at && item.bottles.filter((b) => ["cellar", "opened"].includes(b.status)).length === 1;
    let rebuy = false;
    const rebuyBox = h("button", {
      type: "button", role: "checkbox", class: "pick-box", "aria-checked": "false", "aria-labelledby": "out-rebuy", "aria-describedby": "out-rebuy-hint",
      onClick: () => {
        rebuy = !rebuy;
        rebuyBox.setAttribute("aria-checked", String(rebuy));
        rebuyRow.classList.toggle("pick-row--off", !rebuy);
      },
    }, icon("check", "icon--sm"));
    const rebuyRow = last && h("div", { class: "pick-row pick-row--off" }, rebuyBox,
      h("span", { class: "row__main row__main--col" },
        h("span", { class: "row__title", id: "out-rebuy" }, t("cellar.rebuy.on")),
        h("span", { class: "muted small", id: "out-rebuy-hint" }, t("cellar.rebuy.last"))));
    replaceChildren(
      box2,
      !finished && segmentedChoice(t("cellar.out.status"), ["drunk", "gifted", "broken"].map((id2) => ({ id: id2, content: t(`cellar.status.${id2}`) })), status, (next) => {
        status = next;
        box2.querySelectorAll('[role="radio"]').forEach((button) => {
          const on = button.dataset.value === next;
          button.setAttribute("aria-checked", String(on));
          button.tabIndex = on ? 0 : -1;
        });
        tasting.hidden = next !== "drunk";
      }),
      tasting,
      rebuyRow,
      save,
    );
    const dialog = sheet(t(finished ? "cellar.finished.title" : "cellar.out.title", { name: itemTitle(item) }), box2);
    save.addEventListener("click", async () => {
      save.disabled = true;
      const text = comment.value.trim();
      const people = guests.value.split(",").map((g) => g.trim()).filter(Boolean);
      const body = { status, rebuy };
      if (status === "drunk" && (rating || text || people.length)) body.tasting = { rating, comment: text, guests: people, tasted_on: date.value || null };
      const next = await act(() => takeOutCellarBottle(bottle.id, body, todayIso()), t(finished ? "cellar.finished.done" : `cellar.out.done.${status}`));
      save.disabled = false;
      if (next) dialog.close();
    });
  }

  function moveSheet(bottle) {
    const choices = item.places_list;
    const dialog = sheet(
      t("cellar.move.title"),
      h(
        "div",
        { class: "group" },
        choices.map((place) =>
          h("button", {
            type: "button", class: "row row--link row--button",
            onClick: async () => {
              if (place.kind === "grid") {
                dialog.close();
                location.hash = `#/cave/emplacements/${place.id}?deplacer=${bottle.id}&fiche=${item.id}`;
                return;
              }
              const next = await act(() => updateCellarBottle(bottle.id, { ...bottleBody(bottle), place_id: place.id, slot_row: null, slot_col: null }, todayIso()), t("cellar.move.done"));
              if (next) dialog.close();
            },
          },
          h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, placeText(place)), h("span", { class: "muted small" }, t(`cellar.place.kind.${place.kind}`))),
          place.id === bottle.place_id && icon("check", "accent-text"),
          icon("chev-r", "muted")),
        ),
      ),
      !item.household.places_limited && h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: async () => {
        const next = await act(() => updateCellarBottle(bottle.id, { ...bottleBody(bottle), place_id: null, slot_row: null, slot_col: null }, todayIso()), t("cellar.move.done"));
        if (next) dialog.close();
      } }, t("cellar.move.none")),
    );
  }

  // Niveau par quarts : un choix enregistré tout de suite ; onPicked (fermer la feuille)
  // suit un choix enregistré, ou le niveau actuel touché de nouveau.
  function levelPicker(bottle, { onPicked = null } = {}) {
    let current = bottle.level;
    const buttons = [4, 3, 2, 1].map((level) =>
      h("button", {
        type: "button", role: "radio", "aria-checked": String(level === current), "data-level": String(level),
        onClick: async () => {
          if (level === current) {
            onPicked?.();
            return;
          }
          if (await act(() => setCellarBottleLevel(bottle.id, level, todayIso()), t("cellar.level.saved"))) {
            current = level;
            buttons.forEach((button) => button.setAttribute("aria-checked", String(Number(button.dataset.level) === current)));
            onPicked?.();
          }
        },
      }, levelGauge(level, { label: false }), h("span", {}, levelText(level))));
    return h("div", { class: "stack stack--sm" },
      h("p", { class: "label", id: "level-label" }, t("cellar.level.title")),
      h("div", { class: "level-pick", role: "radiogroup", "aria-labelledby": "level-label" }, buttons));
  }

  // Achat ou cadeau d'une bouteille en cave ; au choix, pour toutes les bouteilles de ce vin.
  function purchaseSheet(bottle) {
    const fields = purchaseFields(bottle);
    const others = item.bottles.filter((b) => b.id !== bottle.id && b.id > 0 && ["cellar", "opened"].includes(b.status));
    const all = others.length > 0 && h("input", { type: "checkbox", id: "purchase-all", checked: true });
    const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
    const save = h("button", { type: "button", class: "btn btn--primary btn--block" }, t("common.save"));
    const dialog = sheet(
      t("cellar.purchase.title"),
      status,
      h("div", { class: "stack" },
        fields.node,
        all && h("label", { class: "check", for: "purchase-all" }, all, h("span", {}, t("cellar.purchase.all", { n: others.length + 1 }))),
        save),
    );
    save.addEventListener("click", async () => {
      replaceChildren(status);
      const values = fields.read();
      if (values.error) {
        replaceChildren(status, h("p", {}, t(`cellar.error.${values.error}`)));
        status.focus();
        return;
      }
      const targets = all?.checked ? [bottle, ...others] : [bottle];
      save.disabled = true;
      const next = await act(async () => {
        let last = null;
        for (const target of targets) last = await updateCellarBottle(target.id, { ...bottleBody(target), ...values }, todayIso());
        return last;
      }, t("common.saved"));
      save.disabled = false;
      if (next) dialog.close();
    });
  }

  function bottleSheet(bottle) {
    const { where, extra } = bottleLine(bottle);
    const opened = bottle.status === "opened";
    const dialog = sheet(
      where,
      extra && h("p", { class: "muted small" }, extra),
      opened && h("p", { class: "notice", role: "status" }, t("cellar.bottle.opened.since", { date: dayText(bottle.opened_on) })),
      opened && levelPicker(bottle),
      h(
        "div",
        { class: "stack stack--sm" },
        h("button", { type: "button", class: "btn btn--primary btn--block", onClick: () => {
          dialog.close();
          outSheet(bottle, { finished: opened });
        } }, t(opened ? "cellar.finished.action" : "cellar.out.action")),
        bottle.status === "cellar" && h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: async () => {
          if (await act(() => openCellarBottle(bottle.id, todayIso()), t("cellar.opened.done"))) dialog.close();
        } }, t("cellar.open.action")),
        h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => {
          dialog.close();
          moveSheet(bottle);
        } }, t("cellar.move.action")),
        h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => {
          dialog.close();
          purchaseSheet(bottle);
        } }, t("cellar.purchase.title")),
        opened && h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: async () => {
          if (await act(() => restoreCellarBottle(bottle.id, todayIso()), t("cellar.closed.done"))) dialog.close();
        } }, t("cellar.open.undo")),
        h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: async () => {
          const ok = await confirmAction({ title: t("cellar.bottle.delete.title"), text: t("cellar.bottle.delete.text"), confirm: t("cellar.bottle.delete"), danger: true });
          if (ok && (await act(() => deleteCellarBottle(bottle.id, todayIso()), t("cellar.bottle.deleted")))) dialog.close();
        } }, t("cellar.bottle.delete")),
      ),
    );
  }

  function addBottlesSheet() {
    const editor = bottlesEditor(item.places_list, { limited: item.household.places_limited });
    const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
    const save = h("button", { type: "button", class: "btn btn--primary btn--block" }, t("cellar.bottles.add.confirm"));
    const dialog = sheet(t("cellar.bottles.add"), status, editor.node, save);
    save.addEventListener("click", async () => {
      replaceChildren(status);
      save.disabled = true;
      const result = await editor.read();
      if (result.error) {
        replaceChildren(status, h("p", {}, t(`cellar.error.${result.error}`)));
        status.focus();
        save.disabled = false;
        return;
      }
      const next = await act(() => addCellarBottles(item.id, result.bottles, todayIso()), t(result.bottles.length === 1 ? "cellar.bottles.added.one" : "cellar.bottles.added.other", { n: result.bottles.length }));
      save.disabled = false;
      if (next) dialog.close();
    });
  }

  function tastingSheet(tasting = null) {
    let rating = tasting?.rating ?? null;
    const comment = h("textarea", { class: "field", id: "t-comment", rows: "4", maxlength: "5000" });
    comment.value = tasting?.comment ?? "";
    const guests = h("input", { class: "field", id: "t-guests", autocomplete: "off", maxlength: "600", value: (tasting?.guests ?? []).join(", ") });
    const date = h("input", { class: "field", id: "t-date", type: "date", value: tasting?.tasted_on ?? todayIso(), max: todayIso() });
    const save = h("button", { type: "button", class: "btn btn--primary btn--block" }, t("common.save"));
    const dialog = sheet(
      t(tasting ? "cellar.tasting.edit" : "cellar.tasting.add"),
      h("div", { class: "form-row" }, h("p", { class: "label" }, t("cellar.tasting.rating")), starRating(rating, (value) => (rating = value), { label: t("cellar.tasting.rating") })),
      h("div", { class: "form-row" }, h("label", { class: "label", for: "t-comment" }, t("cellar.tasting.comment")), comment),
      h("div", { class: "form-row" }, h("label", { class: "label", for: "t-guests" }, t("cellar.tasting.guests")), guests, h("p", { class: "muted small field-hint" }, t("cellar.tasting.guests.hint"))),
      h("div", { class: "form-row" }, h("label", { class: "label", for: "t-date" }, t("cellar.tasting.date")), pickerField(date)),
      save,
      tasting && h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: async () => {
        const ok = await confirmAction({ title: t("cellar.tasting.delete.title"), confirm: t("cellar.tasting.delete"), danger: true });
        if (ok && (await act(() => deleteCellarTasting(tasting.id, todayIso()), t("cellar.tasting.deleted")))) dialog.close();
      } }, t("cellar.tasting.delete")),
    );
    save.addEventListener("click", async () => {
      save.disabled = true;
      const body = { rating, comment: comment.value.trim(), guests: guests.value.split(",").map((g) => g.trim()).filter(Boolean), tasted_on: date.value || null };
      const next = await act(() => (tasting ? updateCellarTasting(tasting.id, body, todayIso()) : addCellarTasting(item.id, body, todayIso())), t("cellar.tasting.saved"));
      save.disabled = false;
      if (next) dialog.close();
    });
  }

  // Spiritueux : la source est dite une fois, en pied de page ; seuls les avertissements
  // (valeur déduite, lecture à vérifier) restent à côté du champ. Le vin garde ses pastilles.
  const fieldPill = (key) => fieldOriginPill(item.provenance[key], item.type);

  function detailRows() {
    const d = item.details;
    const row = (key, label, value) =>
      value != null && value !== "" && value !== false && h("div", { class: "detail-cell", "data-key": key }, h("dt", {}, label, fieldPill(key)), h("dd", {}, String(value)));
    const list = (value) => (value?.length ? value.join(", ") : "");
    const rows = [
      row("producer", t(item.type === "wine" ? "cellar.field.producer.wine" : "cellar.field.producer.spirit"), item.producer),
      item.type === "wine" && row("color", t("cellar.field.color"), item.color && t(`cellar.color.short.${item.color}`)),
      item.type === "other_spirit" && row("subtype", t("cellar.field.subtype"), item.subtype),
      row("appellation", t("cellar.field.appellation"), d.appellation),
      row("category", t(item.type === "gin" ? "cellar.field.style" : "cellar.field.category"), ["whisky", "rum"].includes(item.type) && d.category && categoryText(item)),
      row("bottler", t("cellar.field.bottler"), d.bottler && t(`cellar.bottler.${d.bottler}`)),
      row("region", t(item.type === "rum" ? "cellar.field.zone" : "cellar.field.region"), item.region),
      row("country", t("cellar.field.country"), item.country),
      row("vintage", t("cellar.field.vintage"), item.vintage),
      row("grapes", t("cellar.field.grapes"), list(d.grapes)),
      row("age", t("cellar.field.age"), d.age != null && t("cellar.age.value", { n: d.age })),
      row("cask", t("cellar.field.cask"), d.cask),
      row("peat", t("cellar.field.peat"), d.peat && t(`cellar.peat.long.${d.peat}`)),
      row("style", t("cellar.field.style"), d.style && styleText(d.style)),
      row("sugar", t("cellar.field.sugar"), d.sugar != null && t("cellar.sugar.value", { n: number(d.sugar) })),
      row("botanicals", t("cellar.field.botanicals"), list(d.botanicals)),
      row("abv", t("cellar.field.abv"), item.abv != null && `${number(item.abv)} %`),
      row("drink_from", t("cellar.field.window"), windowYears(item)),
      row("peak", t("cellar.field.peak"), d.peak),
      row("serving_temp", t("cellar.field.serving_temp"), d.serving_temp),
      row("decanting", t("cellar.field.decanting"), d.decanting != null && t("cellar.decanting.value", { n: d.decanting })),
      row("pairings", t("cellar.field.pairings"), list(d.pairings)),
    ].filter(Boolean);
    return rows;
  }

  // Détails en cases sur deux colonnes, dans l'ordre de la fiche : une valeur longue prend
  // toute la largeur, et une case restée seule en fin de ligne s'élargit (pas de trou).
  function detailsGrid() {
    const rows = detailRows();
    if (!rows.length) return null;
    const wide = (row) => Math.max(row.querySelector("dd").textContent.length, row.querySelector("dt").textContent.trim().length * 0.75) > 20;
    let alone = null; // case étroite qui attend sa voisine sur la ligne
    for (const row of rows) {
      if (wide(row)) {
        alone?.classList.add("detail-cell--wide");
        alone = null;
        row.classList.add("detail-cell--wide");
      } else alone = alone ? null : row;
    }
    alone?.classList.add("detail-cell--wide");
    return h("dl", { class: "detail-grid" }, rows);
  }

  function detailsCard(canWrite) {
    const grid = detailsGrid();
    const grapeMinds = item.type === "wine" && canWrite && h("button", { type: "button", class: "link-button link-button--small", onClick: () => grapeMindsSheet({
      household: item.household.id, name: item.name, producer: item.producer, vintage: item.vintage, profile, toast,
      current: item,
      onApply: async (fields) => Boolean(await act(() => applyItem(fields), t("cellar.grapeminds.applied"))),
    }) }, icon("link", "icon--sm"), t("cellar.grapeminds.button"));
    if (!grid && !grapeMinds) return null;
    return h(
      "section",
      { class: "card stack stack--sm", "aria-labelledby": "item-details" },
      h("div", { class: "card-head" }, h("h2", { class: "card-title", id: "item-details" }, t("cellar.details.title")), grapeMinds),
      grid ?? h("p", { class: "muted small" }, t("cellar.details.none")),
    );
  }

  // Spiritueux sans fiche whisky.fr : la chercher par son nom, puis reprendre ce qu'on coche.
  function lmdwSearchSheet() {
    let dialog = null;
    const search = lmdwSearch({
      household: item.household.id, producer: item.producer, name: item.name, type: item.type, auto: true,
      onPick: (url) => {
        dialog.close();
        lmdwUpdateSheet({ item, url, onApplied: (action) => act(action, t("cellar.lmdw.link.done")) });
      },
    });
    dialog = sheet(t("cellar.lmdw.search.title"), search.node, h("p", { class: "muted small" }, t("cellar.lmdw.search.after")));
  }

  // Lien vers la fiche d'origine, en pied de page comme pour une recette.
  function sourceFooter() {
    const url = item.details.source_url;
    const lmdw = /^https:\/\/(www\.)?whisky\.fr\//.test(url ?? "");
    const searchButton = !lmdw && item.type !== "wine" && item.household.access === "write" && h("button", {
      type: "button", class: "link-button", onClick: lmdwSearchSheet,
    }, icon("search", "icon--xs"), t("cellar.lmdw.search.button"));
    if (!url) return searchButton ? h("p", { class: "recipe-footer muted small" }, searchButton) : null;
    // Une fiche lue sur whisky.fr peut être relue pour reprendre ce qui a changé ou manque.
    const update = lmdw && item.household.access === "write" && h("button", {
      type: "button", class: "link-button",
      onClick: () => lmdwUpdateSheet({ item, onApplied: (action) => act(action, t("cellar.lmdw.update.done")) }),
    }, icon("refresh", "icon--xs"), t("cellar.lmdw.update"));
    return h("p", { class: "recipe-footer muted small" },
      h("a", { class: "source-link", href: url, target: "_blank", rel: "noopener noreferrer" }, t(lmdw ? "cellar.lmdw.open" : "cellar.source.open"), icon("ext-link", "icon--xs")),
      update, searchButton);
  }

  function referenceNotes() {
    const d = item.details;
    const keys = ["nose", "palate", "finish"].filter((key) => d[key]);
    if (!keys.length) return null;
    // Textes longs : l'étiquette au-dessus du texte.
    return h(
      "div",
      { class: "stack" },
      h("div", { class: "stack" }, keys.map((key) =>
        h("div", { class: "stack stack--xs" }, h("p", { class: "muted small" }, t(`cellar.field.${key}`), " ", fieldPill(key)), h("p", { class: "pre-line" }, d[key])))),
    );
  }

  // Textes de la fiche, chacun sous son titre ; le profil de goût seulement si demandé.
  const DESCRIPTION_KEYS = ["description", "pairing_note", "window_note"];
  const hasFlavor = () => Boolean(item.details.flavor && Object.keys(item.details.flavor).length > 0);

  function texts(keys, { withFlavor = false } = {}) {
    const d = item.details;
    const sections = keys.filter((key) => d[key]);
    const flavor = withFlavor && hasFlavor();
    if (!sections.length && !flavor) return null;
    return h(
      "div",
      { class: "stack" },
      sections.map((key) =>
        h("div", { class: "stack stack--xs" }, h("h3", { class: "card-title" }, t(`cellar.field.${key}`)), h("p", { class: "pre-line" }, d[key]), item.type === "wine" && sourceLine(item.provenance[key]))),
      flavor && h(
        "div",
        { class: "stack stack--sm" },
        h("h3", { class: "card-title" }, t("cellar.field.flavor")),
        h("dl", { class: "flavor" }, FLAVORS.filter((key) => d.flavor[key] != null).map((key) =>
          h("div", { class: "flavor__row" },
            h("dt", {}, t(`cellar.flavor.${key}`)),
            h("dd", {}, h("span", { class: "flavor__bar", style: `--level: ${d.flavor[key] * 20}%`, role: "img", "aria-label": t("cellar.flavor.value", { n: d.flavor[key] }) }))))),
        sourceLine(item.provenance.flavor),
      ),
    );
  }

  function bottlesSection(canWrite) {
    const present = item.bottles.filter((b) => ["cellar", "opened"].includes(b.status));
    const gone = item.bottles.filter((b) => !["cellar", "opened"].includes(b.status));
    const line = (bottle) => {
      const { where, extra } = bottleLine(bottle);
      const opened = bottle.status === "opened";
      const content = [
        h("span", { class: "row__main row__main--col" },
          h("span", { class: "row__title" }, where),
          h("span", { class: "muted small" }, [opened && (bottle.opened_on ? t("cellar.opened.on", { date: shortDay(bottle.opened_on) }) : t("cellar.bottle.opened")), extra].filter(Boolean).join(" · "))),
        opened && bottle.level && levelGauge(bottle.level),
      ];
      return canWrite
        ? h("button", { type: "button", class: "row row--link row--button", "aria-label": t("cellar.bottle.actions", { where }), onClick: () => bottleSheet(bottle) }, content, icon("more", "muted"))
        : h("div", { class: "row" }, content);
    };
    return h(
      "div",
      { class: "stack stack--sm" },
      present.length > 0 ? h("div", { class: "group group--flat" }, present.map(line)) : h("p", { class: "muted small" }, t("cellar.bottles.none")),
      canWrite && h("button", { type: "button", class: "btn btn--soft btn--block", onClick: addBottlesSheet }, icon("plus"), t("cellar.bottles.add")),
      gone.length > 0 && h(
        "details",
        { class: "card" },
        h("summary", { class: "row__title" }, t("cellar.bottles.gone", { n: gone.length })),
        h("div", { class: "group group--flat" }, gone.map((bottle) =>
          h("div", { class: "row" },
            h("span", { class: "row__main row__main--col" },
              h("span", { class: "row__title" }, t(`cellar.status.${bottle.status}`)),
              h("span", { class: "muted small" }, [bottle.out_on && dayText(bottle.out_on), bottleLine(bottle).where].filter(Boolean).join(" · "))),
            canWrite && h("button", { type: "button", class: "btn btn--ghost btn--fit", onClick: () => act(() => restoreCellarBottle(bottle.id, todayIso()), t("cellar.restored")) }, t("cellar.restore"))))),
      ),
    );
  }

  function reviewsSection() {
    const mine = item.reviews.find((r) => r.mine);
    const others = item.reviews.filter((r) => !r.mine);
    const comment = h("textarea", { class: "field", id: "review-comment", rows: "3", maxlength: "5000", placeholder: t("cellar.review.placeholder") });
    comment.value = mine?.comment ?? "";
    let rating = mine?.rating ?? null;
    const save = (message) => act(() => reviewCellarItem(item.id, { rating, comment: comment.value.trim() }, todayIso()), message);
    return h(
      "div",
      { class: "stack stack--sm" },
      h(
        "div",
        { class: "stack stack--sm" },
        starRating(rating, (value) => {
          rating = value;
          save(t("cellar.review.saved"));
        }),
        h("label", { class: "visually-hidden", for: "review-comment" }, t("cellar.review.comment")),
        comment,
        h("button", { type: "button", class: "btn btn--secondary btn--fit", onClick: () => save(t("cellar.review.saved")) }, t("cellar.review.save")),
      ),
      others.length > 0 && h("div", { class: "group group--flat" }, others.map((review) =>
        h("div", { class: "row" },
          h("span", { class: "avatar avatar--xs", "aria-hidden": "true" }, (review.name || "?").charAt(0).toUpperCase()),
          h("span", { class: "row__main row__main--col" },
            h("span", { class: "row__title" }, review.name, review.rating != null && h("span", { class: "muted" }, ` · ${t("rating.value", { value: number(review.rating) })}`)),
            review.comment && h("span", { class: "muted small pre-line" }, review.comment))))),
    );
  }

  function tastingsSection() {
    return h(
      "div",
      { class: "stack stack--sm" },
      item.tastings.length > 0 && h("div", { class: "group group--flat" }, item.tastings.map((tasting) => {
        const content = [
          h("span", { class: "row__main row__main--col" },
            h("span", { class: "row__title" }, [dayText(tasting.tasted_on), tasting.name, tasting.rating != null && t("rating.value", { value: number(tasting.rating) })].filter(Boolean).join(" · ")),
            tasting.comment && h("span", { class: "small pre-line" }, tasting.comment),
            tasting.guests.length > 0 && h("span", { class: "muted small" }, t("cellar.tasting.with", { names: tasting.guests.join(", ") }))),
        ];
        return tasting.mine
          ? h("button", { type: "button", class: "row row--link row--button", "aria-label": t("cellar.tasting.edit.label", { date: dayText(tasting.tasted_on) }), onClick: () => tastingSheet(tasting) }, content, icon("pencil", "muted"))
          : h("div", { class: "row" }, content);
      })),
      h("button", { type: "button", class: "btn btn--soft btn--compact btn--block", onClick: () => tastingSheet() }, icon("plus"), t("cellar.tasting.add")),
    );
  }

  const presentBottles = () => item.bottles.filter((b) => ["cellar", "opened"].includes(b.status));
  // Bouteille entamée montrée en haut : la plus anciennement ouverte.
  const openedBottle = () => presentBottles().filter((b) => b.status === "opened").sort((a, b) => String(a.opened_on).localeCompare(String(b.opened_on)))[0];
  let busy = false;
  const once = async (action) => {
    if (busy) return;
    busy = true;
    try {
      await action();
    } finally {
      busy = false;
    }
  };

  // « − » : une bouteille sortie tout de suite, comme bue (l'entamée d'abord), avec « Annuler ».
  function quickOut() {
    return once(async () => {
      const bottle = openedBottle() ?? presentBottles()[0];
      if (!bottle) return;
      const next = await attempt(() => takeOutCellarBottle(bottle.id, { status: "drunk" }, todayIso()), toast);
      if (!next) return;
      refresh(next);
      toast(wasQueued(next) ? t("offline.queued.out") : t(next.count ? "cellar.qty.out.done" : "cellar.qty.out.last"), {
        label: t("common.undo"),
        onClick: async () => {
          const back = await attempt(() => restoreCellarBottle(bottle.id, todayIso(), { slot_row: bottle.slot_row, slot_col: bottle.slot_col }), toast);
          if (back) refresh(back);
        },
      });
    });
  }

  // « + » : une bouteille ajoutée tout de suite, comme la dernière (emplacement, contenance,
  // prix, achat ; première case libre d'un casier), avec « Annuler ».
  function quickAdd() {
    return once(async () => {
      const model = [...item.bottles].sort((a, b) => b.id - a.id)[0];
      const place = model && item.places_list.find((p) => p.id === model.place_id);
      if (!model || (model.place_id != null && !place)) {
        addBottlesSheet();
        return;
      }
      let slot = [null, null];
      // Sans réseau, pas de case : la bouteille ira dans l'emplacement, sans case.
      if (place?.kind === "grid" && navigator.onLine) {
        const free = await attempt(() => freeSlots(place.id, 1), toast);
        if (!free) return;
        slot = free[0] ?? slot;
      }
      const body = {
        place_id: model.place_id, slot_row: slot[0], slot_col: slot[1], volume_ml: model.volume_ml, price: model.price,
        purchased_on: model.purchased_on, purchased_at: model.purchased_at, barcode: model.barcode,
      };
      const known = new Set(item.bottles.map((b) => b.id));
      const next = await attempt(() => addCellarBottles(item.id, [body], todayIso()), toast);
      if (!next) return;
      refresh(next);
      const added = next.bottles.find((b) => !known.has(b.id));
      toast(t(wasQueued(next) ? "offline.queued.add" : "cellar.qty.add.done", { where: added ? bottleLine(added).where : "" }), added && {
        label: t("common.undo"),
        onClick: async () => {
          const back = await attempt(() => deleteCellarBottle(added.id, todayIso()), toast);
          if (back) refresh(back);
        },
      });
    });
  }

  // Niveau d'une bouteille entamée, d'un geste depuis le haut de la fiche.
  function levelSheet(bottle) {
    const dialog = sheet(
      t("cellar.level.sheet", { name: itemTitle(item) }),
      bottle.opened_on && h("p", { class: "notice", role: "status" }, t("cellar.bottle.opened.since", { date: dayText(bottle.opened_on) })),
      levelPicker(bottle, { onPicked: () => dialog.close() }),
      h("button", { type: "button", class: "btn btn--primary btn--block", onClick: () => {
        dialog.close();
        outSheet(bottle, { finished: true });
      } }, t("cellar.finished.action")),
    );
  }

  // Haut de la fiche, à côté de la photo : la note (ligne 1), puis « 2 bt » et un petit
  // « − | + » (ligne 2) ; à droite, sur les deux lignes, la jauge de l'entamée.
  function itemMeta(canWrite) {
    const n = presentBottles().length;
    const opened = openedBottle();
    const gaugeLabel = opened && t("cellar.qty.level.label", { level: opened.level ? levelText(opened.level) : t("cellar.bottle.opened") });
    const gauge = opened && (canWrite
      ? h("button", { type: "button", class: "qty-gauge", "aria-label": gaugeLabel, onClick: () => levelSheet(opened) }, levelGauge(opened.level ?? 4, { label: false }))
      : h("span", { class: "qty-gauge", role: "img", "aria-label": gaugeLabel }, levelGauge(opened.level ?? 4, { label: false })));
    return h(
      "div",
      { class: "item-meta" },
      householdRating(),
      h(
        "div",
        { class: "item-meta__qty" },
        h("p", { class: "item-meta__count" },
          h("span", { "aria-hidden": "true" }, h("span", { class: "item-meta__n" }, String(n)), " ", t("cellar.qty.short")),
          h("span", { class: "visually-hidden" }, `${n} ${tn("cellar.qty.unit", n)} ${t("cellar.qty.in_cellar")}`)),
        canWrite && h("span", { class: "qty-step qty-step--small" },
          h("button", { type: "button", "aria-label": t("cellar.qty.out"), disabled: n === 0, onClick: quickOut }, icon("minus")),
          h("button", { type: "button", "aria-label": t("cellar.qty.add"), onClick: quickAdd }, icon("plus"))),
      ),
      gauge,
    );
  }

  // Note du foyer en étoiles ; la toucher, ou « Noter » sans note, ouvre l'onglet « Avis ».
  function householdRating() {
    if (item.rating == null) {
      return h("p", { class: "item-rating" }, h("button", { type: "button", class: "link-button link-button--small", onClick: rateNow }, icon("star", "icon--sm"), t("cellar.rate")));
    }
    const value = number(item.rating);
    return h("p", { class: "item-rating" }, h(
      "button",
      { type: "button", class: "item-rating__button", "aria-label": t("cellar.rating.open", { value }), onClick: rateNow },
      h("span", { class: "item-rating__stars", "aria-hidden": "true" }, [1, 2, 3, 4, 5].map((n) => {
        const fill = Math.max(0, Math.min(1, item.rating - (n - 1)));
        return h("span", { class: "star", style: `--fill: ${fill * 100}%` }, icon("star", "star__empty"), h("span", { class: "star__full" }, icon("star")));
      })),
      h("span", { class: "small strong", "aria-hidden": "true" }, t("cellar.rating.short", { value })),
      item.rating_count > 1 && h("span", { class: "muted small", "aria-hidden": "true" }, tn("cellar.rating.count", item.rating_count, { count: item.rating_count })),
    ));
  }

  // Onglets sous les détails : le premier qui existe s'ouvre d'office, puis l'onglet
  // choisi est gardé pendant la visite de la fiche.
  let currentTab = null;
  const tabsBox = h("div", { class: "stack stack--sm" });

  function tabList(canWrite) {
    const d = item.details;
    const hasDescription = DESCRIPTION_KEYS.some((key) => d[key]);
    const hasNotes = ["nose", "palate", "finish", "tasting_note"].some((key) => d[key]) || hasFlavor();
    const section = (id, title, content) => content && h("section", { class: "stack stack--sm", "aria-labelledby": id }, h("h3", { class: "card-title", id }, title), content);
    return [
      hasDescription && { id: "description", label: t("cellar.tab.description"), content: () => texts(DESCRIPTION_KEYS) },
      hasNotes && { id: "notes", label: t("cellar.tab.notes"), content: () => [section("item-ref-notes", t("cellar.notes.title"), referenceNotes()), texts(["tasting_note"], { withFlavor: true })] },
      { id: "bottles", label: t("cellar.tab.bottles"), content: () => bottlesSection(canWrite) },
      { id: "review", label: t("cellar.tab.review"), content: () => [section("item-review", t("cellar.review.title"), reviewsSection()), section("item-tastings", t("cellar.tastings"), tastingsSection())] },
      cookTotal > 0 && { id: "cook", label: t("cellar.tab.cook"), content: () => cookBox },
    ].filter(Boolean);
  }

  function drawTabs({ focus = false } = {}) {
    const canWrite = item.household.access === "write";
    const tabs = tabList(canWrite);
    const current = tabs.find((tab) => tab.id === currentTab) ?? tabs[0];
    currentTab = current.id;
    const select = (id) => {
      currentTab = id;
      drawTabs({ focus: true });
    };
    const buttons = tabs.map((tab, index) => h("button", {
      type: "button", class: "tabs__tab", role: "tab", id: `item-tab-${tab.id}`, "aria-controls": "item-panel",
      "aria-selected": String(tab === current), tabindex: tab === current ? "0" : "-1",
      onClick: () => select(tab.id),
      onKeydown: (event) => {
        const to = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 }[event.key];
        if (to == null) return;
        event.preventDefault();
        select(tabs[(to + tabs.length) % tabs.length].id);
      },
    }, tab.label));
    replaceChildren(
      tabsBox,
      h("div", { class: "item-tabs" }, h("div", { class: "tabs", role: "tablist", "aria-label": t("cellar.tabs.label") }, buttons)),
      h("div", { class: "card stack item-panel", role: "tabpanel", id: "item-panel", "aria-labelledby": `item-tab-${current.id}` }, current.content()),
    );
    const active = buttons[tabs.indexOf(current)];
    if (focus) active.focus();
    // Barre qui défile de côté : l'onglet courant reste visible.
    requestAnimationFrame(() => {
      const list = active.parentElement;
      const box = list.getBoundingClientRect();
      const tab = active.getBoundingClientRect();
      if (tab.left < box.left) list.scrollLeft -= box.left - tab.left;
      else if (tab.right > box.right) list.scrollLeft += tab.right - box.right;
    });
  }

  function rateNow() {
    currentTab = "review";
    drawTabs();
    tabsBox.scrollIntoView({ behavior: "smooth", block: "start" });
    tabsBox.querySelector(".stars__input")?.focus({ preventScroll: true });
  }

  // « À racheter » : un signet dans l'en-tête, posé ou enlevé d'un geste (commun au foyer).
  const rebuyButton = item.household.access === "write" && h("button", {
    type: "button", class: "icon-btn icon-btn--flat icon-btn--toggle", "aria-label": t("cellar.rebuy.on"),
    onClick: () => once(async () => {
      const on = !item.rebuy_at;
      await act(() => setCellarRebuy(item.id, on, todayIso()), t(on ? "cellar.rebuy.added" : "cellar.rebuy.removed"));
    }),
  }, icon("bookmark"));

  // Partager : un lien public vers la fiche (jamais le stock, l'emplacement ni le prix).
  const share = shareControls({ kind: "bottle", objectId: item.id, title: itemTitle(item), toast, flat: true });

  function draw() {
    const canWrite = item.household.access === "write";
    titleNode.textContent = itemTitle(item);
    document.title = `${itemTitle(item)} · ${t("app.name")}`;
    if (rebuyButton) rebuyButton.setAttribute("aria-pressed", String(Boolean(item.rebuy_at)));
    drawTabs();
    replaceChildren(
      box,
      // Sur ordinateur, deux colonnes : la carte du haut et les détails à gauche,
      // les onglets et le bas de fiche à droite.
      h(
        "div",
        { class: "item-side" },
        h("div", { class: "card item-top" }, h(
          "div",
          { class: "cellar-hero" },
          item.photo_id ? photoButton(item.photo_id, "cellar-hero__photo", itemTitle(item)) : h("div", { class: "cellar-hero__photo cellar-hero__photo--empty", "aria-hidden": "true" }, itemDot(item), icon("bottle", "icon--lg")),
          h(
            "div",
            { class: "stack stack--xs cellar-hero__text" },
            // Le type seul : le domaine, la catégorie et le pays sont dans les détails.
            h("p", { class: "muted small" }, typeText(item)),
            FLAGS.some((flag) => item.details[flag]) && h("div", { class: "facts" }, FLAGS.filter((flag) => item.details[flag]).map((flag) => h("span", { class: "chip" }, t(`cellar.flag.${flag}`)))),
            h("div", { class: "row-actions row-actions--wrap" }, windowBadge(item.window), windowYears(item) && h("span", { class: "muted small" }, windowYears(item))),
            itemMeta(canWrite),
            item.rebuy_at && h("p", {}, h("span", { class: "chip chip--accent" }, icon("bookmark", "icon--xs"), t("cellar.rebuy.on"))),
            // Repère : prévue pour un repas partagé (aucune réservation, rien n'est retiré seul).
            (item.meals ?? []).map((meal) => h("p", {}, h("a", { class: "chip chip--accent cellar-meal", href: `#/repas/${meal.id}` }, icon("users", "icon--xs"),
              tn(meal.past ? "cellar.meal.past" : "cellar.meal.planned", meal.bottles ?? 1, { n: meal.bottles ?? 1, title: meal.title })))),
          ),
        )),
        detailsCard(canWrite),
      ),
      h(
        "div",
        { class: "item-main" },
        tabsBox,
        // Bas de fiche resserré : supprimer, puis la ligne du lien vers la source.
        h("div", { class: "item-end" }, canWrite && h("button", { type: "button", class: "btn btn--ghost btn--compact btn--danger-text", onClick: async () => {
          const ok = await confirmAction({ title: t("cellar.delete.title", { name: itemTitle(item) }), text: t("cellar.delete.text"), confirm: t("cellar.delete"), danger: true });
          if (!ok) return;
          if (await attempt(() => deleteCellarItem(item.id).then(() => true), toast)) {
            toast(t("cellar.deleted"));
            location.hash = back;
          }
        } }, t("cellar.delete")), sourceFooter()),
      ),
    );
  }

  const applyItem = (fields) => applyWine(item.id, fields, todayIso());

  draw();
  if (query.get("ajout") === "1" && item.household.access === "write") setTimeout(addBottlesSheet, 0);
  return [
    h(
      "header",
      { class: "page-head page-head--tight" },
      h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
      h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, item.household.name), titleNode),
      share.button,
      rebuyButton,
      item.household.access === "write" && h("a", { class: "icon-btn icon-btn--flat", href: `#/cave/${item.id}/modifier`, "aria-label": t("cellar.edit") }, icon("pencil")),
    ),
    box,
    share.status,
  ];
}

// Corps complet d'une bouteille pour PUT /bottles/{id} (déplacer garde l'achat).
export function bottleBody(bottle) {
  return {
    place_id: bottle.place_id ?? null,
    slot_row: bottle.slot_row ?? null,
    slot_col: bottle.slot_col ?? null,
    volume_ml: bottle.volume_ml ?? null,
    price: bottle.price ?? null,
    purchased_on: bottle.purchased_on ?? null,
    purchased_at: bottle.purchased_at ?? "",
    gift: Boolean(bottle.gift),
    gift_from: bottle.gift_from ?? "",
    barcode: bottle.barcode ?? null,
  };
}

// --- Réglages de la cave (personnels)

// Réglages › Modules › Cave : types affichés, alerte, et un lien vers la lecture par IA. Les
// connexions (lecture par IA, GrapeMinds) sont dans Mon compte, les emplacements sur la liste de la cave.
export async function cellarSettingsView({ profile, toast }) {
  const [first, ai] = await Promise.all([getCellarSettings(), getAiService()]);
  let settings = first;
  const box = h("div", { class: "stack stack--lg" });
  const TYPES = ["wine", "whisky", "rum", "gin", "other_spirit"];

  async function save(changes) {
    const next = await attempt(() => saveCellarSettings(changes), toast);
    if (next) settings = next;
    draw();
  }

  // Qui lit les étiquettes se règle dans Connexions › Lecture par IA (pour la cave et les
  // recettes) : ici, une ligne qui le dit et y mène.
  function readingSection() {
    return h(
      "section",
      { class: "stack stack--sm", "aria-labelledby": "cs-label" },
      h("h2", { class: "section-title", id: "cs-label" }, t("cellar.settings.reading")),
      h("div", { class: "group" }, h("a", { class: "row row--link", href: "#/reglages/connexions?ia" },
        h("span", { class: "module-icon module-icon--on" }, icon("camera")),
        h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("reading.title")), h("span", { class: "muted small" }, readingStateText(ai))),
        icon("chev-r", "muted"))),
      h("p", { class: "muted small section-help" }, t("cellar.settings.reading.help")),
    );
  }

  function draw() {
    const focused = document.activeElement?.dataset?.focusKey;
    replaceChildren(
      box,
      h(
        "section",
        { class: "stack stack--sm", "aria-labelledby": "cs-types" },
        h("h2", { class: "section-title", id: "cs-types" }, t("cellar.settings.types")),
        h("div", { class: "group" }, TYPES.map((type) => {
          const shown = !settings.hidden_types.includes(type);
          return h("div", { class: "row" },
            h("span", { class: "row__main row__title" }, t(`cellar.type.${type}`)),
            h("button", {
              type: "button", role: "switch", class: "switch", "aria-checked": String(shown), "aria-label": t("cellar.settings.show", { type: t(`cellar.type.${type}`) }),
              "data-focus-key": `type:${type}`,
              onClick: () => save({ hidden_types: shown ? [...settings.hidden_types, type] : settings.hidden_types.filter((x) => x !== type) }),
            }));
        })),
        h("p", { class: "muted small section-help" }, t("cellar.settings.types.help")),
      ),
      h(
        "section",
        { class: "stack stack--sm", "aria-labelledby": "cs-alert" },
        h("h2", { class: "section-title", id: "cs-alert" }, t("cellar.settings.alert")),
        h("div", { class: "card" }, segmentedChoice(t("cellar.settings.alert"), [3, 6, 12, 24].map((n) => ({ id: String(n), content: t("cellar.settings.months", { n }) })), String(settings.alert_months), (value) => save({ alert_months: Number(value) }))),
        h("p", { class: "muted small section-help" }, t("cellar.settings.alert.help")),
      ),
      readingSection(),
    );
    if (focused) box.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }
  draw();
  return [head(t("module.cellar"), "#/reglages/modules", t("settings.modules")), box];
}
