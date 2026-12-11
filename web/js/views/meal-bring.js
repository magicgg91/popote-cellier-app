// Repas partagés, qui apporte quoi : compteurs par type (jamais bloquants), apports, feuille
// « J'apporte » avec ses raccourcis (recette du livre, bouteille de la cave), et « Ce qu'il
// faut » dans le formulaire du repas. Aucun apport n'est mis en évidence : seul le compteur
// dit qu'il y en a en plus.
import { addMealContribution, ApiError, getCellar, listRecipes, removeMealContribution, updateMealContribution } from "../api.js";
import { segmentedChoice } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";
import { confirmAction, sheet } from "../recipe-ui.js";

export const NEED_KINDS = ["aperitif", "starter", "main", "dessert", "drinks"];
const NEEDS_MAX = 12;
const WANTED_MAX = 20;
const FOR_MAX = 100;
const BOTTLES_MAX = 24;
const ORIGINS = ["made", "bought", "any"];
const enabled = (profile, id) => profile.modules.some((module) => module.id === id && module.enabled);

function errorText(error) {
  if (error instanceof TypeError) return t("offline.unavailable");
  const code = error instanceof ApiError ? error.detail?.code : null;
  const key = `meals.error.${code}`;
  return code && t(key) !== key ? t(key) : t("error.server");
}

export const needName = (need) => (!need ? t("meals.need.other") : need.kind === "custom" ? need.label : t(`meals.need.kind.${need.kind}`));

// « 1 dessert, 1 boisson ».
export function missingList(missing) {
  return missing
    .map((m) => (m.kind === "custom" ? t("meals.need.missing.custom", { label: m.label, n: m.n }) : tn(`meals.need.missing.${m.kind}`, m.n, { n: m.n })))
    .join(", ");
}

// « 1 / 2 », « 3 / 2 · 1 en plus » ; rien sans compteur.
export function counterText(need) {
  if (!need.wanted) return "";
  const text = `${need.count} / ${need.wanted}`;
  return need.extra ? `${text} · ${t("meals.need.extra", { n: need.extra })}` : text;
}

function counterState(need) {
  if (!need.wanted) return "";
  if (need.extra) return "extra";
  return need.missing ? "short" : "ok";
}

// Étiquette d'un type dans « Quoi ? » : « Dessert · il en manque 1 », « Boissons · 2 / 2 ».
function chipText(need) {
  if (!need?.wanted) return needName(need);
  return `${needName(need)} · ${need.missing ? t("meals.need.left", { n: need.missing }) : counterText(need)}`;
}

function contributionTitle(c) {
  return c.bottles > 1 ? `${c.text} · ${tn("meals.contrib.bottles", c.bottles, { n: c.bottles })}` : c.text;
}

// « Paul · pour 10 », « Nous · recette du livre, pour 12 », « Léa et Tom · acheté ».
function contributionDetails(c, host) {
  const parts = [];
  if (c.by_hosts) parts.push(t(host ? "meals.contrib.us" : "meals.contrib.hosts"));
  else if (c.who != null) parts.push(c.who || t("meals.contrib.someone"));
  if (c.recipe) parts.push(t("meals.contrib.book"));
  else if (c.bottle) parts.push(t("meals.contrib.cellar"));
  else if (c.origin !== "any") parts.push(t(`meals.origin.short.${c.origin}`));
  if (c.people) parts.push(t("meals.contrib.for", { n: c.people }));
  return parts.join(" · ");
}

const contributionIcon = (c) => (c.bottle || c.bottles ? "bottle" : c.recipe ? "book" : c.origin === "bought" ? "basket" : "pot");

// Groupes : chaque type avec un compteur ou des apports, puis « Autre ».
function groupsOf(meal) {
  const byNeed = new Map();
  for (const c of meal.contributions) {
    const key = meal.needs.some((n) => n.id === c.need_id) ? c.need_id : null;
    if (!byNeed.has(key)) byNeed.set(key, []);
    byNeed.get(key).push(c);
  }
  const groups = meal.needs
    .map((need) => ({ need, items: byNeed.get(need.id) ?? [] }))
    .filter((group) => group.items.length || group.need.wanted);
  if (byNeed.has(null)) groups.push({ need: null, items: byNeed.get(null) });
  return groups;
}

// --- Section « Qui apporte quoi » d'un repas (appli)

export function bringSection({ meal, profile, today, toast, reload }) {
  const host = meal.role === "host";
  const open = !meal.archived && !meal.cancelled;
  // Une fois le repas passé, on ne prévoit plus rien : on peut encore corriger un apport.
  const upcoming = open && !meal.past;
  const canBring = upcoming && (host || meal.my_response);
  const groups = groupsOf(meal);

  const row = (c) => {
    const editable = open && c.editable;
    const main = h("span", { class: "row__main row__main--col" },
      h("span", { class: "row__title" }, contributionTitle(c)),
      h("span", { class: "muted small" }, contributionDetails(c, host)),
      /^https?:\/\//.test(c.recipe_url) && h("a", { class: "small", href: c.recipe_url, target: "_blank", rel: "noopener noreferrer nofollow" }, t("meals.contrib.recipe")));
    return h("div", { class: "row" }, icon(contributionIcon(c), "muted"), main,
      editable && h("button", {
        type: "button", class: "icon-btn icon-btn--flat", "data-focus-key": `contribution:${c.id}`,
        "aria-label": t("meals.contrib.edit.label", { text: c.text }), onClick: () => bringSheet({ meal, profile, today, toast, reload, contribution: c }),
      }, icon("pencil")));
  };

  const groupNode = ({ need, items }) => {
    const state = need ? counterState(need) : "";
    return h("div", { class: "bring-group" },
      h("p", { class: "bring-group__head" }, h("b", {}, needName(need)),
        need?.wanted > 0 && h("span", { class: `bring-count bring-count--${state}` }, counterText(need), state === "ok" && icon("check", "icon--sm"))),
      items.map(row));
  };

  // Courses : les recettes du livre que nous apportons.
  const ours = meal.contributions.filter((c) => c.recipe);
  const shopping = enabled(profile, "recipes") && upcoming && ours.length > 0
    && h("a", { class: "row row--link", href: `#/repas/${meal.id}/courses`, "data-focus-key": "meal-shopping" },
      h("span", { class: "plan-slot__free plan-slot__thumb", "aria-hidden": "true" }, icon("basket")),
      h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("meals.shopping.title")),
        h("span", { class: "muted small" }, ours.map((c) => c.recipe.title).join(", "))),
      icon("chev-r", "muted"));
  // Après le repas : les bouteilles prévues sont proposées à la sortie, jamais retirées seules.
  const bottles = meal.past && !meal.archived ? meal.contributions.filter((c) => c.bottle) : [];

  return h("section", { class: "stack stack--sm", "aria-labelledby": "meal-bring-title" },
    h("h2", { class: "section-title", id: "meal-bring-title" }, t("meals.contrib.section")),
    groups.length ? h("div", { class: "group" }, groups.map(groupNode)) : h("p", { class: "muted small" }, t("meals.contrib.none")),
    meal.missing.length > 0 && !meal.past && h("p", { class: "small bring-missing" }, t("meals.need.missing", { list: missingList(meal.missing) })),
    canBring && h("button", {
      type: "button", class: "btn btn--primary btn--block", "data-focus-key": "meal-bring",
      onClick: () => bringSheet({ meal, profile, today, toast, reload }),
    }, icon("plus"), t("meals.contrib.bring")),
    upcoming && !host && !meal.my_response && h("p", { class: "muted small" }, t("meals.contrib.answer.first")),
    shopping && h("div", { class: "group" }, shopping),
    bottles.length > 0 && h("div", { class: "stack stack--sm" },
      h("p", { class: "muted small" }, t("meals.contrib.bottles.after")),
      h("div", { class: "group" }, bottles.map((c) => h("a", { class: "row row--link", href: `#/cave/${c.bottle.item_id}` },
        icon("bottle", "muted"),
        h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, contributionTitle(c)),
          h("span", { class: "muted small" }, t("meals.contrib.bottles.out"))),
        icon("chev-r", "muted"))))),
  );
}

// --- Feuille « J'apporte » : ajouter, ou modifier (et retirer) un apport.

function countStepper({ value, min, max, text, less, more, onChange }) {
  let current = value;
  const label = h("span", { class: "stepper__value", "aria-live": "polite" });
  const minus = h("button", { type: "button", class: "stepper__btn", "aria-label": less }, icon("minus"));
  const plus = h("button", { type: "button", class: "stepper__btn", "aria-label": more }, icon("plus"));
  const draw = () => {
    label.textContent = text(current);
    minus.disabled = current <= min;
    plus.disabled = current >= max;
  };
  const step = (delta) => {
    current = Math.min(max, Math.max(min, current + delta));
    draw();
    onChange(current);
  };
  minus.addEventListener("click", () => step(-1));
  plus.addEventListener("click", () => step(1));
  draw();
  return h("div", { class: "stepper stepper--sm", role: "group" }, minus, label, plus);
}

export function bringSheet({ meal, profile, today, toast, reload, contribution = null }) {
  const editing = Boolean(contribution);
  const coming = (meal.counts.yes_people || 0) + (meal.counts.maybe_people || 0);
  const state = {
    need: contribution ? contribution.need_id : undefined,
    text: contribution?.text ?? "",
    people: contribution?.people ?? null,
    origin: contribution?.origin ?? "any",
    url: contribution?.recipe_url ?? "",
    recipe: contribution?.recipe ?? null,
    servings: contribution?.recipe?.servings ?? null,
    item: contribution?.bottle ? { id: contribution.bottle.item_id, name: contribution.bottle.name, vintage: contribution.bottle.vintage } : null,
    bottles: contribution?.bottle?.count ?? 1,
    mode: "form",
  };
  const withRecipes = !editing && enabled(profile, "recipes");
  const withCellar = !editing && enabled(profile, "cellar");
  const body = h("div", { class: "stack" });
  const errors = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
  const text = h("input", { class: "field", id: "bring-text", maxlength: "80", autocomplete: "off", placeholder: t("meals.contrib.text.example") });
  const people = h("input", { class: "field field--small", id: "bring-people", type: "number", min: "1", max: String(FOR_MAX), inputmode: "numeric" });
  const url = h("input", { class: "field", id: "bring-url", type: "url", maxlength: "500", placeholder: "https://…", autocomplete: "off" });
  text.value = state.text;
  people.value = state.people ?? "";
  url.value = state.url;
  text.addEventListener("input", () => (state.text = text.value));
  people.addEventListener("input", () => (state.people = people.value));
  url.addEventListener("input", () => (state.url = url.value));
  const submit = h("button", { type: "button", class: "btn btn--primary btn--block", onClick: () => save() }, t(editing ? "meals.contrib.save" : "meals.contrib.add"));
  const dialog = sheet(t(editing ? "meals.contrib.edit.title" : "meals.contrib.title"), body);

  const chosenNeed = () => meal.needs.find((n) => n.id === state.need) ?? null;

  function needChips() {
    const options = [...meal.needs, null];
    const group = h("div", { class: "chips", role: "radiogroup", "aria-labelledby": "bring-what" }, options.map((need) => {
      const id = need ? need.id : null;
      const on = state.need === id;
      return h("button", {
        type: "button", role: "radio", "aria-checked": String(on), class: `chip chip--btn${on ? " chip--accent" : ""}`, "data-need": String(id),
        onClick: () => {
          state.need = id;
          draw();
          body.querySelector(`[data-need="${id}"]`)?.focus();
        },
      }, on && icon("check", "icon--sm"), chipText(need));
    }));
    const need = chosenNeed();
    const full = need && need.wanted && !need.missing;
    const already = full && meal.contributions.filter((c) => c.need_id === need.id && c.id !== contribution?.id).map((c) => c.text).join(", ");
    return [
      h("p", { class: "label", id: "bring-what" }, t("meals.contrib.what")),
      group,
      full && h("p", { class: "notice small" }, icon("info"), t("meals.need.full", { name: needName(need), count: need.count, wanted: need.wanted, items: already })),
    ];
  }

  function shortcuts() {
    if (state.recipe || state.item) {
      const isRecipe = Boolean(state.recipe);
      return h("div", { class: "card bring-pick" },
        h("div", { class: "row" }, icon(isRecipe ? "book" : "bottle", "muted"),
          h("span", { class: "row__main row__main--col" },
            h("span", { class: "row__title" }, isRecipe ? state.recipe.title : [state.item.name, state.item.vintage].filter(Boolean).join(" ")),
            h("span", { class: "muted small" }, t(isRecipe ? "meals.contrib.book" : "meals.contrib.cellar"))),
          !editing && h("button", {
            type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("meals.contrib.shortcut.clear"),
            onClick: () => {
              state.recipe = null;
              state.item = null;
              draw();
            },
          }, icon("close"))),
        isRecipe
          ? h("div", { class: "form-row" }, h("p", { class: "label" }, t("meals.contrib.servings")),
            countStepper({ value: state.servings || 4, min: 1, max: FOR_MAX, text: (n) => tn("planning.people", n, { n }), less: t("planning.people.less"), more: t("planning.people.more"), onChange: (n) => (state.servings = n) }))
          : h("div", { class: "form-row" }, h("p", { class: "label" }, t("meals.contrib.bottles.count")),
            countStepper({ value: state.bottles, min: 1, max: BOTTLES_MAX, text: (n) => String(n), less: t("meals.contrib.bottles.less"), more: t("meals.contrib.bottles.more"), onChange: (n) => (state.bottles = n) })),
        !isRecipe && h("p", { class: "muted small" }, t("meals.contrib.cellar.note")));
    }
    if (!withRecipes && !withCellar) return null;
    const rowButton = (iconName, label, hint, mode) => h("button", { type: "button", class: "row row--link row--button", onClick: () => {
      state.mode = mode;
      draw();
    } }, icon(iconName, "muted"), h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, label), h("span", { class: "muted small" }, hint)), icon("chev-r", "muted"));
    return h("div", { class: "stack stack--sm" },
      h("p", { class: "label" }, t("meals.contrib.shortcuts")),
      h("div", { class: "group" },
        withRecipes && rowButton("book", t("meals.contrib.from.book"), t("meals.contrib.from.book.hint"), "recipe"),
        withCellar && rowButton("bottle", t("meals.contrib.from.cellar"), t("meals.contrib.from.cellar.hint"), "bottle")));
  }

  // Choisir dans le livre ou dans la cave : une liste filtrée, dans la même feuille.
  async function picker(mode) {
    const search = h("input", { type: "search", class: "search__input", placeholder: t(mode === "recipe" ? "meals.contrib.search.recipe" : "meals.contrib.search.bottle"), "aria-label": t(mode === "recipe" ? "meals.contrib.search.recipe" : "meals.contrib.search.bottle") });
    const list = h("div", { class: "stack stack--sm", "aria-live": "polite" }, h("p", { class: "muted small" }, t("common.loading")));
    const back = h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: () => {
      state.mode = "form";
      draw();
    } }, t("common.back"));
    replaceChildren(body, h("div", { class: "search" }, icon("search"), search), list, back);
    let cellarItems = null;
    let latest = 0;
    const choose = (picked) => {
      state.mode = "form";
      if (mode === "recipe") {
        state.recipe = { id: picked.id, title: picked.title };
        state.servings = coming || picked.servings || 4;
        state.origin = "made";
      } else {
        state.item = { id: picked.id, name: picked.name, vintage: picked.vintage };
        state.bottles = 1;
        const drinks = meal.needs.find((n) => n.kind === "drinks");
        if (state.need === undefined && drinks) state.need = drinks.id;
      }
      if (!state.text) state.text = mode === "recipe" ? picked.title : [picked.name, picked.vintage].filter(Boolean).join(" ");
      text.value = state.text;
      draw();
    };
    const fill = async () => {
      const q = search.value.trim();
      const asked = ++latest;
      let found;
      try {
        if (mode === "recipe") found = (await listRecipes(q ? { q } : {})).items ?? [];
        else {
          cellarItems ??= (await getCellar({ day: today })).items.filter((item) => item.count > 0);
          const words = q.toLocaleLowerCase().split(/\s+/).filter(Boolean);
          found = cellarItems.filter((item) => words.every((w) => `${item.name} ${item.producer ?? ""} ${item.vintage ?? ""}`.toLocaleLowerCase().includes(w)));
        }
      } catch (error) {
        if (asked === latest) replaceChildren(list, h("p", { class: "muted small" }, errorText(error)));
        return;
      }
      if (asked !== latest) return;
      replaceChildren(list, found.length
        ? h("div", { class: "group" }, found.slice(0, 20).map((picked) => h("button", { type: "button", class: "row row--link row--button", onClick: () => choose(picked) },
          icon(mode === "recipe" ? "book" : "bottle", "muted"),
          h("span", { class: "row__main row__main--col" },
            h("span", { class: "row__title" }, mode === "recipe" ? picked.title : [picked.name, picked.vintage].filter(Boolean).join(" ")),
            h("span", { class: "muted small" }, mode === "recipe"
              ? (picked.servings ? tn("planning.people", picked.servings, { n: picked.servings }) : "")
              : tn("meals.contrib.bottles", picked.count, { n: picked.count }))))))
        : h("p", { class: "muted small" }, t(mode === "recipe" ? "meals.contrib.search.none" : "meals.contrib.search.none.bottle")));
    };
    let timer;
    search.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(fill, 200);
    });
    fill();
    search.focus();
  }

  function draw() {
    if (state.mode !== "form") {
      picker(state.mode);
      return;
    }
    const origin = h("div");
    const drawOrigin = () => replaceChildren(origin, segmentedChoice(t("meals.contrib.origin"), ORIGINS.map((id) => ({ id, content: t(`meals.origin.${id}`) })), state.origin, (id) => {
      state.origin = id;
      drawOrigin();
      origin.querySelector('[aria-checked="true"]')?.focus();
    }));
    drawOrigin();
    replaceChildren(body,
      errors,
      needChips(),
      shortcuts(),
      h("div", { class: "form-row" }, h("label", { class: "label", for: "bring-text" }, t("meals.contrib.text")), text),
      !state.recipe && !state.item && h("div", { class: "form-row" }, h("p", { class: "label" }, t("meals.contrib.origin")), origin),
      !state.recipe && h("div", { class: "form-row" }, h("label", { class: "label", for: "bring-people" }, t("meals.contrib.people")), people),
      !state.item && h("div", { class: "form-row" }, h("label", { class: "label", for: "bring-url" }, t("meals.contrib.url")), url),
      submit,
      editing && h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: remove }, icon("trash"), t("meals.contrib.remove")));
  }

  async function save() {
    replaceChildren(errors);
    const count = people.value === "" ? null : Number(people.value);
    let problem = "";
    if (state.need === undefined) problem = t("public.meal.error.need_invalid");
    else if (!text.value.trim()) problem = t("public.meal.error.text_invalid");
    else if (!state.recipe && count != null && (!Number.isInteger(count) || count < 1 || count > FOR_MAX)) problem = t("public.meal.error.for_invalid");
    else if (url.value.trim() && !/^https?:\/\/\S+$/.test(url.value.trim())) problem = t("public.meal.error.url_invalid");
    if (problem) {
      replaceChildren(errors, h("p", {}, problem));
      errors.focus();
      return;
    }
    const values = {
      need_id: state.need, text: text.value.trim(), origin: state.item ? "any" : state.origin,
      people: state.recipe ? state.servings : count, recipe_url: state.item ? "" : url.value.trim(),
    };
    if (state.recipe) values.servings = state.servings;
    if (state.item) values.bottles = state.bottles;
    if (!editing && state.recipe) values.recipe_id = state.recipe.id;
    if (!editing && state.item) values.cellar_item = state.item.id;
    submit.disabled = true;
    try {
      if (editing) await updateMealContribution(meal.id, contribution.id, values, today);
      else await addMealContribution(meal.id, values, today);
    } catch (error) {
      submit.disabled = false;
      replaceChildren(errors, h("p", {}, errorText(error)));
      errors.focus();
      return;
    }
    dialog.close();
    toast(t(editing ? "meals.contrib.saved" : "meals.contrib.added", { text: values.text }));
    reload();
  }

  async function remove() {
    const ok = await confirmAction({ title: t("meals.contrib.remove.title", { text: contribution.text }), text: t("meals.contrib.remove.text"), confirm: t("meals.contrib.remove"), danger: true });
    if (!ok) return;
    try {
      await removeMealContribution(meal.id, contribution.id, today);
    } catch (error) {
      toast(errorText(error));
      return;
    }
    dialog.close();
    toast(t("meals.contrib.removed"));
    reload();
  }

  draw();
}

// --- « Ce qu'il faut » dans le formulaire du repas : − / + par type, types libres.

export function needsEditor(initial) {
  const needs = (initial ?? NEED_KINDS.map((kind) => ({ id: null, kind, label: "", wanted: 0 }))).map((need) => ({ ...need }));
  const box = h("div", { class: "stack stack--sm" });
  const input = h("input", { class: "field", id: "need-new", maxlength: "40", autocomplete: "off", placeholder: t("meals.needs.add.example") });
  const add = h("button", { type: "button", class: "btn btn--secondary", onClick: () => {
    const label = input.value.trim().replace(/\s+/g, " ");
    if (!label || needs.length >= NEEDS_MAX) return;
    if (needs.some((need) => needName(need).toLocaleLowerCase() === label.toLocaleLowerCase())) {
      input.select();
      return;
    }
    needs.push({ id: null, kind: "custom", label, wanted: 1 });
    input.value = "";
    draw();
    input.focus();
  } }, icon("plus"), t("meals.needs.add"));
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      add.click();
    }
  });

  function draw() {
    replaceChildren(box,
      h("div", { class: "group" }, needs.map((need, index) => h("div", { class: "row" },
        h("span", { class: "row__main" }, h("span", { class: "row__title" }, needName(need))),
        countStepper({
          value: need.wanted, min: 0, max: WANTED_MAX, text: (n) => (n ? String(n) : t("meals.needs.none")),
          less: t("meals.needs.less", { name: needName(need) }), more: t("meals.needs.more", { name: needName(need) }),
          onChange: (n) => (need.wanted = n),
        }),
        need.kind === "custom" && h("button", {
          type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("meals.needs.remove", { name: need.label }),
          onClick: () => {
            needs.splice(index, 1);
            draw();
          },
        }, icon("close"))))),
      needs.length < NEEDS_MAX && h("div", { class: "need-add" },
        h("label", { class: "visually-hidden", for: "need-new" }, t("meals.needs.add.label")), input, add));
  }
  draw();
  return {
    element: box,
    value: () => needs.map((need) => ({ ...(need.id ? { id: need.id } : {}), kind: need.kind, label: need.kind === "custom" ? need.label : "", wanted: need.wanted })),
  };
}
