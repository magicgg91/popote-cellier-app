// Planning des repas de la semaine, commun au foyer : semaine (liste sur téléphone, grille à
// glisser-déposer sur ordinateur), feuilles Ajouter, Repas, Déplacer, « Prévoir ce repas »
// depuis une recette, réglage des moments montrés. Le code ne suppose aucun autre module :
// recettes, stock et mode cuisine ne sont proposés que s'ils sont actifs.
import { addMeal, deleteMeal, getPlanning, getPlanningIdeas, getPlanningSettings, getPlanningShopping, listRecipes, markMealCooked, moveMeal, savePlanningSettings, unmarkMealCooked, updateMeal } from "../api.js";
import { segmentedChoice } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { attachMenu, householdItems } from "../menu.js";
import { t, tn } from "../i18n.js";
import { formatDay, recipePhoto, seasonTitle, sheet, todayIso } from "../recipe-ui.js";
import { recipeTabs } from "../recipe-tabs.js";
import { settingsHead } from "./settings.js";
import { shoppingHref, shoppingParams, shoppingSummary } from "./planning-shopping.js";
import { dayKcalButton, dayKcalCell, mealKcalText } from "./planning-kcal.js";
import { apiErrorText, attempt as attemptWith } from "../errors.js";

const errorText = (error) => apiErrorText(error, "planning");
const attempt = (action, toast) => attemptWith(action, toast, errorText);

const MOMENTS = ["breakfast", "lunch", "snack", "dinner"];
// Heure (locale) à partir de laquelle un moment de la journée est passé (tuile d'accueil).
const PASSED_AT = { breakfast: 10, lunch: 14, snack: 17, dinner: 24 };

// Premier moment pas encore passé aujourd'hui, à l'heure de l'appareil.
export function currentMoment() {
  const hour = new Date().getHours();
  return MOMENTS.find((moment) => hour < PASSED_AT[moment]) ?? "dinner";
}
const FREE_IDEAS = ["leftovers", "restaurant", "pizza", "friends", "picnic", "tv"];
const WIDE = matchMedia("(min-width: 900px)");

const enabled = (profile, id) => profile.modules.some((module) => module.id === id && module.enabled);

// --- Dates (texte AAAA-MM-JJ, jour local)

function parse(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day);
}

function iso(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function addDays(day, n) {
  const date = parse(day);
  date.setDate(date.getDate() + n);
  return iso(date);
}

export function mondayOf(day) {
  const date = parse(day);
  return addDays(day, -((date.getDay() + 6) % 7));
}

const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);
const weekday = (day) => formatDay(day, { weekday: "long" });

// « aujourd'hui », « demain », « vendredi 11 » (minuscules, au fil d'une phrase).
function dayInText(day, today, { number = true } = {}) {
  if (day === today) return t("planning.today");
  if (day === addDays(today, 1)) return t("planning.tomorrow");
  return number ? formatDay(day, { weekday: "long", day: "numeric" }) : weekday(day);
}

// « ce soir », « demain midi », « vendredi soir », « samedi 12 au goûter »…
export function whenText(day, moment, today, options) {
  if (day === today) return t(`planning.now.${moment}`);
  return t(`planning.at.${moment}`, { day: dayInText(day, today, options) });
}

function servingsText(n) {
  return tn("planning.people", n, { n });
}

function mealTitle(meal) {
  return meal.recipe ? meal.recipe.title : meal.label;
}

// Moments montrés un jour donné : ceux de la personne, plus ceux où quelqu'un a prévu un repas.
function momentsOf(day, shown, meals) {
  const used = new Set(shown);
  for (const meal of meals) if (meal.day === day) used.add(meal.moment);
  return MOMENTS.filter((moment) => used.has(moment));
}

// --- Petits éléments partagés

function stepper(value, onChange, label) {
  let current = value;
  const text = h("span", { class: "stepper__value", "aria-live": "polite" });
  const minus = h("button", { type: "button", class: "stepper__btn", "aria-label": t("planning.people.less") }, icon("minus"));
  const plus = h("button", { type: "button", class: "stepper__btn", "aria-label": t("planning.people.more") }, icon("plus"));
  const draw = () => {
    text.textContent = servingsText(current);
    minus.disabled = current <= 1;
    plus.disabled = current >= 100;
  };
  const step = (delta) => {
    current = Math.min(100, Math.max(1, current + delta));
    draw();
    onChange(current);
  };
  minus.addEventListener("click", () => step(-1));
  plus.addEventListener("click", () => step(1));
  draw();
  return h("div", { class: "stepper plan-stepper", role: "group", "aria-label": label ?? t("planning.people.label") }, minus, text, plus);
}

function mealThumb(meal, className = "plan-slot__thumb") {
  if (meal.recipe) return recipePhoto(meal.recipe.photo_id, { className });
  return h("span", { class: `plan-slot__free ${className}`, "aria-hidden": "true" }, icon("meal"));
}

function doneBadge() {
  return h("span", { class: "plan-done" }, icon("check"), t("planning.cooked"));
}

// « 4 pers. · Camille » : le nom seulement si une autre personne a prévu le repas.
function mealDetails(meal, profile) {
  const parts = [];
  if (meal.recipe && meal.servings) parts.push(servingsText(meal.servings));
  if (!meal.recipe) parts.push(t("planning.free"));
  if (meal.author && meal.author.id !== profile.user.id) parts.push(meal.author.name);
  return parts.join(" · ");
}

// Choix d'un jour : des pastilles (jour abrégé, numéro), un seul choix, flèches pour changer.
function dayChips(days, current, today, onChoose) {
  const group = h("div", { class: "day-chips", role: "radiogroup", "aria-label": t("planning.which.day") });
  const buttons = days.map((day) =>
    h("button", {
      type: "button", role: "radio", class: "day-chip", "aria-checked": String(day === current), tabindex: day === current ? "0" : "-1",
      "aria-label": capital(dayInText(day, today)), "data-day": day, onClick: () => onChoose(day),
    }, h("span", { "aria-hidden": "true" }, formatDay(day, { weekday: "short" })), h("b", { "aria-hidden": "true" }, formatDay(day, { day: "numeric" }))),
  );
  group.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const index = buttons.findIndex((b) => b.getAttribute("aria-checked") === "true");
    const next = buttons[Math.min(buttons.length - 1, Math.max(0, index + step))];
    next.focus();
    onChoose(next.dataset.day);
  });
  group.append(...buttons);
  requestAnimationFrame(() => group.querySelector('[aria-checked="true"]')?.scrollIntoView({ block: "nearest", inline: "nearest" }));
  return group;
}

function momentChoice(moments, current, onChoose) {
  return segmentedChoice(t("planning.which.moment"), moments.map((id) => ({ id, content: t(`planning.moment.${id}`) })), current, onChoose);
}

// Semaines lues pour les feuilles (Déplacer, Prévoir), gardées le temps de la feuille.
function weekReader(household, today) {
  const cache = new Map();
  return (day) => {
    const start = mondayOf(day);
    if (!cache.has(start)) cache.set(start, getPlanning({ household, start, day: today }).catch(() => null));
    return cache.get(start);
  };
}

async function occupant(readWeek, day, moment, except) {
  const week = await readWeek(day);
  return week?.meals.find((meal) => meal.day === day && meal.moment === moment && meal.id !== except) ?? null;
}

// --- Feuille « Ajouter un repas »

function pickButton(recipe, sub, selected, onPick) {
  return h("li", {}, h("button", {
    type: "button", class: "pick", "aria-pressed": String(selected), onClick: () => onPick(recipe),
  }, recipePhoto(recipe.photo_id, { className: "plan-slot__thumb" }),
  h("span", { class: "plan-slot__main" }, h("span", { class: "plan-slot__title" }, recipe.title), sub && h("span", { class: "muted small" }, sub)),
  selected && h("span", { class: "pick__check" }, icon("check"))));
}

const capitalized = (text) => text.charAt(0).toUpperCase() + text.slice(1);

function sinceText(day, today) {
  if (!day) return t("planning.ideas.never");
  const days = Math.round((parse(today) - parse(day)) / 86400000);
  const months = Math.floor(days / 30);
  return months >= 1 ? tn("planning.ideas.months", months, { n: months }) : tn("planning.ideas.weeks", Math.floor(days / 7), { n: Math.floor(days / 7) });
}

function addSheet({ day, moment, household, today, profile, toast, onDone, meal = null }) {
  const withRecipes = enabled(profile, "recipes") && !meal;
  const editing = Boolean(meal);
  const state = { mode: withRecipes ? "recipe" : "free", recipe: null, servings: 4, label: meal?.label ?? "", q: "" };
  const when = whenText(day, moment, today);
  const body = h("div", { class: "stack" });
  const submit = h("button", { type: "button", class: "btn btn--primary btn--block" });
  let ideas = null;
  let results = null;
  let timer;
  let latest = 0;

  const searchInput = h("input", {
    type: "search", class: "search__input", placeholder: t("planning.search"), "aria-label": t("planning.search"), enterkeyhint: "search",
  });
  searchInput.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      state.q = searchInput.value.trim();
      const asked = ++latest;
      const data = state.q ? await listRecipes({ q: state.q }).catch(() => null) : null;
      if (asked !== latest) return;
      results = data;
      drawPicks();
    }, 200);
  });
  const picks = h("div", { class: "stack stack--sm", "aria-live": "polite" });
  const labelInput = h("input", { class: "field", maxlength: "100", value: state.label, "aria-labelledby": "plan-free-label", autocomplete: "off" });
  labelInput.addEventListener("input", () => {
    state.label = labelInput.value;
    drawSubmit();
  });

  const pick = (recipe) => {
    state.recipe = state.recipe?.id === recipe.id ? null : recipe;
    if (state.recipe) state.servings = recipe.servings || 4;
    drawPicks();
    draw();
  };

  function section(title, items, sub) {
    if (!items?.length) return null;
    return [h("p", { class: "label-sm" }, title), h("ul", { class: "group pick-list" }, items.map((recipe) => pickButton(recipe, sub(recipe), state.recipe?.id === recipe.id, pick)))];
  }

  function drawPicks() {
    if (state.q) {
      const items = results?.items ?? [];
      replaceChildren(picks, items.length
        ? section(t("planning.ideas.results"), items.slice(0, 12), () => "")
        : h("p", { class: "muted small" }, results ? t("planning.ideas.none") : t("error.server")));
      return;
    }
    if (!ideas) {
      replaceChildren(picks, h("p", { class: "muted small" }, t("common.loading")));
      return;
    }
    const stock = section(t("planning.ideas.stock"), ideas.stock, (r) => (r.missing.length ? t("planning.ideas.missing", { names: r.missing.join(", ") }) : t("planning.ideas.ready")));
    const forgotten = section(t("planning.ideas.favorites"), ideas.favorites, (r) => sinceText(r.last_cooked, today));
    // De saison d'abord, avec les fruits et légumes de saison de chaque recette.
    const season = section(seasonTitle(Number(today.slice(5, 7))), ideas.season, (r) => capitalized(r.fresh.join(", ")));
    const recent = !stock && !forgotten && !season && section(t("planning.ideas.recent"), ideas.recent, () => "");
    replaceChildren(picks, season, stock, forgotten, recent, !stock && !forgotten && !season && !recent && h("p", { class: "muted small" }, t("planning.ideas.empty")));
  }

  function drawSubmit() {
    const ready = state.mode === "recipe" ? Boolean(state.recipe) : Boolean(state.label.trim());
    submit.disabled = !ready;
    submit.textContent = editing ? t("common.save") : t("planning.plan.at", { when });
  }

  function draw() {
    replaceChildren(
      body,
      withRecipes && segmentedChoice(t("planning.kind"), [{ id: "recipe", content: t("planning.kind.recipe") }, { id: "free", content: t("planning.kind.free") }], state.mode, (mode) => {
        state.mode = mode;
        draw();
        (mode === "free" ? labelInput : searchInput).focus();
      }),
      state.mode === "recipe" && [
        h("label", { class: "search" }, icon("search", "icon--sm"), searchInput),
        picks,
        state.recipe && [h("p", { class: "label-sm" }, t("planning.people.label")), stepper(state.servings, (n) => (state.servings = n))],
      ],
      state.mode === "free" && [
        h("div", { class: "stack stack--sm" }, h("p", { class: "label-sm", id: "plan-free-label" }, t("planning.free.label")), labelInput),
        h("div", { class: "chips", role: "group", "aria-label": t("planning.free.ideas") }, FREE_IDEAS.map((id) => {
          const text = t(`planning.free.${id}`);
          return h("button", {
            type: "button", class: state.label === text ? "chip chip--btn chip--accent" : "chip chip--btn", "aria-pressed": String(state.label === text),
            onClick: () => {
              state.label = text;
              labelInput.value = text;
              draw();
            },
          }, text);
        })),
      ],
      submit,
    );
    drawSubmit();
  }

  submit.addEventListener("click", async () => {
    submit.disabled = true;
    const done = editing
      ? await attempt(() => updateMeal(meal.id, { label: state.label.trim() }), toast)
      : await attempt(() => addMeal({
          household_id: household, day, moment,
          ...(state.mode === "recipe" ? { recipe_id: state.recipe.id, servings: state.servings } : { label: state.label.trim() }),
        }), toast);
    if (!done) {
      drawSubmit();
      onDone?.();
      return;
    }
    dialog.close();
    if (!editing) toast(t("planning.added", { when }));
    onDone?.(done);
  });

  draw();
  drawPicks();
  const dialog = sheet(editing ? mealTitle(meal) : capital(whenText(day, moment, today)), body);
  if (withRecipes) {
    Promise.all([getPlanningIdeas(today).catch(() => ({ stock: null, favorites: null })), listRecipes({ sort: "recent" }).catch(() => null)]).then(([found, recent]) => {
      ideas = { ...found, recent: recent?.items.slice(0, 6) ?? [] };
      drawPicks();
    });
  }
  (state.mode === "free" ? labelInput : searchInput).focus();
  return dialog;
}

// --- Feuille d'un repas

function sheetRow(iconName, label, { href, onClick, chevron = Boolean(href) } = {}) {
  return h(href ? "a" : "button", { class: "sheet-row", href, type: href ? null : "button", onClick },
    icon(iconName), h("span", { class: "spacer" }, label), chevron && icon("chev-r", "muted"));
}

function mealSheet(meal, { today, profile, toast, onDone, household, moments }) {
  const withRecipes = enabled(profile, "recipes") && meal.recipe;
  let servings = meal.servings ?? meal.recipe?.servings ?? 4;
  let timer;
  const close = () => dialog.close();
  const when = whenText(meal.day, meal.moment, today);
  const links = h("div", { class: "group" });
  const drawLinks = () => replaceChildren(
    links,
    withRecipes && sheetRow("book", t("planning.meal.open"), { href: `#/recettes/${meal.recipe.id}`, onClick: close }),
    withRecipes && sheetRow("pot", t("planning.meal.cook"), { href: `#/recettes/${meal.recipe.id}/cuisine?personnes=${servings}`, onClick: close }),
    withRecipes && enabled(profile, "stock") && sheetRow("basket", t("stock.recipe.short"), { href: `#/recettes/${meal.recipe.id}/stock?personnes=${servings}`, onClick: close }),
    !meal.recipe && sheetRow("pencil", t("planning.meal.edit"), {
      onClick: () => {
        close();
        addSheet({ day: meal.day, moment: meal.moment, household, today, profile, toast, onDone, meal });
      },
      chevron: true,
    }),
    sheetRow("move", t("planning.meal.move"), {
      onClick: () => {
        close();
        moveSheet(meal, { today, profile, toast, onDone, household, moments });
      },
      chevron: true,
    }),
    sheetRow(meal.cooked_on ? "reset" : "check", t(meal.cooked_on ? "planning.meal.uncook" : "planning.meal.cooked"), {
      onClick: async () => {
        // Cuisiné le jour prévu s'il est passé, sinon aujourd'hui.
        const day = meal.day < today ? meal.day : today;
        const done = await attempt(() => (meal.cooked_on ? unmarkMealCooked(meal.id) : markMealCooked(meal.id, day)), toast);
        if (!done) return;
        close();
        // Recette cuisinée, avec le stock : proposer le retrait, jamais le faire seul.
        const deduct = done.cooked_on && withRecipes && enabled(profile, "stock") && {
          label: t("planning.cooked.deduct"),
          onClick: () => (location.hash = `#/recettes/${meal.recipe.id}/retrait?personnes=${servings}`),
        };
        toast(done.cooked_on ? (deduct ? t("planning.cooked.noted.recipe", { title: meal.recipe.title }) : t("planning.cooked.noted")) : t("planning.cooked.undone"), deduct || undefined, deduct ? { duration: 10000 } : undefined);
        onDone?.(done);
      },
    }),
  );
  drawLinks();
  const remove = h("button", {
    type: "button", class: "btn btn--danger-outline btn--block",
    onClick: async () => {
      // deleteMeal ne renvoie rien (204) : seule une erreur l'arrête.
      const removed = await attempt(async () => (await deleteMeal(meal.id), true), toast);
      if (!removed) return;
      close();
      onDone?.();
      toast(t("planning.removed", { title: mealTitle(meal) }), {
        label: t("common.undo"),
        onClick: async () => {
          const back = meal.recipe ? { recipe_id: meal.recipe.id, servings: meal.servings } : { label: meal.label };
          const again = await attempt(() => addMeal({ household_id: meal.household_id, day: meal.day, moment: meal.moment, ...back }), toast);
          if (again) onDone?.(again);
        },
      });
    },
  }, icon("trash"), t("planning.meal.remove"));
  const dialog = sheet(
    mealTitle(meal),
    h("div", { class: "stack" },
      h("p", { class: "muted sheet-kicker" }, meal.author ? t("planning.meal.when.by", { when: capital(when), name: meal.author.name }) : capital(when)),
      meal.cooked_on && h("p", {}, doneBadge()),
      meal.recipe && [
        h("p", { class: "label-sm" }, t("planning.people.label")),
        stepper(servings, (n) => {
          servings = n;
          drawLinks();
          clearTimeout(timer);
          timer = setTimeout(async () => {
            const done = await attempt(() => updateMeal(meal.id, { servings: n }), toast);
            if (done) {
              Object.assign(meal, done);
              onDone?.(done, { quiet: true });
            }
          }, 400);
        }),
      ],
      links,
      remove,
    ),
  );
  return dialog;
}

// --- Feuille « Déplacer »

export function moveSheet(meal, { today, toast, onDone, household, moments = ["lunch", "dinner"] }) {
  const readWeek = weekReader(household ?? meal.household_id, today);
  const first = meal.day < today ? meal.day : today;
  const days = Array.from({ length: 14 }, (_, n) => addDays(first, n));
  const shown = MOMENTS.filter((m) => m === meal.moment || moments.includes(m));
  const state = { day: meal.day, moment: meal.moment };
  const body = h("div", { class: "stack" });
  const note = h("p", { class: "note", "aria-live": "polite" });
  const submit = h("button", { type: "button", class: "btn btn--primary btn--block" });
  let other = null;
  let asked = 0;

  async function check() {
    const mine = ++asked;
    submit.disabled = true;
    const found = await occupant(readWeek, state.day, state.moment, meal.id);
    if (mine !== asked) return;
    other = found;
    const target = whenText(state.day, state.moment, today, { number: false });
    const same = state.day === meal.day && state.moment === meal.moment;
    note.textContent = same ? t("planning.move.same") : other ? t("planning.move.swap", { when: capital(target), other: mealTitle(other), back: whenText(meal.day, meal.moment, today, { number: false }) }) : "";
    submit.textContent = other ? t("planning.move.swap.button") : t("planning.move.to", { when: target });
    submit.disabled = same;
  }

  function draw() {
    replaceChildren(
      body,
      h("p", { class: "label-sm" }, t("planning.which.day")),
      dayChips(days, state.day, today, (day) => {
        state.day = day;
        draw();
        body.querySelector(`[data-day="${day}"]`)?.focus();
      }),
      h("p", { class: "label-sm" }, t("planning.which.moment")),
      momentChoice(shown, state.moment, (moment) => {
        state.moment = moment;
        draw();
        body.querySelector(`[data-value="${moment}"]`)?.focus();
      }),
      note,
      submit,
    );
    check();
  }

  submit.addEventListener("click", async () => {
    submit.disabled = true;
    const done = await attempt(() => moveMeal(meal.id, state.day, state.moment), toast);
    if (!done) return check();
    dialog.close();
    toast(done.swapped ? t("planning.swapped") : t("planning.moved", { when: whenText(state.day, state.moment, today) }));
    onDone?.(done.meal);
  });

  draw();
  const dialog = sheet(t("planning.move.title", { title: mealTitle(meal) }), body);
  return dialog;
}

// --- « Prévoir ce repas » (fiche d'une recette)

export async function planRecipeSheet(recipe, { toast, servings }) {
  const today = todayIso();
  let week;
  let settings;
  try {
    [week, settings] = await Promise.all([getPlanning({ start: mondayOf(today), day: today }), getPlanningSettings()]);
  } catch (error) {
    toast(errorText(error));
    return null;
  }
  if (!week.household) {
    return sheet(t("planning.plan"), h("div", { class: "stack" },
      h("p", {}, t("planning.no.household")),
      h("a", { class: "btn btn--secondary btn--block", href: "#/reglages/foyers", onClick: (event) => event.currentTarget.closest("dialog").close() }, icon("users"), t("households.title"))));
  }
  const household = week.household.id;
  const readWeek = weekReader(household, today);
  const moments = settings.moments;
  const days = Array.from({ length: 14 }, (_, n) => addDays(today, n));
  const hour = new Date().getHours();
  // Première case libre à partir de maintenant.
  let state = null;
  for (const day of days) {
    const data = await readWeek(day);
    const moment = moments.find((m) => (day !== today || hour < PASSED_AT[m]) && !data?.meals.some((meal) => meal.day === day && meal.moment === m));
    if (moment) {
      state = { day, moment };
      break;
    }
  }
  state ??= { day: today, moment: moments.at(-1) };
  state.servings = servings ?? recipe.servings ?? 4;
  const body = h("div", { class: "stack" });
  const note = h("p", { class: "note", "aria-live": "polite" });
  const submit = h("button", { type: "button", class: "btn btn--primary btn--block" });
  let asked = 0;

  async function check() {
    const mine = ++asked;
    submit.disabled = true;
    const other = await occupant(readWeek, state.day, state.moment);
    if (mine !== asked) return;
    const target = whenText(state.day, state.moment, today, { number: false });
    note.textContent = other
      ? t("planning.plan.taken", { household: week.household.name, when: capital(target), other: mealTitle(other) })
      : t("planning.plan.free", { household: week.household.name, when: target });
    submit.textContent = t("planning.plan.at", { when: target });
    submit.disabled = Boolean(other);
  }

  function draw() {
    replaceChildren(
      body,
      h("p", { class: "label-sm" }, t("planning.which.day")),
      dayChips(days, state.day, today, (day) => {
        state.day = day;
        draw();
        body.querySelector(`[data-day="${day}"]`)?.focus();
      }),
      h("p", { class: "label-sm" }, t("planning.which.moment")),
      momentChoice(moments, state.moment, (moment) => {
        state.moment = moment;
        draw();
        body.querySelector(`[data-value="${moment}"]`)?.focus();
      }),
      h("p", { class: "label-sm" }, t("planning.people.label")),
      stepper(state.servings, (n) => (state.servings = n)),
      note,
      submit,
    );
    check();
  }

  submit.addEventListener("click", async () => {
    submit.disabled = true;
    const done = await attempt(() => addMeal({ household_id: household, day: state.day, moment: state.moment, recipe_id: recipe.id, servings: state.servings }), toast);
    if (!done) return check();
    dialog.close();
    toast(t("planning.added", { when: whenText(state.day, state.moment, today) }), {
      label: t("planning.see.week"),
      onClick: () => (location.hash = `#/semaine?debut=${mondayOf(state.day)}`),
    });
  });

  draw();
  const dialog = sheet(t("planning.plan"), body);
  return dialog;
}

// --- La semaine

function weekTitle(start, today) {
  const current = mondayOf(today);
  if (start === current) return t("planning.week.this");
  if (start === addDays(current, 7)) return t("planning.week.next");
  if (start === addDays(current, -7)) return t("planning.week.last");
  return t("planning.week.of", { date: formatDay(start, { day: "numeric", month: "long" }) });
}

export function weekRange(start) {
  const end = addDays(start, 6);
  const sameMonth = start.slice(0, 7) === end.slice(0, 7);
  const from = formatDay(start, sameMonth ? { day: "numeric" } : { day: "numeric", month: "long" });
  return `${from} – ${formatDay(end, { day: "numeric", month: "long" })}`;
}

function dayHeading(day, today) {
  if (day === today) return [t("planning.today.title"), " ", h("span", { class: "plan-day__date" }, formatDay(day, { weekday: "long", day: "numeric" }))];
  if (day === addDays(today, 1)) return [t("planning.tomorrow.title"), " ", h("span", { class: "plan-day__date" }, formatDay(day, { weekday: "long", day: "numeric" }))];
  return capital(formatDay(day, { weekday: "long", day: "numeric" }));
}

// « Demain, vendredi 18 » : le jour en entier, pour le titre de la feuille des calories.
function dayTitle(day, today) {
  const date = formatDay(day, { weekday: "long", day: "numeric" });
  if (day === today) return `${t("planning.today.title")}, ${date}`;
  if (day === addDays(today, 1)) return `${t("planning.tomorrow.title")}, ${date}`;
  return capital(date);
}

export async function planningView({ profile, query, toast, onLeave }) {
  const today = todayIso();
  const start = mondayOf(/^\d{4}-\d{2}-\d{2}$/.test(query.get("debut") ?? "") ? query.get("debut") : today);
  const requested = query.get("foyer");
  let data = await getPlanning({ household: requested, start, day: today });
  const withRecipes = enabled(profile, "recipes");
  const content = h("div", { class: "plan" });
  let pastOpen = start < mondayOf(today);

  const go = (changes) => {
    const next = new URLSearchParams({ debut: start, ...(data.household ? { foyer: data.household.id } : {}), ...changes });
    location.hash = `#/semaine?${next}`;
  };

  async function reload() {
    try {
      data = await getPlanning({ household: data.household?.id, start, day: today });
    } catch (error) {
      toast(errorText(error));
    }
    draw();
    loadShopping();
  }

  // Courses de la semaine : une entrée tant qu'il reste des repas avec une recette à venir.
  let shopping = null;
  async function loadShopping() {
    if (!withRecipes || !data.household || addDays(start, 6) < today) return;
    try {
      shopping = await getPlanningShopping(shoppingParams(start, data.household.id));
    } catch {
      shopping = null;
    }
    draw();
  }

  function shoppingEntry() {
    if (!shopping?.meals.length) return null;
    return h("div", { class: "group" }, h("a", { class: "row row--link", href: shoppingHref(start, data.household.id), "data-focus-key": "shopping" },
      h("span", { class: "plan-slot__free plan-slot__thumb", "aria-hidden": "true" }, icon("basket")),
      h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("planning.shopping.entry.title")),
        h("span", { class: "muted small" }, shoppingSummary(shopping))),
      icon("chev-r", "muted")));
  }

  const ctx = () => ({ today, profile, toast, household: data.household?.id, moments: data.moments, onDone: (_, options) => (options?.quiet ? null : reload()) });
  const mealAt = (day, moment) => data.meals.find((meal) => meal.day === day && meal.moment === moment);
  // Repas partagés de la semaine (reçus ou où l'on est invité) : un lien vers le repas.
  const sharedAt = (day, moment) => (data.shared ?? []).filter((meal) => meal.day === day && meal.moment === moment);
  const sharedDetails = (meal) => t(meal.role === "host" ? "planning.shared.host" : "planning.shared.guest");

  function sharedSlot(meal, moment) {
    return h("a", {
      class: "plan-slot", href: `#/repas/${meal.id}`, "data-focus-key": `shared:${meal.id}`,
    }, h("span", { class: "plan-slot__when" }, t(`planning.moment.${moment}`)),
    h("span", { class: "plan-slot__free plan-slot__thumb", "aria-hidden": "true" }, icon("users")),
    h("span", { class: "plan-slot__main" }, h("span", { class: "plan-slot__title" }, meal.title), h("span", { class: "muted small" }, sharedDetails(meal))),
    icon("chev-r", "muted"));
  }

  function slot(day, moment) {
    const shared = sharedAt(day, moment).map((meal) => sharedSlot(meal, moment));
    const planned = plannedSlot(day, moment, shared.length > 0);
    return [planned, shared];
  }

  // Un repas partagé occupe la case : on n'y propose plus d'ajouter un repas.
  function plannedSlot(day, moment, taken) {
    const meal = mealAt(day, moment);
    const label = h("span", { class: "plan-slot__when" }, t(`planning.moment.${moment}`));
    if (meal) {
      return h("button", {
        // Nom lu = texte visible (moment, titre, détails, « Cuisiné ») : WCAG 2.5.3.
        type: "button", class: "plan-slot", "data-focus-key": `slot:${day}:${moment}`,
        onClick: () => mealSheet(meal, ctx()),
      }, label, mealThumb(meal),
      h("span", { class: "plan-slot__main" }, h("span", { class: "plan-slot__title" }, mealTitle(meal)),
        h("span", { class: "muted small" }, [mealDetails(meal, profile), data.nutrition && mealKcalText(meal)].filter(Boolean).join(" · "))),
      meal.cooked_on && doneBadge());
    }
    if (taken) return null;
    if (day < today) return h("div", { class: "plan-slot plan-slot--past" }, label, h("span", { class: "muted small" }, t("planning.nothing")));
    return h("button", {
      type: "button", class: "plan-slot plan-slot--add", "data-focus-key": `slot:${day}:${moment}`,
      onClick: () => addSheet({ day, moment, household: data.household.id, ...ctx() }),
    }, label, h("span", { class: "plan-slot__plus", "aria-hidden": "true" }, icon("plus")), h("span", {}, t("planning.add")),
    // Nom lu = texte visible, puis le jour (WCAG 2.5.3 : la commande vocale « Ajouter » marche).
    h("span", { class: "visually-hidden" }, t("planning.add.slot", { when: whenText(day, moment, today) })));
  }

  // Calories prévues du jour : ses repas, les repas partagés (pas comptés) et son nom.
  const dayMeals = (day) => data.meals.filter((meal) => meal.day === day);
  const dayShared = (day) => (data.shared ?? []).filter((meal) => meal.day === day);
  const kcalButton = (day) => data.nutrition && dayKcalButton(dayMeals(day), dayShared(day), dayTitle(day, today));

  function daySection(day) {
    return h("section", { class: "plan-day", "aria-labelledby": `plan-${day}` },
      h("div", { class: "plan-day__top" }, h("h2", { class: "plan-day__head", id: `plan-${day}` }, dayHeading(day, today)), kcalButton(day)),
      h("div", { class: "group" }, momentsOf(day, data.moments, [...data.meals, ...(data.shared ?? [])]).map((moment) => slot(day, moment))));
  }

  // Jours passés de la semaine en cours : repliés sur une ligne.
  function pastRow(days) {
    const meals = data.meals.filter((meal) => days.includes(meal.day));
    const cooked = meals.filter((meal) => meal.cooked_on).length;
    const range = days.length === 1 ? capital(weekday(days[0])) : t("planning.past.range", { from: capital(weekday(days[0])), to: weekday(days.at(-1)) });
    const summary = meals.length ? `${tn("planning.past.meals", meals.length, { n: meals.length })}, ${tn("planning.past.cooked", cooked, { n: cooked })}` : t("planning.past.none");
    return h("div", { class: "group plan-day" }, h("button", {
      type: "button", class: "plan-past", "aria-expanded": String(pastOpen), "data-focus-key": "past",
      onClick: () => {
        pastOpen = !pastOpen;
        draw();
      },
    }, icon("history"), h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, range), h("span", { class: "muted small" }, summary)), icon("chev-d", "muted plan-past__chev")));
  }

  function list() {
    const past = start === mondayOf(today) ? data.days.filter((day) => day < today) : [];
    return [
      past.length > 0 && pastRow(past),
      past.length > 0 && pastOpen && past.map(daySection),
      data.days.filter((day) => !past.includes(day)).map(daySection),
    ];
  }

  // Ordinateur : une grille jours × moments ; un repas se glisse vers une autre case
  // (les deux repas échangent leur place si elle est prise).
  function grid() {
    const moments = MOMENTS.filter((moment) => data.moments.includes(moment) || [...data.meals, ...(data.shared ?? [])].some((meal) => meal.moment === moment));
    let dragged = null;
    const cell = (day, moment) => {
      const meal = mealAt(day, moment);
      const past = day < today;
      const node = meal
        ? h("button", {
            type: "button", class: `week-cell${past ? " week-cell--past" : ""}`, draggable: "true", "data-focus-key": `cell:${day}:${moment}`,
            onClick: () => mealSheet(meal, ctx()),
          }, meal.recipe ? recipePhoto(meal.recipe.photo_id, { className: "week-cell__photo" }) : h("span", { class: "week-cell__photo plan-slot__free", "aria-hidden": "true" }, icon("meal")),
          h("span", { class: "week-cell__title" }, mealTitle(meal)),
          h("span", { class: "muted small" }, mealDetails(meal, profile)),
          data.nutrition && h("span", { class: "small week-cell__kcal" }, mealKcalText(meal)),
          meal.cooked_on && doneBadge(),
          // Le texte visible d'abord, puis le jour et le moment (WCAG 2.5.3).
          h("span", { class: "visually-hidden" }, `, ${whenText(day, moment, today)}`))
        : past
          ? h("div", { class: "week-cell week-cell--blank" })
          : h("button", {
              type: "button", class: "week-cell week-cell--empty", "data-focus-key": `cell:${day}:${moment}`,
              onClick: () => addSheet({ day, moment, household: data.household.id, ...ctx() }),
            }, icon("plus"), h("span", {}, t("planning.add.short")),
            h("span", { class: "visually-hidden" }, t("planning.add.slot", { when: whenText(day, moment, today) })));
      if (meal) {
        node.addEventListener("dragstart", (event) => {
          dragged = meal;
          event.dataTransfer.effectAllowed = "move";
          event.dataTransfer.setData("text/plain", String(meal.id));
          node.classList.add("week-cell--drag");
        });
        node.addEventListener("dragend", () => node.classList.remove("week-cell--drag"));
      }
      node.addEventListener("dragover", (event) => {
        if (!dragged || dragged === meal) return;
        event.preventDefault();
        node.classList.add("week-cell--drop");
      });
      node.addEventListener("dragleave", () => node.classList.remove("week-cell--drop"));
      node.addEventListener("drop", async (event) => {
        event.preventDefault();
        node.classList.remove("week-cell--drop");
        const moving = dragged;
        dragged = null;
        if (!moving) return;
        const done = await attempt(() => moveMeal(moving.id, day, moment), toast);
        if (!done) return;
        toast(done.swapped ? t("planning.swapped") : t("planning.moved", { when: whenText(day, moment, today) }));
        reload();
      });
      return node;
    };
    // Un repas partagé prend la case vide ; à côté d'un repas prévu, il s'ajoute dessous.
    const sharedCells = (day, moment) => {
      const shared = sharedAt(day, moment).map((meal) => h("a", {
        class: `week-cell week-cell--shared${day < today ? " week-cell--past" : ""}`, href: `#/repas/${meal.id}`, "data-focus-key": `shared-cell:${meal.id}`,
      }, h("span", { class: "week-cell__title" }, icon("users", "icon--sm"), " ", meal.title), h("span", { class: "muted small" }, sharedDetails(meal))));
      if (shared.length && !mealAt(day, moment)) return shared;
      return [cell(day, moment), shared];
    };
    return h("div", { class: "week-grid", role: "grid", "aria-label": weekTitle(start, today) },
      h("div", { role: "row", class: "week-grid__row" },
        h("span", { role: "columnheader", class: "week-grid__corner" }),
        data.days.map((day) => h("span", { role: "columnheader", class: day === today ? "week-grid__head week-grid__head--today" : "week-grid__head" },
          capital(formatDay(day, { weekday: "short" })), " ", formatDay(day, { day: "numeric" })))),
      moments.map((moment) => h("div", { role: "row", class: "week-grid__row" },
        h("span", { role: "rowheader", class: "week-grid__when" }, t(`planning.moment.${moment}`)),
        data.days.map((day) => h("div", { role: "gridcell", class: "week-grid__cell" }, sharedCells(day, moment))))),
      // Calories prévues : le total de chaque jour sous la grille.
      data.nutrition && data.meals.some((meal) => meal.kcal?.per_person != null) && h("div", { role: "row", class: "week-grid__row" },
        h("span", { role: "rowheader", class: "week-grid__when" }, t("planning.kcal.grid")),
        data.days.map((day) => h("div", { role: "gridcell", class: "week-grid__cell week-grid__cell--kcal" },
          dayKcalCell(dayMeals(day), dayShared(day), dayTitle(day, today))))));
  }

  function householdButton() {
    if (data.households.length < 2) return null;
    const button = h("button", { type: "button", class: "chip chip--btn plan-household", "aria-label": t("planning.household.change", { name: data.household.name }) },
      icon("home", "icon--sm"), data.household.name, icon("chev-d", "icon--sm"));
    return attachMenu(button, { label: t("planning.household"), items: householdItems(data.households, data.household.id, { onChoose: (id) => go({ foyer: id }) }) });
  }

  function draw() {
    const focused = document.activeElement?.dataset?.focusKey;
    if (!data.household) {
      replaceChildren(content, h("div", { class: "card empty" }, icon("calendar", "icon--lg"), h("p", {}, t("planning.no.household")),
        h("a", { class: "btn btn--secondary", href: "#/reglages/foyers" }, icon("users"), t("households.title"))));
      return;
    }
    replaceChildren(
      content,
      h("div", { class: "plan-nav" },
        h("button", { type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("planning.week.previous"), onClick: () => go({ debut: addDays(start, -7) }) }, icon("chev-l")),
        h("div", { class: "plan-nav__text" },
          h("span", { class: "plan-nav__title" }, weekTitle(start, today)),
          h("span", { class: "muted small" }, data.households.length < 2 ? `${weekRange(start)} · ${data.household.name}` : weekRange(start))),
        h("button", { type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("planning.week.next.label"), onClick: () => go({ debut: addDays(start, 7) }) }, icon("chev-r"))),
      householdButton(),
      shoppingEntry(),
      start !== mondayOf(today) && h("p", { class: "center" }, h("a", { class: "small link-tap", href: `#/semaine${data.household ? `?foyer=${data.household.id}` : ""}` }, t("planning.week.back"))),
      WIDE.matches ? grid() : list(),
    );
    if (focused) content.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }

  // Fenêtre élargie ou rétrécie : liste ou grille.
  const redraw = () => draw();
  WIDE.addEventListener("change", redraw);
  onLeave(() => WIDE.removeEventListener("change", redraw));
  draw();
  loadShopping();
  return [
    h("header", { class: "page-head" }, h("h1", { class: "title page-head__text" }, t(withRecipes ? "recipes.title" : "nav.planning"))),
    recipeTabs(profile, "week"),
    content,
  ];
}

// --- Réglages › Modules › Planning

export async function planningSettingsView({ toast }) {
  let settings = await getPlanningSettings();
  const box = h("div", { class: "stack stack--lg" });
  async function save(moments) {
    const next = await attempt(() => savePlanningSettings(moments), toast);
    if (next) settings = next;
    draw();
  }
  function draw() {
    const focused = document.activeElement?.dataset?.focusKey;
    replaceChildren(
      box,
      h("section", { class: "stack stack--sm", "aria-labelledby": "ps-moments" },
        h("h2", { class: "section-title", id: "ps-moments" }, t("planning.settings.moments")),
        h("div", { class: "group" }, MOMENTS.map((moment) => {
          const on = settings.moments.includes(moment);
          // Il reste toujours au moins un repas affiché.
          const last = on && settings.moments.length === 1;
          return h("div", { class: "row" },
            h("span", { class: "row__main row__title" }, t(`planning.moment.long.${moment}`)),
            h("button", {
              type: "button", role: "switch", class: "switch", "aria-checked": String(on), "aria-disabled": last ? "true" : null,
              "aria-label": t("planning.settings.show", { moment: t(`planning.moment.long.${moment}`) }), "data-focus-key": `moment:${moment}`,
              onClick: () => {
                if (last) return toast(t("planning.settings.one"));
                save(on ? settings.moments.filter((m) => m !== moment) : [...settings.moments, moment]);
              },
            }));
        }))),
    );
    if (focused) box.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }
  draw();
  return [settingsHead(t("module.planning"), "#/reglages/modules"), box];
}

