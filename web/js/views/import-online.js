// Chercher une recette sur les sites sources (Marmiton, 750g, Cuisine AZ, Ptitchef, Cookomix, cocktail.fr,
// 1001 Cocktails) sans quitter Popote.
// Le serveur lit une page de résultats par site coché. Toucher un résultat lit la recette (import
// par lien) et l'affiche en aperçu ; « Importer cette recette » ouvre la relecture habituelle,
// rien n'est enregistré avant. Une recette déjà importée depuis la même page s'ouvre directement.
import { ApiError, importFromUrl, photoUrl, recipeThumbUrl, searchRecipesOnline } from "../api.js";
import { h, icon, replaceChildren, safeHref } from "../dom.js";
import { t } from "../i18n.js";
import { attachMenu } from "../menu.js";
import { formatMinutes } from "../quantities.js";
import { sheet } from "../recipe-ui.js";

export const ONLINE_SITES = ["marmiton", "750g", "cuisineaz", "ptitchef", "cookomix", "cocktailfr", "1001cocktails"];
// On retient les sites décochés : un site ajouté plus tard est coché d'office.
const OFF_KEY = "popote.import.sites.off";
// Ancienne préférence (sites cochés, parmi les trois premiers), reprise une fois.
const OLD_KEY = "popote.import.sites";
const OLD_SITES = ["marmiton", "750g", "cuisineaz"];
const PREVIEW_INGREDIENTS = 12;

const siteName = (id) => t(`import.online.site.${id}`);

// « https://… », ou « www.site.fr/recette » sans espace : une adresse plutôt qu'une recherche.
export const isLink = (text) => /^https?:\/\/\S+$/i.test(text) || /^(www\.)?[a-z0-9-]+(\.[a-z0-9-]+)+\/\S*$/i.test(text);

function savedSites() {
  try {
    let off = JSON.parse(localStorage.getItem(OFF_KEY) ?? "null");
    const old = JSON.parse(localStorage.getItem(OLD_KEY) ?? "null");
    if (!Array.isArray(off) && Array.isArray(old)) off = OLD_SITES.filter((id) => !old.includes(id));
    if (Array.isArray(off)) return new Set(ONLINE_SITES.filter((id) => !off.includes(id)));
  } catch {
    // Tous les sites par défaut.
  }
  return new Set(ONLINE_SITES);
}

function saveSites(chosen) {
  try {
    localStorage.setItem(OFF_KEY, JSON.stringify(ONLINE_SITES.filter((id) => !chosen.has(id))));
    localStorage.removeItem(OLD_KEY);
  } catch {
    // Préférence seulement.
  }
}

// Miniature servie par Popote ; une icône si le site n'en a pas ou si elle ne se charge pas.
function thumb(image) {
  const empty = () => h("span", { class: "lmdw-thumb lmdw-thumb--empty online-thumb" }, icon("book"));
  if (!image) return empty();
  const img = h("img", { class: "lmdw-thumb online-thumb", src: recipeThumbUrl(image), alt: "", loading: "lazy" });
  img.addEventListener("error", () => img.replaceWith(empty()));
  return img;
}

const nbsp = (text) => text.replace(/ /g, " ");

function meta(result) {
  return [
    siteName(result.site),
    result.rating != null && `★ ${result.rating.toLocaleString(document.documentElement.lang || "fr", { maximumFractionDigits: 1 })}`,
    result.votes != null && t(result.votes === 1 ? "import.online.votes.one" : "import.online.votes.other", { n: result.votes.toLocaleString(document.documentElement.lang || "fr") }),
    result.minutes && nbsp(formatMinutes(result.minutes)),
  ].filter(Boolean).join(" · ");
}

// Panneau « Chercher » : champ, choix des sites, résultats et aperçu.
// `read(request, button)` : la lecture commune de l'écran Importer (brouillon puis relecture).
// `errorText(error)` : message d'une lecture refusée. `query` : recherche lancée tout de suite.
export function onlinePanel({ read, errorText, query = "" }) {
  const input = h("input", {
    class: "field", id: "import-online-q", type: "search", autocomplete: "off", maxlength: "200", enterkeyhint: "search",
    placeholder: t("import.online.placeholder"), value: query,
  });
  const status = h("div", { class: "stack stack--sm", "aria-live": "polite" });
  const go = h("button", { type: "submit", class: "btn btn--secondary" }, icon("search"), t("import.online.search"));
  const chosen = savedSites();
  let changed = false;
  const caption = h("span", { class: "lookup-sites__text" });
  const picker = h("button", { type: "button", class: "btn btn--secondary lookup-sites" },
    h("span", { class: "visually-hidden" }, `${t("import.online.sites")} : `), caption, icon("chev-d", "icon--sm"));

  function drawPicker() {
    const ids = ONLINE_SITES.filter((id) => chosen.has(id));
    caption.textContent = ids.length === ONLINE_SITES.length ? t("import.online.all")
      : ids.length === 0 ? t("import.online.none")
        : ids.length <= 2 ? ids.map(siteName).join(", ")
          : t("import.online.count", { n: ids.length });
  }
  const toggle = (id) => {
    chosen.has(id) ? chosen.delete(id) : chosen.add(id);
    changed = true;
    saveSites(chosen);
    drawPicker();
  };
  attachMenu(picker, {
    label: t("import.online.sites"),
    items: () => [
      { text: t("import.online.all"), toggle: true, checked: chosen.size === ONLINE_SITES.length, onSelect: () => {
        if (chosen.size === ONLINE_SITES.length) chosen.clear();
        else for (const id of ONLINE_SITES) chosen.add(id);
        changed = true;
        saveSites(chosen);
        drawPicker();
      } },
      { separator: true },
      ...ONLINE_SITES.map((id) => ({ text: siteName(id), toggle: true, checked: chosen.has(id), onSelect: () => toggle(id) })),
    ],
    // Sites changés après une recherche : elle repart sur les sites cochés.
    onClose: () => {
      if (changed && chosen.size > 0 && input.value.trim().length >= 2 && status.childElementCount > 0) run();
      changed = false;
    },
  });
  drawPicker();

  const form = h("form", { class: "stack stack--sm", novalidate: true, role: "search" },
    h("label", { class: "label", for: "import-online-q" }, t("import.online.label")), input,
    h("div", { class: "lookup-row" }, picker, go),
    h("p", { class: "muted small" }, t("import.online.help")));

  function rows(results) {
    return h("div", { class: "group" }, results.map((result) => {
      const main = [thumb(result.image), h("span", { class: "row__main row__main--col" },
        h("span", { class: "row__title" }, result.title), h("span", { class: "muted small" }, meta(result)),
        result.recipe_id && h("span", { class: "small accent-text" }, t("import.online.already")))];
      return result.recipe_id
        ? h("a", { class: "row lmdw-result lmdw-result--button", href: `#/recettes/${result.recipe_id}` }, ...main, icon("chev-r", "muted"))
        : h("button", { type: "button", class: "row lmdw-result lmdw-result--button", "aria-haspopup": "dialog", onClick: (event) => preview(result, event.currentTarget) },
          ...main, icon("chev-r", "muted"));
    }));
  }

  async function run() {
    const text = input.value.trim();
    // Une adresse collée (avec ou sans https://) : la recette de cette page, lue tout de suite.
    if (isLink(text)) {
      replaceChildren(status);
      read(() => importFromUrl(/^https?:\/\//i.test(text) ? text : `https://${text}`), go);
      return;
    }
    if (chosen.size === 0) {
      replaceChildren(status, h("p", { class: "small warn-text", role: "alert" }, t("import.online.pick")));
      return;
    }
    if (text.length < 2) {
      replaceChildren(status, h("p", { class: "small warn-text", role: "alert" }, t("import.online.short")));
      input.focus();
      return;
    }
    go.disabled = true;
    replaceChildren(status, h("p", { class: "loading muted", role: "status" }, t("import.online.running")));
    try {
      const found = await searchRecipesOnline(text, ONLINE_SITES.filter((id) => chosen.has(id)));
      const down = Object.keys(found.errors ?? {});
      const downText = down.length > 0 && h("p", { class: "small warn-text" }, t("import.online.down", { sites: down.map(siteName).join(", ") }));
      if (!found.results.length) {
        replaceChildren(status, h("p", { class: "notice", role: "status" }, t("import.online.nothing", { query: found.query })), downText);
        return;
      }
      const sites = [...new Set(found.results.map((result) => siteName(result.site)))].join(", ");
      replaceChildren(status,
        h("p", { class: "muted small", role: "status" }, t(found.results.length === 1 ? "import.online.found.one" : "import.online.found.other", { n: found.results.length, sites })),
        downText, rows(found.results));
    } catch (error) {
      const code = error instanceof ApiError ? error.detail?.code : null;
      replaceChildren(status, h("p", { class: "notice notice--warn", role: "alert" },
        code === "search_short" ? t("import.online.short") : code === "search_unavailable" ? t("import.online.unavailable") : t("error.server")));
    } finally {
      go.disabled = false;
    }
  }

  // Aperçu : la recette lue sur sa page, avant de l'importer.
  function preview(result, trigger) {
    const body = h("div", { class: "stack stack--sm online-preview" }, h("p", { class: "loading muted", role: "status" }, t("import.reading")));
    const dialog = sheet(result.title, body);
    dialog.addEventListener("close", () => trigger?.isConnected && trigger.focus());
    importFromUrl(result.url).then((draft) => {
      if (!dialog.open) return;
      const times = [
        draft.servings && t("import.online.servings", { n: draft.servings }),
        draft.prep_minutes && t("import.online.prep", { time: nbsp(formatMinutes(draft.prep_minutes)) }),
        draft.cook_minutes && t("import.online.cook", { time: nbsp(formatMinutes(draft.cook_minutes)) }),
      ].filter(Boolean).join(" · ");
      const lines = draft.ingredients.map((item) => item.raw || item.name).filter(Boolean);
      const importButton = h("button", { type: "button", class: "btn btn--primary btn--block" }, t("import.online.take"));
      importButton.addEventListener("click", () => {
        dialog.close();
        read(async () => draft, importButton);
      });
      replaceChildren(body,
        h("div", { class: "online-preview__head" },
          draft.photo_id ? h("img", { class: "online-preview__photo", src: photoUrl(draft.photo_id, "thumb"), alt: "" }) : thumb(result.image),
          h("div", { class: "stack stack--xs" },
            h("p", { class: "muted small" }, meta(result)),
            times && h("p", { class: "muted small" }, times))),
        lines.length > 0 && h("h3", { class: "label" }, t("import.online.ingredients", { n: lines.length })),
        lines.length > 0 && h("ul", { class: "online-preview__list" }, lines.slice(0, PREVIEW_INGREDIENTS).map((line) => h("li", {}, line))),
        lines.length > PREVIEW_INGREDIENTS && h("p", { class: "muted small" }, t("import.online.more", { n: lines.length - PREVIEW_INGREDIENTS })),
        draft.steps.length > 0 && h("p", { class: "muted small" }, t(draft.steps.length === 1 ? "import.online.steps.one" : "import.online.steps.other", { n: draft.steps.length })),
        draft.duplicate && h("p", { class: "notice" }, t("import.review.duplicate", { title: draft.duplicate.title }), " ",
          h("a", { href: `#/recettes/${draft.duplicate.id}`, onClick: () => dialog.close() }, t("import.review.duplicate.open"))),
        h("div", { class: "stack stack--sm" },
          importButton,
          h("a", { class: "btn btn--secondary btn--block", href: safeHref(result.url), target: "_blank", rel: "noopener noreferrer" },
            t("import.online.open", { site: siteName(result.site) }), icon("ext-link", "icon--sm"))));
      importButton.focus();
    }).catch((error) => {
      if (!dialog.open) return;
      replaceChildren(body,
        h("p", { class: "notice notice--warn", role: "alert" }, errorText(error)),
        h("a", { class: "btn btn--secondary btn--block", href: safeHref(result.url), target: "_blank", rel: "noopener noreferrer" },
          t("import.online.open", { site: siteName(result.site) }), icon("ext-link", "icon--sm")));
    });
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    run();
  });
  if (query.trim()) run();
  return { form: h("div", { class: "stack" }, form, status), focus: () => input.focus(), button: go };
}
