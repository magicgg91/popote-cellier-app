// Éléments communs aux écrans de la cave : textes d'une fiche, pastilles, erreurs.
import { ApiError, photoUrl } from "./api.js";
import { h, icon } from "./dom.js";
import { getLocale, t } from "./i18n.js";
import { apiErrorText, attempt as attemptWith } from "./errors.js";
import { formatDay } from "./recipe-ui.js";

// Refus du serveur → texte « cellar.error.<code> » (GrapeMinds et lecture d'étiquette compris).
export function cellarErrorText(error) {
  const detail = error instanceof ApiError && error.detail && typeof error.detail === "object" ? error.detail : {};
  return apiErrorText(error, "cellar", { params: { seconds: detail.retry_after ?? detail.seconds ?? 30 } });
}

export const attempt = (action, toast) => attemptWith(action, toast, cellarErrorText);

const numberFormats = new Map();
export function number(value, digits = 1) {
  const key = `${getLocale()}|${digits}`;
  if (!numberFormats.has(key)) numberFormats.set(key, new Intl.NumberFormat(getLocale(), { maximumFractionDigits: digits }));
  return numberFormats.get(key).format(value);
}

export function parseNumber(text) {
  const raw = String(text ?? "").trim().replace(",", ".");
  if (!raw) return null;
  const value = Number(raw);
  return Number.isFinite(value) ? value : NaN;
}

// « Clos des Essais 2019 »
export const itemTitle = (item) => (item.vintage ? `${item.name} ${item.vintage}` : item.name);

// « Vin rouge », « Whisky », « Cognac » (autre spiritueux nommé).
export function typeText(item) {
  if (item.type === "wine") return item.color ? t(`cellar.color.${item.color}`) : t("cellar.type.wine");
  if (item.type === "other_spirit" && item.subtype) return item.subtype;
  return t(`cellar.type.${item.type}`);
}

// Pastille de couleur (vin) ou de famille (bière, spiritueux), décorative.
export function itemDot(item) {
  const kind = item.type === "wine" ? item.color || "unknown" : item.type === "beer" ? "beer" : "spirit";
  return h("span", { class: `wine-dot wine-dot--${kind}`, "aria-hidden": "true" });
}

const WINDOW_TONES = { early: "badge", ready: "badge badge--success", ending: "badge badge--warn", past: "badge badge--danger" };
// type : une bière dit sa date limite (« À boire bientôt », « Date passée »), un vin sa garde.
export function windowBadge(window, type = null) {
  if (!window) return null;
  return h("span", { class: WINDOW_TONES[window] }, t(type === "beer" ? `cellar.beer.window.${window}` : `cellar.window.${window}`));
}

// Bière : « avant le 20 déc. 2026 » (la bouteille la plus pressée).
export function beforeText(item, options = { day: "numeric", month: "short", year: "numeric" }) {
  return item.best_before ? t("cellar.beer.before", { date: formatDay(item.best_before, options) }) : "";
}

// « 2024 – 2032 », « dès 2024 », « jusqu'en 2032 ».
export function windowYears(item) {
  const from = item.drink_from ?? item.details?.drink_from;
  const until = item.drink_until ?? item.details?.drink_until;
  if (from && until) return t("cellar.window.range", { from, until });
  if (from) return t("cellar.window.from", { from });
  if (until) return t("cellar.window.until", { until });
  return "";
}

// Catégorie d'un whisky ou d'un rhum, style d'un gin (code traduit, sinon texte libre).
export function categoryText(item) {
  const d = item.details ?? {};
  const category = item.category ?? d.category;
  if (category) return t(`cellar.category.${item.type}.${category}`);
  if (item.type === "gin" && d.style) return styleText(d.style);
  return "";
}

export const GIN_STYLES = ["london_dry", "plymouth", "old_tom", "navy_strength", "contemporary", "sloe", "other"];
// Bière : couleur et style (codes du serveur, `beer_styles.py`) ; un style hors liste reste un texte libre.
export const BEER_COLORS = ["blond", "white", "amber", "red", "brown", "black"];
export const BEER_STYLE_GROUPS = {
  lager: ["lager", "pils", "bock"],
  ale: ["pale_ale", "ipa", "neipa", "double_ipa", "session_ipa", "scotch_ale", "barley_wine"],
  belgian: ["dubbel", "tripel", "quadrupel", "saison", "biere_de_garde", "belgian_strong"],
  wheat: ["witbier", "weizen"],
  dark: ["stout", "imperial_stout", "porter"],
  sour: ["sour", "lambic", "fruit"],
  seasonal: ["christmas"],
};
export const BEER_STYLES = Object.values(BEER_STYLE_GROUPS).flat();
export const styleText = (style) =>
  GIN_STYLES.includes(style) ? t(`cellar.gin_style.${style}`) : BEER_STYLES.includes(style) ? t(`cellar.beer_style.${style}`) : style;
export const beerColorText = (color) => (BEER_COLORS.includes(color) ? t(`cellar.beer_color.${color}`) : "");
export const beerColorDot = (color) => h("span", { class: `wine-dot beer-dot--${color}`, "aria-hidden": "true" });

export const levelText = (level) => t(`cellar.level.${level}`);

// Petite bouteille remplie selon le niveau (4 pleine … 1 un quart), avec ou sans son texte.
export function levelGauge(level, { label = true } = {}) {
  return h(
    "span",
    { class: "level", role: "img", "aria-label": t("cellar.level.aria", { level: levelText(level) }) },
    h("span", { class: "level__bottle", "aria-hidden": "true" }, h("span", { class: "level__fill", style: `height: ${level * 25}%` })),
    label && h("span", { "aria-hidden": "true" }, levelText(level)),
  );
}

// Niveau montré dans la liste (l'entamée la plus ancienne, sinon la prochaine pleine) :
// toujours pour un spiritueux, pour un vin seulement une fois entamé, jamais pour une bière.
function listGauge(item) {
  const gauge = item.count > 0 && item.type !== "beer" ? item.gauge : null;
  if (!gauge || (item.type === "wine" && !gauge.opened)) return null;
  return gauge;
}

// La jauge, ou, avec onGauge, un bouton qui ouvre le choix du niveau sans ouvrir la fiche.
function gaugeOf(item, onGauge) {
  const gauge = listGauge(item);
  if (!gauge) return null;
  const visual = levelGauge(gauge.level, { label: false });
  if (!onGauge) return visual;
  return h("button", {
    type: "button", class: "gauge-btn", "data-focus-key": `gauge:${item.id}`,
    "aria-label": t("cellar.level.change", { name: itemTitle(item), level: levelText(gauge.level) }),
    onClick: () => onGauge(item, gauge),
  }, visual);
}

// Lien vers la fiche. Avec un bouton de niveau à l'intérieur, la ligne devient un bloc dont le
// lien couvre toute la surface (un bouton ne peut pas être dans un lien).
function itemLink(item, attrs, children, clickable) {
  const href = `#/cave/${item.id}`;
  if (!clickable) return h("a", { ...attrs, href }, children);
  return h("div", { ...attrs, class: `${attrs.class} has-stretch` }, h("a", { class: "stretch-link", href, "aria-label": itemTitle(item) }), children);
}

function countText(item) {
  if (!item.count) return t("cellar.count.none");
  return t(item.count === 1 ? "cellar.count.one" : "cellar.count.other", { n: item.count });
}

function shortCountText(item) {
  return t(item.count === 1 ? "cellar.count.short.one" : "cellar.count.short.other", { n: item.count });
}

// Photo de la fiche, sinon une bouteille dessinée.
// extra : classe en plus (taille), sans toucher au suffixe « --empty ».
export function itemThumb(item, className, extra = "") {
  const classes = (...names) => [...names, extra].filter(Boolean).join(" ");
  return item.photo_id
    ? h("img", { class: classes(className), src: photoUrl(item.photo_id, "thumb"), alt: "", loading: "lazy", decoding: "async" })
    : h("span", { class: classes(className, `${className}--empty`), "aria-hidden": "true" }, icon("bottle"));
}

// « ● Rouge · Domaine · Région » : la pastille seulement pour un vin, avec sa couleur en toutes lettres.
// Cases d'un casier (« B3, B4 ») dans une pastille bien visible ; lue « Cases B3, B4 ».
function slotBadge(slots, className) {
  if (!slots?.length) return null;
  const text = slots.join(", ");
  return h("span", { class: className },
    h("span", { class: "visually-hidden" }, t(slots.length === 1 ? "cellar.place.slots.one" : "cellar.place.slots.other", { slots: text })),
    h("span", { "aria-hidden": "true" }, text));
}

// « ● France · Domaine des Trois Chênes » : pays, puis domaine, marque ou distillerie.
// La pastille de couleur seulement pour un vin ; showType ajoute le type (pages qui mêlent les types).
// slots : cases d'un casier, en tête pour rester visibles.
function itemMeta(item, { where = null, showType = false, slots = null } = {}) {
  const kind = showType ? typeText(item) : item.type === "other_spirit" && item.subtype;
  const parts = [kind, item.country, item.producer, where?.length ? where.join(", ") : null].filter(Boolean);
  return h("span", { class: "muted small cellar-meta" },
    slotBadge(slots, "cellar-slot"),
    item.type === "wine" && item.color && itemDot(item),
    h("span", { class: "cellar-meta__text" }, parts.join(" · ")));
}

// « 46 % » : le degré, sans zéro inutile.
const abvText = (item) => (item.abv != null ? `${number(item.abv)}\u00a0%` : null);

// Troisième ligne : la région et la garde d'un vin (« Bourgogne · À boire »), le degré d'un spiritueux (« 46 % »),
// la couleur, le style et le degré d'une bière, avec sa date limite quand elle approche (« Blonde · Triple · 8,5 % · avant le 20 déc. »).
function itemState(item) {
  if (item.elsewhere) return tastedState(item);
  if (item.type === "beer") {
    const first = [beerColorText(item.beer_color), styleText(item.style), abvText(item)].filter(Boolean).join(" · ") || null;
    const soon = item.count && item.window ? h("span", { class: `cellar-state--${item.window}` }, beforeText(item, { day: "numeric", month: "short" })) : null;
    if (!first && !soon) return null;
    return h("span", { class: "small cellar-state" }, first, first && soon && " · ", soon);
  }
  const first = item.type === "wine" ? item.region || item.appellation || null : abvText(item);
  const window = item.count && item.window ? h("span", { class: `cellar-state--${item.window}` }, t(`cellar.window.${item.window}`)) : null;
  if (!first && !window) return null;
  return h("span", { class: "small cellar-state" }, first, first && window && " · ", window);
}

// Goûté ailleurs : « Goûté le 12 déc. · Bistrot du port ».
export function tastedState(item) {
  if (!item.tasted) return h("span", { class: "small cellar-state" }, t("cellar.elsewhere.badge"));
  const day = t("cellar.elsewhere.on", { date: formatDay(item.tasted.on) });
  return h("span", { class: "small cellar-state" }, item.tasted.place ? `${day} · ${item.tasted.place}` : day);
}

// Ordinateur, affichage en table : une ligne par fiche, colonnes alignées. Chacun choisit les colonnes
// de chaque type (réglage du compte) ; le nom et le nombre de bouteilles sont toujours là. L'ordre est fixe,
// le même que sur le serveur. value : ce qui s'affiche ; sort : la clé de tri (vide en dernier).
const WINDOW_ORDER = { past: 0, ending: 1, ready: 2, early: 3 };
const text = (value) => value || "";
export const TABLE_COLUMNS = [
  { key: "vintage", width: "104px", end: true, value: (i) => i.vintage ?? "", sort: (i) => i.vintage },
  { key: "color", width: "minmax(84px, 0.7fr)", value: (i) => (i.color ? t(`cellar.color.short.${i.color}`) : "") },
  { key: "country", width: "minmax(84px, 0.8fr)", value: (i) => text(i.country) },
  { key: "region", width: "minmax(104px, 1.1fr)", value: (i) => text(i.region || (i.type === "wine" ? i.appellation : "")) },
  { key: "appellation", width: "minmax(124px, 1.2fr)", value: (i) => text(i.appellation) },
  { key: "producer", width: "minmax(120px, 1.6fr)", value: (i) => text(i.producer) },
  { key: "category", width: "minmax(108px, 1fr)", value: (i) => categoryText(i) },
  { key: "beer_color", width: "minmax(84px, 0.7fr)", value: (i) => beerColorText(i.beer_color) },
  { key: "style", width: "minmax(108px, 1fr)", value: (i) => text(styleText(i.style)) },
  { key: "age", width: "64px", end: true, value: (i) => (i.age != null ? t("cellar.age.value", { n: i.age }) : ""), sort: (i) => i.age },
  { key: "abv", width: "68px", end: true, value: (i) => abvText(i) ?? "", sort: (i) => i.abv },
  { key: "ibu", width: "64px", end: true, value: (i) => (i.ibu != null ? String(i.ibu) : ""), sort: (i) => i.ibu },
  { key: "volumes", width: "minmax(96px, 0.8fr)", value: (i) => volumesText(i), sort: (i) => i.volumes?.find((v) => v.volume_ml)?.volume_ml },
  { key: "rating", width: "84px", end: true, value: (i) => (i.rating != null ? `${number(i.rating)} ★` : ""), sort: (i) => i.rating },
  { key: "my_rating", width: "72px", end: true, value: (i) => (i.my_rating != null ? `${number(i.my_rating)} ★` : ""), sort: (i) => i.my_rating },
  { key: "bought_at", width: "minmax(112px, 1fr)", value: (i) => text(i.bought_at) },
  { key: "places", width: "minmax(132px, 1.1fr)", value: (i, places) => i.places.map((id) => places.get(id)?.name).filter(Boolean).join(", ") },
  {
    key: "window", width: "128px",
    value: (i) => (i.count && i.window ? h("span", { class: `cellar-state--${i.window}` }, t(`cellar.window.${i.window}`)) : ""),
    sort: (i) => (i.count && i.window ? WINDOW_ORDER[i.window] : null),
  },
  {
    // Bière : la date limite la plus proche, en couleur quand elle approche ou est passée.
    key: "best_before", width: "112px",
    value: (i) => (i.count && i.best_before ? h("span", { class: i.window ? `cellar-state--${i.window}` : "" }, formatDay(i.best_before, { day: "numeric", month: "short", year: "numeric" })) : ""),
    sort: (i) => (i.count ? i.best_before : null),
  },
];
const NAME_COLUMN = { key: "name", sort: (i) => itemTitle(i) };
const COUNT_COLUMN = { key: "count", sort: (i) => i.count };

// Tri d'une colonne : nombres ou textes (sans accents ni casse) ; les cases vides toujours en dernier.
const collator = () => new Intl.Collator(getLocale(), { sensitivity: "base", numeric: true });
function sortItems(items, key, dir, places = new Map()) {
  const column = [NAME_COLUMN, COUNT_COLUMN, ...TABLE_COLUMNS].find((c) => c.key === key);
  if (!column) return items;
  const keyOf = column.sort ?? ((i) => { const v = column.value(i, places); return typeof v === "string" ? v : ""; });
  const compare = collator().compare;
  const sign = dir === "desc" ? -1 : 1;
  return [...items].sort((a, b) => {
    const x = keyOf(a), y = keyOf(b);
    const emptyX = x == null || x === "", emptyY = y == null || y === "";
    if (emptyX || emptyY) return emptyX === emptyY ? 0 : emptyX ? 1 : -1;
    return sign * (typeof x === "number" && typeof y === "number" ? x - y : compare(String(x), String(y)));
  });
}

// Titre d'une colonne : « Brasserie » plutôt que « Domaine ou marque » pour la bière.
export const columnLabel = (key, type) => t(key === "producer" && type === "beer" ? "cellar.field.producer.beer" : `cellar.col.${key}`);

// keys : colonnes choisies pour ce type ; sort : { key, dir } ; places : Map id → emplacement.
export function itemTable(items, { keys, sort = null, places = new Map(), id = "", onSort, onSettings, onGauge = null }) {
  const cols = keys.map((key) => TABLE_COLUMNS.find((c) => c.key === key)).filter(Boolean);
  const style = `grid-template-columns: ${["36px", "minmax(160px, 2.2fr)", ...cols.map((c) => c.width), "120px"].join(" ")}`;
  const withVintage = keys.includes("vintage");
  // En-tête : chaque titre trie la table (un second appui inverse l'ordre).
  const sortButton = (key, end = false) => {
    const label = columnLabel(key, id);
    const active = sort?.key === key;
    return h("button", {
      type: "button",
      class: `cellar-table__sort${end ? " cellar-table__sort--end" : ""}`,
      "data-focus-key": `sort:${id}:${key}`,
      "aria-label": active ? t(`cellar.col.sorted.${sort.dir}`, { col: label }) : t("cellar.col.sort", { col: label }),
      onClick: () => onSort(key, active && sort.dir === "asc" ? "desc" : "asc"),
    }, h("span", { class: "cellar-table__label" }, label), active && icon("arrow-up", `cellar-table__arrow cellar-table__arrow--${sort.dir}`));
  };
  const head = h("div", { class: "cellar-table__head", style },
    h("span"),
    h("span", { class: "cellar-table__c" }, sortButton("name")),
    ...cols.map((c) => h("span", { class: `cellar-table__c${c.end ? " cellar-table__c--end" : ""}` }, sortButton(c.key, c.end))),
    h("span", { class: "cellar-table__c cellar-table__c--end cellar-table__last" },
      sortButton("count", true),
      h("button", { type: "button", class: "cellar-table__gear", "aria-label": t("cellar.col.settings"), onClick: onSettings }, icon("gear"))));
  const shown = sort ? sortItems(items, sort.key, sort.dir, places) : items;
  return h("div", { class: "cellar-table" }, head, shown.map((item) => {
    const title = withVintage ? item.name : itemTitle(item);
    const gauge = gaugeOf(item, onGauge);
    return itemLink(item, { class: "cellar-table__row", style }, [
      itemThumb(item, "cellar-thumb", "cellar-thumb--sm"),
      h("span", { class: "cellar-table__c cellar-table__c--name" }, item.type === "wine" && item.color && itemDot(item), h("span", { class: "cellar-table__title", title }, title)),
      ...cols.map((c) => {
        const value = c.value(item, places);
        return h("span", { class: `cellar-table__c muted${c.end ? " cellar-table__c--end" : ""}`, title: typeof value === "string" && value ? value : null }, value);
      }),
      h("span", { class: "cellar-table__c cellar-table__c--count" }, gauge, countBadge(item, "cellar-count")),
    ], Boolean(onGauge && gauge));
  }));
}

function countBadge(item, className) {
  // Goûté ailleurs : la note des dégustations à la place du nombre de bouteilles.
  if (item.elsewhere) {
    const rating = item.tasted?.rating;
    return rating != null && h("span", { class: className },
      h("span", { "aria-hidden": "true" }, `★ ${number(rating)}`),
      h("span", { class: "visually-hidden" }, t("rating.value", { value: number(rating) })));
  }
  return h("span", { class: item.count ? className : `${className} ${className}--none` },
    h("span", { "aria-hidden": "true" }, item.count ? shortCountText(item) : t("cellar.count.none")),
    item.count > 0 && h("span", { class: "visually-hidden" }, countText(item)));
}

// Une ligne de fiche : liste de la cave, recherche globale, « À racheter ».
// Avec onClick, la ligne est un bouton (choisir une bouteille à déplacer dans un casier).
export function itemRow(item, { where = null, showType = false, slots = null, onClick = null, pressed = false, onGauge = null } = {}) {
  const content = [
    itemThumb(item, "cellar-thumb"),
    h("span", { class: "row__main row__main--col cellar-row__main" },
      h("span", { class: "row__title cellar-row__title" }, itemTitle(item)),
      itemMeta(item, { where, showType, slots }),
      itemState(item)),
  ];
  if (onClick) {
    return h("button", { type: "button", class: `row row--link row--button cellar-row${pressed ? " row--selected" : ""}`, "aria-pressed": String(pressed), onClick },
      content, h("span", { class: "cellar-row__end" }, countBadge(item, "cellar-count"), gaugeOf(item, null)));
  }
  const gauge = gaugeOf(item, onGauge);
  const sizes = item.count > 0 && volumesText(item, { always: false });
  return itemLink(item, { class: "row row--link cellar-row" }, [...content, h("span", { class: "cellar-row__end" },
    h("span", { class: "cellar-row__count" }, countBadge(item, "cellar-count"), sizes && h("span", { class: "muted small cellar-sizes" }, sizes)), gauge)], Boolean(onGauge && gauge));
}

// Une vignette : photo en grand, nombre de bouteilles et niveau par-dessus.
export function itemTile(item, { showType = false, slots = null, onGauge = null } = {}) {
  const gauge = gaugeOf(item, onGauge);
  return itemLink(item, { class: "cellar-tile" }, [
    h("span", { class: "cellar-tile__img" },
      itemThumb(item, "cellar-tile__photo"),
      countBadge(item, "cellar-tile__count"),
      slotBadge(slots, "cellar-slot cellar-tile__slot"),
      gauge && h("span", { class: "cellar-tile__level" }, gauge)),
    h("span", { class: "cellar-tile__name" }, itemTitle(item)),
    itemMeta(item, { showType }),
    itemState(item),
  ], Boolean(onGauge && gauge));
}

// Provenance d'un champ : étiquette, base (Open Food Facts, GrapeMinds), ou déduit.
// Pastille d'un champ selon le type : pour un spiritueux, la source n'est pas répétée
// à chaque champ (un seul lien en bas de la fiche) ; seuls les avertissements restent.
export function fieldOriginPill(entry, type) {
  if (!entry || type === "wine") return originPill(entry);
  const warning = entry.method === "deduced" || (entry.source === "label" && entry.confidence === "low");
  return warning ? originPill(entry) : null;
}

function originPill(entry) {
  if (!entry) return null;
  let tone = "label";
  let text = t("cellar.origin.label");
  if (entry.source === "grapeminds") {
    tone = "base";
    text = t("cellar.origin.grapeminds");
  } else if (entry.source === "openfoodfacts") {
    tone = "base";
    text = t("cellar.origin.openfoodfacts");
  } else if (["lmdw", "untappd", "vandb", "wdm"].includes(entry.source)) {
    tone = "base";
    text = t(`cellar.origin.${entry.source}`);
  } else if (entry.source === "assistant") {
    tone = "base";
    text = t("cellar.origin.assistant");
  }
  if (entry.method === "deduced") {
    tone = "deduced";
    text = entry.source === "label" ? t("cellar.origin.deduced") : `${text} · ${t("cellar.origin.estimated")}`;
  } else if (entry.source === "label" && entry.confidence === "low") {
    tone = "deduced";
    text = t("cellar.origin.check");
  }
  const source = t(`cellar.origin.source.${entry.source}`);
  return h("span", { class: `pill pill--${tone}`, title: source }, h("span", { class: "visually-hidden" }, `${source} : `), text);
}

// « Source : GrapeMinds » sous un texte long importé.
export function sourceLine(entry) {
  if (!entry) return null;
  return h("p", { class: "muted small" }, t(`cellar.origin.source.${entry.source}`));
}

export const placeText = (place) => (place ? `${place.room} › ${place.name}` : t("cellar.place.none"));

// Case d'une grille : « B3 » (ligne en lettre, colonne en chiffre).
export function slotText(row, col) {
  if (row == null) return "";
  return `${String.fromCharCode(64 + row)}${col}`;
}

// Contenance habituelle d'un type : la liste ne la répète pas (une bière montre toujours la sienne).
const USUAL_VOLUME = { wine: 750, whisky: 700, rum: 700, gin: 700, other_spirit: 700 };

// « 33 cl · 75 cl » : contenances des bouteilles en cave (les non précisées sont tues).
export function volumesText(item, { always = true } = {}) {
  const known = (item.volumes ?? []).filter((v) => v.volume_ml);
  if (!known.length || (!always && known.length === 1 && known[0].volume_ml === USUAL_VOLUME[item.type])) return "";
  return known.map((v) => volumeText(v.volume_ml)).join(" · ");
}

export function volumeText(ml) {
  if (!ml) return "";
  return ml >= 1000 ? `${number(ml / 1000, 2)} L` : `${number(ml / 10, 1)} cl`;
}
