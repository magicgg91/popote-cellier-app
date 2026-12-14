// Sites de fiches : whisky.fr (La Maison du Whisky) pour les spiritueux, Untappd pour les
// bières. Chercher une fiche par son nom, et mettre à jour une bouteille depuis sa fiche. Pour
// la mise à jour, la fiche est relue, seuls les champs qui diffèrent sont proposés, et la
// personne coche ce qu'elle reprend. Une valeur saisie à la main n'est jamais remplacée d'office.
import { applySiteUpdate, checkSiteUpdate, searchSite, siteThumbUrl } from "../api.js";
import { categoryText, cellarErrorText, number, styleText, volumeText } from "../cellar-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { sheet } from "../recipe-ui.js";

const LONG = ["description", "nose", "palate", "finish"];

// Textes propres à chaque site ; les autres sont communs (cellar.lmdw.*).
export const SITES = {
  lmdw: {
    id: "lmdw", icon: "bottle", url: /^https:\/\/(www\.)?whisky\.fr\/\S+\.html/,
    text: {
      add: "cellar.add.lmdw", addHint: "cellar.add.lmdw.hint", read: "cellar.lmdw.read", running: "cellar.lmdw.search.running",
      title: "cellar.lmdw.search.title", button: "cellar.lmdw.search.button", offer: "cellar.lmdw.offer.title",
      open: "cellar.lmdw.open", updateMenu: "cellar.lmdw.update.menu", updateTitle: "cellar.lmdw.update.title",
    },
  },
  untappd: {
    id: "untappd", icon: "bottle", url: /^https:\/\/(www\.)?untappd\.com\/b\/\S+/,
    text: {
      add: "cellar.add.untappd", addHint: "cellar.add.untappd.hint", read: "cellar.untappd.read", running: "cellar.untappd.search.running",
      title: "cellar.untappd.search.title", button: "cellar.untappd.search.button", offer: "cellar.untappd.offer.title",
      open: "cellar.untappd.open", updateMenu: "cellar.untappd.update.menu", updateTitle: "cellar.untappd.update.title",
    },
  },
};

// Site où chercher la fiche d'un type de bouteille (aucun pour un vin).
export const siteForType = (type) => (type === "wine" ? null : type === "beer" ? SITES.untappd : SITES.lmdw);
// Site d'une adresse de fiche déjà reliée.
export const siteOfUrl = (url) => Object.values(SITES).find((site) => site.url.test(url ?? "")) ?? null;

// Miniature servie par Popote ; une icône si le site n'en a pas ou si elle ne se charge pas.
function thumb(site, result) {
  const empty = () => h("span", { class: "lmdw-thumb lmdw-thumb--empty" }, icon(site.icon));
  if (!result.image) return empty();
  const img = h("img", { class: "lmdw-thumb", src: siteThumbUrl(site.id, result.image), alt: "", loading: "lazy" });
  img.addEventListener("error", () => img.replaceWith(empty()));
  return img;
}

function resultMeta(result) {
  return [
    result.family, result.volume_ml && volumeText(result.volume_ml)?.replace(" ", "\u00a0"), result.abv != null && `${number(result.abv)}\u00a0%`,
    result.ibu != null && t("cellar.ibu.value", { n: result.ibu }), result.country,
  ].filter(Boolean).join(" · ");
}

// Champ « nom ou adresse » et résultats de la recherche sur `site`. `onPick(url)` reçoit
// l'adresse de la fiche choisie (ou collée). `action` : libellé d'un bouton par résultat (sinon
// la ligne entière se touche). `auto` : la recherche est lancée tout de suite avec le texte de départ.
export function siteSearch({ site, household, query = "", producer = "", name = "", type = "", action = null, auto = false, onPick }) {
  const input = h("input", {
    class: "field", id: "lmdw-query", type: "search", autocomplete: "off", maxlength: "1000", enterkeyhint: "search",
    value: query || [producer, name].filter(Boolean).join(" "),
  });
  const status = h("div", { class: "stack stack--sm", "aria-live": "polite" });
  const go = h("button", { type: "submit", class: "btn btn--secondary btn--block" }, icon("search"), t("cellar.lmdw.search.action"));
  const form = h("form", { class: "stack stack--sm", novalidate: true, role: "search" },
    h("label", { class: "label", for: "lmdw-query" }, t("cellar.lmdw.search.label")), input, go);

  function rows(results) {
    return h("div", { class: "group" }, results.map((result) => {
      const main = [thumb(site, result), h("span", { class: "row__main row__main--col" },
        h("span", { class: "row__title" }, result.name), h("span", { class: "muted small" }, resultMeta(result)))];
      return action
        ? h("div", { class: "row lmdw-result" }, ...main,
          h("button", { type: "button", class: "btn btn--soft btn--fit", "aria-label": t("cellar.lmdw.search.take", { name: result.name }), onClick: () => onPick(result.url) }, action))
        : h("button", { type: "button", class: "row lmdw-result lmdw-result--button", onClick: () => onPick(result.url) }, ...main, icon("chev-r", "muted"));
    }));
  }

  // Le premier essai depuis une fiche part de la marque et du nom (avec repli) ; ensuite, le texte du champ.
  let first = auto && !query;
  async function run() {
    const text = input.value.trim();
    if (site.url.test(text)) {
      onPick(text);
      return;
    }
    if (text.length < 2) {
      replaceChildren(status, h("p", { class: "small warn-text", role: "alert" }, t("cellar.lmdw.search.short")));
      return;
    }
    go.disabled = true;
    replaceChildren(status, h("p", { class: "loading muted", role: "status" }, t(site.text.running)));
    try {
      const found = await searchSite(site.id, household, first ? { producer, name, type } : { query: text, type });
      first = false;
      if (!found.results.length) {
        replaceChildren(status, h("p", { class: "notice", role: "status" }, t("cellar.lmdw.search.none", { query: found.query || text })));
        return;
      }
      replaceChildren(status,
        h("p", { class: "muted small", role: "status" }, t(found.results.length === 1 ? "cellar.lmdw.search.found.one" : "cellar.lmdw.search.found.other", { n: found.results.length, query: found.query })),
        rows(found.results));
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

function valueText(item, field, value) {
  if (value == null || value === "") return "";
  switch (field) {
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
