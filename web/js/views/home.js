// Accueil : tuiles choisies par chaque personne.
import { getHome } from "../api.js";
import { h, icon } from "../dom.js";
import { getLocale, t } from "../i18n.js";
import { formatMinutes } from "../quantities.js";
import { formatDay, loadMeta, recipePhoto, todayIso } from "../recipe-ui.js";

export const TILE_ICONS = { search: "search", recipe_of_day: "meal", add_recipe: "plus", import_recipe: "import", favorites: "heart", recent: "history" };

function details(recipe) {
  return [formatMinutes(recipe.total_minutes), t("recipe.servings.count", { n: recipe.servings }), recipe.category && t(`category.${recipe.category}`)].filter(Boolean);
}

function tileClass(tile, extra = "") {
  return `tile tile--${tile.size} ${extra}`.trim();
}

function searchTile(tile) {
  const input = h("input", { type: "search", class: "search__input", name: "q", placeholder: t("home.search.placeholder"), "aria-label": t("recipes.search.label"), enterkeyhint: "search" });
  return h(
    "form",
    {
      class: tileClass(tile, "search"),
      role: "search",
      onSubmit: (event) => {
        event.preventDefault();
        location.hash = `#/chercher?q=${encodeURIComponent(input.value.trim())}`;
      },
    },
    icon("search", "icon--sm"),
    input,
  );
}

function recipeOfDayTile(tile, recipe) {
  const label = h("p", { class: "tile__eyebrow" }, t("home.tile.recipe_of_day"));
  if (!recipe) {
    return h("div", { class: tileClass(tile, "tile--card") }, label, h("p", { class: "muted small" }, t("home.recipe_of_day.empty")));
  }
  if (tile.size === "large") {
    return h(
      "a",
      { class: tileClass(tile, "tile--card tile--hero"), href: `#/recettes/${recipe.id}` },
      recipePhoto(recipe.photo_id, { size: "full", className: "tile__photo" }),
      h("div", { class: "tile__text" }, label, h("p", { class: "tile__title" }, recipe.title), h("p", { class: "muted small tile__meta" }, details(recipe).map((d) => h("span", {}, d)))),
    );
  }
  return h(
    "a",
    { class: tileClass(tile, "tile--card tile--row"), href: `#/recettes/${recipe.id}` },
    tile.size === "wide" && recipePhoto(recipe.photo_id, { className: "tile__thumb" }),
    h("div", { class: "tile__text" }, label, h("p", { class: "tile__title tile__title--sm" }, recipe.title), tile.size === "wide" && h("p", { class: "muted small" }, details(recipe).join(" · "))),
  );
}

function addTile(tile) {
  return h("a", { class: tileClass(tile, "tile--action"), href: "#/recettes/nouvelle" }, icon("plus", "icon--lg"), h("span", { class: "tile__action-label" }, t("recipes.add")));
}

function sectionTile(tile, title, body, more) {
  return h(
    "section",
    { class: tileClass(tile, "tile--card tile--section"), "aria-label": title },
    h("h2", { class: "tile__heading" }, icon(TILE_ICONS[tile.id], "icon--sm"), h("span", { class: "spacer" }, title), more),
    body,
  );
}

function favoritesTile(tile, data) {
  const more = data.total > data.items.length && h("a", { class: "small tile__more", href: "#/recettes?filtre=favorites" }, t("home.more", { n: data.total }));
  const body = data.items.length
    ? h(
        "ul",
        { class: "mini-grid" },
        data.items.map((recipe) =>
          h("li", {}, h("a", { class: "mini-card", href: `#/recettes/${recipe.id}` }, recipePhoto(recipe.photo_id, { className: "mini-card__photo" }), h("span", { class: "mini-card__title" }, recipe.title))),
        ),
      )
    : h("p", { class: "muted small" }, t("home.favorites.empty"));
  return sectionTile(tile, t("home.tile.favorites"), body, more);
}

function recentTile(tile, items) {
  const body = items.length
    ? h(
        "ul",
        { class: "mini-list" },
        items.map((recipe) =>
          h(
            "li",
            {},
            h(
              "a",
              { class: "mini-row", href: `#/recettes/${recipe.id}` },
              recipePhoto(recipe.photo_id, { className: "mini-row__photo" }),
              h("span", { class: "row__main" }, h("span", { class: "mini-row__title" }, recipe.title), h("span", { class: "muted small" }, eventText(recipe))),
            ),
          ),
        ),
      )
    : h("p", { class: "muted small" }, t("home.recent.empty"));
  return sectionTile(tile, t("home.tile.recent"), body);
}

function eventText(recipe) {
  const today = todayIso();
  const yesterday = (() => {
    const d = new Date();
    d.setDate(d.getDate() - 1);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  })();
  const when = recipe.date === today ? "today" : recipe.date === yesterday ? "yesterday" : "date";
  return t(`home.recent.${recipe.event}.${when}`, { date: formatDay(recipe.date, { day: "numeric", month: "long" }) });
}

export async function homeView({ profile }) {
  const [data] = await Promise.all([getHome(todayIso()), loadMeta()]);
  const today = new Intl.DateTimeFormat(getLocale(), { weekday: "long", day: "numeric", month: "long" }).format(new Date());
  const tiles = data.tiles.map((tile) => {
    switch (tile.id) {
      case "search":
        return searchTile(tile);
      case "recipe_of_day":
        return recipeOfDayTile(tile, data.data.recipe_of_day);
      case "add_recipe":
        return addTile(tile);
      case "import_recipe":
        return h("a", { class: tileClass(tile, "tile--action"), href: "#/importer" }, icon("import", "icon--lg"), h("span", { class: "tile__action-label" }, t("import.title")));
      case "favorites":
        return favoritesTile(tile, data.data.favorites);
      case "recent":
        return recentTile(tile, data.data.recent);
      default:
        return null;
    }
  });
  return [
    h(
      "header",
      { class: "page-head" },
      h(
        "div",
        { class: "page-head__text" },
        h("p", { class: "muted small" }, today.charAt(0).toUpperCase() + today.slice(1)),
        h("h1", { class: "display" }, t("home.hello", { name: profile.user.name })),
      ),
    ),
    data.tiles.length
      ? h("div", { class: "tiles" }, tiles)
      : h("div", { class: "card empty" }, icon("home", "icon--lg"), h("p", {}, t("home.empty")), h("a", { class: "btn btn--secondary", href: "#/reglages/accueil" }, t("home.edit"))),
  ];
}
