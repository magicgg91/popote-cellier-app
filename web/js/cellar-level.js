// Niveau d'une bouteille par quarts (Pleine, ¾, ½, ¼) : le régler l'entame, « Pleine » la
// referme. Choix partagé par la fiche et par la jauge des listes de la cave.
import { setCellarBottleLevel } from "./api.js";
import { attempt, itemTitle, levelGauge, levelText } from "./cellar-ui.js";
import { h } from "./dom.js";
import { t } from "./i18n.js";
import { wasQueued } from "./offline.js";
import { sheet, todayIso } from "./recipe-ui.js";

export const LEVEL_CHOICES = [4, 3, 2, 1];

// Boutons radio du niveau ; save(level) enregistre et dit si c'est fait. onPicked suit un
// choix enregistré, ou le niveau actuel touché de nouveau.
export function levelChoices(current, { save, onPicked = null }) {
  let value = current;
  const buttons = LEVEL_CHOICES.map((level) =>
    h("button", {
      type: "button", role: "radio", "aria-checked": String(level === value), "data-level": String(level),
      onClick: async () => {
        if (level === value) {
          onPicked?.();
          return;
        }
        if (await save(level)) {
          value = level;
          buttons.forEach((button) => button.setAttribute("aria-checked", String(Number(button.dataset.level) === value)));
          onPicked?.();
        }
      },
    }, levelGauge(level, { label: false }), h("span", {}, levelText(level))));
  return h("div", { class: "stack stack--sm" },
    h("p", { class: "label", id: "level-label" }, t("cellar.level.title")),
    h("div", { class: "level-pick", role: "radiogroup", "aria-labelledby": "level-label" }, buttons));
}

// Depuis une liste : le niveau de la bouteille montrée par la jauge, sans ouvrir la fiche.
// « Bouteille terminée » ouvre la fiche sur la sortie de cette bouteille.
export function listLevelSheet(item, gauge, { toast, onChanged }) {
  let changed = false;
  const dialog = sheet(
    t("cellar.level.sheet", { name: itemTitle(item) }),
    levelChoices(gauge.level, {
      save: async (level) => {
        const next = await attempt(() => setCellarBottleLevel(gauge.bottle_id, level, todayIso()), toast);
        if (next) {
          changed = true;
          toast(wasQueued(next) ? t("offline.queued") : t("cellar.level.saved"));
        }
        return next;
      },
      onPicked: () => dialog.close(),
    }),
    h("a", { class: "btn btn--primary btn--block", href: `#/cave/${item.id}?fin=${gauge.bottle_id}`, onClick: () => dialog.close() }, t("cellar.finished.action")),
  );
  dialog.addEventListener("close", () => changed && onChanged?.());
  return dialog;
}
