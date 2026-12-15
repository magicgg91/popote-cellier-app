// « Ajouter une recette » : un seul « + » mène à des onglets Chercher (un nom ou l'adresse d'une page),
// Texte, Photo et À la main. Les trois premiers sont la page Importer (#/importer), le dernier le formulaire vide (#/recettes/nouvelle).
// Le dernier onglet choisi est retenu par l'appareil ; « #/recettes/ajouter » y mène.
import { markTopTabs, rememberTab, savedTab, topTabs } from "../components.js";
import { t } from "../i18n.js";

export const ADD_TABS = ["search", "text", "photo", "manual"];
const TAB_KEY = "popote.import.tab";
const ICONS = { search: "search", text: "copy", photo: "camera", manual: "pencil" };
const PREFIX = "import-tab";

export const savedAddTab = () => savedTab(TAB_KEY, ADD_TABS, "search");
export const rememberAddTab = (tab) => rememberTab(TAB_KEY, tab);

export function addRecipeHash() {
  return savedAddTab() === "manual" ? "#/recettes/nouvelle" : "#/importer";
}

// Barre d'onglets ; panel : identifiant du panneau commandé, null sur le formulaire, qui n'en a pas.
export function addTabs(current, onSelect, { panel = "import-panel" } = {}) {
  return topTabs({
    tabs: ADD_TABS.map((id) => ({ id, icon: ICONS[id], text: t(`import.tab.${id}`) })),
    current, label: t("recipes.add"), prefix: PREFIX, panel, onSelect,
  });
}

// Marque l'onglet choisi dans une barre déjà affichée.
export const markAddTab = (tabs, current) => markTopTabs(tabs, PREFIX, current);
