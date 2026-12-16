// Mode cuisine : grand format, étapes une par une, ingrédients cochables,
// minuteurs, écran maintenu allumé. L'avancement est gardé sur l'appareil.
import { addCooked, deleteCooked, getRecipe } from "../api.js";
import { translatedRecipe, translationState } from "../translation.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { scaleIngredient } from "../quantities.js";
import { loadMeta, recipePhoto, servingsText, todayIso } from "../recipe-ui.js";
import * as timers from "../timers.js";

const PROGRESS_TTL = 24 * 3600 * 1000;
const progressKey = (id) => `popote.cooking.${id}`;

// Avancement retrouvé si la recette n'a pas changé depuis et qu'il date de moins d'un jour.
function loadProgress(recipe) {
  try {
    const saved = JSON.parse(localStorage.getItem(progressKey(recipe.id)) ?? "null");
    if (!saved || saved.updated_at !== recipe.updated_at || Date.now() - saved.at > PROGRESS_TTL) return null;
    return saved;
  } catch {
    return null;
  }
}

function saveProgress(recipe, progress) {
  try {
    localStorage.setItem(progressKey(recipe.id), JSON.stringify({ ...progress, updated_at: recipe.updated_at, at: Date.now() }));
  } catch {
    // Stockage indisponible : l'avancement vit le temps de la page.
  }
}

function clearProgress(id) {
  try {
    localStorage.removeItem(progressKey(id));
  } catch {
    // Rien à effacer.
  }
}

// Écran maintenu allumé tant que la vue est ouverte et visible.
function keepScreenAwake(onChange) {
  let lock = null;
  let wanted = true;
  async function request() {
    if (!("wakeLock" in navigator) || document.visibilityState !== "visible" || lock) return;
    try {
      lock = await navigator.wakeLock.request("screen");
      lock.addEventListener("release", () => {
        lock = null;
        onChange(false);
      });
      if (!wanted) lock.release();
      else onChange(true);
    } catch {
      onChange(false);
    }
  }
  const onVisibility = () => wanted && request();
  document.addEventListener("visibilitychange", onVisibility);
  request();
  return () => {
    wanted = false;
    document.removeEventListener("visibilitychange", onVisibility);
    lock?.release();
  };
}

export async function cookingView({ params, query, profile, toast, onLeave }) {
  const id = Number(params[0]);
  const [original] = await Promise.all([getRecipe(id), loadMeta()]);
  // Même texte que la fiche : la traduction si la recette est montrée traduite.
  const recipe = translatedRecipe(original, translationState("recipe", original));
  const saved = loadProgress(recipe);
  const asked = Number(query.get("personnes"));
  const servings = Number.isInteger(asked) && asked >= 1 && asked <= 100 ? asked : saved?.servings ?? recipe.servings;
  const factor = servings / recipe.servings;
  const total = recipe.steps.length;
  const ingredientCount = recipe.ingredients.length;
  let tab = total ? saved?.tab ?? "steps" : "ingredients";
  let step = Math.min(saved?.step ?? 0, total); // total : écran de fin
  const checked = new Set((saved?.checked ?? []).filter((i) => i < ingredientCount));
  let cookedEntry = null;

  const persist = () => saveProgress(recipe, { servings, tab, step, checked: [...checked] });
  const timerId = (index) => `${id}:${index}`;
  const backHref = `#/recettes/${id}`;

  // --- En-tête : quitter, titre, écran allumé, onglets.
  const awake = h("span", { class: "awake", hidden: true }, icon("sun", "icon--xs"), t("cook.awake"));
  const tabSteps = h("button", { type: "button", role: "tab", id: "cook-tab-steps", "aria-controls": "cook-panel", "data-focus-key": "tab:steps" }, t("cook.tab.steps"));
  const tabIngredients = h("button", { type: "button", role: "tab", id: "cook-tab-ingredients", "aria-controls": "cook-panel", "data-focus-key": "tab:ingredients" });
  const tabs = total > 0 && ingredientCount > 0 && h("div", { class: "segmented", role: "tablist", "aria-label": t("cook.tabs") }, tabSteps, tabIngredients);
  const panel = h("div", { class: "cook__main", id: "cook-panel", role: tabs ? "tabpanel" : null });
  const live = h("p", { class: "visually-hidden", "aria-live": "polite" });
  const prev = h("button", { type: "button", class: "btn btn--secondary cook__nav", "data-focus-key": "prev" });
  const next = h("button", { type: "button", class: "btn btn--primary cook__nav", "data-focus-key": "next" });
  const footer = h("footer", { class: "cook__foot" }, prev, next);
  const root = h("div", { class: "cook" });

  // Tablette en paysage : l'étape à gauche, les ingrédients à droite, sans onglets.
  const wideQuery = matchMedia("(min-width: 900px) and (orientation: landscape)");
  let wide = wideQuery.matches;
  const side = h("aside", { class: "cook__side", "aria-labelledby": "cook-side-title" });
  // Ce que montre la colonne principale : l'étape (toujours, en paysage) ou l'onglet choisi.
  const shown = () => (wide && total ? "steps" : tab);

  // --- Ingrédients cochables.
  function ingredientButton(index) {
    const ingredient = recipe.ingredients[index];
    const scaled = scaleIngredient(ingredient, factor);
    const isChecked = checked.has(index);
    return h(
      "button",
      {
        type: "button",
        class: "check-item",
        "aria-pressed": String(isChecked),
        "data-focus-key": `ingredient:${index}`,
        onClick: () => {
          if (checked.has(index)) checked.delete(index);
          else checked.add(index);
          persist();
          draw();
        },
      },
      h("span", { class: "check-item__box", "aria-hidden": "true" }, isChecked && icon("check", "icon--sm")),
      h(
        "span",
        { class: "check-item__text" },
        scaled.text && h("strong", {}, `${scaled.text} `),
        ingredient.name,
        ingredient.note && h("span", { class: "muted" }, ` · ${ingredient.note}`),
      ),
    );
  }

  // Ingrédients regroupés comme dans la recette (« Pour la pâte »…), éventuellement filtrés.
  function groupsOf(keep = () => true) {
    const groups = [];
    recipe.ingredients.forEach((ingredient, index) => {
      if (!keep(index)) return;
      const last = groups.at(-1);
      if (last && last.name === ingredient.group) last.items.push(index);
      else groups.push({ name: ingredient.group, items: [index] });
    });
    return groups;
  }

  function ingredientsPanel() {
    const groups = groupsOf();
    return [
      h("p", { class: "muted" }, servingsText("cook.servings", servings, recipe.category)),
      ingredientCount === 0 && h("p", { class: "muted" }, t("recipe.ingredients.none")),
      groups.map((group) => [group.name && h("h2", { class: "group-name" }, group.name), h("div", { class: "check-list" }, group.items.map(ingredientButton))]),
    ];
  }

  // Colonne des ingrédients (paysage) : ceux de l'étape d'abord, puis les autres.
  function sidePanel() {
    const used = step < total ? (recipe.steps[step].ingredients ?? []).filter((i) => i < ingredientCount) : [];
    const others = groupsOf((index) => !used.includes(index));
    return [
      h("h2", { class: "cook__side-title", id: "cook-side-title" }, t("cook.tab.ingredients", { done: checked.size, total: ingredientCount })),
      used.length > 0 && [h("h3", { class: "section-title" }, t("cook.for.step")), h("div", { class: "check-list" }, used.map(ingredientButton))],
      used.length > 0 && others.length > 0 && h("h3", { class: "section-title sheet__gap" }, t("cook.ingredients.other")),
      others.map((group) => [group.name && h("h3", { class: "group-name" }, group.name), h("div", { class: "check-list" }, group.items.map(ingredientButton))]),
    ];
  }

  // --- Minuteur d'une étape : le texte du temps change chaque seconde, les boutons quand l'état change.
  const timerBox = h("div");
  const othersBox = h("div");

  function timerState(timer) {
    if (!timer) return "idle";
    if (timer.done) return "done";
    return timer.endAt ? "running" : "paused";
  }

  function drawTimer() {
    const current = recipe.steps[step];
    if (shown() !== "steps" || !current?.timer_minutes) {
      replaceChildren(timerBox);
      return;
    }
    const key = timerId(step);
    const timer = timers.get(key);
    const state = timerState(timer);
    const seconds = timer ? timers.remaining(timer) : current.timer_minutes * 60;
    const clock = timerBox.querySelector(".timer__clock");
    if (timerBox.dataset.state === state && timerBox.dataset.step === String(step) && clock) {
      clock.textContent = timers.formatClock(seconds);
      return;
    }
    timerBox.dataset.state = state;
    timerBox.dataset.step = String(step);
    const focused = document.activeElement?.getAttribute("data-focus-key");
    const action = (label, onClick, primary = true) =>
      h("button", { type: "button", class: `btn ${primary ? "btn--primary" : "btn--secondary"} timer__btn`, "data-focus-key": "timer", onClick }, label);
    const startIt = () => timers.start(key, { seconds: current.timer_minutes * 60, label: t("timer.name", { title: recipe.title, n: step + 1 }), recipeId: id, step });
    const buttons = {
      idle: [action(t("timer.start"), startIt)],
      running: [
        h("button", { type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("timer.reset"), onClick: () => timers.stop(key) }, icon("reset")),
        action(t("timer.pause"), () => timers.pause(key), false),
      ],
      paused: [
        h("button", { type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("timer.reset"), onClick: () => timers.stop(key) }, icon("reset")),
        action(t("timer.resume"), () => timers.resume(key)),
      ],
      done: [action(t("timer.stop"), () => timers.stop(key))],
    }[state];
    replaceChildren(
      timerBox,
      h(
        "div",
        { class: `timer timer--${state}`, role: "group", "aria-label": t("timer.label") },
        h(
          "div",
          { class: "timer__text" },
          h("p", { class: "small timer__label" }, t(state === "done" ? "timer.finished" : state === "paused" ? "timer.paused" : "timer.label")),
          h("p", { class: "timer__clock" }, timers.formatClock(seconds)),
        ),
        h("div", { class: "timer__actions" }, buttons),
      ),
    );
    if (focused === "timer") timerBox.querySelector('[data-focus-key="timer"]')?.focus();
  }

  // Minuteurs des autres étapes de cette recette : une puce pour y revenir.
  function drawOthers() {
    const others = timers.list().filter((timer) => timer.recipeId === id && !(shown() === "steps" && timer.step === step));
    replaceChildren(
      othersBox,
      others.length > 0 &&
        h(
          "div",
          { class: "running-timers", role: "group", "aria-label": t("cook.timers") },
          others.map((timer) =>
            h("button", {
              type: "button",
              class: `timer-chip${timer.done ? " timer-chip--done" : ""}`,
              onClick: () => {
                tab = "steps";
                step = timer.step;
                persist();
                draw({ announce: true });
              },
            }, icon("clock", "icon--xs"), t("cook.timer.chip", { n: timer.step + 1, time: timers.formatClock(timers.remaining(timer)) })),
          ),
        ),
    );
  }

  const unsubscribe = timers.subscribe(() => {
    drawTimer();
    drawOthers();
  });

  // --- Écran de fin.
  function finishPanel() {
    const mark = h("button", { type: "button", class: "btn btn--primary btn--lg btn--block", "data-focus-key": "cooked", disabled: Boolean(cookedEntry) }, icon("check"), t(cookedEntry ? "cook.cooked.done" : "recipe.cooked.mark"));
    mark.addEventListener("click", async () => {
      try {
        const me = await addCooked(id, todayIso());
        cookedEntry = me.cooked.find((c) => c.date === todayIso());
      } catch {
        toast(t("error.save"));
        return;
      }
      clearProgress(id);
      draw();
      toast(t("recipe.cooked.noted"), {
        label: t("common.undo"),
        onClick: async () => {
          try {
            await deleteCooked(id, cookedEntry.id);
            cookedEntry = null;
            draw();
          } catch {
            toast(t("error.save"));
          }
        },
      });
    });
    // Avec le module Stock : retirer du stock ce qui a été utilisé, après relecture.
    const stockEnabled = profile.modules.some((module) => module.id === "stock" && module.enabled);
    const deduct = stockEnabled && ingredientCount > 0 && h("a", { class: "btn btn--secondary btn--lg btn--block", href: `#/recettes/${id}/retrait?personnes=${servings}` }, icon("basket"), t("stock.deduct.open"));
    return h("div", { class: "cook__finish" }, h("span", { class: "cook__finish-icon", "aria-hidden": "true" }, icon("meal", "icon--lg")), h("h2", { class: "display" }, t("cook.finish.title")), h("p", { class: "muted" }, t("cook.finish.text")), mark, deduct);
  }

  // --- Étape courante.
  function stepPanel() {
    if (step >= total) return finishPanel();
    const current = recipe.steps[step];
    const used = (current.ingredients ?? []).filter((i) => i < ingredientCount);
    return [
      h(
        "div",
        {},
        h("p", { class: "cook__count" }, t("cook.step", { n: step + 1, total })),
        h("div", { class: "cook__progress", "aria-hidden": "true" }, recipe.steps.map((_, index) => h("span", { class: index <= step ? "on" : null }))),
      ),
      h("p", { class: "cook__text pre-line" }, current.text),
      current.photo_id && recipePhoto(current.photo_id, { size: "full", className: "cook__photo" }),
      timerBox,
      used.length > 0 && !wide && h("section", { "aria-labelledby": "cook-used" }, h("h2", { class: "section-title", id: "cook-used" }, t("cook.for.step")), h("div", { class: "check-list" }, used.map(ingredientButton))),
    ];
  }

  function draw({ announce = false } = {}) {
    const focused = document.activeElement?.getAttribute("data-focus-key");
    const view = shown();
    root.classList.toggle("cook--wide", wide && total > 0);
    side.hidden = !(wide && total > 0 && ingredientCount > 0);
    if (!side.hidden) replaceChildren(side, sidePanel());
    else replaceChildren(side);
    if (tabs) {
      tabs.hidden = wide;
      panel.setAttribute("role", wide ? "region" : "tabpanel");
      tabSteps.setAttribute("aria-selected", String(tab === "steps"));
      tabIngredients.setAttribute("aria-selected", String(tab === "ingredients"));
      tabSteps.tabIndex = tab === "steps" ? 0 : -1;
      tabIngredients.tabIndex = tab === "ingredients" ? 0 : -1;
      tabIngredients.textContent = t("cook.tab.ingredients", { done: checked.size, total: ingredientCount });
      // En paysage, plus d'onglets : la colonne principale est la zone « Étapes ».
      if (wide) {
        panel.removeAttribute("aria-labelledby");
        panel.setAttribute("aria-label", t("cook.tab.steps"));
      } else {
        panel.removeAttribute("aria-label");
        panel.setAttribute("aria-labelledby", tab === "steps" ? "cook-tab-steps" : "cook-tab-ingredients");
      }
    }
    timerBox.dataset.state = "";
    replaceChildren(panel, view === "steps" ? stepPanel() : ingredientsPanel(), othersBox);
    drawTimer();
    drawOthers();

    // Pied : précédente et suivante, ou retour aux étapes depuis les ingrédients.
    prev.hidden = view !== "steps";
    prev.disabled = step === 0;
    replaceChildren(prev, icon("chev-l"), t("cook.prev"));
    if (view === "ingredients") {
      replaceChildren(next, total ? [t("cook.to.steps"), icon("chev-r")] : t("cook.exit.short"));
    } else if (step < total - 1) replaceChildren(next, t("cook.next"), icon("chev-r"));
    else if (step === total - 1) replaceChildren(next, t("cook.finish"), icon("check"));
    else replaceChildren(next, t("cook.exit.short"));
    footer.classList.toggle("cook__foot--single", prev.hidden);

    if (announce) live.textContent = step < total ? `${t("cook.step", { n: step + 1, total })}. ${recipe.steps[step].text}` : t("cook.finish.title");
    if (focused) root.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }

  function goTo(index) {
    if (index < 0 || index > total) return;
    step = index;
    tab = "steps";
    persist();
    draw({ announce: true });
    window.scrollTo(0, 0);
  }

  function leave() {
    if (step >= total) clearProgress(id);
    location.hash = backHref;
  }

  prev.addEventListener("click", () => goTo(step - 1));
  next.addEventListener("click", () => {
    if (shown() === "ingredients") {
      if (total) goTo(step);
      else leave();
    } else if (step < total) goTo(step + 1);
    else leave();
  });
  const selectTab = (value) => {
    tab = value;
    persist();
    draw();
  };
  tabSteps.addEventListener("click", () => selectTab("steps"));
  tabIngredients.addEventListener("click", () => selectTab("ingredients"));
  // Flèches du clavier : entre les onglets quand l'un d'eux a le focus, sinon entre les étapes.
  const onKey = (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    const forward = event.key === "ArrowRight";
    if (tabs && event.target.getAttribute?.("role") === "tab") {
      selectTab(forward ? "ingredients" : "steps");
      (forward ? tabIngredients : tabSteps).focus();
      event.preventDefault();
      return;
    }
    if (shown() !== "steps" || event.target.closest?.("input, textarea")) return;
    goTo(step + (forward ? 1 : -1));
    event.preventDefault();
  };
  window.addEventListener("keydown", onKey);

  // Glisser du doigt vers la gauche ou la droite pour changer d'étape.
  let swipe = null;
  panel.addEventListener("pointerdown", (event) => {
    if (event.pointerType === "touch") swipe = { x: event.clientX, y: event.clientY };
  });
  panel.addEventListener("pointerup", (event) => {
    if (!swipe || shown() !== "steps") return;
    const dx = event.clientX - swipe.x;
    const dy = event.clientY - swipe.y;
    swipe = null;
    if (Math.abs(dx) > 60 && Math.abs(dx) > 1.5 * Math.abs(dy)) goTo(step + (dx < 0 ? 1 : -1));
  });
  panel.addEventListener("pointercancel", () => (swipe = null));

  const onResize = () => {
    wide = wideQuery.matches;
    draw();
  };
  wideQuery.addEventListener("change", onResize);

  const release = keepScreenAwake((on) => (awake.hidden = !on));
  onLeave(() => {
    release();
    unsubscribe();
    window.removeEventListener("keydown", onKey);
    wideQuery.removeEventListener("change", onResize);
  });

  root.append(
    h(
      "header",
      { class: "cook__head" },
      h(
        "div",
        { class: "cook__bar" },
        h("a", { class: "icon-btn icon-btn--soft", href: backHref, "aria-label": t("cook.exit"), onClick: (event) => {
          event.preventDefault();
          leave();
        } }, icon("close")),
        h("div", { class: "cook__title" }, h("h1", { class: "strong" }, recipe.title), h("p", { class: "muted small" }, servingsText("cook.servings", servings, recipe.category))),
        awake,
      ),
      tabs,
    ),
    panel,
    side,
    live,
    footer,
  );
  draw();
  return root;
}
