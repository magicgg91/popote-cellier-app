// Cave › Importer un tableur : un CSV ou un classeur Excel, en trois étapes (fichier, colonnes,
// vérification). Le serveur lit le fichier sans le garder ; rien n'est écrit avant « Importer ».
import { getCellar, importCellar, previewCellarImport, readCellarFile } from "../api.js";
import { attempt, placeText } from "../cellar-ui.js";
import { segmentedChoice, selectBox } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";
import { head, noHousehold } from "./cellar-common.js";

const FIELDS = [
  "name", "producer", "vintage", "type", "color", "country", "region", "appellation", "grapes", "abv",
  "quantity", "volume", "price", "purchased_on", "purchased_at", "drink_from", "drink_until", "rating", "comment", "barcode",
];
const TYPES = ["wine", "beer", "whisky", "rum", "gin", "other_spirit"];
const ACCEPT = ".csv,.tsv,.txt,.xlsx,text/csv,text/plain,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

export async function cellarImportView({ query, toast, profile, rerender }) {
  const data = await getCellar({ household: query.get("foyer") || undefined });
  const back = "#/reglages/modules/cave";
  const top = () => head(t("cellar.import.title"), back, t("module.cellar"));
  if (!data.household) return [top(), noHousehold(data, profile, toast, rerender)];
  const household = data.household;
  if (household.access !== "write") return [top(), h("p", { class: "card empty" }, t("cellar.import.read_only"))];

  const box = h("div", { class: "stack stack--lg" });
  const state = {
    step: 1,
    file: null,
    read: null,
    mapping: {},
    place: data.places[0]?.id ?? null,
    type: TYPES.find((type) => !household.types || household.types.includes(type)) || "wine",
    preview: null,
    excluded: new Set(),
    busy: false,
    // Import fait : la fin propose de compléter les fiches créées.
    result: null,
  };

  const steps = () => h(
    "ol",
    { class: "import-steps", "aria-label": t("cellar.import.steps") },
    ["file", "columns", "check"].map((key, index) => {
      const n = index + 1;
      return h(
        "li",
        { class: state.result || n < state.step ? "is-done" : n === state.step ? "is-current" : "", "aria-current": n === state.step && !state.result ? "step" : null },
        h("span", { class: "import-steps__n", "aria-hidden": "true" }, state.result || n < state.step ? icon("check", "icon--xs") : String(n)),
        t(`cellar.import.step.${key}`),
      );
    }),
  );

  const payload = (extra = {}) => ({
    household_id: household.id,
    rows: state.read.rows,
    lines: state.read.lines,
    mapping: state.mapping,
    default_type: state.type,
    place_id: state.place,
    ...extra,
  });

  function busyButton(label, action, { primary = true } = {}) {
    return h("button", {
      type: "button", class: `btn ${primary ? "btn--primary btn--lg" : "btn--secondary"} btn--block`, disabled: state.busy,
      onClick: async () => {
        state.busy = true;
        draw();
        try {
          await action();
        } finally {
          state.busy = false;
          draw();
        }
      },
    }, label);
  }

  // --- 1. Fichier, emplacement, type par défaut

  const input = h("input", { type: "file", accept: ACCEPT, class: "visually-hidden", tabindex: "-1", "aria-hidden": "true" });
  input.addEventListener("change", async () => {
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    state.busy = true;
    draw();
    const read = await attempt(() => readCellarFile(file), toast);
    state.busy = false;
    if (read) {
      state.file = file.name;
      state.read = read;
      state.mapping = { ...read.mapping };
      state.preview = null;
      state.excluded = new Set();
    }
    draw();
  });

  function fileStep() {
    const placeSelect = h(
      "select",
      { class: "field", id: "imp-place", onChange: (event) => (state.place = event.target.value ? Number(event.target.value) : null) },
      !household.places_limited && h("option", { value: "" }, t("cellar.place.none")),
      data.places.map((place) => h("option", { value: String(place.id) }, placeText(place))),
    );
    placeSelect.value = state.place == null ? "" : String(state.place);
    const allowed = TYPES.filter((type) => !household.types || household.types.includes(type));
    const typeRow = segmentedChoice(
      t("cellar.import.default_type"),
      allowed.map((type) => ({ id: type, content: t(`cellar.type.short.${type}`) })),
      state.type,
      (type) => {
        state.type = type;
        draw();
      },
    );
    typeRow.classList.add("segmented--compact");
    return [
      h("p", { class: "muted" }, t("cellar.import.intro")),
      state.read
        ? h("div", { class: "group" }, h("div", { class: "row" },
          h("span", { class: "module-icon module-icon--on" }, icon("import")),
          h("span", { class: "row__main row__main--col" },
            h("span", { class: "row__title" }, state.file),
            h("span", { class: "muted small" }, tn("cellar.import.file.size", state.read.rows.length, { rows: state.read.rows.length, columns: state.read.columns.length }))),
          h("button", { type: "button", class: "btn btn--ghost btn--fit", disabled: state.busy, onClick: () => input.click() }, t("cellar.import.file.change"))))
        : h("button", { type: "button", class: "btn btn--secondary btn--block", disabled: state.busy, onClick: () => input.click() },
          icon("import"), t(state.busy ? "cellar.import.file.reading" : "cellar.import.file.choose")),
      input,
      h("section", { class: "stack stack--sm", "aria-labelledby": "imp-place-title" },
        h("h2", { class: "section-title", id: "imp-place-title" }, h("label", { for: "imp-place" }, t("cellar.import.place"))),
        data.places.length || !household.places_limited ? selectBox(placeSelect) : h("p", { class: "notice notice--warn" }, t("cellar.import.no_place")),
        h("p", { class: "muted small section-help" }, t("cellar.import.place.help"))),
      h("section", { class: "stack stack--sm", "aria-labelledby": "imp-type-title" },
        h("h2", { class: "section-title", id: "imp-type-title" }, t("cellar.import.default_type")),
        typeRow,
        h("p", { class: "muted small section-help" }, t("cellar.import.default_type.help"))),
      h("button", {
        type: "button", class: "btn btn--primary btn--lg btn--block", disabled: !state.read || state.busy,
        onClick: () => {
          state.step = 2;
          draw();
        },
      }, t("common.continue")),
    ];
  }

  // --- 2. Colonnes : pour chaque champ de Popote, la colonne du fichier (variante A)

  const example = (index) => {
    if (index == null) return "";
    const found = state.read.rows.find((row) => row[index]);
    return found ? found[index] : "";
  };

  function columnsStep() {
    const known = FIELDS.filter((field) => state.mapping[field] != null).length;
    const rows = FIELDS.map((field) => {
      const id = `imp-col-${field}`;
      const select = h(
        "select",
        {
          class: "field field--small import-col", id,
          onChange: (event) => {
            state.mapping[field] = event.target.value === "" ? null : Number(event.target.value);
            state.preview = null;
            draw();
          },
        },
        h("option", { value: "" }, t("cellar.import.column.none")),
        state.read.columns.map((title, index) => h("option", { value: String(index) }, title)),
      );
      select.value = state.mapping[field] == null ? "" : String(state.mapping[field]);
      const sample = example(state.mapping[field]);
      return h(
        "div",
        { class: state.mapping[field] == null ? "row row--off" : "row" },
        h("span", { class: "row__main row__main--col" },
          h("label", { class: "row__title", for: id }, t(`cellar.import.field.${field}`), field === "name" && " *"),
          sample && h("span", { class: "muted small import-sample" }, t("cellar.import.example", { value: sample }))),
        selectBox(select),
      );
    });
    return [
      h("p", { class: "muted" }, t("cellar.import.columns.intro", { known, total: state.read.columns.length })),
      h("div", { class: "group" }, rows),
      state.mapping.name == null && h("p", { class: "notice notice--warn", role: "status" }, t("cellar.import.name_required")),
      busyButton(t("common.continue"), async () => {
        if (state.mapping.name == null) return;
        const preview = await attempt(() => previewCellarImport(payload()), toast);
        if (preview) {
          state.preview = preview;
          state.excluded = new Set();
          state.step = 3;
        }
      }),
      h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: () => {
        state.step = 1;
        draw();
      } }, t("common.back")),
    ];
  }

  // --- 3. Vérifier, puis importer

  function entryRow(entry) {
    const id = `imp-entry-${entry.key}`;
    const box = h("input", { type: "checkbox", id });
    box.checked = !state.excluded.has(entry.key);
    box.addEventListener("change", () => {
      if (box.checked) state.excluded.delete(entry.key);
      else state.excluded.add(entry.key);
      draw();
    });
    const line = [entry.producer, entry.vintage, entry.type !== "wine" && (entry.subtype || t(`cellar.type.short.${entry.type}`))].filter(Boolean).join(" · ");
    return h(
      "label",
      { class: "row import-entry", for: id },
      box,
      h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, entry.name), line && h("span", { class: "muted small" }, line)),
      h("span", { class: "muted" }, t(entry.existing_id ? "cellar.import.more_bottles" : "cellar.import.bottles", { n: entry.count })),
    );
  }

  function checkStep() {
    const preview = state.preview;
    const kept = preview.entries.filter((entry) => !state.excluded.has(entry.key));
    const items = kept.filter((entry) => !entry.existing_id).length;
    const bottles = kept.reduce((sum, entry) => sum + entry.count, 0);
    const existing = preview.entries.filter((entry) => entry.existing_id);
    const fresh = preview.entries.filter((entry) => !entry.existing_id);
    const place = data.places.find((p) => p.id === state.place);
    const skipped = {};
    for (const skip of preview.skipped) (skipped[skip.reason] ||= []).push(skip.line);
    const lines = (numbers) => (numbers.length > 8 ? `${numbers.slice(0, 8).join(", ")}…` : numbers.join(", "));
    const section = (key, entries, help) => entries.length > 0 && h(
      "section",
      { class: "stack stack--sm", "aria-labelledby": `imp-${key}` },
      h("h2", { class: "section-title", id: `imp-${key}` }, t(`cellar.import.${key}`, { n: entries.length })),
      help && h("p", { class: "muted small section-help" }, help),
      h("div", { class: "group" }, entries.map(entryRow)),
    );
    return [
      h("div", { class: "card stack stack--sm" },
        h("p", { class: "import-total" }, t("cellar.import.total", { items: tn("cellar.import.items", items, { n: items }), bottles: tn("cellar.import.bottle_count", bottles, { n: bottles }) })),
        h("p", { class: "muted" }, t("cellar.import.into", { place: placeText(place) }))),
      Object.entries(skipped).map(([reason, numbers]) => h("p", { class: "notice notice--warn" },
        tn(`cellar.import.skip.${reason}`, numbers.length, { n: numbers.length, lines: lines(numbers) }))),
      preview.notes.map((note) => h("p", { class: "notice" }, tn(`cellar.import.note.${note.code}`, note.count, { n: note.count }))),
      section("existing", existing, t("cellar.import.existing.help")),
      section("new", fresh, null),
      busyButton(tn("cellar.import.run", bottles, { n: bottles }), async () => {
        if (!kept.length) return;
        const result = await attempt(() => importCellar(payload({ exclude: [...state.excluded] })), toast);
        if (result) {
          state.result = result;
          draw();
        }
      }),
      h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: () => {
        state.step = 2;
        draw();
      } }, t("common.back")),
    ];
  }

  // Fin : ce qui a été importé, puis compléter les fiches créées (sans photo ni description).
  function doneStep() {
    const { items, bottles } = state.result;
    const cave = `#/cave?foyer=${household.id}`;
    return [
      h("section", { class: "card stack stack--sm" },
        h("h2", { class: "card-title import-done" }, icon("check"), t("cellar.import.finished")),
        h("p", { role: "status" }, t("cellar.import.done", { items: tn("cellar.import.items", items, { n: items }), bottles: tn("cellar.import.bottle_count", bottles, { n: bottles }) }))),
      items > 0 && h("section", { class: "card stack stack--sm" },
        h("h2", { class: "card-title" }, t("cellar.todo.title")),
        h("p", {}, tn("cellar.import.complete.text", items, { n: items })),
        h("a", { class: "btn btn--primary btn--block", href: `#/cave/completer?foyer=${household.id}` }, icon("search"), tn("cellar.import.complete.action", items, { n: items })),
        h("p", { class: "muted small" }, t("cellar.import.complete.later"))),
      h("a", { class: items > 0 ? "btn btn--secondary btn--block" : "btn btn--primary btn--block", href: cave }, t("cellar.todo.back")),
    ];
  }

  let shownStep = state.step;
  function draw() {
    const body = state.result ? doneStep() : state.step === 1 ? fileStep() : state.step === 2 ? columnsStep() : checkStep();
    replaceChildren(box, steps(), ...body);
    // Nouvelle étape : on repart du haut de la page.
    if (state.step !== shownStep || state.result) {
      shownStep = state.step;
      window.scrollTo(0, 0);
    }
  }
  draw();
  return [top(), box];
}
