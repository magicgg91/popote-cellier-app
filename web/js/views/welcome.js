import { h, icon } from "../dom.js";
import { t } from "../i18n.js";
import { accentPicker, moduleSwitch, MODULE_ICONS, themePicker } from "../components.js";

// Assistant de première connexion : 1. modules, 2. thème et couleur.
export function welcomeView({ profile, changeSettings, changeModule, rerender, state }) {
  const step = state.welcomeStep ?? 1;
  const next = () => {
    state.welcomeStep = 2;
    rerender();
  };
  const finish = () => changeSettings({ onboarded: true }, { goHome: true });

  if (step === 1) {
    return [
      h(
        "div",
        { class: "stack" },
        h("p", { class: "eyebrow" }, t("welcome.step", { step: 1, total: 2 })),
        h("h1", { class: "display" }, t("welcome.title")),
        h("p", { class: "muted" }, t("welcome.modules.intro")),
        h(
          "div",
          { class: "stack stack--sm" },
          profile.modules.map((module) =>
            h(
              "div",
              { class: module.enabled ? "choice-card choice-card--on" : "choice-card" },
              h("span", { class: module.enabled ? "module-icon module-icon--on" : "module-icon" }, icon(MODULE_ICONS[module.id])),
              h(
                "span",
                { class: "row__main" },
                h("span", { class: "row__title", style: "display:block;font-weight:600" }, t(`module.${module.id}`)),
                h("span", { class: "muted small", style: "display:block" }, t(`module.${module.id}.hint`)),
              ),
              moduleSwitch(module, changeModule),
            ),
          ),
        ),
      ),
      h(
        "div",
        { class: "step-footer" },
        h("button", { type: "button", class: "btn btn--primary btn--block btn--lg", onClick: next }, t("welcome.next")),
        h("p", { class: "muted small", style: "text-align:center" }, t("welcome.next.hint")),
      ),
    ];
  }
  return [
    h(
      "div",
      { class: "stack" },
      h("p", { class: "eyebrow" }, t("welcome.step", { step: 2, total: 2 })),
      h("h1", { class: "display" }, t("welcome.appearance.title")),
      h("p", { class: "muted" }, t("welcome.appearance.intro")),
      h(
        "div",
        { class: "card stack" },
        h("p", { class: "row__title" }, t("settings.theme")),
        themePicker(profile.settings.theme, (theme) => changeSettings({ theme })),
        h("p", { class: "row__title" }, t("settings.accent")),
        accentPicker(profile.settings.accent, (accent) => changeSettings({ accent })),
      ),
    ),
    h(
      "div",
      { class: "step-footer" },
      h("button", { type: "button", class: "btn btn--primary btn--block btn--lg", onClick: finish }, t("welcome.finish")),
      h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: () => { state.welcomeStep = 1; rerender(); } }, t("welcome.back")),
    ),
  ];
}
