// Quantités : mise à l'échelle, unité la plus lisible, arrondi en fractions.
// Les unités connues (clés « g », « tbsp »…) viennent de /api/recipes/meta.
import { getLocale, pluralForm, t } from "./i18n.js";

let UNITS = {};

export function setUnits(list) {
  UNITS = Object.fromEntries(list.map((unit) => [unit.key, unit]));
}

export function isKnownUnit(key) {
  return key in UNITS;
}

// Passage à l'unité voisine quand le nombre sort d'une plage lisible.
const UP = { mg: ["g", 1000], g: ["kg", 1000], ml: ["l", 1000], cl: ["l", 100], dl: ["l", 10], tsp: ["tbsp", 3] };
const DOWN = { kg: "g", l: "cl", dl: "cl", cl: "ml", tbsp: "tsp" };
const FRACTIONS = [
  [0, ""],
  [1 / 8, "1/8"],
  [1 / 4, "1/4"],
  [1 / 3, "1/3"],
  [1 / 2, "1/2"],
  [2 / 3, "2/3"],
  [3 / 4, "3/4"],
  [1, ""],
];

function convert(value, from, to) {
  return (value * UNITS[from].factor) / UNITS[to].factor;
}

// Choisit l'unité de la même famille où la valeur se lit le mieux.
export function readableUnit(value, unit) {
  let current = unit;
  for (let guard = 0; guard < 4; guard += 1) {
    const up = UP[current];
    // Cuillères : on ne passe aux c. à s. que pour un compte rond (4 c. à c. reste tel quel).
    const clean = current !== "tsp" || (convert(value, unit, "tbsp") * 2) % 1 < 0.01;
    if (up && clean && isKnownUnit(up[0]) && convert(value, unit, current) >= up[1]) {
      current = up[0];
      continue;
    }
    const down = DOWN[current];
    if (down && isKnownUnit(down) && convert(value, unit, current) < 1) {
      current = down;
      continue;
    }
    break;
  }
  return current;
}

function usesFractions(unit) {
  const family = UNITS[unit]?.family;
  return family !== "mass" && family !== "volume";
}

const number = (value, digits = 2) => new Intl.NumberFormat(getLocale(), { maximumFractionDigits: digits }).format(value);

// Arrondi des unités métriques : précis pour les petites valeurs, au 5 ou au 10 au-delà.
function roundMetric(value) {
  if (value < 10) return Math.round(value * 10) / 10;
  if (value < 100) return Math.round(value);
  if (value < 1000) return Math.round(value / 5) * 5;
  return Math.round(value / 10) * 10;
}

// Arrondi aux fractions de cuisine (1/4, 1/3, 1/2…) ; renvoie la valeur et son texte.
function roundFraction(value) {
  if (value >= 10) return { value: Math.round(value), text: number(Math.round(value)) };
  let whole = Math.floor(value);
  const rest = value - whole;
  let [best, label] = FRACTIONS.reduce((a, b) => (Math.abs(b[0] - rest) < Math.abs(a[0] - rest) ? b : a));
  if (best === 1) {
    whole += 1;
    [best, label] = [0, ""];
  }
  if (whole === 0 && best === 0) [best, label] = FRACTIONS[1]; // jamais « 0 »
  const text = [whole ? number(whole) : "", label].filter(Boolean).join(" ");
  return { value: whole + best, text };
}

// Une pincée, un trait ou une goutte ne se divisent pas : nombre entier, au moins 1.
const WHOLE = new Set(["pinch", "dash", "drop", "knob", "handful"]);

function rounded(value, unit) {
  if (WHOLE.has(unit)) {
    const whole = Math.max(1, Math.round(value));
    return { value: whole, text: number(whole) };
  }
  if (usesFractions(unit)) return roundFraction(value);
  const result = roundMetric(value);
  return { value: result, text: number(result, 1) };
}

export function unitLabel(unit, value = 1) {
  if (!unit) return "";
  if (!isKnownUnit(unit)) return unit;
  return pluralForm(value) === "one" ? t(`unit.${unit}`) : t(`unit.${unit}.other`);
}

// Ingrédient mis à l'échelle : { quantity, quantity_max, unit } arrondis, plus le texte à afficher.
export function scaleIngredient(ingredient, factor) {
  const { quantity, quantity_max: max, unit } = ingredient;
  if (quantity == null) return { quantity: null, quantity_max: null, unit, text: unitLabel(unit) };
  let low = quantity * factor;
  let high = max == null ? null : max * factor;
  let target = unit;
  if (isKnownUnit(unit) && UNITS[unit].family !== "count") {
    target = readableUnit(low, unit);
    low = convert(low, unit, target);
    if (high != null) high = convert(high, unit, target);
  }
  const a = rounded(low, target);
  const b = high == null ? null : rounded(high, target);
  const amount = b && b.value > a.value ? t("quantity.range", { min: a.text, max: b.text }) : a.text;
  const label = unitLabel(target, (b ?? a).value);
  return {
    quantity: a.value,
    quantity_max: b && b.value > a.value ? b.value : null,
    unit: target,
    text: label ? `${amount} ${label}` : amount,
  };
}

// Saisie libre d'une quantité : « 2 », « 1,5 », « 1/2 », « 1 1/2 », « 2-3 », « 2 à 3 ».
export function parseQuantity(text) {
  const clean = text.trim().replace(/½/g, " 1/2").replace(/¼/g, " 1/4").replace(/¾/g, " 3/4").trim();
  if (!clean) return { quantity: null, quantity_max: null };
  const parts = clean.split(/\s*(?:-|–|à|ou)\s*/);
  if (parts.length > 2) return null;
  const values = parts.map(parseNumber);
  if (values.some((v) => v == null)) return null;
  const [low, high] = values;
  return { quantity: low, quantity_max: high != null && high > low ? high : null };
}

function parseNumber(text) {
  let total = 0;
  for (const piece of text.trim().split(/\s+/)) {
    const fraction = piece.match(/^(\d+)\/(\d+)$/);
    if (fraction && Number(fraction[2]) > 0) total += Number(fraction[1]) / Number(fraction[2]);
    else if (/^\d+(?:[.,]\d+)?$/.test(piece)) total += Number(piece.replace(",", "."));
    else return null;
  }
  return Math.round(total * 10000) / 10000;
}

// Texte d'une quantité pour un champ de saisie (« 1 1/2 », « 2-3 »), sans conversion.
export function quantityInput(quantity, max) {
  if (quantity == null) return "";
  const show = (value) => {
    const { value: approx, text } = roundFraction(value);
    return Math.abs(approx - value) < 0.001 ? text : number(value, 3);
  };
  return max != null ? `${show(quantity)}-${show(max)}` : show(quantity);
}

export function formatMinutes(minutes) {
  if (!minutes) return "";
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (!hours) return t("time.minutes", { m: rest });
  return rest ? t("time.hours.minutes", { h: hours, m: String(rest).padStart(2, "0") }) : t("time.hours", { h: hours });
}
