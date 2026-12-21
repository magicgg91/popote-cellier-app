// Impression d'une recette par le navigateur (imprimante ou « Enregistrer en PDF ») :
// une feuille de choix (photo, nutrition, notes), puis une page noir sur blanc, photo en
// bandeau, ingrédients à gauche et étapes à droite. Aucune dépendance : window.print().
import { api, photoUrl } from "./api.js";
import { h, icon } from "./dom.js";
import { getLocale, t } from "./i18n.js";
import { formatMinutes, scaleIngredient } from "./quantities.js";
import { formatDay, sheet, servingsText as portions, todayIso } from "./recipe-ui.js";

const MACROS = ["protein", "carbs", "fat"];

// Feuille « Imprimer la recette ». recipe : la recette affichée (traduite s'il y a lieu) ;
// servings : le nombre de personnes affiché ; me : note et commentaire personnels.
export function printRecipeSheet(recipe, { servings, me, profile, subtitle, toast }) {
  const choices = { photo: Boolean(recipe.photo_id), nutrition: false, notes: false };
  const hasNotes = Boolean(me.rating || me.comment?.trim());
  const rows = [
    recipe.photo_id && ["photo", t("print.photo"), null],
    profile.settings.show_nutrition && recipe.ingredients.length > 0 && ["nutrition", t("print.nutrition"), t("print.nutrition.hint")],
    hasNotes && ["notes", t("print.notes"), t("print.notes.hint")],
  ].filter(Boolean);
  const switchRow = ([key, title, hint]) => {
    const id = `print-${key}`;
    const button = h("button", {
      type: "button", role: "switch", class: "switch", "aria-checked": String(choices[key]), "aria-labelledby": id,
      onClick: () => {
        choices[key] = !choices[key];
        button.setAttribute("aria-checked", String(choices[key]));
      },
    });
    return h("div", { class: "row row--plain" },
      h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title", id }, title), hint && h("span", { class: "muted small" }, hint)),
      button);
  };
  const printButton = h("button", {
    type: "button", class: "btn btn--primary",
    onClick: async () => {
      printButton.disabled = true;
      try {
        const nutrition = choices.nutrition ? await api(`/api/recipes/${recipe.id}/nutrition`).catch(() => null) : null;
        dialog.close();
        await printPage(recipePage(recipe, { servings, me, subtitle, choices, nutrition }));
      } catch {
        toast(t("error.server"));
      } finally {
        printButton.disabled = false;
      }
    },
  }, icon("printer"), t("print.button"));
  const dialog = sheet(
    t("print.title"),
    h("div", { class: "stack" },
      h("p", { class: "muted small" }, portions("print.servings", servings, recipe.category)),
      rows.length > 0 && h("div", { class: "stack stack--xs" }, rows.map(switchRow)),
      h("p", { class: "muted small" }, t("print.hint")),
      h("div", { class: "sheet__actions" },
        h("button", { type: "button", class: "btn btn--secondary", onClick: () => dialog.close() }, t("common.cancel")),
        printButton)),
  );
  return dialog;
}

// La page imprimée : texte seulement (textContent), aucune donnée en HTML.
export function recipePage(recipe, { servings, me, subtitle, choices, nutrition }) {
  const factor = servings / recipe.servings;
  const times = ["prep", "cook", "rest"].filter((k) => recipe[`${k}_minutes`]).map((k) =>
    h("span", {}, `${t(`recipe.time.${k}`)} `, h("b", {}, formatMinutes(recipe[`${k}_minutes`]))));
  const groups = [];
  for (const ingredient of recipe.ingredients) {
    const last = groups.at(-1);
    if (last && last.name === ingredient.group) last.items.push(ingredient);
    else groups.push({ name: ingredient.group, items: [ingredient] });
  }
  const values = nutrition && (nutrition.use === "site" ? nutrition.site?.per_serving : nutrition.counted > 0 ? nutrition.per_serving : null);
  const grams = (value) => t("nutrition.grams", { n: new Intl.NumberFormat(getLocale(), { maximumFractionDigits: value < 10 ? 1 : 0 }).format(value) });
  const notes = choices.notes && [
    me.rating > 0 && h("p", {}, t("print.rating", { n: me.rating })),
    me.comment?.trim() && h("p", { class: "print-recipe__pre" }, me.comment.trim()),
  ].filter(Boolean);
  return h("article", { class: "print-recipe" },
    h("h1", {}, recipe.title),
    subtitle && h("p", { class: "print-recipe__sub" }, subtitle),
    h("p", { class: "print-recipe__meta" }, times, h("b", {}, portions("recipe.servings.short", servings, recipe.category))),
    choices.photo && recipe.photo_id && h("img", { class: "print-recipe__photo", src: photoUrl(recipe.photo_id), alt: "" }),
    h("div", { class: "print-recipe__cols" },
      h("section", { class: "print-recipe__side" },
        recipe.ingredients.length > 0 && [
          h("h2", {}, t("recipe.ingredients")),
          groups.map((group) => [
            group.name && h("h3", {}, group.name),
            h("ul", {}, group.items.map((ingredient) => {
              const scaled = scaleIngredient(ingredient, factor).text;
              return h("li", {}, scaled && h("b", {}, scaled), h("span", {}, ingredient.name, ingredient.note && ` · ${ingredient.note}`));
            })),
          ]),
        ],
        values && values.kcal != null && [
          h("h2", {}, t("print.nutrition.title")),
          h("p", {}, t("nutrition.about", { n: Math.round(values.kcal) }), " ", t("nutrition.unit.kcal")),
          h("p", { class: "print-recipe__small" }, MACROS.filter((n) => values[n] != null).map((n) => `${t(`nutrition.short.${n}`)} ${grams(values[n])}`).join(" · ")),
        ]),
      h("section", {},
        recipe.steps.length > 0 && [
          h("h2", {}, t("recipe.steps")),
          h("ol", {}, recipe.steps.map((step) => h("li", {}, h("span", { class: "print-recipe__pre" }, step.text),
            step.timer_minutes && h("span", { class: "print-recipe__small" }, ` (${formatMinutes(step.timer_minutes)})`)))),
        ],
        notes?.length > 0 && [h("h2", {}, t("print.notes")), notes])),
    h("p", { class: "print-recipe__foot" }, t("print.footer", { date: formatDay(todayIso(), { day: "numeric", month: "long", year: "numeric" }) })));
}

// Imprime un élément seul : il est ajouté à la page, le reste est masqué à l'impression,
// puis il est retiré. La photo est attendue (au plus quelques secondes).
async function printPage(page) {
  document.querySelector(".print-recipe")?.remove();
  document.body.append(page);
  document.documentElement.classList.add("printing");
  const img = page.querySelector("img");
  if (img && !img.complete) {
    await Promise.race([new Promise((resolve) => { img.onload = img.onerror = resolve; }), new Promise((resolve) => setTimeout(resolve, 4000))]);
  }
  // La page reste cachée à l'écran : on la retire après l'impression, ou en quittant la recette
  // (certains navigateurs n'envoient pas « afterprint »).
  const done = () => {
    document.documentElement.classList.remove("printing");
    page.remove();
    window.removeEventListener("afterprint", done);
    window.removeEventListener("hashchange", done);
  };
  window.addEventListener("afterprint", done);
  window.addEventListener("hashchange", done);
  window.print();
}
