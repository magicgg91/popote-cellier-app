// Nutrition d'une recette : la carte sous les ingrédients, les détails, le calcul ingrédient
// par ingrédient et le choix d'un aliment de la table Ciqual (retenu pour toute la maison).
import { api } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { getLocale, t, tn } from "../i18n.js";
import { scaleIngredient } from "../quantities.js";
import { formatDay, sheet, sourceLabel } from "../recipe-ui.js";

const NUTRIENTS = ["kcal", "protein", "carbs", "sugars", "fat", "sat_fat", "fibre", "salt"];
const SUB = new Set(["sugars", "sat_fat"]);
const MACROS = ["protein", "carbs", "fat"];

const getNutrition = (id) => api(`/api/recipes/${id}/nutrition`);
const searchFoods = (q) => api(`/api/nutrition/foods?q=${encodeURIComponent(q)}`);
const linkIngredient = (id, body) => api(`/api/recipes/${id}/nutrition/link`, { method: "PUT", body });
const unlinkIngredient = (id, ingredientId) => api(`/api/recipes/${id}/nutrition/link/${ingredientId}`, { method: "DELETE" });
const chooseValues = (id, computed) => api(`/api/recipes/${id}/nutrition/use`, { method: "PUT", body: { computed } });

const formats = new Map();
function number(value, digits) {
  const key = `${getLocale()}|${digits}`;
  if (!formats.has(key)) formats.set(key, new Intl.NumberFormat(getLocale(), { maximumFractionDigits: digits }));
  return formats.get(key).format(value);
}

// « 560 kcal », « 48 g », « 0,6 g » : des chiffres utiles, pas une fausse précision.
function amount(nutrient, value) {
  if (value == null) return t("nutrition.none");
  if (nutrient === "kcal") return t("nutrition.kcal", { n: number(Math.round(value), 0) });
  return t("nutrition.grams", { n: number(value, value < 10 ? 1 : 0) });
}

function grams(value) {
  return value >= 1000 ? t("nutrition.kg", { n: number(value / 1000, 2) }) : t("nutrition.grams", { n: number(value, value < 10 ? 1 : 0) });
}

// Valeurs affichées : celles du site si la personne les garde, sinon le calcul.
function shown(data) {
  return data.use === "site" ? data.site.per_serving : data.per_serving;
}

const missingItems = (data) => data.items.filter((item) => item.status !== "ok" && item.status !== "ignored");
const fixable = (item) => item.status === "unknown" || item.status === "no_weight";

function coverage(data) {
  return t("nutrition.coverage", { counted: data.counted, total: data.countable });
}

function siteName(data) {
  return sourceLabel(data.site?.source) || t("nutrition.site.unknown");
}

// --- La carte sous les ingrédients.

export function nutritionCard(recipe, { getServings, toast, names }) {
  const card = h("section", { class: "card stack stack--sm nutrition-card", "aria-labelledby": "r-nutrition" });
  const state = { data: null };

  function draw() {
    const data = state.data;
    const head = h("div", { class: "card-head" }, h("h2", { class: "card-title", id: "r-nutrition" }, t("nutrition.title")), h("span", { class: "muted small" }, t("nutrition.per_person")));
    if (!data) return replaceChildren(card, head, h("p", { class: "muted small" }, t("common.loading")));
    const values = shown(data);
    const open = h("button", { type: "button", class: "btn btn--ghost nutrition-more", onClick: () => openDetails() }, t("nutrition.details"), icon("chev-r", "icon--xs"));
    if (data.use !== "site" && data.counted === 0) {
      return replaceChildren(card, head, h("p", { class: "muted small" }, t("nutrition.empty")), open);
    }
    replaceChildren(
      card,
      head,
      h("p", { class: "nutrition-kcal" }, h("strong", {}, t("nutrition.about", { n: number(Math.round(values.kcal ?? 0), 0) })), h("span", {}, t("nutrition.unit.kcal"))),
      h("div", { class: "nutrition-macros" },
        MACROS.map((n) => h("div", { class: "nutrition-macro" }, h("strong", {}, amount(n, values[n])), h("span", {}, t(`nutrition.short.${n}`))))),
      data.use === "site"
        ? h("p", { class: "muted small" }, h("span", { class: "nutrition-tag" }, t("nutrition.site.by", { site: siteName(data) })))
        : h("p", { class: "muted small" }, t("nutrition.coverage.short", { coverage: coverage(data) })),
      open,
    );
  }

  async function refresh(next) {
    state.data = next ?? (await getNutrition(recipe.id));
    draw();
  }

  // Nom affiché d'un ingrédient (traduit si la recette l'est) : même ordre que la recette.
  const nameOf = (item) => names[state.data.items.indexOf(item)] ?? item.name;

  function openDetails(mode = "per") {
    const data = state.data;
    const servings = getServings();
    const values = shown(data);
    let current = mode;
    const body = h("div", { class: "stack stack--sm" });
    const segmented = h("div", { class: "segmented", role: "radiogroup", "aria-label": t("nutrition.title") });
    const choices = ["per", "all"].map((key) =>
      h("button", { type: "button", role: "radio", "aria-checked": String(key === current), onClick: () => { current = key; drawBody(); } }, t(`nutrition.mode.${key}`)));
    segmented.append(...choices);

    function drawBody() {
      choices.forEach((button, index) => button.setAttribute("aria-checked", String(["per", "all"][index] === current)));
      const factor = current === "per" ? 1 : servings;
      const missing = missingItems(data);
      const firstFixable = missing.find(fixable);
      replaceChildren(
        body,
        h("p", { class: "muted small" }, current === "per" ? tn("nutrition.mode.per.hint", servings, { n: servings }) : tn("nutrition.mode.all.hint", servings, { n: servings })),
        data.use === "site" && h("p", { class: "small" }, h("span", { class: "nutrition-tag" }, t("nutrition.site.given", { site: siteName(data) })),
          data.site.imported_at && ` ${t("nutrition.site.imported", { date: formatDay(data.site.imported_at.slice(0, 10), { day: "numeric", month: "long", year: "numeric" }) })}`),
        h("dl", { class: "nutrition-table" },
          NUTRIENTS.map((n) => [
            h("dt", { class: SUB.has(n) ? "sub" : "" }, t(n === "kcal" ? "nutrition.kcal_label" : `nutrition.${n}`)),
            h("dd", { class: SUB.has(n) ? "sub" : "" }, amount(n, values[n] == null ? null : values[n] * factor)),
          ])),
        data.use === "computed" && missing.length > 0 && h("div", { class: "notice notice--warn small nutrition-notice" }, icon("info", "icon--xs"),
          h("span", {}, t("nutrition.missing", { coverage: coverage(data), names: missing.map(nameOf).join(", ") })),
          firstFixable && h("button", { type: "button", class: "btn btn--ghost btn--fit", onClick: () => { dialog.close(); openLink(firstFixable); } }, t("nutrition.link.one", { name: nameOf(firstFixable) }))),
        data.use === "site" && h("p", { class: "muted small" }, t("nutrition.site.compare", { n: number(Math.round(data.per_serving.kcal), 0) })),
        data.site && h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => switchValues(data.use === "site") },
          data.use === "site" ? t("nutrition.site.use_computed") : t("nutrition.site.use_site", { site: siteName(data) })),
        h("button", { type: "button", class: "btn btn--ghost btn--fit", onClick: () => { dialog.close(); openCalculation(); } }, t("nutrition.calc.open"), icon("chev-r", "icon--xs")),
        h("p", { class: "muted small" }, data.use === "site" ? t("nutrition.disclaimer") : t("nutrition.source")),
      );
    }

    async function switchValues(computed) {
      try {
        await refresh(await chooseValues(recipe.id, computed));
        dialog.close();
        openDetails(current);
      } catch {
        toast(t("error.save"));
      }
    }

    drawBody();
    const dialog = sheet(t("nutrition.title"), segmented, body);
  }

  function openCalculation() {
    const data = state.data;
    const total = data.total.kcal;
    const missing = missingItems(data);
    const rows = data.items.map((item) => {
      const quantity = scaleIngredient(item, 1).text;
      const status = item.status === "ok" ? item.food.name
        : item.status === "ignored" ? t("nutrition.status.ignored")
        : item.status === "no_quantity" ? t("nutrition.status.no_quantity")
        : item.status === "no_weight" ? t("nutrition.status.no_weight")
        : t("nutrition.status.unknown");
      const weight = item.status !== "ok" ? "—"
        : item.eaten_grams < item.grams ? t("nutrition.calc.eaten", { eaten: grams(item.eaten_grams), total: grams(item.grams) })
        : grams(item.grams);
      const warn = fixable(item) || item.status === "no_quantity";
      return h(
        "button",
        { type: "button", class: "nutrition-row", onClick: () => { dialog.close(); openLink(item); }, "aria-label": t("nutrition.calc.change", { name: nameOf(item) }) },
        h("span", { class: "nutrition-row__name" }, h("strong", {}, nameOf(item)), quantity && h("span", { class: "muted" }, ` ${quantity}`)),
        h("span", { class: warn ? "nutrition-row__kcal nutrition-warn" : "nutrition-row__kcal" }, item.status === "ok" ? amount("kcal", item.values.kcal) : warn ? t("nutrition.calc.todo") : ""),
        h("span", { class: warn ? "muted nutrition-warn" : "muted" }, status),
        h("span", { class: "muted nutrition-row__grams" }, weight),
      );
    });
    const firstFixable = missing.find(fixable);
    const dialog = sheet(
      t("nutrition.calc.title"),
      h("p", { class: "muted small" }, t("nutrition.calc.hint")),
      h("div", { class: "nutrition-rows" }, rows),
      firstFixable && h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => { dialog.close(); openLink(firstFixable); } }, t("nutrition.link.one", { name: nameOf(firstFixable) })),
      h("p", { class: "muted small" },
        missing.length
          ? tn("nutrition.calc.total.missing", data.servings, { n: data.servings, kcal: amount("kcal", total), names: missing.map(nameOf).join(", ") })
          : tn("nutrition.calc.total", data.servings, { n: data.servings, kcal: amount("kcal", total) })),
    );
  }

  function openLink(item) {
    const name = nameOf(item);
    let chosen = item.food?.code ?? null;
    let timer = null;
    const results = h("div", { class: "choice-list", role: "radiogroup", "aria-label": t("nutrition.link.results") });
    const status = h("p", { class: "muted small", "aria-live": "polite" });
    const field = h("input", { class: "field", id: "n-search", type: "search", value: item.food ? item.food.name.split(",")[0] : name, autocomplete: "off" });
    const piece = h("input", { class: "field", id: "n-piece", inputmode: "decimal", value: item.piece_grams ?? "", placeholder: t("nutrition.link.piece.auto") });
    const counted = item.unit === "" || !["g", "kg", "mg", "ml", "cl", "dl", "l", "oz", "lb", "floz", "tsp", "tbsp", "cup"].includes(item.unit);
    const error = h("p", { class: "nutrition-error small", role: "alert" });

    function drawResults(found) {
      replaceChildren(
        results,
        found.map((food) =>
          h("button", {
            type: "button", role: "radio", class: "choice-list__item", "aria-checked": String(food.code === chosen),
            onClick: (event) => { chosen = food.code; results.querySelectorAll("[role=radio]").forEach((b) => b.setAttribute("aria-checked", String(b === event.currentTarget))); },
          },
          h("span", { class: "choice-list__mark", "aria-hidden": "true" }),
          h("span", { class: "nutrition-result" }, h("span", {}, food.name),
            h("span", { class: "muted small" }, food.kcal == null ? t("nutrition.link.no_kcal") : t("nutrition.link.per100", { kcal: number(Math.round(food.kcal), 0) })))),
        ),
      );
      status.textContent = found.length ? "" : t("nutrition.link.nothing");
    }

    async function search() {
      const q = field.value.trim();
      if (!q) return drawResults([]);
      try {
        drawResults((await searchFoods(q)).items);
      } catch {
        status.textContent = t("error.server");
      }
    }
    field.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(search, 250);
    });

    async function save(foodCode) {
      const text = piece.value.trim().replace(",", ".");
      const weight = text ? Number(text) : null;
      if (text && !(weight > 0 && weight <= 100000)) {
        error.textContent = t("nutrition.link.piece.invalid");
        piece.focus();
        return;
      }
      if (foodCode !== null && !foodCode) {
        error.textContent = t("nutrition.link.choose");
        return;
      }
      try {
        await refresh(await linkIngredient(recipe.id, { ingredient_id: item.ingredient_id, food_code: foodCode, piece_grams: counted ? weight : null }));
        dialog.close();
        toast(t("nutrition.link.saved"));
        openCalculation();
      } catch {
        toast(t("error.save"));
      }
    }

    async function forget() {
      try {
        await refresh(await unlinkIngredient(recipe.id, item.ingredient_id));
        dialog.close();
        openCalculation();
      } catch {
        toast(t("error.save"));
      }
    }

    const dialog = sheet(
      t("nutrition.link.title", { name }),
      h("label", { class: "label", for: "n-search" }, t("nutrition.link.search")),
      field,
      results,
      status,
      counted && h("label", { class: "label", for: "n-piece" }, t(item.unit ? "nutrition.link.measure" : "nutrition.link.piece")),
      counted && h("div", { class: "nutrition-piece" }, piece, h("span", {}, t("nutrition.unit.g"))),
      error,
      h("p", { class: "muted small" }, t("nutrition.link.house", { name })),
      h("button", { type: "button", class: "btn btn--primary btn--block", onClick: () => save(chosen) }, t("common.save")),
      h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => save(null) }, t("nutrition.link.ignore")),
      item.chosen && h("button", { type: "button", class: "btn btn--ghost btn--fit", onClick: forget }, t("nutrition.link.forget")),
    );
    search();
  }

  draw();
  refresh().catch(() => replaceChildren(card, h("h2", { class: "card-title", id: "r-nutrition" }, t("nutrition.title")), h("p", { class: "muted small" }, t("error.server"))));
  return card;
}
