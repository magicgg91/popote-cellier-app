// Onglets en tête de Recettes : « Toutes les recettes | Semaine | Repas », selon les modules
// actifs. Sans le module Recettes, Semaine et Repas ont chacun leur entrée dans la barre.
import { h } from "./dom.js";
import { t } from "./i18n.js";

const enabled = (profile, id) => profile.modules.some((module) => module.id === id && module.enabled);

const TABS = [
  { id: "recipes", href: "#/recettes", label: "planning.tab.recipes" },
  { id: "week", href: "#/semaine", label: "planning.tab.week", module: "planning" },
  { id: "meals", href: "#/repas", label: "meals.tab", module: "meals" },
];

// Les onglets, ou null quand il n'y en a qu'un (ou que Recettes est désactivé). À trois
// onglets, « Toutes les recettes » devient « Recettes » pour tenir sur une ligne.
export function recipeTabs(profile, current) {
  if (!enabled(profile, "recipes")) return null;
  const tabs = TABS.filter((tab) => !tab.module || enabled(profile, tab.module));
  if (tabs.length < 2) return null;
  return h("nav", { class: "tabs plan-tabs", "aria-label": t("recipes.title") },
    tabs.map((tab) => h("a", {
      class: "tabs__tab", href: tab.href, "aria-current": current === tab.id ? "page" : null, "data-focus-key": `tab:${tab.id}`,
    }, t(tab.id === "recipes" && tabs.length > 2 ? "nav.recipes" : tab.label))));
}
