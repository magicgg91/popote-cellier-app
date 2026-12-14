// Filtres d'une liste (cave, recettes) : tout se choisit dans la feuille « Filtres » ;
// les filtres en cours sont rappelés sous la recherche, une croix pour chacun.
import { h, icon } from "./dom.js";
import { t } from "./i18n.js";

export const filterChip = (label, pressed, onClick, key) =>
  h("button", { type: "button", class: "filter-chip filter-chip--tap", "aria-pressed": String(pressed), "data-focus-key": key, onClick }, label);

// Une section de la feuille : son titre, puis ses choix à la ligne. Rien si elle est vide.
export function filterSection(label, chips) {
  const list = chips.filter(Boolean);
  if (!list.length) return null;
  return h("div", { class: "stack stack--xs" },
    h("p", { class: "label" }, label),
    h("div", { class: "filter-row filter-row--wrap", role: "group", "aria-label": label }, list));
}

// Filtre en cours : « text » est son nom en clair, lu par le lecteur d'écran avec « Retirer ».
export const activeChip = (label, text, onRemove, key) =>
  h("button", { type: "button", class: "filter-chip filter-chip--tap filter-chip--active", "aria-label": t("filters.remove", { name: text }), "data-focus-key": key, onClick: onRemove },
    label, icon("close", "icon--sm"));

export function activeRow(chips) {
  const list = chips.filter(Boolean);
  return list.length ? h("div", { class: "filter-row filter-row--wrap", role: "group", "aria-label": t("filters.active") }, list) : null;
}

// Le bouton « Filtres » : le nombre de filtres en cours en pastille, et dans son nom.
export function filterButton(onClick) {
  const badge = h("span", { class: "icon-btn__badge", hidden: true });
  const button = h("button", { type: "button", class: "icon-btn filter-btn", "aria-haspopup": "dialog", onClick }, icon("sliders"), badge);
  button.setCount = (n) => {
    badge.hidden = n === 0;
    badge.textContent = String(n);
    button.setAttribute("aria-label", n ? t("filters.button.active", { n }) : t("filters.title"));
  };
  button.setCount(0);
  return button;
}
