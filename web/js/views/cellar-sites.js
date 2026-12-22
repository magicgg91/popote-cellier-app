// Sites de fiches : La Maison du Whisky (whisky.fr) et Whiskies du Monde pour les spiritueux,
// Untappd pour les bières, V and B pour tous. « Chercher en ligne » interroge les sites du type à la fois et
// regroupe une même bouteille vue sur plusieurs ; une bouteille se met à jour depuis sa fiche. Pour
// la mise à jour, la fiche est relue, seuls les champs qui diffèrent sont proposés, et la
// personne coche ce qu'elle reprend. Une valeur saisie à la main n'est jamais remplacée d'office.
import { applyLookupUpdate, applySiteUpdate, checkLookupUpdate, checkSiteUpdate, lookupSites, siteThumbUrl } from "../api.js";
import { beerColorText, categoryText, cellarErrorText, number, styleText, volumeText } from "../cellar-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { attachMenu } from "../menu.js";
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
  wdm: {
    id: "wdm", icon: "bottle", url: /^https:\/\/(www\.)?whiskiesdumonde\.fr\/fr\/[a-z0-9-]+\/[a-z0-9-]+\/[a-z0-9-]+/,
    text: { open: "cellar.wdm.open", updateMenu: "cellar.wdm.update.menu", updateTitle: "cellar.wdm.update.title" },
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
  if (type === "beer") return [SITES.untappd, SITES.vandb];
  return [SITES.lmdw, SITES.wdm, SITES.vandb];
}
// Site d'une adresse de fiche déjà reliée.
export const siteOfUrl = (url) => Object.values(SITES).find((site) => site.url.test(url ?? "")) ?? null;
export const siteName = (id) => t(`cellar.origin.${id}`);
// Les autres provenances nommées d'une valeur (une saisie n'en a pas).
const OTHER_ORIGINS = ["grapeminds", "openfoodfacts", "label", "assistant"];

// Miniature servie par Popote ; une icône si le site n'en a pas ou si elle ne se charge pas.
function thumb(siteId, image) {
  const empty = () => h("span", { class: "lmdw-thumb lmdw-thumb--empty" }, icon("bottle"));
  if (!image) return empty();
  const img = h("img", { class: "lmdw-thumb", src: siteThumbUrl(siteId, image), alt: "", loading: "lazy" });
  img.addEventListener("error", () => img.replaceWith(empty()));
  return img;
}

// Contenances d'un résultat : celles des fiches réunies, sinon celle de la fiche.
const volumesOf = (result) => (result.volumes?.length ? result.volumes : result.volume_ml ? [result.volume_ml] : []);

function resultMeta(result) {
  return [
    result.family, volumesOf(result).map((ml) => volumeText(ml).replace(" ", "\u00a0")).join(t("cellar.lookup.or")) || null, result.abv != null && `${number(result.abv)}\u00a0%`,
    result.ibu != null && t("cellar.ibu.value", { n: result.ibu }), result.country,
  ].filter(Boolean).join(" · ");
}

// Chercher en ligne : champ « nom ou adresse », sites cochés dans une liste à côté de « Chercher »
// (« Tous les sites » d'office),
// résultats regroupés par bouteille avec les sites qui l'ont. `onPick(sources, volumes)` reçoit les fiches
// ({ site, url }) de la bouteille choisie, ou celle dont l'adresse a été collée. `sites` : ceux
// proposés (ceux du type par défaut). `action` : libellé d'un bouton par résultat (sinon la ligne
// entière se touche). `auto` : la recherche part tout de suite de la marque et du nom.
export function lookupSearch({ household, query = "", producer = "", name = "", type = "", sites = sitesForType(type), action = null, auto = false, onPick }) {
  const input = h("input", {
    class: "field", id: "lmdw-query", type: "search", autocomplete: "off", maxlength: "1000", enterkeyhint: "search",
    value: query || [producer, name].filter(Boolean).join(" "),
  });
  const status = h("div", { class: "stack stack--sm", "aria-live": "polite" });
  // Un seul site : pas de choix à faire. Sinon une liste à cases, un ou plusieurs sites.
  const several = sites.length > 1;
  const go = h("button", { type: "submit", class: `btn btn--secondary${several ? "" : " btn--block"}` }, icon("search"), t("cellar.lmdw.search.action"));
  const chosen = new Set(sites.map((site) => site.id));
  let changed = false;
  const caption = h("span", { class: "lookup-sites__text" });
  // Le lecteur d'écran lit « Sites où chercher : » puis le texte visible.
  const picker = several && h("button", { type: "button", class: "btn btn--secondary lookup-sites" },
    h("span", { class: "visually-hidden" }, `${t("cellar.lookup.chosen")} `), caption, icon("chev-d", "icon--sm"));
  // « Tous les sites », deux sigles, ou « n sites ».
  function drawPicker() {
    if (!picker) return;
    const ids = sites.map((site) => site.id).filter((id) => chosen.has(id));
    caption.textContent = ids.length === sites.length ? t("cellar.lookup.all")
      : ids.length === 0 ? t("cellar.lookup.none")
        : ids.length <= 2 ? ids.map((id) => t(`cellar.lookup.short.${id}`)).join(", ")
          : t("cellar.lookup.count", { n: ids.length });
  }
  const toggle = (id) => {
    chosen.has(id) ? chosen.delete(id) : chosen.add(id);
    changed = true;
    drawPicker();
  };
  if (picker) {
    attachMenu(picker, {
      label: t("cellar.lookup.sites"),
      items: () => [
        { text: t("cellar.lookup.all"), toggle: true, checked: chosen.size === sites.length, onSelect: () => {
          if (chosen.size === sites.length) chosen.clear();
          else for (const site of sites) chosen.add(site.id);
          changed = true;
          drawPicker();
        } },
        { separator: true },
        ...sites.map((site) => ({ text: siteName(site.id), toggle: true, checked: chosen.has(site.id), onSelect: () => toggle(site.id) })),
      ],
      // Choix changé alors qu'une recherche est lancée : elle repart sur les sites cochés.
      onClose: () => {
        if (changed && chosen.size > 0 && input.value.trim().length >= 2 && status.childElementCount > 0) run();
        changed = false;
      },
    });
    drawPicker();
  }
  const form = h("form", { class: "stack stack--sm", novalidate: true, role: "search" },
    h("label", { class: "label", for: "lmdw-query" }, t("cellar.lmdw.search.label")), input,
    several ? h("div", { class: "lookup-row" }, picker, go) : go);

  function rows(results) {
    return h("div", { class: "group" }, results.map((result) => {
      const names = result.sources.map((source) => siteName(source.site));
      const main = [thumb(result.image_site, result.image), h("span", { class: "row__main row__main--col" },
        h("span", { class: "row__title" }, result.name), h("span", { class: "muted small" }, resultMeta(result)),
        h("span", { class: "chips", "aria-label": t("cellar.lookup.on", { sites: names.join(", ") }) }, names.map((text) => h("span", { class: "pill pill--base", "aria-hidden": "true" }, text))))];
      const pick = () => onPick(result.sources, volumesOf(result));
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
    if (several && chosen.size === 0) {
      replaceChildren(status, h("p", { class: "small warn-text", role: "alert" }, t("cellar.lookup.pick")));
      return;
    }
    if (text.length < 2) {
      replaceChildren(status, h("p", { class: "small warn-text", role: "alert" }, t("cellar.lmdw.search.short")));
      return;
    }
    go.disabled = true;
    replaceChildren(status, h("p", { class: "loading muted", role: "status" }, t("cellar.lookup.running")));
    const names = sites.map((site) => site.id).filter((id) => chosen.has(id));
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

// Cases à cocher des spiritueux : leur libellé est celui de la case.
const FLAGS = ["non_chill_filtered", "natural_color", "limited_edition"];

function label(item, field) {
  if (field === "producer") return t(item.type === "beer" ? "cellar.field.producer.beer" : "cellar.field.producer.spirit");
  if (field === "region" && item.type === "rum") return t("cellar.field.zone");
  if (field === "category" && item.type === "gin") return t("cellar.field.style");
  if (field === "photo") return t("cellar.field.photo");
  if (FLAGS.includes(field)) return t(`cellar.flag.${field}`);
  return t(`cellar.field.${field}`);
}

export function valueText(item, field, value) {
  if (value == null || value === "") return "";
  if (typeof value === "boolean") return t(value ? "common.yes" : "common.no");
  switch (field) {
    case "color": return t(`cellar.color.${value}`);
    case "abv": return `${number(value)} %`;
    case "age": return t("cellar.age.value", { n: value });
    case "category": return categoryText({ type: item.type, details: { category: value } });
    case "bottler": return t(`cellar.bottler.${value}`);
    case "peat": return t(`cellar.peat.long.${value}`);
    case "beer_color": return beerColorText(value) || String(value);
    case "style": return styleText(value);
    case "ibu": return t("cellar.ibu.value", { n: value });
    case "photo": return t("cellar.lmdw.update.photo");
    default: return Array.isArray(value) ? value.join(", ") : String(value);
  }
}

// Feuille des champs à reprendre, commune à « Mettre à jour depuis… » et « Compléter
// depuis… ». `load()` rend { changes, same, … } ; `apply(fields, photoId)` enregistre (par
// `onApplied`, qui dit si c'est fait). `linkOnly` : appliquer sans rien cocher relie seulement
// la fiche. `intro(result)` : la phrase du haut. Une valeur venue d'un autre site dit d'où.
function fieldsSheet({ title, item, load, apply, linkOnly = false, intro = null, texts = {}, onApplied }) {
  const words = { choose: "cellar.lmdw.update.choose", one: "cellar.lmdw.update.apply.one", other: "cellar.lmdw.update.apply.other", ...texts };
  const body = h("div", { class: "stack", "aria-live": "polite" });
  const dialog = sheet(title, body);
  const from = (source) => (source && source !== "assistant" && source !== "label" ? siteName(source) : "");
  // D'où vient la valeur actuelle : rien pour une saisie à la main.
  const origin = (source) => (Object.hasOwn(SITES, source) || OTHER_ORIGINS.includes(source) ? siteName(source) : "");

  const fail = (error) => replaceChildren(body,
    h("p", { class: "notice notice--warn", role: "status" }, cellarErrorText(error)),
    h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: start }, t("common.retry")));

  async function start() {
    replaceChildren(body, h("p", { class: "loading muted", role: "status" }, t("cellar.lmdw.update.reading")));
    try {
      show(await load());
    } catch (error) {
      fail(error);
    }
  }

  async function save(button, fields, photoId) {
    button.disabled = true;
    const ok = await onApplied(() => apply(fields, photoId));
    if (ok) dialog.close();
    else button.disabled = false;
  }

  // L'état d'un champ ; avec plusieurs sites, celui d'où vient la valeur proposée.
  function statusText(change, site, currentSite, result) {
    const status = change.status === "edited" && currentSite ? t("cellar.complete.replaces") : t(`cellar.lmdw.update.status.${change.status}`);
    return site && result.sources?.length > 1 ? t("cellar.complete.status", { status, site }) : status;
  }

  function show(result) {
    const { changes, same } = result;
    const sameText = same.length > 0 && h("p", { class: "muted small" }, t("cellar.lmdw.update.same", { fields: same.map((field) => label(item, field).toLowerCase()).join(", ") }));
    const head = intro && h("p", { class: "muted" }, intro(result));
    if (!changes.length) {
      const linkButton = linkOnly && h("button", { type: "button", class: "btn btn--primary btn--block", onClick: () => save(linkButton, [], null) }, t("cellar.lmdw.link.only"));
      replaceChildren(body, head, h("p", { class: "notice notice--success", role: "status" }, icon("check"), h("span", {}, t(linkOnly ? "cellar.lmdw.link.same" : "cellar.lmdw.update.none"))), sameText, linkButton);
      return;
    }
    // Cochés d'office : les champs vides et ceux que le même site a changés ; pas une saisie de la personne.
    const picked = new Set(changes.filter((change) => change.status !== "edited").map((change) => change.field));
    const list = h("div", { class: "group" });
    const button = h("button", { type: "button", class: "btn btn--primary btn--block" });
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
        const site = from(change.source), currentSite = change.current_source ? origin(change.current_source) : "";
        const current = change.current != null && (change.field === "photo" ? t("cellar.lmdw.update.photo") : valueText(item, change.field, change.current));
        return h("div", { class: on ? "pick-row" : "pick-row pick-row--off" }, box,
          h("span", { class: "row__main row__main--col gm-field" },
            h("span", { class: "row__title" }, name),
            h("span", { class: LONG.includes(change.field) ? "small clamp-2" : "small" }, valueText(item, change.field, change.value)),
            current && h("span", { class: "muted small" }, currentSite ? t("cellar.complete.current", { value: current, site: currentSite }) : t("cellar.lmdw.update.current", { value: current })),
            h("span", { class: change.status === "edited" ? "small warn-text" : "small accent-text" }, statusText(change, site, currentSite, result))));
      }));
      // Appliquer sans rien cocher relie seulement la fiche (quand c'est possible).
      button.disabled = picked.size === 0 && !linkOnly;
      button.textContent = picked.size === 0 ? t(linkOnly ? "cellar.lmdw.link.only" : "cellar.lmdw.update.apply.none")
        : t(picked.size === 1 ? words.one : words.other, { n: picked.size });
    };
    button.addEventListener("click", () => {
      const photo = changes.find((change) => change.field === "photo");
      save(button, [...picked], picked.has("photo") ? photo.value : null);
    });
    replaceChildren(body,
      head,
      h("p", { class: "notice", role: "status" }, t(changes.length === 1 ? "cellar.lmdw.update.found.one" : "cellar.lmdw.update.found.other", { n: changes.length })),
      h("p", {}, t(words.choose)),
      list,
      sameText,
      button);
    draw();
  }

  start();
  return dialog;
}

// `url` : fiche choisie après une recherche ; elle est reliée à la bouteille en appliquant
// (même sans rien cocher), et « Mettre à jour » la relira ensuite.
export function siteUpdateSheet({ site, item, url = null, onApplied }) {
  return fieldsSheet({
    title: t(site.text.updateTitle), item, linkOnly: Boolean(url), onApplied,
    load: () => checkSiteUpdate(site.id, item.id, url),
    apply: (fields, photoId) => applySiteUpdate(site.id, item.id, fields, photoId, undefined, url),
  });
}

// Compléter depuis… : les fiches d'une même bouteille (un ou plusieurs sites), fusionnées.
// Une fiche sans lien vers un site y est reliée, même sans rien cocher.
// `texts` : d'autres libellés du bouton (la file « Compléter les fiches » enchaîne sur la suivante).
export function completeSheet({ item, sources, onApplied, texts = {} }) {
  const urls = sources.map((source) => source.url);
  return fieldsSheet({
    title: t("cellar.complete.title"), item, linkOnly: !siteOfUrl(item.details.source_url), onApplied,
    texts: { choose: "cellar.complete.choose", one: "cellar.complete.apply.one", other: "cellar.complete.apply.other", ...texts },
    intro: (result) => t("cellar.complete.found", { sites: result.sources.map((source) => siteName(source.site)).join(", "), name: result.name }),
    load: () => checkLookupUpdate(item.id, urls),
    apply: (fields, photoId) => applyLookupUpdate(item.id, urls, fields, photoId),
  });
}
