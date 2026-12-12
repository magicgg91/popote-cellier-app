// Éléments communs aux écrans de la cave : textes d'une fiche, pastilles, erreurs.
import { ApiError, photoUrl } from "./api.js";
import { h, icon } from "./dom.js";
import { getLocale, t } from "./i18n.js";

// Refus du serveur → texte « cellar.error.<code> » (GrapeMinds et lecture d'étiquette compris).
export function cellarErrorText(error) {
  const detail = error instanceof ApiError ? error.detail : null;
  const code = detail && typeof detail === "object" ? detail.code : null;
  if (code && t(`cellar.error.${code}`) !== `cellar.error.${code}`) {
    return t(`cellar.error.${code}`, { ...detail, seconds: detail.retry_after ?? detail.seconds ?? 30 });
  }
  // fetch a échoué : pas de réseau (et la modification n'est pas de celles qui attendent).
  if (error instanceof TypeError) return t("offline.unavailable");
  return t("error.server");
}

export async function attempt(action, toast) {
  try {
    return await action();
  } catch (error) {
    toast(cellarErrorText(error));
    return null;
  }
}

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

// Pastille de couleur (vin) ou de famille (spiritueux), décorative.
export function itemDot(item) {
  const kind = item.type === "wine" ? item.color || "unknown" : "spirit";
  return h("span", { class: `wine-dot wine-dot--${kind}`, "aria-hidden": "true" });
}

const WINDOW_TONES = { early: "badge", ready: "badge badge--success", ending: "badge badge--warn", past: "badge badge--danger" };
export function windowBadge(window) {
  if (!window) return null;
  return h("span", { class: WINDOW_TONES[window] }, t(`cellar.window.${window}`));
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
export const styleText = (style) => (GIN_STYLES.includes(style) ? t(`cellar.gin_style.${style}`) : style);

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

// Première bouteille entamée d'une fiche (la plus ancienne) : sa date et son niveau.
function firstOpen(item) {
  return [...(item.open_bottles ?? [])].sort((a, b) => String(a.opened_on).localeCompare(String(b.opened_on)))[0] ?? null;
}

export function countText(item) {
  if (!item.count) return t("cellar.count.none");
  return t(item.count === 1 ? "cellar.count.one" : "cellar.count.other", { n: item.count });
}

export function shortCountText(item) {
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
export const abvText = (item) => (item.abv != null ? `${number(item.abv)}\u00a0%` : null);

// Troisième ligne : la région et la garde d'un vin (« Bourgogne · À boire »), le degré d'un spiritueux (« 46 % »).
function itemState(item) {
  const first = item.type === "wine" ? item.region || item.appellation || null : abvText(item);
  const window = item.count && item.window ? h("span", { class: `cellar-state--${item.window}` }, t(`cellar.window.${item.window}`)) : null;
  if (!first && !window) return null;
  return h("span", { class: "small cellar-state" }, first, first && window && " · ", window);
}

// Ordinateur, affichage en table : une ligne par fiche, colonnes alignées.
export function itemTableHead() {
  return h("div", { class: "cellar-table__head", "aria-hidden": "true" },
    h("span"), ...["name", "country", "region", "producer", "abv", "window", "count"].map((key) => h("span", { class: `cellar-table__c cellar-table__c--${key}` }, t(`cellar.col.${key}`))));
}
export function itemTableRow(item) {
  const open = firstOpen(item);
  return h("a", { class: "cellar-table__row", href: `#/cave/${item.id}` },
    itemThumb(item, "cellar-thumb", "cellar-thumb--sm"),
    h("span", { class: "cellar-table__c cellar-table__c--name" }, item.type === "wine" && item.color && itemDot(item), h("span", { class: "cellar-table__title" }, itemTitle(item))),
    h("span", { class: "cellar-table__c muted" }, item.country ?? ""),
    h("span", { class: "cellar-table__c muted" }, item.region || item.appellation || ""),
    h("span", { class: "cellar-table__c muted" }, item.producer ?? ""),
    h("span", { class: "cellar-table__c cellar-table__c--abv" }, abvText(item) ?? ""),
    h("span", { class: `cellar-table__c small cellar-state--${item.window ?? "none"}` }, item.count && item.window ? t(`cellar.window.${item.window}`) : ""),
    h("span", { class: "cellar-table__c cellar-table__c--count" }, item.count > 0 && open?.level && levelGauge(open.level, { label: false }), countBadge(item, "cellar-count")),
  );
}

function countBadge(item, className) {
  return h("span", { class: item.count ? className : `${className} ${className}--none` },
    h("span", { "aria-hidden": "true" }, item.count ? shortCountText(item) : t("cellar.count.none")),
    item.count > 0 && h("span", { class: "visually-hidden" }, countText(item)));
}

// Une ligne de fiche : liste de la cave, recherche globale, « À racheter ».
// Avec onClick, la ligne est un bouton (choisir une bouteille à déplacer dans un casier).
export function itemRow(item, { where = null, showType = false, slots = null, onClick = null, pressed = false } = {}) {
  const open = firstOpen(item);
  return h(
    onClick ? "button" : "a",
    onClick
      ? { type: "button", class: `row row--link row--button cellar-row${pressed ? " row--selected" : ""}`, "aria-pressed": String(pressed), onClick }
      : { class: "row row--link cellar-row", href: `#/cave/${item.id}` },
    itemThumb(item, "cellar-thumb"),
    h("span", { class: "row__main row__main--col cellar-row__main" },
      h("span", { class: "row__title cellar-row__title" }, itemTitle(item)),
      itemMeta(item, { where, showType, slots }),
      itemState(item)),
    h("span", { class: "cellar-row__end" }, countBadge(item, "cellar-count"), item.count > 0 && open?.level && levelGauge(open.level, { label: false })),
  );
}

// Une vignette : photo en grand, nombre de bouteilles et niveau par-dessus.
export function itemTile(item, { showType = false, slots = null } = {}) {
  const open = firstOpen(item);
  return h(
    "a",
    { class: "cellar-tile", href: `#/cave/${item.id}` },
    h("span", { class: "cellar-tile__img" },
      itemThumb(item, "cellar-tile__photo"),
      countBadge(item, "cellar-tile__count"),
      slotBadge(slots, "cellar-slot cellar-tile__slot"),
      item.count > 0 && open?.level && h("span", { class: "cellar-tile__level" }, levelGauge(open.level, { label: false }))),
    h("span", { class: "cellar-tile__name" }, itemTitle(item)),
    itemMeta(item, { showType }),
    itemState(item),
  );
}

// Provenance d'un champ : étiquette, base (Open Food Facts, GrapeMinds), ou déduit.
// Pastille d'un champ selon le type : pour un spiritueux, la source n'est pas répétée
// à chaque champ (un seul lien en bas de la fiche) ; seuls les avertissements restent.
export function fieldOriginPill(entry, type) {
  if (!entry || type === "wine") return originPill(entry);
  const warning = entry.method === "deduced" || (entry.source === "label" && entry.confidence === "low");
  return warning ? originPill(entry) : null;
}

export function originPill(entry) {
  if (!entry) return null;
  let tone = "label";
  let text = t("cellar.origin.label");
  if (entry.source === "grapeminds") {
    tone = "base";
    text = t("cellar.origin.grapeminds");
  } else if (entry.source === "openfoodfacts") {
    tone = "base";
    text = t("cellar.origin.openfoodfacts");
  } else if (entry.source === "lmdw") {
    tone = "base";
    text = t("cellar.origin.lmdw");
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

export function volumeText(ml) {
  if (!ml) return "";
  return ml >= 1000 ? `${number(ml / 1000, 2)} L` : `${number(ml / 10, 1)} cl`;
}
