// Éléments d'interface communs aux écrans de recettes.
import { photoUrl, recipesMeta } from "./api.js";
import { h, icon } from "./dom.js";
import { getLocale, t } from "./i18n.js";
import { setUnits } from "./quantities.js";

// Portions : « 4 pers. » pour un plat, « 1 verre » pour une boisson. `key` : la clé des
// plats ; une boisson prend « key.drink.one » ou « key.drink.other ».
export function servingsText(key, n, category, values = {}) {
  if (category !== "drink") return t(key, { ...values, n });
  return t(`${key}.drink.${n === 1 ? "one" : "other"}`, { ...values, n });
}

// Catégories, étiquettes et unités : chargées une fois, rechargées après un enregistrement.
let meta = null;
export async function loadMeta({ refresh = false } = {}) {
  if (!meta || refresh) {
    meta = await recipesMeta();
    setUnits(meta.units);
  }
  return meta;
}

// Vignette ou grande photo ; sans photo, un aplat avec l'icône du livre.
// Sur ordinateur, la fiche s'ouvre à côté de la liste (par défaut) ou en grand ; l'appareil retient le choix.
const SPLIT_KEY = "popote.recipes.split";
export function splitWanted() {
  try {
    return localStorage.getItem(SPLIT_KEY) !== "off";
  } catch {
    return true;
  }
}
export function setSplitWanted(on) {
  try {
    if (on) localStorage.removeItem(SPLIT_KEY);
    else localStorage.setItem(SPLIT_KEY, "off");
  } catch {
    // Stockage indisponible : le choix vaut jusqu'au prochain rechargement.
  }
}

export function recipePhoto(photoId, { size = "thumb", className = "" } = {}) {
  if (!photoId) return h("div", { class: `recipe-photo recipe-photo--empty ${className}`.trim(), "aria-hidden": "true" }, icon("book", "icon--lg"));
  return h("img", { class: `recipe-photo ${className}`.trim(), src: photoUrl(photoId, size), alt: "", loading: "lazy", decoding: "async" });
}

// « https://www.exemple.fr/recette » → « Exemple » ; un texte libre reste tel quel.
export function sourceLabel(source) {
  if (!source) return "";
  try {
    const url = new URL(source);
    const parts = url.hostname.replace(/^www\./, "").split(".");
    const name = parts.length > 1 ? parts.slice(0, -1).join(".") : parts[0];
    return name.charAt(0).toUpperCase() + name.slice(1);
  } catch {
    return source;
  }
}

export function isUrl(text) {
  return /^https?:\/\//i.test(text ?? "");
}

// Un formateur par langue et par jeu d'options : en créer un est coûteux (listes de 1 000 produits).
const dayFormats = new Map();

export function formatDay(isoDate, options = { day: "numeric", month: "short" }) {
  const [year, month, day] = isoDate.split("-").map(Number);
  const key = `${getLocale()}|${JSON.stringify(options)}`;
  if (!dayFormats.has(key)) dayFormats.set(key, new Intl.DateTimeFormat(getLocale(), options));
  return dayFormats.get(key).format(new Date(year, month - 1, day));
}

export function todayIso() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

// « De saison en décembre » : mois (1 à 12) en toutes lettres dans la langue de l'interface.
export function seasonTitle(month) {
  return t("season.in", { month: new Intl.DateTimeFormat(getLocale(), { month: "long" }).format(new Date(2000, month - 1, 1)) });
}

export function seasonChip() {
  return h("span", { class: "chip chip--season" }, icon("leaf", "icon--sm"), t("season.chip"));
}

export function chip(text, className = "chip") {
  return h("span", { class: className }, text);
}

// Cinq étoiles remplies selon la note (0 à 5, fractions comprises) ; décoratives : le texte
// de la note est donné à côté ou par l'étiquette du parent.
export function starIcons(value) {
  return [1, 2, 3, 4, 5].map((n) => {
    const fill = Math.max(0, Math.min(1, value - (n - 1)));
    return h("span", { class: "star", style: `--fill: ${fill * 100}%` }, icon("star", "star__empty"), h("span", { class: "star__full" }, icon("star")));
  });
}

// Étoiles de 0 à 5 par demi-points : un curseur natif (clavier, lecteur d'écran)
// posé sur cinq étoiles dessinées. `onChange` reçoit la nouvelle note.
export function starRating(value, onChange, { label = t("rating.mine") } = {}) {
  const stars = h("span", { class: "stars__row", "aria-hidden": "true" });
  const draw = (current) => {
    stars.replaceChildren(...starIcons(current));
  };
  const text = (current) => (current ? t("rating.value", { value: new Intl.NumberFormat(getLocale()).format(current) }) : t("rating.none"));
  const input = h("input", {
    type: "range",
    class: "stars__input",
    min: "0",
    max: "5",
    step: "0.5",
    value: String(value ?? 0),
    "aria-label": label,
    "aria-valuetext": text(value),
    "data-focus-key": "rating",
  });
  input.addEventListener("input", () => {
    draw(Number(input.value));
    input.setAttribute("aria-valuetext", text(Number(input.value)));
  });
  input.addEventListener("change", () => onChange(Number(input.value) || null));
  draw(value ?? 0);
  // Au doigt ou à la souris, la note vient de l'étoile touchée (moitié gauche : demi-étoile) ;
  // toucher la note actuelle l'efface. Le curseur reste pour le clavier et les lecteurs d'écran.
  const box = h("span", { class: "stars" }, stars, input);
  box.addEventListener("click", (event) => {
    const star = [...stars.children].find((node) => {
      const rect = node.getBoundingClientRect();
      return event.clientX <= rect.right;
    }) || stars.lastElementChild;
    const index = [...stars.children].indexOf(star);
    const rect = star.getBoundingClientRect();
    let next = index + (event.clientX < rect.left + rect.width / 2 ? 0.5 : 1);
    if (next === Number(input.value)) next = 0;
    input.value = String(next);
    input.dispatchEvent(new Event("input"));
    input.dispatchEvent(new Event("change"));
    input.focus({ preventScroll: true });
  });
  return box;
}

// Feuille modale (dialog natif) : renvoie l'élément ; `close()` la ferme.
export function sheet(title, ...content) {
  const dialog = h(
    "dialog",
    { class: "sheet", "aria-label": title },
    h(
      "div",
      { class: "sheet__head" },
      h("h2", { class: "sheet__title" }, title),
      h("button", { type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("common.close"), onClick: () => dialog.close() }, icon("close")),
    ),
    h("div", { class: "sheet__body" }, content),
  );
  dialog.addEventListener("close", () => dialog.remove());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  document.body.append(dialog);
  dialog.showModal();
  return dialog;
}

// Confirmation avant une action irréversible. Renvoie une promesse de booléen.
export function confirmAction({ title, text, confirm, danger = false }) {
  return new Promise((resolve) => {
    let answer = false;
    const dialog = sheet(
      title,
      text && h("p", { class: "muted" }, text),
      h(
        "div",
        { class: "sheet__actions" },
        h("button", { type: "button", class: "btn btn--secondary", onClick: () => dialog.close() }, t("common.cancel")),
        h(
          "button",
          {
            type: "button",
            class: danger ? "btn btn--danger" : "btn btn--primary",
            onClick: () => {
              answer = true;
              dialog.close();
            },
          },
          confirm,
        ),
      ),
    );
    // Fenêtre centrée sur tous les écrans, sans croix : Annuler ou Échap.
    dialog.classList.add("sheet--alert");
    dialog.setAttribute("role", "alertdialog");
    dialog.querySelector(".sheet__body .btn")?.focus();
    dialog.addEventListener("close", () => resolve(answer));
  });
}
