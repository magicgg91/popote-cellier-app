// Traduction du contenu (recettes et fiches de la cave, français ↔ anglais) : montrer la
// traduction dans la langue de la personne, la ligne discrète qui le dit, les entrées du menu ⋯
// et la feuille « Modifier la traduction ». Une seule traduction possible : vers l'autre langue.
import { saveCellarItemTranslation, saveRecipeTranslation, translateCellarItem, translateRecipe } from "./api.js";
import { segmentedChoice } from "./components.js";
import { h, icon } from "./dom.js";
import { apiErrorText } from "./errors.js";
import { getLanguage, t } from "./i18n.js";
import { confirmAction, sheet } from "./recipe-ui.js";

// « recipe:32 » : la personne a demandé le texte original (le temps de la session).
const originals = new Set();
// Traductions demandées et pas encore revenues : pas de second envoi.
const pending = new Set();

// Ce que l'écran montre pour une recette ou une fiche :
//   null       rien à dire (texte dans la langue de la personne, ou rien à traduire)
//   offer      texte dans l'autre langue, sans traduction : « Traduire en … » dans le menu
//   shown      traduction affichée ; original : texte original affiché à la demande
export function translationState(kind, item) {
  const mine = getLanguage();
  if (!item.lang || item.lang === mine) return null;
  const key = `${kind}:${item.id}`;
  if (!item.translation) return item.has_text ? { key, kind, mode: "offer", target: mine, source: item.lang } : null;
  return {
    key, kind, target: mine, source: item.lang,
    mode: originals.has(key) ? "original" : "shown",
    stale: item.translation.stale,
    manual: item.translation.method === "manual",
    content: item.translation.content,
  };
}

// La recette telle qu'affichée : titre, groupes, ingrédients, notes et étapes traduits.
// Une traduction qui ne colle plus (ingrédients ou étapes ajoutés) laisse l'original.
export function translatedRecipe(recipe, state) {
  if (state?.mode !== "shown") return recipe;
  const content = state.content;
  if (content.ingredients.length !== recipe.ingredients.length || content.steps.length !== recipe.steps.length) {
    state.unusable = true;
    return recipe;
  }
  return {
    ...recipe,
    title: content.title || recipe.title,
    ingredients: recipe.ingredients.map((ingredient, index) => {
      const done = content.ingredients[index];
      return { ...ingredient, group: done.group || ingredient.group, name: done.name || ingredient.name, note: done.note || ingredient.note };
    }),
    steps: recipe.steps.map((step, index) => ({ ...step, text: content.steps[index] || step.text })),
  };
}

// La fiche telle qu'affichée : description et notes traduites (seulement les textes encore là).
export function translatedItem(item, state) {
  if (state?.mode !== "shown") return item;
  const details = { ...item.details };
  for (const [key, value] of Object.entries(state.content.details ?? {})) {
    if (details[key]) details[key] = value;
  }
  return { ...item, details };
}

function errorText(error) {
  return apiErrorText(error, "translation", { fallback: "translation.error.default" });
}

// Envoie le texte à l'IA de la lecture (geste de la personne), puis redessine l'écran.
async function translate(state, id, { toast, rerender }) {
  if (pending.has(state.key)) return;
  if (state.manual && !(await confirmAction({
    title: t("translation.redo.title"),
    text: t("translation.redo.manual"),
    confirm: t("translation.redo"),
  }))) return;
  pending.add(state.key);
  toast(t("translation.working"));
  try {
    await (state.kind === "recipe" ? translateRecipe : translateCellarItem)(id, state.target);
    originals.delete(state.key);
    toast(t("translation.done"));
    rerender();
  } catch (error) {
    toast(errorText(error));
  } finally {
    pending.delete(state.key);
  }
}

function toggle(state, rerender) {
  if (originals.has(state.key)) originals.delete(state.key);
  else originals.add(state.key);
  rerender();
}

// Petite ligne sous le sous-titre : « Traduite de l'anglais · Voir l'original ».
export function translationNote(state, id, context) {
  if (!state || state.mode === "offer") return null;
  const action = (text, onClick) => h("button", { type: "button", class: "link-button link-button--small", onClick }, text);
  if (state.stale || state.unusable) {
    return h("p", { class: "translation-note translation-note--stale small" }, icon("sparkle", "icon--xs"),
      h("span", {}, t("translation.stale"), " · "), action(t("translation.redo"), () => translate(state, id, context)));
  }
  const shown = state.mode === "shown";
  return h("p", { class: "translation-note small" }, icon("sparkle", "icon--xs"),
    h("span", {}, t(shown ? `translation.from.${state.kind}.${state.source}` : `translation.original.${state.source}`), " · "),
    action(t(shown ? "translation.show.original" : "translation.show.translation"), () => toggle(state, context.rerender)));
}

// Entrées du menu ⋯ (en tête, suivies d'un trait).
export function translationMenuItems(state, id, context, { edit } = {}) {
  if (!state) return [];
  if (state.mode === "offer") {
    return [{ icon: "sparkle", text: t(`translation.translate.${state.target}`), onSelect: () => translate(state, id, context) }, { separator: true }];
  }
  return [
    { icon: "book", text: t(state.mode === "original" ? "translation.show.translation" : "translation.show.original"), onSelect: () => toggle(state, context.rerender) },
    edit && { icon: "pencil", text: t("translation.edit"), onSelect: edit },
    { icon: "refresh", text: t("translation.redo"), onSelect: () => translate(state, id, context) },
    { separator: true },
  ];
}

// --- Modifier la traduction à la main : chaque texte traduit sous son original.

function field(original, value, { multiline = false, label = null } = {}) {
  const control = multiline
    ? h("textarea", { class: "field", rows: "3", maxlength: "3000" })
    : h("input", { class: "field", type: "text", maxlength: "200" });
  control.value = value ?? "";
  const row = h("label", { class: "form-row translation-field" },
    label && h("span", { class: "label" }, label),
    h("span", { class: "muted small translation-field__original" }, original),
    control);
  return { row, get: () => control.value.trim() };
}

function recipeFields(recipe, content) {
  const title = field(recipe.title, content?.title, { label: t("translation.field.title") });
  // Un groupe se traduit une fois, même s'il couvre plusieurs ingrédients.
  const groups = new Map();
  const ingredients = recipe.ingredients.map((ingredient, index) => {
    const done = content?.ingredients?.[index] ?? {};
    if (ingredient.group && !groups.has(ingredient.group)) groups.set(ingredient.group, field(ingredient.group, done.group));
    return {
      group: ingredient.group,
      name: field(ingredient.name, done.name),
      note: ingredient.note ? field(ingredient.note, done.note) : null,
    };
  });
  const steps = recipe.steps.map((step, index) => field(step.text, content?.steps?.[index], { multiline: true }));
  const rows = [
    title.row,
    groups.size > 0 && h("h3", { class: "section-title" }, t("translation.field.groups")), [...groups.values()].map((f) => f.row),
    ingredients.length > 0 && h("h3", { class: "section-title" }, t("recipe.ingredients")), ingredients.map((f) => [f.name.row, f.note?.row]),
    steps.length > 0 && h("h3", { class: "section-title" }, t("recipe.steps")), steps.map((f) => f.row),
  ];
  const read = () => ({
    title: title.get(),
    ingredients: ingredients.map((f) => ({ group: f.group ? groups.get(f.group).get() : "", name: f.name.get(), note: f.note ? f.note.get() : "" })),
    steps: steps.map((f) => f.get()),
  });
  return { rows, read };
}

const CELLAR_TEXT = ["description", "tasting_note", "pairing_note", "window_note", "nose", "palate", "finish", "pairings"];

function itemFields(item, content) {
  const fields = CELLAR_TEXT.filter((key) => item.details?.[key] && (!Array.isArray(item.details[key]) || item.details[key].length > 0)).map((key) => {
    const value = item.details[key];
    const done = content?.details?.[key];
    if (Array.isArray(value)) {
      const parts = value.map((part, index) => field(part, Array.isArray(done) ? done[index] : ""));
      return { key, rows: [h("h3", { class: "section-title" }, t(`cellar.field.${key}`)), parts.map((f) => f.row)], get: () => parts.map((f) => f.get()) };
    }
    const one = field(value, done, { multiline: true, label: t(`cellar.field.${key}`) });
    return { key, rows: [one.row], get: one.get };
  });
  return { rows: fields.map((f) => f.rows), read: () => ({ details: Object.fromEntries(fields.map((f) => [f.key, f.get()])) }) };
}

// original : la recette ou la fiche telle que l'API la rend (textes originaux).
export function editTranslation(state, original, { toast, rerender }) {
  const form = state.kind === "recipe" ? recipeFields(original, state.content) : itemFields(original, state.content);
  const save = h("button", { type: "submit", class: "btn btn--primary" }, t("common.save"));
  let dialog = null;
  const body = h("form", {
    class: "stack",
    onSubmit: async (event) => {
      event.preventDefault();
      save.disabled = true;
      try {
        await (state.kind === "recipe" ? saveRecipeTranslation : saveCellarItemTranslation)(original.id, state.target, form.read());
        originals.delete(state.key);
        dialog.close();
        toast(t("translation.saved"));
        rerender();
      } catch (error) {
        save.disabled = false;
        toast(errorText(error));
      }
    },
  },
  h("p", { class: "muted small" }, t("translation.edit.hint")),
  form.rows,
  h("div", { class: "sheet__actions" },
    h("button", { type: "button", class: "btn btn--secondary", onClick: () => dialog.close() }, t("common.cancel")),
    save));
  dialog = sheet(t("translation.edit.title"), body);
}

// « Langue du texte » des formulaires : déduite d'office (site importé, sinon le texte, sinon la
// langue de la personne), modifiable. current : "fr", "en" ou "" (pas encore connue).
export function languageField(current, onChange) {
  let value = current || "";
  const label = t("translation.lang.label");
  const holder = h("div");
  const draw = () => holder.replaceChildren(segmentedChoice(label, ["fr", "en"].map((code) => ({ id: code, content: t(`translation.lang.${code}`) })), value, (code) => {
    value = code;
    onChange(code);
    draw();
    holder.querySelector('[aria-checked="true"]')?.focus();
  }));
  draw();
  return h("div", { class: "form-row" },
    h("span", { class: "label" }, label),
    holder,
    h("p", { class: "muted small field-hint" }, t("translation.lang.hint")));
}
