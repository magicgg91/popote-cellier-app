// Ajout d'une bouteille (photo de l'étiquette, code-barres ou saisie) et formulaire d'une fiche,
// partagé avec la modification. Rien n'est enregistré avant « Ajouter à la cave » :
// la personne relit le brouillon, chaque champ lu garde sa pastille de provenance tant qu'elle n'y touche pas.
import {
  ApiError, createCellarItem, getCellar, getCellarItem, getCellarSettings, lookupCellarBarcode, readCellarLabel, readLookup, updateCellarItem, uploadPhoto,
} from "../api.js";
import { BEER_COLORS, BEER_STYLES, BEER_STYLE_GROUPS, GIN_STYLES, attempt, beerColorDot, beerColorText, cellarErrorText, fieldOriginPill, itemThumb, itemTitle, number, parseNumber, typeText } from "../cellar-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { photoButton, rememberTab, savedTab, segmentedChoice, selectBox, topTabs } from "../components.js";
import { t } from "../i18n.js";
import { confirmAction, todayIso } from "../recipe-ui.js";
import { cameraAvailable, startScanner, validBarcode } from "../scanner.js";
import { bottlesEditor, tastingFields } from "./cellar-common.js";
import { grapeMindsSheet } from "./cellar-grapeminds.js";
import { lookupSearch, siteName, sitesForType, valueText } from "./cellar-sites.js";
import { languageField } from "../translation.js";

const TYPES = ["wine", "beer", "whisky", "rum", "gin", "other_spirit"];
const COLORS = ["red", "white", "rose", "sparkling", "sweet", "orange"];
const FLAVORS = ["sweetness", "acidity", "tannins", "alcohol", "body", "finish"];
const WINE_KEYS = ["appellation", "color", "grapes", "drink_from", "drink_until", "peak", "serving_temp", "decanting", "pairings", "description", "tasting_note", "pairing_note", "window_note", "flavor", "source_url"];
const SPIRIT_KEYS = [
  "category", "age", "cask", "style", "botanicals", "pairings", "bottler", "peat",
  "non_chill_filtered", "natural_color", "limited_edition", "sugar", "nose", "palate", "finish", "description", "source_url",
];
// Bière : ni millésime ni garde ; la date limite est celle de chaque bouteille.
const BEER_KEYS = ["beer_color", "style", "ibu", "serving_temp", "pairings", "description", "source_url"];
const CATEGORIES = {
  whisky: ["single_malt", "blended_malt", "single_grain", "blend", "bourbon", "rye", "other"],
  rum: ["agricole", "traditional", "molasses", "spiced", "other"],
};
const FLAGS = ["non_chill_filtered", "natural_color", "limited_edition"];
// Détails propres à certains types de spiritueux (retirés de l'envoi pour les autres).
const ONLY_FOR = {
  category: ["whisky", "rum"], bottler: ["whisky"], peat: ["whisky"], non_chill_filtered: ["whisky"], natural_color: ["whisky"],
  limited_edition: ["whisky"], sugar: ["rum"], botanicals: ["gin"],
};
const LISTS = ["grapes", "botanicals", "pairings"];
const INTEGERS = ["vintage", "drink_from", "drink_until", "peak", "decanting", "age", "ibu"];
const GRAPEMINDS = { source: "grapeminds", method: "read", confidence: "high", reader: "" };

function head(title, back, kicker) {
  return h(
    "header",
    { class: "page-head" },
    h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
    h("div", { class: "page-head__text" }, kicker && h("p", { class: "muted small" }, kicker), h("h1", { class: "title" }, title)),
  );
}

// Valeur d'un champ sous forme de texte, pour comparer à ce qui a été lu.
function asText(value) {
  if (value == null) return "";
  if (Array.isArray(value)) return value.join(", ");
  if (typeof value === "object") return JSON.stringify(Object.fromEntries(FLAVORS.filter((k) => value[k] != null).map((k) => [k, value[k]])));
  // Décimale à la façon de la langue (8,5 en français), sans séparateur de milliers ; relue par parseNumber.
  if (typeof value === "number" && !Number.isInteger(value)) return String(value).replace(".", number(1.5).charAt(1));
  return String(value);
}

// --- Formulaire d'une fiche

// draft : { type, name, …, details, photo_id } ; origin : provenance des champs lus.
// elsewhere : « Goûté ailleurs », la dégustation remplace les bouteilles.
// alternatives : { champ: [{ value, source }] }, les autres valeurs lues sur d'autres sites.
function itemForm({ mode, household, places, draft, origin: givenOrigin = {}, bottle = {}, barcode = null, matches = [], toast, onTypeChange, elsewhere = false, alternatives = {}, beerStyles = null }) {
  const isNew = mode === "new";
  const values = { type: draft.type ?? "wine", photo_id: draft.photo_id ?? null, lang: draft.lang ?? "" };
  const origin = { ...givenOrigin };
  const imported = {};
  const controls = {};
  const pills = {};
  // Un même champ peut avoir deux places (le style d'une bière et d'un spiritueux) : toutes ont leur pastille.
  const pillHosts = {};
  const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
  const initial = { ...draft, ...(draft.details ?? {}) };

  function refreshPill(key) {
    const host = pills[key];
    if (!host) return;
    const same = origin[key] && controls[key].get() === imported[key];
    for (const each of pillHosts[key] ?? [host]) replaceChildren(each, same ? fieldOriginPill(origin[key], values.type) : null);
  }
  const watch = (key) => () => refreshPill(key);

  // Un champ avec son étiquette et sa pastille.
  function labelRow(key, label, forId) {
    pills[key] = h("span", { class: "pill-host" });
    (pillHosts[key] ??= []).push(pills[key]);
    return h("div", { class: "label-row" }, forId ? h("label", { class: "label", for: forId }, label) : h("p", { class: "label" }, label), pills[key]);
  }

  function text(key, label, props = {}, hint = null) {
    const id = `f-${key}`;
    const input = h(props.rows ? "textarea" : "input", { class: "field", id, autocomplete: "off", ...props });
    input.value = asText(initial[key]);
    input.addEventListener("input", watch(key));
    controls[key] = { get: () => input.value.trim(), set: (value) => (input.value = asText(value)), input };
    return h("div", { class: "form-row" }, labelRow(key, label, id), input, hint && h("p", { class: "muted small field-hint" }, hint));
  }

  function selectField(key, label, options) {
    const id = `f-${key}`;
    const select = h("select", { class: "field", id });
    let type = null;
    const fill = (forType) => {
      type = forType;
      const codes = options(forType);
      const value = initial[key] ?? "";
      // Une valeur libre déjà enregistrée (ancien style de gin) reste proposée.
      const extra = value && !codes.includes(value) && (key !== "category") ? [value] : [];
      replaceChildren(select, h("option", { value: "" }, "—"), [...codes, ...extra].map((code) =>
        h("option", { value: code }, codes.includes(code) ? t(`cellar.${key === "style" ? "gin_style" : `category.${forType}`}.${code}`) : code)));
      select.value = [...codes, ...extra].includes(value) ? value : "";
    };
    select.addEventListener("change", watch(key));
    controls[key] = { get: () => select.value, set: (value) => (select.value = value ?? ""), fill, type: () => type };
    fill(values.type);
    return h("div", { class: "form-row" }, labelRow(key, label, id), selectBox(select));
  }

  function segmentField(key, label, codes, textKey) {
    let value = initial[key] ?? "";
    const root = h("div", { class: "segmented", role: "radiogroup", "aria-label": label });
    const draw = () => replaceChildren(root, codes.map((code) =>
      h("button", {
        type: "button", role: "radio", "aria-checked": String(value === code),
        // Toucher le choix actif l'efface (champ facultatif).
        onClick: () => {
          value = value === code ? "" : code;
          draw();
          refreshPill(key);
        },
      }, t(`${textKey}.${code}`))));
    controls[key] = { get: () => value, set: (next) => { value = next ?? ""; draw(); } };
    draw();
    return h("div", { class: "form-row" }, labelRow(key, label), root);
  }

  function checkField(key) {
    const id = `f-${key}`;
    const input = h("input", { type: "checkbox", id });
    input.checked = Boolean(initial[key]);
    input.addEventListener("change", watch(key));
    controls[key] = { get: () => (input.checked ? "true" : ""), value: () => input.checked, set: (next) => (input.checked = Boolean(next)) };
    pills[key] = h("span", { class: "pill-host" });
    return h("label", { class: "check", for: id }, input, h("span", {}, t(`cellar.flag.${key}`)), pills[key]);
  }

  function colorField() {
    let value = initial.color ?? "";
    const root = h("div", { class: "filter-row filter-row--wrap", role: "radiogroup", "aria-label": t("cellar.field.color") });
    const draw = () => replaceChildren(root, COLORS.map((color) =>
      h("button", {
        type: "button", role: "radio", class: "filter-chip filter-chip--tap", "aria-checked": String(value === color),
        onClick: () => {
          value = value === color ? "" : color;
          draw();
          refreshPill("color");
        },
      }, h("span", { class: `wine-dot wine-dot--${color}`, "aria-hidden": "true" }), t(`cellar.color.short.${color}`))));
    controls.color = { get: () => value, set: (next) => { value = next ?? ""; draw(); } };
    draw();
    return h("div", { class: "form-row" }, labelRow("color", t("cellar.field.color")), root);
  }

  // Couleur d'une bière : pastilles, comme la couleur d'un vin (codes distincts : une bière blanche n'est pas un vin blanc).
  function beerColorField() {
    let value = initial.beer_color ?? "";
    const root = h("div", { class: "filter-row filter-row--wrap", role: "radiogroup", "aria-label": t("cellar.field.beer_color") });
    const draw = () => replaceChildren(root, BEER_COLORS.map((color) =>
      h("button", {
        type: "button", role: "radio", class: "filter-chip filter-chip--tap", "aria-checked": String(value === color),
        onClick: () => {
          value = value === color ? "" : color;
          draw();
          refreshPill("beer_color");
        },
      }, beerColorDot(color), beerColorText(color))));
    controls.beer_color = { get: () => value, set: (next) => { value = BEER_COLORS.includes(next) ? next : ""; draw(); } };
    draw();
    return h("div", { class: "form-row" }, labelRow("beer_color", t("cellar.field.beer_color")), root);
  }

  // Style d'une bière : liste par familles, « Vos styles » (styles libres déjà saisis dans le foyer),
  // puis « Autre… » qui ouvre un champ de saisie.
  function beerStyleField(own) {
    const id = "f-beer-style";
    const OTHER = "__other__";
    const select = h("select", { class: "field", id });
    const input = h("input", { class: "field", id: "f-beer-style-other", autocomplete: "off", maxlength: "120", "aria-label": t("cellar.beer_style.other.label") });
    const otherBox = h("div", { class: "stack stack--xs beer-style-other", hidden: true }, input,
      h("p", { class: "muted small field-hint" }, t("cellar.beer_style.other.hint")));
    let mine = [];
    const fill = (keep) => {
      replaceChildren(select, h("option", { value: "" }, "—"),
        Object.entries(BEER_STYLE_GROUPS).map(([group, codes]) =>
          h("optgroup", { label: t(`cellar.beer_style.group.${group}`) }, codes.map((code) => h("option", { value: code }, t(`cellar.beer_style.${code}`))))),
        mine.length ? h("optgroup", { label: t("cellar.beer_style.group.mine") }, mine.map((style) => h("option", { value: style }, style))) : null,
        h("option", { value: OTHER }, t("cellar.beer_style.other")));
      if (keep !== undefined) set(keep);
    };
    const showOther = (on) => { otherBox.hidden = !on; };
    const set = (value) => {
      const style = (value ?? "").trim();
      if (style && !BEER_STYLES.includes(style) && !mine.includes(style)) {
        mine = [...mine, style].sort((a, b) => a.localeCompare(b));
        fill();
      }
      select.value = style;
      input.value = "";
      showOther(false);
    };
    const get = () => (select.value === OTHER ? input.value.trim() : select.value);
    select.addEventListener("change", () => {
      showOther(select.value === OTHER);
      if (select.value === OTHER) input.focus();
      refreshPill("style");
    });
    input.addEventListener("input", watch("style"));
    const start = (initial.type === "beer" ? initial.style : "") ?? "";
    mine = [...new Set(own.filter((style) => style && !BEER_STYLES.includes(style)))].sort((a, b) => a.localeCompare(b));
    fill(start);
    // Les styles libres du foyer arrivent après coup : la liste se complète sans toucher au choix en cours.
    const addOwn = (styles) => {
      const current = get();
      const other = select.value === OTHER;
      mine = [...new Set([...mine, ...styles.filter((style) => style && !BEER_STYLES.includes(style))])].sort((a, b) => a.localeCompare(b));
      fill();
      if (other) { select.value = OTHER; showOther(true); } else select.value = current;
    };
    controls.style = { get, set, addOwn };
    return h("div", { class: "form-row" }, labelRow("style", t("cellar.field.style"), id), selectBox(select), otherBox);
  }

  function flavorField() {
    const current = { ...(initial.flavor ?? {}) };
    const selects = FLAVORS.map((key) => {
      const select = h("select", { class: "field field--small", id: `f-flavor-${key}` },
        h("option", { value: "" }, "—"), [0, 1, 2, 3, 4, 5].map((n) => h("option", { value: String(n) }, String(n))));
      select.value = current[key] != null ? String(current[key]) : "";
      select.addEventListener("change", watch("flavor"));
      return { key, select };
    });
    const read = () => Object.fromEntries(selects.filter(({ select }) => select.value !== "").map(({ key, select }) => [key, Number(select.value)]));
    controls.flavor = {
      get: () => asText(read()),
      value: read,
      set: (next) => selects.forEach(({ key, select }) => (select.value = next?.[key] != null ? String(next[key]) : "")),
    };
    return h("div", { class: "form-row" }, labelRow("flavor", t("cellar.field.flavor")),
      h("div", { class: "flavor-edit" }, selects.map(({ key, select }) => h("label", { class: "flavor-edit__item", for: select.id }, h("span", { class: "small" }, t(`cellar.flavor.${key}`)), selectBox(select)))),
      h("p", { class: "muted small field-hint" }, t("cellar.field.flavor.hint")));
  }

  // Adresse de la fiche d'origine (La Maison du Whisky) : gardée telle quelle, sans champ à remplir.
  controls.source_url = { get: () => initial.source_url ?? "", set: () => {} };

  // Photo : celle de l'étiquette, d'Open Food Facts, ou une autre prise par la personne.
  const photoBox = h("div", { class: "product-photo" });
  const photoInput = h("input", { type: "file", accept: "image/*", class: "visually-hidden", tabindex: "-1", "aria-hidden": "true" });
  controls.photo = { get: () => values.photo_id ?? "", set: (id) => (values.photo_id = id) };
  photoInput.addEventListener("change", async () => {
    const file = photoInput.files?.[0];
    photoInput.value = "";
    if (!file) return;
    try {
      values.photo_id = (await uploadPhoto(file)).id;
      drawPhoto();
    } catch (error) {
      toast(error instanceof ApiError && [413, 415].includes(error.status) ? t("edit.photo.invalid") : t("error.save"));
    }
  });
  function drawPhoto() {
    pills.photo = pills.photo ?? h("span", { class: "pill-host" });
    replaceChildren(
      photoBox,
      values.photo_id ? photoButton(values.photo_id, "product-photo__img", t("cellar.photo")) : h("div", { class: "product-photo__img cellar-photo--empty", "aria-hidden": "true" }, icon("bottle", "icon--lg")),
      h("div", { class: "product-photo__actions" },
        h("div", { class: "label-row" }, h("p", { class: "label" }, t("cellar.photo")), pills.photo),
        h("div", { class: "product-photo__buttons" },
          h("button", { type: "button", class: "icon-btn icon-btn--accent-soft", "aria-label": t(values.photo_id ? "cellar.photo.change" : "stock.photo.add"), onClick: () => photoInput.click() }, icon("camera")),
          values.photo_id && h("button", { type: "button", class: "icon-btn icon-btn--danger", "aria-label": t("cellar.photo.remove"), onClick: () => {
            values.photo_id = null;
            drawPhoto();
          } }, icon("trash")))),
      photoInput,
    );
    refreshPill("photo");
  }

  // Type : choisi à l'ajout seulement (les détails en dépendent), sur une seule rangée.
  const typeRow = segmentedChoice(
    t("cellar.field.type"),
    TYPES.map((type) => ({ id: type, content: t(`cellar.type.short.${type}`) })),
    values.type,
    (type) => {
      values.type = type;
      for (const button of typeRow.querySelectorAll("button")) {
        const checked = button.dataset.value === type;
        button.setAttribute("aria-checked", String(checked));
        button.tabIndex = checked ? 0 : -1;
      }
      showSections();
      for (const key of Object.keys(pills)) refreshPill(key);
      bottles?.setType(type);
      onTypeChange?.(type);
    },
  );
  typeRow.classList.add("segmented--compact");

  const producerLabel = h("span");
  const identity = h(
    "section",
    { class: "card stack", "aria-label": t("cellar.form.identity") },
    photoBox,
    isNew && h("div", { class: "form-row" }, h("p", { class: "label" }, t("cellar.field.type")), typeRow),
    text("name", t("cellar.field.name"), { maxlength: "120", required: true }),
    h("div", { "data-for": "other_spirit" }, text("subtype", t("cellar.field.subtype"), { maxlength: "60", placeholder: t("cellar.field.subtype.placeholder") })),
    text("producer", "", { maxlength: "120" }),
    h("div", { class: "grid-2" },
      // Pas de millésime pour une bière.
      h("div", { "data-for": "wine whisky rum gin other_spirit" }, text("vintage", t("cellar.field.vintage"), { inputmode: "numeric", maxlength: "4" })),
      text("abv", t("cellar.field.abv"), { inputmode: "decimal", maxlength: "5" })),
    h("div", { class: "stack", "data-for": "wine" }, colorField(), text("appellation", t("cellar.field.appellation"), { maxlength: "120" })),
    h("div", { class: "grid-2" }, text("region", t("cellar.field.region"), { maxlength: "80" }), text("country", t("cellar.field.country"), { maxlength: "60" })),
  );
  // L'étiquette du producteur dépend du type (domaine pour un vin, marque ou distillerie sinon),
  // celle de la région aussi (zone pour un rhum).
  identity.querySelector('label[for="f-producer"]').replaceChildren(producerLabel);
  const regionLabel = h("span");
  identity.querySelector('label[for="f-region"]').replaceChildren(regionLabel);

  const wineDetails = h(
    "section",
    { class: "card stack", "data-for": "wine", "aria-labelledby": "f-wine-title" },
    h("h2", { class: "card-title", id: "f-wine-title" }, t("cellar.form.wine")),
    text("grapes", t("cellar.field.grapes"), { maxlength: "600" }, t("cellar.field.list.hint")),
    h("div", { class: "grid-3" },
      text("drink_from", t("cellar.field.drink_from"), { inputmode: "numeric", maxlength: "4" }),
      text("drink_until", t("cellar.field.drink_until"), { inputmode: "numeric", maxlength: "4" }),
      text("peak", t("cellar.field.peak"), { inputmode: "numeric", maxlength: "4" })),
    h("div", { class: "grid-2" },
      text("serving_temp", t("cellar.field.serving_temp"), { maxlength: "40", placeholder: t("cellar.field.serving_temp.placeholder") }),
      text("decanting", t("cellar.field.decanting.minutes"), { inputmode: "numeric", maxlength: "4" })),
  );
  // Style : liste pour un gin, texte libre pour les autres (montré seulement s'il est rempli, sauf « autre spiritueux »).
  const styleSelect = selectField("style", t("cellar.field.style"), () => GIN_STYLES);
  const styleSelectControl = controls.style;
  const styleText = text("style", t("cellar.field.style"), { maxlength: "120" });
  const styleTextControl = controls.style;
  controls.style = {
    get: () => (values.type === "gin" ? styleSelectControl.get() : styleTextControl.get()),
    set: (value) => (values.type === "gin" ? styleSelectControl.set(value) : styleTextControl.set(value)),
  };
  // Bière : style libre, amertume, service. Style et service ont leur propre champ ici ; on lit
  // celui du type choisi.
  const spiritStyle = controls.style;
  const wineServing = controls.serving_temp;
  const ownStyles = (items) => items.filter((item) => item.type === "beer").map((item) => item.style);
  const beerStyleRow = beerStyleField(ownStyles(beerStyles ?? []));
  const beerStyle = controls.style;
  // Modification : les styles libres du foyer se chargent à part (la liste reste utilisable sans eux).
  if (!beerStyles && household?.id) {
    getCellar({ household: household.id, day: todayIso() }).then((data) => beerStyle.addOwn(ownStyles(data.items ?? []))).catch(() => {});
  }
  const beerServingRow = text("serving_temp", t("cellar.field.serving_temp"), { maxlength: "40", placeholder: t("cellar.field.beer_serving.placeholder") });
  const beerServing = controls.serving_temp;
  const byType = (beer, other) => ({ get: () => (values.type === "beer" ? beer : other).get(), set: (value) => (values.type === "beer" ? beer : other).set(value) });
  controls.style = byType(beerStyle, spiritStyle);
  controls.serving_temp = byType(beerServing, wineServing);
  const beerDetails = h(
    "section",
    { class: "card stack", "data-for": "beer", "aria-labelledby": "f-beer-title" },
    h("h2", { class: "card-title", id: "f-beer-title" }, t("cellar.form.beer")),
    beerColorField(),
    beerStyleRow,
    h("div", { class: "grid-2" }, text("ibu", t("cellar.field.ibu"), { inputmode: "numeric", maxlength: "3" }), beerServingRow),
  );
  const spiritTitle = h("h2", { class: "card-title", id: "f-spirit-title" });
  const spiritDetails = h(
    "section",
    { class: "card stack", "data-for": "spirit", "aria-labelledby": "f-spirit-title" },
    spiritTitle,
    h("div", { "data-for": "whisky rum" }, selectField("category", t("cellar.field.category"), (type) => CATEGORIES[type] ?? [])),
    h("div", { "data-for": "gin" }, styleSelect),
    h("div", { "data-for": "whisky" }, segmentField("bottler", t("cellar.field.bottler"), ["official", "independent"], "cellar.bottler")),
    h("div", { "data-for": "whisky rum other_spirit", class: "stack" },
      h("div", { class: "grid-2" }, text("age", t("cellar.field.age.years"), { inputmode: "numeric", maxlength: "3" })),
      text("cask", t("cellar.field.cask.finish"), { maxlength: "120" })),
    h("div", { "data-for": "whisky" }, segmentField("peat", t("cellar.field.peat"), ["none", "light", "peated"], "cellar.peat")),
    h("div", { "data-for": "whisky" }, FLAGS.map(checkField)),
    h("div", { "data-for": "rum" }, text("sugar", t("cellar.field.sugar.unit"), { inputmode: "decimal", maxlength: "6" }, t("cellar.field.sugar.hint"))),
    h("div", { "data-for": "gin" }, text("botanicals", t("cellar.field.botanicals"), { maxlength: "600" }, t("cellar.field.list.hint"))),
    h("div", { "data-for": initial.style ? "whisky rum other_spirit" : "other_spirit" }, styleText),
  );
  // La description sert au vin comme aux spiritueux : le même champ passe d'une carte à l'autre.
  const descriptionField = text("description", t("cellar.field.description"), { rows: "4", maxlength: "3000" });
  const spiritNotesBox = h("div", { class: "stack" }, ["nose", "palate", "finish"].map((key) => text(key, t(`cellar.field.${key}`), { rows: "2", maxlength: "1000" })));
  const spiritNotes = h(
    "details",
    { class: "card stack cellar-form__texts", "data-for": "spirit" },
    h("summary", { class: "card-title" }, t("cellar.texts")),
    spiritNotesBox,
  );
  if (["nose", "palate", "finish", "description"].some((key) => initial[key])) spiritNotes.open = true;
  const shared = h("section", { class: "card stack cellar-form__shared", "aria-label": t("cellar.field.pairings") },
    text("pairings", t("cellar.field.pairings"), { maxlength: "600" }, t("cellar.field.list.hint")),
    // Langue des textes (description, notes) : sert à proposer la traduction.
    languageField(values.lang, (code) => (values.lang = code)));
  const notes = h(
    "details",
    { class: "card stack cellar-form__notes", "data-for": "wine" },
    h("summary", { class: "card-title" }, t("cellar.form.texts")),
    descriptionField,
    text("tasting_note", t("cellar.field.tasting_note"), { rows: "3", maxlength: "3000" }),
    text("pairing_note", t("cellar.field.pairing_note"), { rows: "3", maxlength: "3000" }),
    text("window_note", t("cellar.field.window_note"), { rows: "2", maxlength: "3000" }),
    flavorField(),
  );

  function showSections() {
    const type = values.type;
    const spirit = !["wine", "beer"].includes(type);
    for (const node of [identity, wineDetails, beerDetails, spiritDetails, spiritNotes, notes, shared].flatMap((root) => [root, ...root.querySelectorAll("[data-for]")])) {
      const target = node.dataset?.for;
      if (!target) continue;
      const targets = target.split(" ");
      node.hidden = !(targets.includes(type) || (targets.includes("spirit") && spirit));
    }
    if (type === "wine") notes.querySelector("summary").after(descriptionField);
    else if (type === "beer") beerDetails.append(descriptionField);
    else spiritNotesBox.prepend(descriptionField);
    producerLabel.textContent = t(`cellar.field.producer.${type === "wine" ? "wine" : type === "beer" ? "beer" : "spirit"}`);
    regionLabel.textContent = t(type === "rum" ? "cellar.field.zone" : "cellar.field.region");
    if (spirit) spiritTitle.textContent = t(`cellar.form.spirit.${type}`);
    if (CATEGORIES[type] && controls.category.type() !== type) controls.category.fill(type);
  }

  // Ce que la personne voit maintenant (pour GrapeMinds : ne rien remplacer d'office).
  function currentValues() {
    const details = {};
    for (const key of WINE_KEYS) {
      if (key === "flavor") details.flavor = controls.flavor.value();
      else if (LISTS.includes(key)) details[key] = controls[key].get() ? controls[key].get().split(",").map((s) => s.trim()).filter(Boolean) : [];
      else details[key] = controls[key].get();
    }
    return { region: controls.region.get(), country: controls.country.get(), color: controls.color.get(), details };
  }

  function mark(key, entry) {
    origin[key] = entry;
    imported[key] = controls[key].get();
    refreshPill(key);
  }

  // Champs validés dans la feuille GrapeMinds : repris dans le brouillon, avec leur provenance.
  function takeProposal(fields, proposal) {
    for (const field of fields) {
      const value = proposal[field];
      if (field === "window") {
        for (const key of ["drink_from", "drink_until"]) {
          if (value[key]) {
            controls[key].set(value[key]);
            mark(key, { ...GRAPEMINDS, method: "deduced", confidence: "medium" });
          }
        }
        if (value.note) {
          controls.window_note.set(value.note);
          mark("window_note", { ...GRAPEMINDS, method: "deduced", confidence: "medium" });
        }
        continue;
      }
      controls[field].set(value);
      mark(field, GRAPEMINDS);
    }
    if (fields.some((f) => ["description", "tasting_note", "pairing_note", "flavor", "window"].includes(f))) notes.open = true;
    return true;
  }

  const grapeMindsButton = h("button", { type: "button", class: "btn btn--secondary btn--block", "data-for": "wine", onClick: () => {
    const name = controls.name.get();
    if (!name) {
      replaceChildren(status, h("p", {}, t("cellar.error.name_invalid")));
      status.focus();
      return;
    }
    const vintage = parseNumber(controls.vintage.get());
    grapeMindsSheet({ household: household.id, name, producer: controls.producer.get(), vintage: Number.isInteger(vintage) ? vintage : null, current: currentValues(), onApply: takeProposal });
  } }, icon("link"), t("cellar.grapeminds.button"));
  identity.append(grapeMindsButton);

  const bottles = isNew && !elsewhere ? bottlesEditor(places, { volume: bottle.volume_ml ?? bottle.found_volumes?.[0] ?? null, found: bottle.found_volumes ?? [], limited: household.places_limited, type: values.type }) : null;
  // Goûté ailleurs : la dégustation et « Envie d'en acheter » (mis dans « À acheter »).
  const tasting = isNew && elsewhere ? tastingFields("f-t") : null;
  let rebuy = false;
  const rebuyBox = tasting && h("button", {
    type: "button", role: "checkbox", class: "pick-box", "aria-checked": "false", "aria-labelledby": "f-rebuy",
    onClick: () => {
      rebuy = !rebuy;
      rebuyBox.setAttribute("aria-checked", String(rebuy));
      rebuyRow.classList.toggle("pick-row--off", !rebuy);
    },
  }, icon("check", "icon--sm"));
  const rebuyRow = tasting && h("div", { class: "pick-row pick-row--off" }, rebuyBox,
    h("span", { class: "row__main" }, h("span", { class: "row__title", id: "f-rebuy" }, t("cellar.elsewhere.want"))));

  // Corps envoyé au serveur ; { error } si un nombre ne se lit pas.
  function read() {
    const type = values.type;
    const keys = type === "wine" ? WINE_KEYS : type === "beer" ? BEER_KEYS : SPIRIT_KEYS;
    const out = { name: controls.name.get(), producer: controls.producer.get(), country: controls.country.get(), region: controls.region.get(), subtype: type === "other_spirit" ? controls.subtype.get() : "" };
    const parse = (key) => {
      const raw = controls[key].get();
      if (!raw) return null;
      const value = parseNumber(raw);
      if (Number.isNaN(value) || (INTEGERS.includes(key) && !Number.isInteger(value))) {
        throw new Error({ vintage: "vintage_invalid", age: "age_invalid", ibu: "ibu_invalid", decanting: "details_invalid", sugar: "sugar_invalid" }[key] ?? "year_invalid");
      }
      return value;
    };
    try {
      out.vintage = type === "beer" ? null : parse("vintage");
      const abv = controls.abv.get() ? parseNumber(controls.abv.get()) : null;
      if (Number.isNaN(abv)) throw new Error("abv_invalid");
      out.abv = abv;
      const details = {};
      for (const key of keys) {
        if (key === "flavor") details.flavor = controls.flavor.value();
        else if (key === "color") details.color = controls.color.get() || null;
        else if (key === "beer_color") details.beer_color = controls.beer_color.get() || null;
        else if (LISTS.includes(key)) details[key] = controls[key].get().split(",").map((s) => s.trim()).filter(Boolean);
        else if (INTEGERS.includes(key) || key === "sugar") details[key] = parse(key);
        else if (FLAGS.includes(key)) details[key] = controls[key].value();
        else if (["category", "bottler", "peat"].includes(key)) details[key] = controls[key].get() || null;
        else details[key] = controls[key].get();
      }
      for (const [key, types] of Object.entries(ONLY_FOR)) if (!types.includes(type)) delete details[key];
      out.details = details;
    } catch (error) {
      return { error: error.message };
    }
    if (!out.name) return { error: "name_invalid" };
    out.photo_id = values.photo_id;
    // Pas encore choisie : le serveur la déduit du texte.
    out.lang = values.lang || null;
    return { body: out };
  }

  // Seuls les champs laissés tels qu'ils ont été lus gardent leur provenance.
  function keptOrigin() {
    return Object.fromEntries(Object.entries(origin).filter(([key, entry]) => entry && controls[key] && controls[key].get() === imported[key]));
  }

  const matchBox = matches.length > 0 && h(
    "div",
    { class: "notice notice--warn stack stack--xs", role: "status" },
    h("p", { class: "strong" }, t("cellar.matches.title")),
    h("div", { class: "stack stack--xs" }, matches.map((match) =>
      elsewhere
        ? h("a", { class: "btn btn--secondary btn--block", href: `#/cave/${match.id}?degustation=1` }, t("cellar.matches.taste", { name: itemTitle(match) }))
        : h("a", { class: "btn btn--secondary btn--block", href: `#/cave/${match.id}?ajout=1` }, t("cellar.matches.add", { name: itemTitle(match), n: match.count })))),
    h("p", { class: "small" }, t("cellar.matches.hint")),
  );

  for (const key of Object.keys(controls)) imported[key] = controls[key].get();
  drawPhoto();
  showSections();
  for (const key of Object.keys(pills)) refreshPill(key);

  const node = h(
    "div",
    { class: "stack stack--lg" },
    status,
    matchBox,
    // Ordinateur : la fiche à gauche (et les bouteilles à l'ajout), les détails à droite ; une seule colonne sur téléphone.
    h("div", { class: "cellar-form" },
      // Téléphone : l'ordre d'origine revient par « order » (identité, détails, textes, accords, bouteilles).
      h("div", { class: "cellar-form__col" }, identity, spiritNotes, notes),
      h("div", { class: "cellar-form__col" },
        wineDetails,
        beerDetails,
        spiritDetails,
        shared)),
  );
  // Ajout : les bouteilles (ou la dégustation) forment la seconde étape, montrée à part.
  const extra = bottles
    ? h("section", { class: "card stack", "aria-labelledby": "f-bottles" }, h("h2", { class: "card-title", id: "f-bottles" }, t("cellar.form.bottles")), bottles.node)
    : tasting && h("section", { class: "card stack", "aria-labelledby": "f-tasting" }, h("h2", { class: "card-title", id: "f-tasting" }, t("cellar.elsewhere.tasting")), tasting.nodes, rebuyRow);

  // Fiches de plusieurs sites : sous un champ, l'autre valeur trouvée, à prendre d'un appui. La
  // valeur remplacée devient l'autre proposée, pour revenir en arrière.
  function alternativeRows(key, others) {
    const control = controls[key];
    const rows = (pillHosts[key] ?? []).map((host) => host.closest(".form-row")).filter(Boolean);
    if (typeof control?.set !== "function" || !rows.length) return;
    const slots = rows.map((row) => {
      const slot = h("div", { class: "field-alt" });
      row.append(slot);
      return { slot, field: row.querySelector(".label")?.textContent ?? key };
    });
    let current = initial[key];
    let choices = others.map((other) => ({ value: other.value, origin: { source: other.source, method: "read", confidence: "high", reader: "" } }));
    const take = (index) => {
      const choice = choices[index];
      // La valeur affichée revient dans les choix si elle venait d'une fiche et n'a pas été retouchée.
      const previous = origin[key] && control.get() === asText(current) ? { value: current, origin: origin[key] } : null;
      control.set(choice.value);
      current = choice.value;
      mark(key, choice.origin);
      choices = choices.filter((_, i) => i !== index);
      if (previous && previous.value != null && previous.value !== "") choices.splice(index, 0, previous);
      draw();
    };
    const draw = () => {
      for (const { slot, field } of slots) {
        replaceChildren(slot, choices.map((choice, index) => {
          const site = siteName(choice.origin.source);
          return h("p", { class: "field-alt__row small" },
            h("span", { class: "muted" }, t("cellar.lookup.other", { site, value: valueText({ type: values.type }, key, choice.value) })),
            h("button", { type: "button", class: "btn btn--soft btn--fit", "aria-label": t("cellar.lookup.take.label", { field, site }), onClick: () => take(index) }, t("cellar.lookup.take")));
        }));
      }
    };
    draw();
  }
  for (const [key, others] of Object.entries(alternatives)) alternativeRows(key, others);

  async function collect() {
    replaceChildren(status);
    const result = read();
    const fail = (code) => {
      replaceChildren(status, h("p", {}, t(`cellar.error.${code}`)));
      status.focus();
      return null;
    };
    if (result.error) return fail(result.error);
    const body = { ...result.body };
    if (isNew && tasting) {
      const first = tasting.read();
      if (!first.rating && !first.comment) return fail("tasting_empty");
      body.household_id = household.id;
      body.type = values.type;
      body.bottles = [];
      body.tasting = first;
      body.rebuy = rebuy;
      body.origin = keptOrigin();
    } else if (isNew) {
      const bottleList = await bottles.read();
      if (bottleList.error) return fail(bottleList.error);
      body.household_id = household.id;
      body.type = values.type;
      body.bottles = bottleList.bottles.map((b) => ({ ...b, barcode }));
      body.origin = keptOrigin();
    }
    return body;
  }
  // Fin de la première étape : la fiche doit se lire (nom, nombres) avant de passer aux bouteilles.
  function check() {
    replaceChildren(status);
    const result = read();
    if (!result.error) return true;
    replaceChildren(status, h("p", {}, t(`cellar.error.${result.error}`)));
    status.focus();
    return false;
  }
  // Rappel de la fiche en tête de la seconde étape.
  function summary() {
    const color = values.type === "wine" ? controls.color.get() : "";
    const vintage = values.type === "beer" ? "" : controls.vintage.get();
    return {
      type: values.type, color, photo_id: values.photo_id, name: controls.name.get(),
      kind: [typeText({ type: values.type, color, subtype: controls.subtype.get() }), vintage].filter(Boolean).join(" · "),
      place: [controls.producer.get(), controls.region.get()].filter(Boolean).join(" · "),
    };
  }
  return { node, extra, check, summary, collect, identity: () => ({ name: controls.name.get(), producer: controls.producer.get(), type: values.type }), showStatus: (text) => {
    replaceChildren(status, h("p", {}, text));
    status.focus();
  } };
}

// --- Ajouter : un onglet par façon de faire (le dernier choisi est retenu), puis relire le brouillon

const ADD_TABS = ["search", "label", "barcode", "manual"];
const ADD_TAB_KEY = "popote.cellar.add.tab";
const ADD_ICONS = { search: "search", label: "camera", barcode: "barcode", manual: "pencil" };

export async function cellarAddView({ query, profile, toast, onLeave }) {
  const [data, settings] = await Promise.all([getCellar({ household: query.get("foyer"), day: todayIso() }), getCellarSettings()]);
  if (!data.household || data.household.access !== "write") return [h("p", { class: "card empty" }, t("error.notfound"))];
  const household = data.household;
  const back = `#/cave?foyer=${household.id}`;
  // Ordinateur : la page est large pour le formulaire ; le choix et les étapes restent à largeur de lecture.
  const box = h("div", { class: "stack stack--lg cellar-add" });
  const allowed = TYPES.filter((type) => (!household.types || household.types.includes(type)) && !data.hidden_types.includes(type));
  let scanner = null;
  // Retour du navigateur pendant la seconde étape d'un brouillon : revenir à la fiche.
  let stepBack = null;
  const onPop = () => stepBack?.();
  window.addEventListener("popstate", onPop);
  onLeave(() => {
    scanner?.stop();
    window.removeEventListener("popstate", onPop);
  });
  // « Des bouteilles » ou « Goûté ailleurs » (sans bouteille). Pas pour un accès limité à
  // certains emplacements : une fiche sans bouteille n'a pas d'emplacement, elle serait invisible.
  const canElsewhere = !household.places_limited;
  let elsewhere = canElsewhere && query.get("mode") === "ailleurs";
  // Fiche déjà dans la cave : y ajouter des bouteilles, ou y noter la dégustation.
  const known = (id) => `#/cave/${id}?${elsewhere ? "degustation" : "ajout"}=1`;
  let tab = savedTab(ADD_TAB_KEY, ADD_TABS, "search");
  // Saisie commencée dans l'onglet « À la main » : la quitter se confirme.
  let dirty = false;
  // Texte de la recherche en ligne, gardé quand la lecture d'une fiche échoue.
  let searchValue = "";

  // top : en-tête et panneau des onglets pour « À la main » ; null après une lecture (brouillon seul).
  function showDraft({ fields = {}, origin = {}, bottle = {}, barcode = null, matches = [], note = null, offer = false, alternatives = {} }, top = null) {
    scanner?.stop();
    const type = allowed.includes(fields.type) ? fields.type : allowed[0] ?? "wine";
    const form = itemForm({ mode: "new", household, places: data.places, draft: { ...fields, type }, origin, bottle, barcode, matches, toast, elsewhere, alternatives, beerStyles: data.items });
    // Après une étiquette : sa fiche peut être cherchée en ligne (photo de l'étiquette gardée).
    const siteSlot = offer ? siteOffer(form, { photo_id: fields.photo_id ?? null, origin: origin.photo ?? null }) : null;
    const save = h("button", { type: "button", class: "btn btn--primary btn--block btn--lg cellar-save" }, t(elsewhere ? "cellar.elsewhere.confirm" : "cellar.add.confirm"));
    const restart = h("button", { type: "button", class: "btn btn--ghost btn--block cellar-save", onClick: () => choose() }, t("cellar.add.restart"));
    const second = t(elsewhere ? "cellar.step.tasting" : "cellar.step.cellar");
    // Deux étapes, un seul enregistrement : la fiche, puis les bouteilles (ou la dégustation).
    const steps = (current) => h("ol", { class: "add-steps", "aria-label": t("cellar.step.label") },
      [t("cellar.step.item"), second].map((text, index) => {
        const n = index + 1;
        return h("li", { class: n === current ? "add-steps__on" : n < current ? "add-steps__done" : "", "aria-current": n === current ? "step" : null },
          h("span", { class: "add-steps__dot", "aria-hidden": "true" }, n < current ? icon("check", "icon--sm") : String(n)),
          h("span", {}, text));
      }));
    let onSecond = false;
    function first() {
      onSecond = false;
      if (top) {
        replaceChildren(top.panel, steps(1), form.node, next);
        replaceChildren(box, ...top.nodes, top.panel);
      } else {
        replaceChildren(box, steps(1), note, siteSlot, form.node, next, restart);
      }
    }
    if (top) {
      const touched = () => { dirty = true; };
      form.node.addEventListener("input", touched);
      form.node.addEventListener("change", touched);
    }
    function secondStep() {
      if (!form.check()) return;
      onSecond = true;
      const info = form.summary();
      const recap = h("section", { class: "card add-recap", "aria-label": t("cellar.step.item") },
        itemThumb(info, "cellar-thumb"),
        h("div", { class: "row__main row__main--col" },
          info.kind && h("span", { class: "muted small" }, info.kind),
          h("span", { class: "row__title" }, info.name),
          info.place && h("span", { class: "muted small" }, info.place)),
        h("button", { type: "button", class: "icon-btn", "aria-label": t("cellar.step.back"), onClick: () => history.back() }, icon("pencil")));
      replaceChildren(box, steps(2), recap, form.extra, save,
        h("button", { type: "button", class: "btn btn--ghost btn--block cellar-save", onClick: () => history.back() }, icon("chev-l"), t("cellar.step.back")));
      // Le retour du navigateur ramène à la fiche, saisie gardée.
      history.pushState({ cellarStep: 2 }, "", location.href);
      window.scrollTo(0, 0);
      box.querySelector(".add-steps")?.scrollIntoView({ block: "nearest" });
    }
    const next = h("button", { type: "button", class: "btn btn--primary btn--block btn--lg cellar-save", onClick: secondStep }, t("cellar.step.next"), icon("chev-r"));
    stepBack = () => {
      if (!onSecond) return;
      first();
      window.scrollTo(0, 0);
    };
    save.addEventListener("click", async () => {
      save.disabled = true;
      const body = await form.collect();
      if (!body) {
        save.disabled = false;
        return;
      }
      try {
        const item = await createCellarItem(body, todayIso());
        toast(t(elsewhere ? "cellar.elsewhere.added" : "cellar.added"));
        location.hash = `#/cave/${item.id}`;
      } catch (error) {
        form.showStatus(cellarErrorText(error));
        save.disabled = false;
      }
    });
    first();
    if (!top) window.scrollTo(0, 0);
  }

  async function readLabel(file) {
    replaceChildren(box, h("div", { class: "card empty", role: "status" }, icon("camera", "icon--lg"), h("p", {}, t("cellar.label.reading")), h("p", { class: "muted small" }, t("cellar.label.wait"))));
    try {
      const photo = await uploadPhoto(file);
      const result = await readCellarLabel(household.id, photo.id);
      const reader = result.reader === "house" ? t("cellar.label.reader.house") : result.service;
      const note = h("p", { class: "notice notice--success", role: "status" }, icon("check"),
        h("span", {}, t(result.fallback ? "cellar.label.read.fallback" : "cellar.label.read", { reader, seconds: Math.round(result.seconds) }), " ", t("cellar.label.check")));
      showDraft({ fields: result.fields, origin: result.origin, bottle: result.bottle, matches: result.matches, note, offer: true });
    } catch (error) {
      choose(cellarErrorText(error));
    }
  }

  async function barcodeFound(code) {
    scanner?.stop();
    replaceChildren(box, h("p", { class: "loading muted", role: "status" }, t("stock.scan.looking")));
    try {
      const result = await lookupCellarBarcode(code, household.id);
      if (result.item_id) {
        toast(t("cellar.barcode.known"));
        location.hash = known(result.item_id);
        return;
      }
      const note = !result.found && h("p", { class: "notice notice--warn", role: "status" }, icon("barcode"), h("span", {}, t(result.unavailable ? "stock.scan.unavailable" : "stock.scan.unknown")));
      showDraft({ fields: { ...(result.fields ?? {}), type: undefined }, origin: result.origin ?? {}, barcode: code, note });
    } catch (error) {
      choose(cellarErrorText(error));
    }
  }

  function barcodePanel(panel) {
    const video = h("video", { class: "scanner__video", "aria-hidden": "true" });
    const cameraStatus = h("p", { class: "scanner__status", role: "status" });
    const camera = h("div", { class: "scanner" }, video, h("div", { class: "scanner__aim", "aria-hidden": "true" }), cameraStatus);
    const input = h("input", { class: "field", id: "cb-code", inputmode: "numeric", autocomplete: "off", maxlength: "14", pattern: "[0-9]*", enterkeyhint: "search" });
    const problem = h("p", { class: "small warn-text", role: "alert" });
    const form = h("form", { class: "card stack", novalidate: true },
      h("label", { class: "label", for: "cb-code" }, t("stock.scan.code")), input, problem,
      h("button", { type: "submit", class: "btn btn--secondary btn--block" }, icon("search"), t("stock.scan.search")));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const value = input.value.replace(/\s/g, "");
      if (!validBarcode(value)) {
        problem.textContent = t("stock.error.barcode_invalid");
        return;
      }
      barcodeFound(value);
    });
    if (cameraAvailable()) {
      cameraStatus.textContent = t("stock.scan.aim");
      scanner = startScanner(video, barcodeFound);
      scanner.ready.catch(() => {
        camera.classList.add("scanner--off");
        cameraStatus.textContent = t("stock.scan.no_camera");
      });
    } else {
      camera.classList.add("scanner--off");
      cameraStatus.textContent = t("stock.scan.no_camera");
    }
    panel.append(camera, form);
    return input;
  }

  // Fiches choisies en ligne (une bouteille, un ou plusieurs sites), lues puis fusionnées.
  // `label` : photo de l'étiquette déjà prise (et sa provenance), gardée si aucune fiche n'en a.
  // `volumes` : contenances trouvées sur les sites, proposées à l'ajout des bouteilles.
  async function lookupFound(sources, label = null, volumes = []) {
    replaceChildren(box, h("p", { class: "loading muted", role: "status" }, t("cellar.lmdw.reading")));
    try {
      const result = await readLookup(household.id, sources.map((source) => source.url));
      if (result.item_id) {
        toast(t("cellar.barcode.known"));
        location.hash = known(result.item_id);
        return;
      }
      const fields = { ...result.fields }, origin = { ...result.origin };
      if (label?.photo_id && !fields.photo_id) {
        fields.photo_id = label.photo_id;
        if (label.origin) origin.photo = label.origin;
        else delete origin.photo;
      }
      const names = result.sources.map((source) => siteName(source.site)).join(", ");
      const note = h("p", { class: "notice notice--success", role: "status" }, icon("check"),
        h("span", {}, t(result.sources.length > 1 ? "cellar.lookup.read.other" : "cellar.lookup.read.one", { sites: names }), " ", t("cellar.label.check")));
      showDraft({ fields, origin, bottle: { ...result.bottle, found_volumes: volumes }, barcode: result.barcode, matches: result.matches, note, alternatives: result.alternatives });
    } catch (error) {
      if (!label) {
        tab = "search";
        searchValue = sources.length === 1 ? sources[0].url : "";
      }
      choose(cellarErrorText(error));
    }
  }

  // Sites des types de bouteilles permis dans ce foyer.
  const allowedSites = () => sitesForType("").filter((site) => allowed.some((type) => sitesForType(type).includes(site)));

  // Chercher en ligne : un nom, ou l'adresse d'une fiche collée.
  function searchPanel(panel) {
    const search = lookupSearch({ household: household.id, query: searchValue, sites: allowedSites(), onPick: (sources, volumes) => lookupFound(sources, null, volumes) });
    panel.append(h("div", { class: "card" }, search.node));
    return search;
  }

  // Photo de l'étiquette : sans « capture », le téléphone propose son menu photo
  // (prendre une photo, ou en choisir une déjà prise).
  function labelPanel(panel) {
    const photoInput = h("input", { type: "file", accept: "image/*", class: "visually-hidden", tabindex: "-1", "aria-hidden": "true" });
    photoInput.addEventListener("change", () => {
      const file = photoInput.files?.[0];
      photoInput.value = "";
      if (file) readLabel(file);
    });
    const vision = settings.vision;
    const take = h("button", { type: "button", class: "btn btn--primary btn--block btn--lg", disabled: !vision.available, onClick: () => photoInput.click() }, icon("camera"), t("cellar.add.label.take"));
    panel.append(h("section", { class: "card stack cellar-add-label", "aria-labelledby": "cellar-add-label-title" },
      h("span", { class: "module-icon module-icon--on" }, icon("camera")),
      h("h2", { class: "row__title", id: "cellar-add-label-title" }, t("cellar.add.label")),
      h("p", { class: "muted small" }, vision.available ? t(vision.remote ? "cellar.add.label.remote" : "cellar.add.label.local", { service: vision.service }) : t("cellar.add.label.off")),
      take), photoInput);
    return take;
  }

  // Après la lecture d'une étiquette : sur un bouton, chercher sa fiche sur les sites du type.
  function siteOffer(form, label) {
    const slot = h("div", {});
    const open = () => {
      const { name, producer, type } = form.identity();
      const search = lookupSearch({
        household: household.id, producer, name, type, auto: true, action: t("cellar.lmdw.search.take.short"),
        onPick: (sources, volumes) => lookupFound(sources, label, volumes),
      });
      replaceChildren(slot, h("section", { class: "card stack stack--sm", "aria-labelledby": "lmdw-offer" },
        h("h2", { class: "card-title", id: "lmdw-offer" }, t("cellar.lookup.offer")),
        search.node,
        h("button", { type: "button", class: "link-button", onClick: () => replaceChildren(slot) }, t("cellar.lmdw.offer.none"))));
    };
    replaceChildren(slot, h("button", { type: "button", class: "btn btn--soft btn--block" }, icon("search"), t("cellar.lookup.button")));
    slot.firstChild.addEventListener("click", open);
    return slot;
  }

  function modeRow() {
    return canElsewhere && segmentedChoice(
      t("cellar.add.mode"),
      [{ id: "bottles", content: t("cellar.add.mode.bottles") }, { id: "elsewhere", content: t("cellar.add.mode.elsewhere") }],
      elsewhere ? "elsewhere" : "bottles",
      async (next) => {
        if ((next === "elsewhere") === elsewhere) return;
        if (!(await leaveManual())) {
          box.querySelector(".cellar-add-mode")?.replaceChildren(modeRow());
          return;
        }
        elsewhere = next === "elsewhere";
        history.replaceState(null, "", `#/cave/ajouter?foyer=${household.id}${elsewhere ? "&mode=ailleurs" : ""}`);
        choose();
        box.querySelector(`[data-value="${next}"]`)?.focus();
      },
    );
  }

  async function leaveManual() {
    if (!dirty) return true;
    const ok = await confirmAction({ title: t("edit.discard.title"), text: t("edit.discard.text"), confirm: t("edit.discard.confirm"), danger: true });
    if (ok) dirty = false;
    return ok;
  }

  async function select(id, focus) {
    if (id === tab || !(await leaveManual())) return;
    tab = id;
    rememberTab(ADD_TAB_KEY, id);
    choose(null, focus);
  }

  // focus : vrai, le champ de l'onglet prend la main ; faux, l'onglet la garde ; absent, rien.
  function choose(problem = null, focus = null) {
    scanner?.stop();
    scanner = null;
    stepBack = null;
    dirty = false;
    const bar = topTabs({
      tabs: ADD_TABS.map((id) => ({ id, icon: ADD_ICONS[id], text: t(`cellar.add.tab.${id}`) })),
      current: tab, label: t("cellar.add"), prefix: "cellar-add-tab", panel: "cellar-add-panel", onSelect: select,
    });
    const panel = h("div", { id: "cellar-add-panel", role: "tabpanel", "aria-labelledby": `cellar-add-tab-${tab}`, class: "stack stack--lg" });
    const mode = modeRow();
    const nodes = [mode && h("div", { class: "cellar-add-mode" }, mode), bar, problem && h("p", { class: "notice notice--warn", role: "alert" }, problem)].filter(Boolean);
    replaceChildren(box, ...nodes, panel);
    let target = null;
    if (tab === "search") target = searchPanel(panel);
    else if (tab === "label") target = labelPanel(panel);
    else if (tab === "barcode") target = barcodePanel(panel);
    else {
      showDraft({}, { nodes, panel });
      target = box.querySelector("#f-name");
    }
    if (focus === true) target?.focus();
    else if (focus === false) bar.querySelector('[aria-selected="true"]')?.focus();
  }

  choose();
  return [head(t("cellar.add"), back, household.name), box];
}

// --- Modifier une fiche

export async function cellarEditView({ params, toast }) {
  const item = await getCellarItem(Number(params[0]), todayIso());
  const back = `#/cave/${item.id}`;
  if (item.household.access !== "write") return [head(itemTitle(item), back), h("p", { class: "card empty" }, t("error.notfound"))];
  const form = itemForm({ mode: "edit", household: item.household, places: item.places_list, draft: item, origin: item.provenance, toast });
  const save = h("button", { type: "button", class: "btn btn--primary btn--block btn--lg cellar-save" }, t("common.save"));
  save.addEventListener("click", async () => {
    save.disabled = true;
    const body = await form.collect();
    if (!body) {
      save.disabled = false;
      return;
    }
    if (await attempt(() => updateCellarItem(item.id, body, todayIso()), (text) => form.showStatus(text))) {
      toast(t("cellar.saved"));
      location.hash = back;
      return;
    }
    save.disabled = false;
  });
  return [head(t("cellar.edit"), back, itemTitle(item)), h("div", { class: "stack stack--lg" }, form.node, save)];
}

