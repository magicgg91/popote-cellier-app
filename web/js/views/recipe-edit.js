// Création, modification, variante et relecture d'une recette importée.
import { ApiError, createRecipe, getRecipe, parseIngredients, updateRecipe, uploadPhoto } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { selectBox } from "../components.js";
import { languageField } from "../translation.js";
import { getLocale, t } from "../i18n.js";
import { clearDraft, loadDraft, sourceLabel } from "./import.js";
import { addTabs, rememberAddTab } from "./recipe-add.js";
import { formatMinutes, isKnownUnit, parseQuantity, quantityInput, scaleIngredient, unitLabel } from "../quantities.js";
import { confirmAction, loadMeta, recipePhoto, sheet } from "../recipe-ui.js";
import { moveItem, reorderHandle } from "../reorder.js";

const UNIT_KEYS = ["g", "kg", "ml", "cl", "dl", "l", "oz", "lb", "floz", "tsp", "tbsp", "cup", "glass", "pinch", "dash", "drop", "knob", "handful", "clove", "slice", "bunch", "sprig", "leaf", "can", "jar", "sachet", "packet", "cube", "stick"];

const emptyItem = () => ({ qty: "", unit: "", text: "" });
const emptyStep = () => ({ text: "", photo_id: null, timer_minutes: null });

// Recette de l'API → état du formulaire (textes tels qu'affichés dans les champs).
function toForm(recipe, factor = 1) {
  const groups = [];
  for (const ingredient of recipe.ingredients) {
    const source = factor === 1 ? ingredient : { ...ingredient, ...scaleIngredient(ingredient, factor) };
    const item = {
      qty: quantityInput(source.quantity, source.quantity_max),
      unit: isKnownUnit(source.unit) ? unitLabel(source.unit) : source.unit,
      text: ingredient.note ? `${ingredient.name}, ${ingredient.note}` : ingredient.name,
    };
    // Ligne importée à vérifier : on garde le texte lu sur la page.
    if (ingredient.doubt) item.raw = ingredient.raw;
    const last = groups.at(-1);
    if (last && last.name === ingredient.group) last.items.push(item);
    else groups.push({ name: ingredient.group, items: [item] });
  }
  return {
    title: recipe.title,
    servings: String(recipe.servings),
    category: recipe.category ?? "",
    prep: recipe.prep_minutes ?? "",
    cook: recipe.cook_minutes ?? "",
    rest: recipe.rest_minutes ?? "",
    source: recipe.source,
    photo_id: recipe.photo_id,
    tags: [...recipe.tags],
    equipment: [...(recipe.equipment ?? [])],
    lang: recipe.lang ?? "",
    groups: groups.length ? groups : [{ name: "", items: [emptyItem()] }],
    steps: recipe.steps.length ? recipe.steps.map((s) => ({ ...emptyStep(), text: s.text, photo_id: s.photo_id ?? null, timer_minutes: s.timer_minutes ?? null })) : [emptyStep()],
  };
}

// Valeur comparable de chaque champ suivi par la provenance (mêmes noms que l'API).
function tracked(form) {
  return {
    title: form.title,
    servings: form.servings,
    category: form.category,
    prep_minutes: String(form.prep),
    cook_minutes: String(form.cook),
    rest_minutes: String(form.rest),
    source: form.source,
    photo: form.photo_id,
    tags: JSON.stringify(form.tags),
    equipment: JSON.stringify([...form.equipment].sort()),
    ingredients: JSON.stringify(form.groups.map((g) => [g.name, g.items.map((i) => [i.qty, i.unit, i.text])])),
    steps: JSON.stringify(form.steps.map((s) => [s.text, s.timer_minutes])),
  };
}

// Brouillon d'import → forme d'une recette de l'API.
function draftRecipe(draft) {
  return { ...draft, servings: draft.servings ?? 4, tags: draft.tags ?? [], equipment: draft.equipment ?? [], photo_id: draft.photo_id ?? null, source: draft.source ?? "" };
}

function blankForm() {
  return {
    title: "",
    servings: "4",
    category: "",
    prep: "",
    cook: "",
    rest: "",
    source: "",
    photo_id: null,
    tags: [],
    equipment: [],
    lang: "",
    groups: [{ name: "", items: [emptyItem()] }],
    steps: [emptyStep()],
  };
}

// État du formulaire → corps de requête, avec la liste des erreurs (champ et message).
function toPayload(form) {
  const errors = [];
  const integer = (value, key, { min = 0, max = 100000, required = false } = {}) => {
    const text = String(value).trim();
    if (!text) {
      if (required) errors.push({ key, message: t("edit.error.required") });
      return null;
    }
    const n = Number(text);
    if (!Number.isInteger(n) || n < min || n > max) {
      errors.push({ key, message: t("edit.error.number", { min, max }) });
      return null;
    }
    return n;
  };
  if (!form.title.trim()) errors.push({ key: "title", message: t("edit.error.title") });
  const payload = {
    title: form.title.trim(),
    servings: integer(form.servings, "servings", { min: 1, max: 100, required: true }),
    category: form.category || null,
    prep_minutes: integer(form.prep, "prep"),
    cook_minutes: integer(form.cook, "cook"),
    rest_minutes: integer(form.rest, "rest"),
    source: form.source.trim(),
    photo_id: form.photo_id,
    tags: form.tags,
    equipment: form.equipment,
    // Pas encore choisie : le serveur la déduit du texte.
    lang: form.lang || null,
    ingredients: [],
    steps: [],
  };
  form.groups.forEach((group, g) => {
    group.items.forEach((item, i) => {
      const text = item.text.trim();
      if (!text && !item.qty.trim()) return;
      const quantity = parseQuantity(item.qty);
      if (!quantity) errors.push({ key: `qty:${g}:${i}`, message: t("edit.error.quantity", { value: item.qty }) });
      if (!text) errors.push({ key: `name:${g}:${i}`, message: t("edit.error.ingredient") });
      if (!quantity || !text) return;
      const comma = text.indexOf(",");
      payload.ingredients.push({
        group: group.name.trim(),
        ...quantity,
        unit: item.unit.trim(),
        name: (comma >= 0 ? text.slice(0, comma) : text).trim(),
        note: comma >= 0 ? text.slice(comma + 1).trim() : "",
      });
    });
  });
  for (const step of form.steps) {
    if (step.text.trim()) payload.steps.push({ text: step.text.trim(), photo_id: step.photo_id, timer_minutes: step.timer_minutes });
  }
  return { payload, errors };
}

export async function recipeEditView({ mode, params, query, state, toast, onLeave }) {
  const meta = await loadMeta({ refresh: true });
  const id = params[0] ? Number(params[0]) : null;
  let original = null;
  let draft = null;
  let form;
  if (mode === "import") {
    draft = loadDraft();
    if (!draft) {
      location.replace("#/importer");
      return [];
    }
    form = toForm(draftRecipe(draft));
  } else if (id) {
    original = await getRecipe(id);
    const servings = Number(query.get("personnes")) || original.servings;
    form = toForm(original, mode === "variant" ? servings / original.servings : 1);
    if (mode === "variant") {
      form.title = t("edit.variant.name", { title: original.title });
      form.servings = String(servings);
    }
  } else {
    form = blankForm();
  }
  const initial = JSON.stringify(form);
  const initialTracked = tracked(form);
  let busy = false;

  // --- Provenance : pastille près de chaque champ importé.
  const origin = draft?.provenance ?? original?.provenance ?? {};
  const needsCheck = (entry) => entry.method === "derived" || entry.confidence === "low";
  const badge = (field) => {
    const entry = origin[field];
    if (field === "servings" && draft?.warnings?.includes("servings")) return h("span", { class: "badge badge--warn" }, t("import.badge.check"));
    if (!entry) return null;
    // « Lu sur la photo » ou « Lu dans le PDF » (un PDF lu sans service l'est comme un texte).
    const pdf = (entry.source ?? draft?.provenance_source) === "pdf";
    const read = pdf && (entry.method === "read" || entry.method === "text") ? "read.pdf" : entry.method === "read" ? "read.photo" : entry.method;
    // Ajouté par un assistant IA (porte MCP) : « Ajouté par Claude ».
    if (entry.source?.startsWith("assistant:")) return h("span", { class: "badge badge--success" }, t("import.badge.assistant", { name: entry.source.slice(10) }));
    const key = entry.method === "derived" ? "derived" : entry.confidence === "low" ? "check" : read;
    const title = entry.source ? t("import.badge.from", { source: sourceLabel(entry.source) }) : null;
    return h("span", { class: `badge ${needsCheck(entry) ? "badge--warn" : "badge--success"}`, title }, t(`import.badge.${key}`));
  };

  // --- Petits constructeurs de champs liés à l'état.
  const field = (key, props, onValue) => {
    const input = h(props.tag ?? "input", { class: "field", id: `f-${key}`, "data-key": key, ...props, tag: null });
    if (props.tag === "textarea") input.value = props.value ?? "";
    input.addEventListener("input", () => onValue(input.value));
    return input;
  };
  // Une pastille pour les trois durées : la moins sûre l'emporte.
  const timesBadge = () => {
    const fields = ["prep_minutes", "cook_minutes", "rest_minutes"].filter((f) => origin[f]);
    return badge(fields.find((f) => needsCheck(origin[f])) ?? fields[0]);
  };
  const labelled = (key, label, input, field) =>
    h("div", { class: "form-row" }, h("div", { class: "label-row" }, h("label", { class: "label", for: `f-${key}` }, label), field && badge(field)), input);

  // --- Photo principale.
  const photoBox = h("div");
  const pickFile = (onFile) => {
    const input = h("input", { type: "file", accept: "image/*", hidden: true });
    input.addEventListener("change", () => input.files[0] && onFile(input.files[0]));
    document.body.append(input);
    input.click();
    setTimeout(() => input.remove(), 60_000);
  };
  async function upload(file, onDone, statusElement) {
    statusElement?.replaceChildren(t("edit.photo.sending"));
    try {
      const photo = await uploadPhoto(file);
      onDone(photo.id);
    } catch (error) {
      toast(error instanceof ApiError && [413, 415].includes(error.status) ? t("edit.photo.invalid") : t("error.save"));
      onDone(undefined);
    }
  }
  const setMainPhoto = (file, statusElement) =>
    upload(file, (photoId) => {
      if (photoId) form.photo_id = photoId;
      drawPhoto();
    }, statusElement);
  function drawPhoto() {
    if (!form.photo_id) {
      const label = h("span", {}, t("edit.photo.add"));
      const button = h("button", { type: "button", class: "photo-drop" }, icon("camera", "icon--lg"), label, h("span", { class: "small wide-only" }, t("edit.photo.drop")));
      button.addEventListener("click", () => pickFile((file) => setMainPhoto(file, label)));
      replaceChildren(photoBox, button);
      return;
    }
    replaceChildren(
      photoBox,
      h(
        "div",
        { class: "photo-preview" },
        recipePhoto(form.photo_id, { size: "full", className: "photo-preview__img" }),
        h(
          "div",
          { class: "row-actions" },
          h("button", {
            type: "button",
            class: "btn btn--secondary",
            onClick: () => pickFile((file) => upload(file, (photoId) => {
              if (photoId) form.photo_id = photoId;
              drawPhoto();
            })),
          }, icon("camera", "icon--sm"), t("edit.photo.change")),
          h("button", { type: "button", class: "btn btn--ghost", onClick: () => { form.photo_id = null; drawPhoto(); } }, t("edit.photo.remove")),
        ),
      ),
    );
  }
  drawPhoto();

  // Sur ordinateur : glisser une image sur la zone de la photo, ou la coller (Ctrl + V).
  const imageIn = (files) => [...(files ?? [])].find((file) => file.type.startsWith("image/"));
  photoBox.addEventListener("dragover", (event) => {
    if (!event.dataTransfer?.types.includes("Files")) return;
    event.preventDefault();
    photoBox.classList.add("photo-box--over");
  });
  photoBox.addEventListener("dragleave", () => photoBox.classList.remove("photo-box--over"));
  photoBox.addEventListener("drop", (event) => {
    event.preventDefault();
    photoBox.classList.remove("photo-box--over");
    const file = imageIn(event.dataTransfer?.files);
    if (file) setMainPhoto(file, photoBox.querySelector(".photo-drop span"));
  });
  // Une image seule dans le presse-papiers ; un texte collé (même illustré) reste un texte.
  const onPaste = (event) => {
    const data = event.clipboardData;
    const file = imageIn(data?.files);
    if (!file || data.types.includes("text/plain")) return;
    event.preventDefault();
    setMainPhoto(file, photoBox.querySelector(".photo-drop span"));
  };
  document.addEventListener("paste", onPaste);
  onLeave(() => document.removeEventListener("paste", onPaste));

  // --- Étiquettes.
  const tagsBox = h("div", { class: "chips chips--wrap" });
  const tagList = h("datalist", { id: "tag-list" }, meta.tags.map(({ tag }) => h("option", { value: tag })));
  function drawTags(focusInput = false) {
    const input = h("input", { class: "field field--chip", list: "tag-list", placeholder: t("edit.tags.placeholder"), "aria-label": t("edit.tags.new"), maxlength: "40", enterkeyhint: "done" });
    const add = () => {
      const value = input.value.trim().replace(/\s+/g, " ");
      if (value && !form.tags.some((tag) => tag.toLowerCase() === value.toLowerCase())) form.tags.push(value);
      drawTags(true);
    };
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === ",") {
        event.preventDefault();
        add();
      }
    });
    input.addEventListener("change", () => input.value.trim() && add());
    replaceChildren(
      tagsBox,
      form.tags.map((tag, index) =>
        h(
          "span",
          { class: "tag" },
          tag,
          h("button", {
            type: "button",
            class: "tag__remove",
            "aria-label": t("edit.tags.remove", { tag }),
            onClick: () => {
              form.tags.splice(index, 1);
              drawTags(true);
            },
          }, icon("close", "icon--xs")),
        ),
      ),
      input,
    );
    if (focusInput) input.focus();
  }
  drawTags();

  // --- Équipement : une pastille par appareil ; ce qui a été deviné à l'import est en pointillé
  // tant que la personne n'y a pas touché.
  const guessed = origin.equipment?.method === "derived";
  const equipmentHint = guessed ? h("p", { class: "muted small" }, t("edit.equipment.derived")) : null;
  const equipmentBox = h(
    "div",
    { class: "filter-row filter-row--wrap", role: "group", "aria-labelledby": "e-equipment" },
    meta.equipment.map((key) => {
      const chip = h("button", {
        type: "button",
        class: `filter-chip filter-chip--tap${guessed ? " filter-chip--derived" : ""}`,
        "aria-pressed": String(form.equipment.includes(key)),
        "data-focus-key": `equipment:${key}`,
        onClick: () => {
          const on = !form.equipment.includes(key);
          form.equipment = meta.equipment.filter((k) => (k === key ? on : form.equipment.includes(k)));
          chip.setAttribute("aria-pressed", String(on));
          equipmentBox.querySelectorAll(".filter-chip--derived").forEach((c) => c.classList.remove("filter-chip--derived"));
          equipmentHint?.remove();
        },
      }, t(`equipment.${key}`));
      return chip;
    }),
  );

  // --- Ingrédients, par groupes.
  const ingredientsBox = h("div", { class: "stack stack--sm" });
  const addIngredientButton = h("button", { type: "button", class: "btn btn--soft btn--compact", onClick: () => addIngredient() }, icon("plus", "icon--sm"), t("edit.ingredient.add"));
  // Déplacements annoncés aux lecteurs d'écran ; consigne de la poignée lue avec elle.
  const moveStatus = h("p", { class: "visually-hidden", "aria-live": "polite" });
  const moveHelp = h("p", { class: "visually-hidden", id: "edit-move-help" }, t("edit.move.help"));
  const announce = (message) => (moveStatus.textContent = message);
  const unitList = h("datalist", { id: "unit-list" }, UNIT_KEYS.filter(isKnownUnit).map((key) => h("option", { value: unitLabel(key) })));
  // Chaque ligne d'ingrédient se déplace par sa poignée, d'un groupe à l'autre au besoin.
  const itemOf = new Map();
  function drawIngredients(focus) {
    itemOf.clear();
    const several = form.groups.length > 1;
    const total = form.groups.reduce((n, group) => n + group.items.length, 0);
    addIngredientButton.hidden = several;
    replaceChildren(
      ingredientsBox,
      form.groups.map((group, g) => [
        h("input", {
          class: "field field--group",
          value: group.name,
          placeholder: t("edit.group.placeholder"),
          "aria-label": t("edit.group.name"),
          onInput: (event) => (group.name = event.target.value),
        }),
        h(
          "div",
          { class: "ingredient-rows" },
          group.items.map((item, i) => {
            const label = item.text || t("edit.ingredient.this");
            const row = h(
              "div",
              { class: item.raw ? "ingredient-row ingredient-row--doubt" : "ingredient-row" },
              total > 1
                ? reorderHandle({
                    rows: () => [...ingredientsBox.querySelectorAll(".ingredient-item")],
                    label: t("edit.ingredient.move", { name: label }),
                    describedBy: "edit-move-help",
                    focusKey: `move-ing:${g}:${i}`,
                    onStep: (delta) => stepIngredient(item, delta),
                    onDrop: () => dropIngredient(item),
                  })
                : h("span", { class: "reorder-handle reorder-handle--none", "aria-hidden": "true" }),
              h("input", { class: "field", value: item.qty, inputmode: "decimal", "aria-label": t("edit.ingredient.qty"), "data-key": `qty:${g}:${i}`, onInput: (e) => (item.qty = e.target.value) }),
              h("input", { class: "field", value: item.unit, list: "unit-list", "aria-label": t("edit.ingredient.unit"), onInput: (e) => (item.unit = e.target.value) }),
              h("input", { class: "field", value: item.text, placeholder: t("edit.ingredient.placeholder"), "aria-label": t("edit.ingredient.name"), "data-key": `name:${g}:${i}`, onInput: (e) => (item.text = e.target.value) }),
              h("button", {
                type: "button",
                class: "icon-btn icon-btn--flat",
                "aria-label": t("edit.ingredient.remove", { name: label }),
                onClick: () => {
                  group.items.splice(i, 1);
                  if (!group.items.length && form.groups.length > 1) form.groups.splice(g, 1);
                  else if (!group.items.length) group.items.push(emptyItem());
                  drawIngredients();
                },
              }, icon("trash", "icon--sm")),
            );
            // Texte d'origine utile seulement s'il diffère de ce qui a été lu.
            const same = item.raw && item.raw.trim().toLowerCase() === `${item.qty} ${item.unit} ${item.text}`.trim().replace(/\s+/g, " ").toLowerCase();
            const wrapper = h(
              "div",
              { class: "ingredient-item", "data-reorder-row": "" },
              row,
              item.raw && h("p", { class: "ingredient-raw" }, same ? t("import.noquantity") : t("import.raw", { text: item.raw })),
            );
            itemOf.set(wrapper, item);
            return wrapper;
          }),
        ),
        several &&
          h("button", {
            type: "button",
            class: "btn btn--soft btn--compact align-start",
            "aria-label": group.name.trim() ? t("edit.ingredient.add.named", { group: group.name.trim() }) : t("edit.ingredient.add.nth", { n: g + 1 }),
            onClick: () => addIngredient(g),
          }, icon("plus", "icon--sm"), t("edit.ingredient.add")),
      ]),
    );
    if (focus) ingredientsBox.querySelector(`[data-key="${focus}"], [data-focus-key="${focus}"]`)?.focus();
  }

  // Un groupe vidé par un déplacement disparaît, comme quand on supprime son dernier ingrédient.
  function pruneGroups() {
    const kept = form.groups.filter((group) => group.items.length);
    form.groups.splice(0, form.groups.length, ...(kept.length ? kept : [{ name: "", items: [emptyItem()] }]));
  }
  function announceIngredient(item) {
    const group = form.groups.find((entry) => entry.items.includes(item));
    const values = { name: item.text || t("edit.ingredient.this"), position: group.items.indexOf(item) + 1, total: group.items.length };
    announce(group.name.trim() && form.groups.length > 1 ? t("edit.ingredient.moved.group", { ...values, group: group.name.trim() }) : t("edit.ingredient.moved", values));
  }
  function focusKeyOf(item) {
    const g = form.groups.findIndex((entry) => entry.items.includes(item));
    return `move-ing:${g}:${form.groups[g].items.indexOf(item)}`;
  }
  // Flèches : on passe d'un ingrédient à l'autre ; au bord d'un groupe, on entre dans le groupe voisin.
  function stepIngredient(item, delta) {
    const g = form.groups.findIndex((entry) => entry.items.includes(item));
    const items = form.groups[g].items;
    const i = items.indexOf(item);
    let moved = moveItem(items, i, i + delta);
    if (!moved && form.groups[g + delta]) {
      items.splice(i, 1);
      if (delta < 0) form.groups[g - 1].items.push(item);
      else form.groups[g + 1].items.unshift(item);
      moved = true;
    }
    if (!moved) return;
    pruneGroups();
    announceIngredient(item);
    drawIngredients(focusKeyOf(item));
  }
  // Fin d'un glisser : l'ordre et les groupes se lisent dans la page.
  function dropIngredient(item) {
    for (const [g, box] of [...ingredientsBox.querySelectorAll(".ingredient-rows")].entries()) {
      form.groups[g].items = [...box.children].map((element) => itemOf.get(element)).filter(Boolean);
    }
    pruneGroups();
    announceIngredient(item);
    drawIngredients();
  }

  function addIngredient(g = form.groups.length - 1) {
    form.groups[g].items.push(emptyItem());
    drawIngredients(`qty:${g}:${form.groups[g].items.length - 1}`);
  }
  drawIngredients();
  function addGroup() {
    form.groups.push({ name: "", items: [emptyItem()] });
    drawIngredients();
    ingredientsBox.querySelectorAll(".field--group")[form.groups.length - 1]?.focus();
  }
  function pasteList() {
    const area = h("textarea", { class: "field", rows: "8", "aria-label": t("edit.paste.label"), placeholder: t("edit.paste.placeholder") });
    const dialog = sheet(
      t("edit.paste.title"),
      h("p", { class: "muted small" }, t("edit.paste.help")),
      area,
      h(
        "div",
        { class: "sheet__actions" },
        h("button", { type: "button", class: "btn btn--secondary", onClick: () => dialog.close() }, t("common.cancel")),
        h("button", {
          type: "button",
          class: "btn btn--primary",
          onClick: async () => {
            let items;
            try {
              ({ items } = await parseIngredients(area.value));
            } catch {
              toast(t("error.server"));
              return;
            }
            // Retire la dernière ligne vide, puis range chaque ingrédient dans son groupe.
            const last = form.groups.at(-1);
            if (last.items.length && !last.items.at(-1).text && !last.items.at(-1).qty) last.items.pop();
            for (const item of items) {
              const row = {
                qty: quantityInput(item.quantity, item.quantity_max),
                unit: isKnownUnit(item.unit) ? unitLabel(item.unit) : item.unit,
                text: item.note ? `${item.name}, ${item.note}` : item.name,
              };
              let group = item.group ? form.groups.find((g) => g.name === item.group) : form.groups.at(-1);
              if (!group) {
                group = { name: item.group, items: [] };
                form.groups.push(group);
              }
              group.items.push(row);
            }
            form.groups = form.groups.filter((g) => g.items.length || g.name);
            if (!form.groups.length) form.groups.push({ name: "", items: [emptyItem()] });
            form.groups.forEach((g) => g.items.length || g.items.push(emptyItem()));
            dialog.close();
            drawIngredients();
            toast(t(items.length === 1 ? "edit.paste.done.one" : "edit.paste.done.other", { n: items.length }));
          },
        }, t("edit.paste.add")),
      ),
    );
    area.focus();
  }

  // --- Étapes.
  const stepsBox = h("ol", { class: "stack" });
  function drawSteps(focus) {
    replaceChildren(
      stepsBox,
      form.steps.map((step, index) => {
        const number = index + 1;
        const status = h("span", { class: "muted small", "aria-live": "polite" });
        const area = h("textarea", { class: "field", rows: "3", "aria-label": t("edit.step.label", { n: number }), "data-key": `step:${index}` });
        area.value = step.text;
        area.addEventListener("input", () => (step.text = area.value));
        const timer = step.timer_minutes
          ? h("button", { type: "button", class: "chip chip--accent chip--btn", "aria-label": t("edit.step.timer.remove", { time: formatMinutes(step.timer_minutes) }), onClick: () => { step.timer_minutes = null; drawSteps(); } }, icon("clock", "icon--xs"), formatMinutes(step.timer_minutes), icon("close", "icon--xs"))
          : h("button", {
              type: "button",
              class: "btn-small",
              onClick: (event) => {
                const input = h("input", { class: "field field--small", type: "number", min: "1", max: "1440", inputmode: "numeric", "aria-label": t("edit.step.timer.minutes") });
                const done = () => {
                  const n = Number(input.value);
                  step.timer_minutes = Number.isInteger(n) && n >= 1 && n <= 1440 ? n : null;
                  drawSteps();
                };
                input.addEventListener("keydown", (e) => e.key === "Enter" && (e.preventDefault(), done()));
                input.addEventListener("blur", done);
                event.currentTarget.replaceWith(h("span", { class: "inline-input" }, input, h("span", { class: "muted small" }, t("edit.step.timer.unit"))));
                input.focus();
              },
            }, icon("clock", "icon--xs"), t("edit.step.timer"));
        const photo = step.photo_id
          ? h("span", { class: "step-photo" }, recipePhoto(step.photo_id, { className: "step-photo__img" }), h("button", { type: "button", class: "btn-small", "aria-label": t("edit.step.photo.remove", { n: number }), onClick: () => { step.photo_id = null; drawSteps(); } }, icon("close", "icon--xs")))
          : h("button", {
              type: "button",
              class: "btn-small",
              onClick: () => pickFile((file) => upload(file, (photoId) => {
                if (photoId) step.photo_id = photoId;
                drawSteps();
              }, status)),
            }, icon("camera", "icon--xs"), t("edit.step.photo"));
        const row = h(
          "li",
          { class: "edit-step", "data-reorder-row": "" },
          h(
            "div",
            { class: "edit-step__side" },
            h("span", { class: "step__num", "aria-hidden": "true" }, String(number)),
            form.steps.length > 1 &&
              reorderHandle({
                rows: () => [...stepsBox.children],
                label: t("edit.step.move", { n: number }),
                describedBy: "edit-move-help",
                focusKey: `move-step:${index}`,
                onStep: (delta) => moveStep(index, index + delta, true),
                onDrop: () => moveStep(index, [...stepsBox.children].indexOf(row)),
              }),
          ),
          h(
            "div",
            { class: "edit-step__body" },
            area,
            h(
              "div",
              { class: "edit-step__tools" },
              photo,
              timer,
              status,
              h("span", { class: "spacer" }),
              form.steps.length > 1 &&
                h("button", {
                  type: "button",
                  class: "icon-btn icon-btn--flat",
                  "aria-label": t("edit.step.remove", { n: number }),
                  onClick: () => {
                    form.steps.splice(index, 1);
                    drawSteps();
                  },
                }, icon("trash", "icon--sm")),
            ),
          ),
        );
        return row;
      }),
    );
    if (focus) stepsBox.querySelector(`[data-key="${focus}"], [data-focus-key="${focus}"]`)?.focus();
  }
  // Une étape déplacée garde sa photo et son minuteur ; les numéros sont recalculés.
  function moveStep(from, to, keyboard = false) {
    if (moveItem(form.steps, from, to)) announce(t("edit.step.moved", { position: to + 1, total: form.steps.length }));
    drawSteps(keyboard ? `move-step:${Math.max(0, Math.min(to, form.steps.length - 1))}` : undefined);
  }
  drawSteps();

  // --- Enregistrement.
  const errorBox = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
  const view = h("div", { class: "edit" });
  const leave = (target) => {
    window.removeEventListener("beforeunload", guard);
    if (state.previousPath === target.replace(/^#\//, "")) history.back();
    else location.replace(target);
  };
  const guard = (event) => {
    if (JSON.stringify(form) !== initial) event.preventDefault();
  };
  window.addEventListener("beforeunload", guard);
  window.addEventListener("hashchange", () => window.removeEventListener("beforeunload", guard), { once: true });

  async function save({ asVersion = false } = {}) {
    if (busy) return;
    for (const element of view.querySelectorAll("[aria-invalid]")) element.removeAttribute("aria-invalid");
    const { payload, errors } = toPayload(form);
    if (errors.length) {
      replaceChildren(errorBox, h("p", { class: "strong" }, t("edit.error.summary")), h("ul", {}, errors.map((e) => h("li", {}, e.message))));
      for (const error of errors) view.querySelector(`[data-key="${CSS.escape(error.key)}"]`)?.setAttribute("aria-invalid", "true");
      (view.querySelector("[aria-invalid]") ?? errorBox).focus();
      errorBox.scrollIntoView({ block: "center" });
      return;
    }
    replaceChildren(errorBox);
    busy = true;
    try {
      let saved;
      if (mode === "import") {
        // Seuls les champs laissés tels qu'ils ont été lus gardent leur provenance.
        const now = tracked(form);
        const fields = Object.fromEntries(Object.entries(draft.provenance).filter(([field]) => now[field] === initialTracked[field]));
        // Valeurs nutritionnelles lues sur la page : gardées telles quelles (leur provenance suit).
        saved = await createRecipe({ ...payload, parent_id: null, nutrition: draft.nutrition ?? undefined, provenance: { source: draft.provenance_source, fields } });
        clearDraft();
      } else if (mode === "edit" && !asVersion) saved = await updateRecipe(id, payload);
      else saved = await createRecipe({ ...payload, parent_id: mode === "new" ? null : id });
      toast(t(mode === "edit" && !asVersion ? "edit.saved" : "edit.created"));
      leave(`#/recettes/${saved.id}`);
    } catch (error) {
      const detail = error instanceof ApiError && error.status === 422 ? t("edit.error.invalid") : t("error.save");
      replaceChildren(errorBox, h("p", {}, detail));
      errorBox.focus();
    } finally {
      busy = false;
    }
  }

  // « Ajouter une recette » : un autre onglet mène à la page Importer ; une saisie commencée est confirmée.
  async function switchTab(tab) {
    if (tab === "manual") return;
    if (JSON.stringify(form) !== initial) {
      const ok = await confirmAction({ title: t("edit.discard.title"), text: t("edit.discard.text"), confirm: t("edit.discard.confirm"), danger: true });
      if (!ok) return;
    }
    rememberAddTab(tab);
    window.removeEventListener("beforeunload", guard);
    location.replace("#/importer");
  }

  async function cancel() {
    if (mode === "import") {
      const ok = await confirmAction({ title: t("import.discard.title"), text: t("import.discard.text"), confirm: t("import.discard.confirm"), danger: true });
      if (!ok) return;
      clearDraft();
      leave("#/importer");
      return;
    }
    if (JSON.stringify(form) !== initial) {
      const ok = await confirmAction({ title: t("edit.discard.title"), text: t("edit.discard.text"), confirm: t("edit.discard.confirm"), danger: true });
      if (!ok) return;
    }
    leave(id ? `#/recettes/${id}` : "#/recettes");
  }

  // Bandeau de relecture : d'où vient la recette, ce qu'il faut vérifier.
  function reviewNotices() {
    if (mode !== "import") return null;
    const doubts = form.groups.flatMap((g) => g.items).filter((i) => i.raw).length;
    const fields = Object.values(draft.provenance).filter(needsCheck).length + (draft.warnings.includes("servings") ? 1 : 0);
    const points = doubts + fields;
    const read = readFrom(draft.origin);
    const check = points ? t(points === 1 ? "import.review.check.one" : "import.review.check.other", { n: points }) : t("import.review.ok");
    return [
      h("div", { class: `notice ${points ? "notice--warn" : "notice--success"}`, role: "status" }, icon(points ? "clock" : "check", "icon--sm"), h("p", {}, h("span", { class: "strong" }, read), " ", check)),
      draft.duplicate &&
        h(
          "div",
          { class: "notice notice--warn" },
          icon("copy", "icon--sm"),
          h("p", {}, t("import.review.duplicate", { title: draft.duplicate.title }), " ", h("a", { href: `#/recettes/${draft.duplicate.id}` }, t("import.review.duplicate.open"))),
        ),
      draft.warnings.includes("photo") && h("p", { class: "muted small" }, t("import.review.photo")),
      draft.warnings.includes("pages_cut") && h("p", { class: "muted small" }, t("import.review.pages_cut", { n: draft.origin.pages })),
    ];
  }

  // « Recette lue sur 2 photos. Par le modèle de la maison. »
  function readFrom(from) {
    if (from.kind === "url") return t("import.review.site", { site: from.site });
    if (from.kind !== "photo" && from.kind !== "pdf") return t("import.review.text");
    const where = from.kind === "pdf" ? t("import.review.pdf") : t(from.pages === 1 ? "import.review.photos.one" : "import.review.photos.other", { n: from.pages });
    if (!from.reader) return where;
    const by = from.reader === "house" ? t("import.review.by.house") : t(from.fallback ? "import.review.by.fallback" : "import.review.by.mine", { service: from.service });
    return `${where} ${by}`;
  }

  // En modification : rappel de l'import d'origine.
  function importedNote() {
    if (mode !== "edit") return null;
    const dates = Object.values(origin).map((entry) => entry.imported_at).sort();
    if (!dates.length) return null;
    const date = new Intl.DateTimeFormat(getLocale(), { day: "numeric", month: "long", year: "numeric" }).format(new Date(dates[0]));
    const source = sourceLabel(Object.values(origin)[0].source);
    return h("p", { class: "muted small" }, t("edit.imported", { source, date }));
  }

  // Ctrl + Entrée (ou Cmd + Entrée) enregistre depuis n'importe quel champ.
  view.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !(event.ctrlKey || event.metaKey)) return;
    event.preventDefault();
    save();
  });

  const heading = t(`edit.title.${mode}`);
  const saveHint = h("span", { class: "muted small wide-only" }, t("edit.save.shortcut"));
  // Ajout d'une recette (onglet « À la main ») : même en-tête que les autres onglets, flèche de retour ;
  // sur téléphone, « Enregistrer » reste en bas du formulaire.
  const asPage = mode === "new";
  const saveButton = h("button", { type: "button", class: `btn btn--primary btn--compact${asPage ? " wide-only" : ""}`, onClick: () => save() }, t("common.save"));
  view.classList.toggle("edit", !asPage);
  replaceChildren(
    view,
    asPage
      ? h(
          "header",
          { class: "page-head" },
          h("button", { type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("import.back"), onClick: cancel }, icon("chev-l")),
          h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, t("nav.recipes")), h("h1", { class: "title" }, heading)),
          saveHint,
          saveButton,
        )
      : h(
          "header",
          { class: "edit-head" },
          h("button", { type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("common.cancel"), onClick: cancel }, icon("close")),
          h("h1", { class: "edit-head__title" }, heading),
          saveHint,
          saveButton,
        ),
    h(
      "form",
      { class: `stack stack--lg edit-form${asPage ? " edit-form--page" : ""}`, novalidate: true, onSubmit: (event) => { event.preventDefault(); save(); } },
      errorBox,
      reviewNotices(),
      importedNote(),
      mode === "new" && addTabs("manual", switchTab, { panel: null }),
      // Sur ordinateur, deux colonnes : informations à gauche, ingrédients et étapes à droite.
      h(
        "div",
        { class: "stack stack--lg edit-form__info" },
        photoBox,
        labelled("title", t("edit.title"), field("title", { value: form.title, maxlength: "200", autocomplete: "off" }, (v) => (form.title = v)), "title"),
        h(
          "div",
          { class: "grid-2" },
          labelled("servings", t("edit.servings"), field("servings", { value: form.servings, inputmode: "numeric" }, (v) => (form.servings = v)), "servings"),
          labelled(
            "category",
            t("edit.category"),
            (() => {
              const select = h("select", { class: "field", id: "f-category" }, h("option", { value: "" }, t("edit.category.none")), meta.categories.map((c) => h("option", { value: c, selected: form.category === c }, t(`category.${c}`))));
              select.addEventListener("change", () => (form.category = select.value));
              return selectBox(select);
            })(),
            "category",
          ),
        ),
        h(
          "fieldset",
          { class: "fieldset" },
          h("legend", { class: "label-row" }, h("span", { class: "label" }, t("edit.times")), timesBadge()),
          h(
            "div",
            { class: "grid-3" },
            ["prep", "cook", "rest"].map((k) =>
              h("label", { class: "small muted" }, t(`recipe.time.${k}`), field(k, { value: String(form[k]), inputmode: "numeric" }, (v) => (form[k] = v))),
            ),
          ),
        ),
        h("div", { class: "form-row" }, h("p", { class: "label" }, t("edit.tags")), tagsBox, tagList),
        h(
          "div",
          { class: "form-row stack stack--xs" },
          h("div", { class: "label-row" }, h("span", { class: "label", id: "e-equipment" }, t("edit.equipment")), badge("equipment")),
          equipmentBox,
          equipmentHint,
        ),
        labelled("source", t("edit.source"), field("source", { value: form.source, maxlength: "500", placeholder: t("edit.source.placeholder"), autocomplete: "off" }, (v) => (form.source = v)), "source"),
        languageField(form.lang, (code) => (form.lang = code)),
      ),
      h(
        "div",
        { class: "stack stack--lg edit-form__content" },
        h(
          "section",
          { class: "card stack stack--sm", "aria-labelledby": "e-ingredients" },
          h("div", { class: "card-head" }, h("h2", { class: "card-title", id: "e-ingredients" }, t("recipe.ingredients")), badge("ingredients")),
          h("p", { class: "muted small" }, t("edit.ingredients.help")),
          ingredientsBox,
          unitList,
          moveStatus,
          moveHelp,
          h(
            "div",
            { class: "row-actions row-actions--wrap" },
            addIngredientButton,
            h("button", { type: "button", class: "btn btn--secondary btn--compact", onClick: addGroup }, t("edit.group.add")),
            h("button", { type: "button", class: "btn btn--secondary btn--compact", onClick: pasteList }, t("edit.paste.title")),
          ),
        ),
        h(
          "section",
          { class: "card stack stack--sm", "aria-labelledby": "e-steps" },
          h("div", { class: "card-head" }, h("h2", { class: "card-title", id: "e-steps" }, t("recipe.steps")), badge("steps")),
          stepsBox,
          h("button", {
            type: "button",
            class: "btn btn--soft btn--compact align-start",
            onClick: () => {
              form.steps.push(emptyStep());
              drawSteps(`step:${form.steps.length - 1}`);
            },
          }, icon("plus", "icon--sm"), t("edit.step.add")),
        ),
        h(
          "div",
          { class: "stack stack--sm" },
          h("button", { type: "submit", class: "btn btn--primary btn--block btn--lg" }, t("common.save")),
          mode === "edit" && h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => save({ asVersion: true }) }, icon("copy", "icon--sm"), t("edit.save.version")),
        ),
      ),
    ),
  );
  return view;
}
