// « Ajouter une recette » : un seul « + » mène à des onglets Chercher, Lien, Texte, Photo et À la main.
// Les quatre premiers sont la page Importer (#/importer), le dernier le formulaire vide (#/recettes/nouvelle).
// Le dernier onglet choisi est retenu par l'appareil ; « #/recettes/ajouter » y mène.
import { h, icon } from "../dom.js";
import { t } from "../i18n.js";

export const ADD_TABS = ["search", "url", "text", "photo", "manual"];
const TAB_KEY = "popote.import.tab";
const ICONS = { search: "search", url: "link", text: "copy", photo: "camera", manual: "pencil" };

export function savedAddTab() {
  try {
    const saved = localStorage.getItem(TAB_KEY);
    return ADD_TABS.includes(saved) ? saved : "search";
  } catch {
    return "search";
  }
}

export function rememberAddTab(tab) {
  try {
    localStorage.setItem(TAB_KEY, tab);
  } catch {
    // Préférence d'affichage seulement.
  }
}

export function addRecipeHash() {
  return savedAddTab() === "manual" ? "#/recettes/nouvelle" : "#/importer";
}

// Barre d'onglets ; onSelect(id, focus) reçoit l'onglet choisi : focus vrai au clic (le champ de l'onglet
// prend la main), faux aux flèches gauche et droite (l'onglet garde la main).
// panel : identifiant du panneau commandé par les onglets ; null sur le formulaire, qui n'en a pas.
export function addTabs(current, onSelect, { panel = "import-panel" } = {}) {
  const tabs = h(
    "div",
    { class: "segmented import-tabs", role: "tablist", "aria-label": t("recipes.add") },
    ADD_TABS.map((id) =>
      h("button", {
        type: "button",
        role: "tab",
        id: `import-tab-${id}`,
        "aria-controls": panel,
        "aria-selected": String(id === current),
        tabindex: id === current ? "0" : "-1",
        onClick: () => onSelect(id, true),
      }, icon(ICONS[id], "icon--sm"), h("span", {}, t(`import.tab.${id}`))),
    ),
  );
  tabs.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const at = ADD_TABS.indexOf(tabs.querySelector('[aria-selected="true"]')?.id.replace("import-tab-", "") ?? current);
    const step = event.key === "ArrowRight" ? 1 : ADD_TABS.length - 1;
    onSelect(ADD_TABS[(at + step) % ADD_TABS.length], false);
    tabs.querySelector('[aria-selected="true"]')?.focus();
  });
  return tabs;
}

// Marque l'onglet choisi dans une barre déjà affichée.
export function markAddTab(tabs, current) {
  for (const button of tabs.children) {
    const on = button.id === `import-tab-${current}`;
    button.setAttribute("aria-selected", String(on));
    button.tabIndex = on ? 0 : -1;
  }
}
