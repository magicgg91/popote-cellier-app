// Sites de fiches : whisky.fr (La Maison du Whisky) pour les spiritueux, Untappd pour les
// bières, V and B pour tous. « Chercher en ligne » interroge les sites du type à la fois et
// regroupe une même bouteille vue sur plusieurs ; une bouteille se met à jour depuis sa fiche. Pour
// la mise à jour, la fiche est relue, seuls les champs qui diffèrent sont proposés, et la
// personne coche ce qu'elle reprend. Une valeur saisie à la main n'est jamais remplacée d'office.
import { applySiteUpdate, checkSiteUpdate, lookupSites, siteThumbUrl } from "../api.js";
import { categoryText, cellarErrorText, number, styleText, volumeText } from "../cellar-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { sheet } from "../recipe-ui.js";

const LONG = ["description", "nose", "palate", "finish"];

// Textes propres à chaque site ; les autres sont communs (cellar.lmdw.*, cellar.lookup.*).
export const SITES = {
  untappd: {
    id: "untappd", icon: "bottle", url: /^https:\/\/(www\.)?untappd\.com\/b\/\S+/,
    text: { open: "cellar.untappd.open", updateMenu: "cellar.untappd.update.menu", updateTitle: "cellar.untappd.update.title" },
  },
  lmdw: {
    id: "lmdw", icon: "bottle", url: /^https:\/\/(www\.)?whisky\.fr\/\S+\.html/,
    text: { open: "cellar.lmdw.open", updateMenu: "cellar.lmdw.update.menu", updateTitle: "cellar.lmdw.update.title" },
  },
  vandb: {
    id: "vandb", icon: "bottle", url: /^https:\/\/(www\.)?vandb\.fr\/eshop\/\S+/,
    text: { open: "cellar.vandb.open", updateMenu: "cellar.vandb.update.menu", updateTitle: "cellar.vandb.update.title" },
  },
};

// Sites d'un type de bouteille, le site spécialisé d'abord ; tous pour un type inconnu.
export function sitesForType(type) {
  if (!type) return Object.values(SITES);
  if (type === "wine") return [SITES.vandb];
  return [type === "beer" ? SITES.untappd : SITES.lmdw, SITES.vandb];
}
// Site d'une adresse de fiche déjà reliée.
export const siteOfUrl = (url) => Object.values(SITES).find((site) => site.url.test(url ?? "")) ?? null;
export const siteName = (id) => t(`cellar.origin.${id}`);

// Miniature servie par Popote ; une icône si le site n'en a pas ou si elle ne se charge pas.
function thumb(siteId, image) {
  const empty = () => h("span", { class: "lmdw-thumb lmdw-thumb--empty" }, icon("bottle"));
  if (!image) return empty();
  const img = h("img", { class: "lmdw-thumb", src: siteThumbUrl(siteId, image), alt: "", loading: "lazy" });
  img.addEventListener("error", () => img.replaceWith(empty()));
  return img;
}

function resultMeta(result) {
  return [
    result.family, result.volume_ml && volumeText(result.volume_ml)?.replace(" ", "\u00a0"), result.abv != null && `${number(result.abv)}\u00a0%`,
    result.ibu != null && t("cellar.ibu.value", { n: result.ibu }), result.country,
  ].filter(Boolean).join(" · ");
}

// Chercher en ligne : champ « nom ou adresse », choix des sites (« Tous les sites » d'office),
// résultats regroupés par bouteille avec les sites qui l'ont. `onPick(sources)` reçoit les fiches
// ({ site, url }) de la bouteille choisie, ou celle dont l'adresse a été collée. `sites` : ceux
// proposés (ceux du type par défaut). `action` : libellé d'un bouton par résultat (sinon la ligne
// entière se touche). `auto` : la recherche part tout de suite de la marque et du nom.
export function lookupSearch({ household, query = "", producer = "", name = "", type = "", sites = sitesForType(type), action = null, auto = false, onPick }) {
  const input = h("input", {
    class: "field", id: "lmdw-query", type: "search", autocomplete: "off", maxlength: "1000", enterkeyhint: "search",
    value: query || [producer, name].filter(Boolean).join(" "),
  });
  const status = h("div", { class: "stack stack--sm", "aria-live": "polite" });
  const go = h("button", { type: "submit", class: "btn btn--secondary btn--block" }, icon("search"), t("cellar.lmdw.search.action"));
  // Un seul site, ou tous : pas de choix à faire quand le type n'en a qu'un.
  let chosen = "all";
  const chips = sites.length > 1 && h("div", { class: "filter-row filter-row--wrap", role: "radiogroup", "aria-label": t("cellar.lookup.sites") });
  const drawChips = () => chips && replaceChildren(chips, [{ id: "all", text: t("cellar.lookup.all") }, ...sites.map((site) => ({ id: site.id, text: siteName(site.id) }))].map((choice) =>
    h("button", {
      type: "button", role: "radio", class: "filter-chip filter-chip--tap", "aria-checked": String(chosen === choice.id), "data-site": choice.id,
      onClick: () => {
        chosen = choice.id;
        drawChips();
        chips.querySelector(`[data-site="${choice.id}"]`)?.focus();
        if (input.value.trim().length >= 2) run();
      },
    }, choice.text)));
  drawChips();
  const form = h("form", { class: "stack stack--sm", novalidate: true, role: "search" },
    h("label", { class: "label", for: "lmdw-query" }, t("cellar.lmdw.search.label")), input, chips, go);

  function rows(results) {
    return h("div", { class: "group" }, results.map((result) => {
      const names = result.sources.map((source) => siteName(source.site));
      const main = [thumb(result.image_site, result.image), h("span", { class: "row__main row__main--col" },
        h("span", { class: "row__title" }, result.name), h("span", { class: "muted small" }, resultMeta(result)),
        h("span", { class: "chips", "aria-label": t("cellar.lookup.on", { sites: names.join(", ") }) }, names.map((text) => h("span", { class: "pill pill--base", "aria-hidden": "true" }, text))))];
      const pick = () => onPick(result.sources);
      return action
        ? h("div", { class: "row lmdw-result" }, ...main,
          h("button", { type: "button", class: "btn btn--soft btn--fit", "aria-label": t("cellar.lmdw.search.take", { name: result.name }), onClick: pick }, action))
        : h("button", { type: "button", class: "row lmdw-result lmdw-result--button", onClick: pick }, ...main, icon("chev-r", "muted"));
    }));
  }

  // Le premier essai depuis une fiche part de la marque et du nom (avec repli) ; ensuite, le texte du champ.
  let first = auto && !query;
  async function run() {
    const text = input.value.trim();
    const pasted = siteOfUrl(text);
    if (pasted) {
      onPick([{ site: pasted.id, url: text }]);
      return;
    }
    if (text.length < 2) {
      replaceChildren(status, h("p", { class: "small warn-text", role: "alert" }, t("cellar.lmdw.search.short")));
      return;
    }
    go.disabled = true;
    replaceChildren(status, h("p", { class: "loading muted", role: "status" }, t("cellar.lookup.running")));
    const names = chosen === "all" ? sites.map((site) => site.id) : [chosen];
    try {
      const found = await lookupSites(household, first ? { producer, name, type, sites: names } : { query: text, type, sites: names });
      first = false;
      const down = Object.keys(found.errors ?? {});
      const downText = down.length > 0 && h("p", { class: "small warn-text" }, t("cellar.lookup.down", { sites: down.map(siteName).join(", ") }));
      if (!found.results.length) {
        replaceChildren(status, h("p", { class: "notice", role: "status" }, t("cellar.lmdw.search.none", { query: found.query || text })), downText);
        return;
      }
      replaceChildren(status,
        h("p", { class: "muted small", role: "status" }, t(found.results.length === 1 ? "cellar.lookup.found.one" : "cellar.lookup.found.other", { n: found.results.length, query: found.query })),
        downText, rows(found.results));
    } catch (error) {
      replaceChildren(status, h("p", { class: "notice notice--warn", role: "alert" }, cellarErrorText(error)));
    } finally {
      go.disabled = false;
    }
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    run();
  });
  if (auto && input.value.trim()) run();
  return { node: h("div", { class: "stack" }, form, status), focus: () => input.focus() };
}

function label(item, field) {
  if (field === "producer") return t(item.type === "beer" ? "cellar.field.producer.beer" : "cellar.field.producer.spirit");
  if (field === "region" && item.type === "rum") return t("cellar.field.zone");
  if (field === "category" && item.type === "gin") return t("cellar.field.style");
  if (field === "photo") return t("cellar.field.photo");
  return t(`cellar.field.${field}`);
}

export function valueText(item, field, value) {
  if (value == null || value === "") return "";
  switch (field) {
    case "color": return t(`cellar.color.${value}`);
    case "abv": return `${number(value)} %`;
    case "age": return t("cellar.age.value", { n: value });
    case "category": return categoryText({ type: item.type, details: { category: value } });
    case "bottler": return t(`cellar.bottler.${value}`);
    case "peat": return t(`cellar.peat.long.${value}`);
    case "style": return styleText(value);
    case "ibu": return t("cellar.ibu.value", { n: value });
    case "photo": return t("cellar.lmdw.update.photo");
    default: return Array.isArray(value) ? value.join(", ") : String(value);
  }
}

// `url` : fiche choisie après une recherche ; elle est reliée à la bouteille en appliquant
// (même sans rien cocher), et « Mettre à jour » la relira ensuite.
export function siteUpdateSheet({ site, item, url = null, onApplied }) {
  const body = h("div", { class: "stack", "aria-live": "polite" });
  const dialog = sheet(t(site.text.updateTitle), body);

  const fail = (error) => replaceChildren(body,
    h("p", { class: "notice notice--warn", role: "status" }, cellarErrorText(error)),
    h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: start }, t("common.retry")));

  async function start() {
    replaceChildren(body, h("p", { class: "loading muted", role: "status" }, t("cellar.lmdw.update.reading")));
    try {
      show(await checkSiteUpdate(site.id, item.id, url));
    } catch (error) {
      fail(error);
    }
  }

  function show({ changes, same }) {
    const sameText = same.length > 0 && h("p", { class: "muted small" }, t("cellar.lmdw.update.same", { fields: same.map((field) => label(item, field).toLowerCase()).join(", ") }));
    const link = async (button) => {
      button.disabled = true;
      const ok = await onApplied(() => applySiteUpdate(site.id, item.id, [], null, undefined, url));
      if (ok) dialog.close();
      else button.disabled = false;
    };
    if (!changes.length) {
      const linkButton = url && h("button", { type: "button", class: "btn btn--primary btn--block", onClick: () => link(linkButton) }, t("cellar.lmdw.link.only"));
      replaceChildren(body, h("p", { class: "notice notice--success", role: "status" }, icon("check"), h("span", {}, t(url ? "cellar.lmdw.link.same" : "cellar.lmdw.update.none"))), sameText, linkButton);
      return;
    }
    // Cochés d'office : les champs vides et ceux que le site a changés ; pas une saisie de la personne.
    const picked = new Set(changes.filter((change) => change.status !== "edited").map((change) => change.field));
    const list = h("div", { class: "group" });
    const apply = h("button", { type: "button", class: "btn btn--primary btn--block" });
    const draw = () => {
      replaceChildren(list, changes.map((change) => {
        const on = picked.has(change.field);
        const name = label(item, change.field);
        const box = h("button", {
          type: "button", role: "checkbox", class: "pick-box", "aria-checked": String(on), "aria-label": t("cellar.lmdw.update.take", { field: name }),
          onClick: () => {
            if (on) picked.delete(change.field);
            else picked.add(change.field);
            draw();
          },
        }, icon("check", "icon--sm"));
        return h("div", { class: on ? "pick-row" : "pick-row pick-row--off" }, box,
          h("span", { class: "row__main row__main--col gm-field" },
            h("span", { class: "row__title" }, name),
            h("span", { class: LONG.includes(change.field) ? "small clamp-2" : "small" }, valueText(item, change.field, change.value)),
            change.current != null && h("span", { class: "muted small" }, t("cellar.lmdw.update.current", { value: valueText(item, change.field, change.current) })),
            h("span", { class: change.status === "edited" ? "small warn-text" : "small accent-text" }, t(`cellar.lmdw.update.status.${change.status}`))));
      }));
      // Après une recherche, appliquer sans rien cocher relie seulement la fiche.
      apply.disabled = picked.size === 0 && !url;
      apply.textContent = picked.size === 0 ? t(url ? "cellar.lmdw.link.only" : "cellar.lmdw.update.apply.none")
        : t(picked.size === 1 ? "cellar.lmdw.update.apply.one" : "cellar.lmdw.update.apply.other", { n: picked.size });
    };
    apply.addEventListener("click", async () => {
      apply.disabled = true;
      const photo = changes.find((change) => change.field === "photo");
      const ok = await onApplied(() => applySiteUpdate(site.id, item.id, [...picked], picked.has("photo") ? photo.value : null, undefined, url));
      if (ok) dialog.close();
      else apply.disabled = false;
    });
    replaceChildren(body,
      h("p", { class: "notice", role: "status" }, t(changes.length === 1 ? "cellar.lmdw.update.found.one" : "cellar.lmdw.update.found.other", { n: changes.length })),
      h("p", {}, t("cellar.lmdw.update.choose")),
      list,
      sameText,
      apply);
    draw();
  }

  start();
  return dialog;
}
