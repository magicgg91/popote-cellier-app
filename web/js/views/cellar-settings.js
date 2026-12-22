// Réglages › Modules › Cave : types affichés, alerte, lecture par IA, import d'un tableur.
import { getAiService, getCellarSettings, saveCellarSettings } from "../api.js";
import { attempt } from "../cellar-ui.js";
import { segmentedChoice } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { head } from "./cellar-common.js";
import { readingStateText } from "./connections.js";

// Réglages › Modules › Cave : types affichés, alerte, et un lien vers la lecture par IA. Les
// connexions (lecture par IA, GrapeMinds) sont dans Mon compte, les emplacements sur la liste de la cave.
export async function cellarSettingsView({ profile, toast }) {
  const [first, ai] = await Promise.all([getCellarSettings(), getAiService()]);
  let settings = first;
  const box = h("div", { class: "stack stack--lg" });
  const TYPES = ["wine", "beer", "whisky", "rum", "gin", "other_spirit"];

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
      ),
      h(
        "section",
        { class: "stack stack--sm", "aria-labelledby": "cs-alert" },
        h("h2", { class: "section-title", id: "cs-alert" }, t("cellar.settings.alert")),
        h("div", { class: "card" }, segmentedChoice(t("cellar.settings.alert"), [3, 6, 12, 24].map((n) => ({ id: String(n), content: t("cellar.settings.months", { n }) })), String(settings.alert_months), (value) => save({ alert_months: Number(value) }))),
        h("p", { class: "muted small section-help" }, t("cellar.settings.alert.help")),
      ),
      readingSection(),
      h(
        "section",
        { class: "stack stack--sm", "aria-labelledby": "cs-import" },
        h("h2", { class: "section-title", id: "cs-import" }, t("cellar.import.section")),
        h("div", { class: "group" }, h("a", { class: "row row--link", href: "#/reglages/modules/cave/importer" },
          h("span", { class: "module-icon module-icon--on" }, icon("import")),
          h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("cellar.import.title")), h("span", { class: "muted small" }, t("cellar.import.row"))),
          icon("chev-r", "muted"))),
      ),
    );
    if (focused) box.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }
  draw();
  return [head(t("module.cellar"), "#/reglages/modules", t("settings.modules")), box];
}
