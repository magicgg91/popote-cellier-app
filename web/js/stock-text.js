// Textes du stock partagés par plusieurs écrans (accueil, courses, notifications) : un petit
// module à part, pour que l'accueil n'ait pas à charger tout l'écran du stock.
import { getLocale, pluralForm, t } from "./i18n.js";
import { formatDay, todayIso } from "./recipe-ui.js";

const numberFormats = new Map();
export const number = (value) => {
  if (!numberFormats.has(getLocale())) numberFormats.set(getLocale(), new Intl.NumberFormat(getLocale(), { maximumFractionDigits: 2 }));
  return numberFormats.get(getLocale()).format(value);
};

export function unitText(unit, value) {
  if (!unit) return "";
  return t(pluralForm(value) === "one" ? `unit.${unit}` : `unit.${unit}.other`);
}

export function quantityText(value, unit) {
  return [number(value), unitText(unit, value)].filter(Boolean).join(" ");
}

export const dayText = (iso) => formatDay(iso, { day: "numeric", month: "short", year: iso.slice(0, 4) === todayIso().slice(0, 4) ? undefined : "numeric" });
