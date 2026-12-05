// Administration › Réglages › « Ranger les préparations des ingrédients » : aperçu avant → après
// par recette, tout coché d'office ; rien ne change avant « Appliquer ».
import { applyPreparations, getPreparations } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";
import { settingsHead as head } from "./settings.js";

const ADMIN_SETTINGS = "#/reglages/comptes?onglet=reglages";

// Ligne de Réglages › Administration ; null s'il n'y a rien à ranger.
export function preparationsRow(count) {
  if (!count) return null;
  return h(
    "a",
    { class: "row row--link", href: "#/reglages/comptes/preparations" },
    h("span", { class: "module-icon module-icon--on" }, icon("pencil")),
    h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("prep.row")), h("span", { class: "muted small" }, tn("prep.row.hint", count, { n: count }))),
    icon("chev-r", "muted"),
  );
}

function itemRow(item, picked, onToggle) {
  const on = picked.has(item.id);
  return h(
    "div",
    { class: `pick-row${on ? "" : " pick-row--off"}` },
    h("button", {
      type: "button", role: "checkbox", class: "pick-box", "aria-checked": String(on), "aria-label": t("prep.pick", { name: item.before }),
      onClick: () => onToggle(item.id),
    }, icon("check", "icon--sm")),
    h(
      "span",
      { class: "row__main row__main--col" },
      h(
        "span",
        { class: "row__title" },
        h("span", { class: "prep-before" }, item.before), " ",
        h("span", { class: "muted", "aria-hidden": "true" }, "→"), h("span", { class: "visually-hidden" }, t("prep.becomes")), " ",
        item.after,
      ),
      h("span", { class: "muted small" }, item.note ? t("prep.detail.note", { preparation: item.preparation, note: item.note }) : t("prep.detail", { preparation: item.preparation })),
    ),
  );
}

export async function preparationsView({ toast }) {
  const box = h("div", { class: "stack stack--lg" });

  function render(data, done) {
    const picked = new Set(data.recipes.flatMap((recipe) => recipe.items.map((item) => item.id)));
    const apply = h("button", { type: "button", class: "btn btn--primary btn--lg btn--block" });
    const groups = h("div", { class: "stack stack--lg" });
    const drawButton = () => {
      apply.disabled = picked.size === 0;
      replaceChildren(apply, icon("check"), tn("prep.apply", picked.size, { n: picked.size }));
    };
    const toggle = (id) => {
      if (picked.has(id)) picked.delete(id);
      else picked.add(id);
      drawGroups();
    };
    function drawGroups() {
      replaceChildren(groups, data.recipes.map((recipe) => h(
        "section",
        { class: "stack stack--sm", "aria-labelledby": `prep-${recipe.id}` },
        h("h2", { class: "section-title", id: `prep-${recipe.id}` }, recipe.title),
        h("div", { class: "group" }, recipe.items.map((item) => itemRow(item, picked, toggle))),
      )));
      drawButton();
    }
    apply.addEventListener("click", async () => {
      apply.disabled = true;
      try {
        const result = await applyPreparations([...picked]);
        render(await getPreparations(), result.changed);
      } catch {
        toast(t("error.save"));
        drawButton();
      }
    });
    const status = done != null && h("p", { class: "notice notice--success", role: "status" }, icon("check"), h("span", {}, tn("prep.done", done, { n: done })));
    if (!data.count) {
      replaceChildren(box, status, h("p", { class: "card empty" }, t("prep.none")));
      return;
    }
    drawGroups();
    replaceChildren(box, status, h("p", { class: "muted" }, t("prep.intro")), groups, apply);
  }

  render(await getPreparations(), null);
  return [head(t("prep.title"), ADMIN_SETTINGS), box];
}
