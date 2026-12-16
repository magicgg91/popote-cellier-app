// Réglages › Foyers : mes foyers et les autres, un foyer, accès d'une personne.
import { ApiError, addStockLocation, api, deleteStockLocation, getStockLocations, renameStockLocation, setHouseholdAutoTranslate } from "../api.js";
import { field, submitter } from "../auth-ui.js";
import { segmentedChoice } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { confirmAction, sheet } from "../recipe-ui.js";
import { apiErrorText, attempt as attemptWith } from "../errors.js";

const errorText = (error) => apiErrorText(error, "households");
const attempt = (action, toast) => attemptWith(action, toast, errorText);

const LEVELS = ["none", "read", "write"];
const BASE = "#/reglages/foyers";

// --- Appels à l'API
const listHouseholds = () => api("/api/households");
const getHousehold = (id) => api(`/api/households/${id}`);
const createHousehold = (name) => api("/api/households", { method: "POST", body: { name } });
const renameHousehold = (id, name) => api(`/api/households/${id}`, { method: "PATCH", body: { name } });
const deleteHousehold = (id) => api(`/api/households/${id}`, { method: "DELETE" });
const askToJoin = (id) => api(`/api/households/${id}/request`, { method: "POST" });
const cancelRequest = (id) => api(`/api/households/${id}/request`, { method: "DELETE" });
const acceptRequest = (id, person, access) => api(`/api/households/${id}/requests/${person}/accept`, { method: "POST", body: { access } });
const refuseRequest = (id, person) => api(`/api/households/${id}/requests/${person}`, { method: "DELETE" });
const changeMember = (id, person, changes) => api(`/api/households/${id}/members/${person}`, { method: "PATCH", body: changes });
const removeMember = (id, person) => api(`/api/households/${id}/members/${person}`, { method: "DELETE" });
const giveOwnership = (id, person) => api(`/api/households/${id}/owner`, { method: "POST", body: { user_id: person } });

// Lance une action ; en cas de refus, un message éphémère.
function head(title, back, kicker) {
  return h(
    "header",
    { class: "page-head" },
    h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
    h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, kicker), h("h1", { class: "title" }, title)),
  );
}

const initial = (name) => (name || "?").trim().charAt(0).toUpperCase();
const avatar = (name) => h("span", { class: "avatar", "aria-hidden": "true" }, initial(name));

// Résumé d'un accès : « Stock et cave : modifier », « Cave : lire, whiskys seulement »…
function accessSummary(access) {
  if (!access) return "";
  const { stock, cellar, cellar_types: types } = access;
  if (stock === "none" && cellar === "none") return t("households.summary.none");
  const places = access.cellar_places;
  if (stock === cellar && stock !== "none" && !types && !places) return t(`households.summary.both.${stock}`);
  const parts = [];
  if (stock !== "none") parts.push(t(`households.summary.stock.${stock}`));
  if (cellar !== "none") {
    const text = t(`households.summary.cellar.${cellar}`);
    parts.push(types ? t("households.summary.only", { text, types: types.map((type) => t(`cellar.type.plural.${type}`)).join(", ") }) : text);
    if (places) parts.push(t(places.length === 1 ? "households.summary.places.one" : "households.summary.places.other", { n: places.length }));
  }
  return parts.join(" · ");
}

function roleText(member) {
  if (member.role === "owner") return t("households.role.owner");
  if (member.role === "coowner") return t("households.role.coowner");
  return accessSummary(member.access);
}

// --- Mes foyers et les autres

export async function householdsView({ toast }) {
  const box = h("div", { class: "stack stack--lg" });

  const mineRow = (household) => {
    let hint = roleText(household);
    if (household.pending_requests) hint += ` · ${t("households.pending", { count: household.pending_requests })}`;
    return h(
      "a",
      { class: "row row--link", href: `${BASE}/${household.id}` },
      h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, household.name), h("span", { class: "muted small" }, hint)),
      h("span", { class: "avatars", "aria-hidden": "true" }, household.members.slice(0, 3).map((member) => h("span", { class: "avatar avatar--xs" }, initial(member.name)))),
      icon("chev-r", "muted"),
    );
  };

  const otherRow = (household) =>
    h(
      "div",
      { class: "row" },
      h(
        "span",
        { class: "row__main row__main--col" },
        h("span", { class: "row__title" }, household.name),
        household.requested
          ? h("span", { class: "small warn-text" }, t("households.requested"))
          : h("span", { class: "muted small" }, t("households.owner", { name: household.owner ?? "?" })),
      ),
      household.requested
        ? h("button", { type: "button", class: "btn btn--ghost btn--compact", "data-focus-key": `other:${household.id}`, onClick: async () => {
            const data = await attempt(() => cancelRequest(household.id), toast);
            if (data) render(data);
          } }, t("common.cancel"))
        : h("button", { type: "button", class: "btn btn--soft btn--compact", "data-focus-key": `other:${household.id}`, onClick: async () => {
            const data = await attempt(() => askToJoin(household.id), toast);
            if (data) {
              render(data);
              toast(t("households.requested.toast"));
            }
          } }, t("households.ask")),
    );

  function render(data) {
    const focused = document.activeElement?.dataset?.focusKey;
    replaceChildren(
      box,
      h(
        "section",
        { class: "stack stack--sm", "aria-labelledby": "hh-mine" },
        h("h2", { class: "section-title", id: "hh-mine" }, t("households.mine")),
        data.mine.length ? h("div", { class: "group" }, data.mine.map(mineRow)) : h("p", { class: "card empty" }, t("households.mine.empty")),
      ),
      data.others.length > 0 &&
        h(
          "section",
          { class: "stack stack--sm", "aria-labelledby": "hh-others" },
          h("h2", { class: "section-title", id: "hh-others" }, t("households.others")),
          h("div", { class: "group" }, data.others.map(otherRow)),
        ),
      h("button", { type: "button", class: "btn btn--primary btn--block btn--lg", onClick: openCreate }, icon("plus"), t("households.create")),
    );
    if (focused) box.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }

  function openCreate() {
    const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
    const name = field("hh-new-name", t("households.name"), { maxlength: "60", required: true, autocomplete: "off" });
    const button = h("button", { type: "submit", class: "btn btn--primary btn--block" }, t("households.create.confirm"));
    const form = h("form", { class: "stack", novalidate: true }, status, name.node, button);
    const dialog = sheet(t("households.create"), form);
    submitter(form, status, button, async () => {
      const created = await createHousehold(name.input.value);
      dialog.close();
      location.hash = `${BASE}/${created.id}`;
    });
    name.input.focus();
  }

  render(await listHouseholds());
  return [head(t("households.title"), "#/reglages", t("settings.title")), box];
}

// --- Un foyer

export async function householdView({ params, profile, toast }) {
  const id = Number(params[0]);
  // Les emplacements du stock ne s'affichent que si le module Stock est actif pour la personne.
  const stockEnabled = profile.modules.some((module) => module.id === "stock" && module.enabled);
  const recipesEnabled = profile.modules.some((module) => module.id === "recipes" && module.enabled);
  const cellarEnabled = profile.modules.some((module) => module.id === "cellar" && module.enabled);
  const box = h("div", { class: "stack stack--lg" });
  let title = h("h1", { class: "title" });

  // Traduction : les nouvelles recettes et fiches du foyer traduites dans l'autre langue dès leur
  // enregistrement, avec l'IA de la personne qui enregistre (désactivé d'office).
  function translationSection(data) {
    return h("section", { class: "stack stack--sm", "aria-labelledby": "hh-translation" },
      h("h2", { class: "section-title", id: "hh-translation" }, t("households.translation")),
      h("div", { class: "group" },
        h("div", { class: "row" },
          h("span", { class: "row__main row__main--col" },
            h("span", { class: "row__title" }, t("households.translation.auto")),
            h("span", { class: "muted small" }, t("households.translation.hint"))),
          h("button", {
            type: "button",
            role: "switch",
            class: "switch",
            "aria-checked": String(Boolean(data.auto_translate)),
            "aria-label": t("households.translation.auto"),
            disabled: !data.can_manage,
            "data-focus-key": "hh-auto-translate",
            onClick: async () => {
              const saved = await attempt(() => setHouseholdAutoTranslate(id, !data.auto_translate), toast);
              if (!saved) return;
              render(saved);
              box.querySelector('[data-focus-key="hh-auto-translate"]')?.focus();
            },
          }))),
      !data.can_manage && h("p", { class: "muted small" }, t("households.translation.managers")));
  }

  // Équipement de la cuisine : sert au filtre « Seulement ce que je peux faire chez moi ».
  // Rien d'indiqué : tout est censé être là ; chaque appui enregistre aussitôt.
  function equipmentSection(data) {
    const owned = data.equipment ?? data.equipment_keys;
    const chips = data.equipment_keys.map((key) =>
      h("button", {
        type: "button",
        class: "filter-chip filter-chip--tap",
        "aria-pressed": String(owned.includes(key)),
        disabled: !data.can_manage,
        "data-focus-key": `hh-equipment:${key}`,
        onClick: async () => {
          const next = data.equipment_keys.filter((k) => (k === key ? !owned.includes(k) : owned.includes(k)));
          const saved = await attempt(() => api(`/api/households/${id}/equipment`, { method: "PUT", body: { equipment: next } }), toast);
          if (!saved) return;
          render(saved);
          document.querySelector(`[data-focus-key="hh-equipment:${key}"]`)?.focus();
        },
      }, t(`equipment.${key}`)));
    return h("section", { class: "card stack stack--sm", "aria-labelledby": "hh-equipment" },
      h("h2", { class: "card-title", id: "hh-equipment" }, t("households.equipment")),
      h("p", { class: "muted small" }, t(data.equipment == null ? "households.equipment.none" : "households.equipment.help")),
      h("div", { class: "filter-row filter-row--wrap", role: "group", "aria-labelledby": "hh-equipment" }, chips),
      !data.can_manage && h("p", { class: "muted small" }, t("households.equipment.managers")));
  }

  function render(data) {
    title.textContent = data.name;
    const meId = profile.user.id;
    const manage = data.can_manage;
    const isOwner = data.role === "owner";

    let nameForm = null;
    if (manage) {
      const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
      const name = field("hh-name", t("households.name"), { value: data.name, maxlength: "60", autocomplete: "off" });
      const save = h("button", { type: "submit", class: "btn btn--soft btn--compact align-start" }, t("common.save"));
      nameForm = h("form", { class: "card stack stack--sm", novalidate: true }, status, name.node, save);
      submitter(nameForm, status, save, async () => {
        render(await renameHousehold(id, name.input.value));
        toast(t("households.saved"));
      });
    }

    const requestCard = (request) =>
      h(
        "div",
        { class: "card stack stack--sm request-card" },
        h("div", { class: "row row--bare" }, avatar(request.name), h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, request.name), h("span", { class: "muted small" }, t("households.request.text")))),
        h(
          "div",
          { class: "row-actions" },
          h("a", { class: "btn btn--primary btn--compact", href: `${BASE}/${id}/demande/${request.id}` }, t("households.request.choose")),
          h("button", { type: "button", class: "btn btn--secondary btn--compact btn--fit", onClick: async () => {
            const ok = await confirmAction({ title: t("households.request.refuse.title", { name: request.name }), confirm: t("households.request.refuse"), danger: true });
            if (!ok) return;
            const next = await attempt(() => refuseRequest(id, request.id), toast);
            if (next) render(next);
          } }, t("households.request.refuse")),
        ),
      );

    // Une personne se règle si on gère le foyer, sauf soi-même et le propriétaire ;
    // un copropriétaire ne règle pas un autre copropriétaire.
    const editable = (member) =>
      manage && member.id !== meId && member.role !== "owner" && (isOwner || member.role !== "coowner");
    const memberRow = (member) => {
      const name = member.id === meId ? t("households.me", { name: member.name }) : member.name;
      const hint = member.role !== "member" || member.access ? roleText(member) : "";
      const content = [avatar(member.name), h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, name), hint && h("span", { class: "muted small" }, hint))];
      return editable(member)
        ? h("a", { class: "row row--link", href: `${BASE}/${id}/personnes/${member.id}` }, content, icon("chev-r", "muted"))
        : h("div", { class: "row" }, content);
    };

    replaceChildren(
      box,
      nameForm,
      data.requests.length > 0 &&
        h(
          "section",
          { class: "stack stack--sm", "aria-labelledby": "hh-requests" },
          h("h2", { class: "section-title", id: "hh-requests" }, t("households.requests", { count: data.requests.length })),
          data.requests.map(requestCard),
        ),
      h(
        "section",
        { class: "stack stack--sm", "aria-labelledby": "hh-people" },
        h("h2", { class: "section-title", id: "hh-people" }, t("households.people")),
        h("div", { class: "group" }, data.members.map(memberRow)),
      ),
      recipesEnabled && equipmentSection(data),
      (recipesEnabled || cellarEnabled) && translationSection(data),
      stockEnabled && data.access.stock === "write" && locationsSection(id, toast),
      isOwner
        ? h("button", { type: "button", class: "btn btn--danger-outline btn--block", onClick: async () => {
            const ok = await confirmAction({ title: t("households.delete.title", { name: data.name }), text: t("households.delete.text"), confirm: t("households.delete"), danger: true });
            if (!ok) return;
            if ((await attempt(() => deleteHousehold(id).then(() => true), toast))) {
              toast(t("households.deleted"));
              location.hash = BASE;
            }
          } }, t("households.delete"))
        : h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: async () => {
            const ok = await confirmAction({ title: t("households.leave.title", { name: data.name }), text: t("households.leave.text"), confirm: t("households.leave"), danger: true });
            if (!ok) return;
            if (await attempt(() => removeMember(id, meId), toast)) {
              toast(t("households.left"));
              location.hash = BASE;
            }
          } }, t("households.leave")),
    );
  }

  render(await getHousehold(id));
  const header = head("", BASE, t("households.title"));
  header.querySelector("h1").replaceWith(title);
  return [header, box];
}

// --- Emplacements du stock du foyer (module Stock)

function locationsSection(householdId, toast) {
  const box = h("div", { class: "location-chips" });
  const errorOf = (error) => {
    const code = error instanceof ApiError ? error.detail?.code : null;
    return code ? t(`stock.error.${code}`) : t("error.server");
  };

  function edit(location) {
    const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
    const name = field("loc-name", t("stock.location.name"), { value: location?.name ?? "", maxlength: "40", autocomplete: "off" });
    const save = h("button", { type: "submit", class: "btn btn--primary btn--block" }, t("common.save"));
    const form = h(
      "form",
      { class: "stack", novalidate: true },
      status, name.node, save,
      location && h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: async () => {
        const ok = await confirmAction({ title: t("stock.location.delete.title", { name: location.name }), text: t("stock.location.delete.text"), confirm: t("stock.location.delete"), danger: true });
        if (!ok) return;
        try {
          draw((await deleteStockLocation(location.id)).locations);
          dialog.close();
        } catch (error) {
          toast(errorOf(error));
        }
      } }, t("stock.location.delete")),
    );
    const dialog = sheet(location ? t("stock.location.edit", { name: location.name }) : t("stock.location.add"), form);
    submitter(form, status, save, async () => {
      try {
        const value = name.input.value;
        draw((location ? await renameStockLocation(location.id, value) : await addStockLocation(householdId, value)).locations);
        dialog.close();
      } catch (error) {
        replaceChildren(status, h("p", {}, errorOf(error)));
        status.focus();
      }
    });
    name.input.focus();
  }

  function draw(locations) {
    replaceChildren(
      box,
      locations.map((location) => h("button", { type: "button", class: "filter-chip filter-chip--tap", onClick: () => edit(location) }, location.name)),
      h("button", { type: "button", class: "filter-chip filter-chip--tap filter-chip--add", onClick: () => edit(null) }, icon("plus", "icon--sm"), t("stock.location.add")),
    );
  }

  getStockLocations(householdId).then((data) => draw(data.locations)).catch(() => replaceChildren(box, h("p", { class: "muted small" }, t("error.server"))));
  return h(
    "section",
    { class: "stack stack--sm", "aria-labelledby": "hh-locations" },
    h("h2", { class: "section-title", id: "hh-locations" }, t("stock.locations")),
    box,
  );
}

// --- Accès d'une personne (ou d'une demande à accepter)

function accessEditor(initialValue, types, places, onChange) {
  const value = {
    stock: initialValue.stock, cellar: initialValue.cellar,
    cellar_types: initialValue.cellar_types ? [...initialValue.cellar_types] : null,
    cellar_places: initialValue.cellar_places ? [...initialValue.cellar_places] : null,
  };
  const root = h("div", { class: "stack" });
  const levelItems = LEVELS.map((level) => ({ id: level, content: t(`households.level.${level}`) }));

  function draw() {
    const focused = document.activeElement?.dataset?.focusKey;
    const limited = value.cellar_types !== null;
    replaceChildren(
      root,
      h(
        "section",
        { class: "card stack stack--sm", "aria-labelledby": "acc-stock" },
        h("h2", { class: "card-title access-title", id: "acc-stock" }, icon("basket", "icon--sm"), t("module.stock")),
        segmentedChoice(t("households.access.stock"), levelItems, value.stock, (level) => {
          value.stock = level;
          changed();
        }),
      ),
      h(
        "section",
        { class: "card stack stack--sm", "aria-labelledby": "acc-cellar" },
        h("h2", { class: "card-title access-title", id: "acc-cellar" }, icon("wine", "icon--sm"), t("module.cellar")),
        segmentedChoice(t("households.access.cellar"), levelItems, value.cellar, (level) => {
          value.cellar = level;
          changed();
        }),
        value.cellar !== "none" && [
          segmentedChoice(
            t("households.scope"),
            [
              { id: "all", content: t("households.scope.all") },
              { id: "some", content: t("households.scope.some") },
            ],
            limited ? "some" : "all",
            (scope) => {
              value.cellar_types = scope === "all" ? null : value.cellar_types ?? [];
              changed();
            },
          ),
          limited &&
            h(
              "div",
              { class: "filter-row filter-row--wrap", role: "group", "aria-label": t("households.scope.types") },
              types.map((type) =>
                h("button", {
                  type: "button",
                  class: "filter-chip filter-chip--tap",
                  "aria-pressed": String(value.cellar_types.includes(type)),
                  "data-focus-key": `type:${type}`,
                  onClick: () => {
                    const list = value.cellar_types;
                    value.cellar_types = list.includes(type) ? list.filter((x) => x !== type) : [...list, type];
                    changed();
                  },
                }, t(`cellar.type.${type}`)),
              ),
            ),
          limited && value.cellar_types.length === 0 && h("p", { class: "small warn-text", role: "status" }, t("households.scope.empty")),
          // Emplacements : toute la cave, ou seulement certains (le bar du salon, pas la cave du sous-sol).
          places.length > 0 && [
            h("p", { class: "label" }, t("households.places")),
            segmentedChoice(
              t("households.places"),
              [
                { id: "all", content: t("households.places.all") },
                { id: "some", content: t("households.places.some") },
              ],
              value.cellar_places !== null ? "some" : "all",
              (scope) => {
                value.cellar_places = scope === "all" ? null : value.cellar_places ?? [];
                changed();
              },
            ),
            value.cellar_places !== null &&
              h("div", { class: "filter-row filter-row--wrap", role: "group", "aria-label": t("households.places.list") },
                places.map((place) =>
                  h("button", {
                    type: "button",
                    class: "filter-chip filter-chip--tap",
                    "aria-pressed": String(value.cellar_places.includes(place.id)),
                    "data-focus-key": `place:${place.id}`,
                    onClick: () => {
                      const list = value.cellar_places;
                      value.cellar_places = list.includes(place.id) ? list.filter((x) => x !== place.id) : [...list, place.id];
                      changed();
                    },
                  }, `${place.room} › ${place.name}`))),
            value.cellar_places !== null && h("p", { class: "muted small" }, t(value.cellar_places.length ? "households.places.hint" : "households.places.empty")),
          ],
        ],
      ),
    );
    if (focused) root.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }

  function changed() {
    draw();
    onChange(valid());
  }
  const valid = () =>
    !(value.cellar !== "none" && ((value.cellar_types && value.cellar_types.length === 0) || (value.cellar_places && value.cellar_places.length === 0)));

  draw();
  return {
    node: root,
    value: () => ({
      stock: value.stock, cellar: value.cellar,
      cellar_types: value.cellar === "none" ? null : value.cellar_types,
      cellar_places: value.cellar === "none" ? null : value.cellar_places,
    }),
    valid,
  };
}

export async function memberAccessView({ params, toast }) {
  const [id, person] = params.map(Number);
  const box = h("div", { class: "stack stack--lg" });
  let data = await getHousehold(id);
  const member = () => data.members.find((m) => m.id === person);
  if (!data.can_manage || !member()) return [head(t("households.title"), `${BASE}/${id}`, ""), h("p", { class: "card empty" }, t("error.notfound"))];
  const isOwner = data.role === "owner";

  function render() {
    const current = member();
    if (!current) {
      location.hash = `${BASE}/${id}`;
      return;
    }
    const coowner = current.role === "coowner";
    let editor = null;
    const save = h("button", { type: "button", class: "btn btn--primary btn--block btn--lg", onClick: async () => {
      const next = await attempt(() => changeMember(id, person, { access: editor.value() }), toast);
      if (next) {
        toast(t("households.saved"));
        location.hash = `${BASE}/${id}`;
      }
    } }, t("common.save"));
    if (!coowner) editor = accessEditor(current.access, data.cellar_types, data.cellar_places ?? [], (ok) => (save.disabled = !ok));

    replaceChildren(
      box,
      editor?.node,
      isOwner &&
        h(
          "div",
          { class: "group" },
          h(
            "div",
            { class: "row" },
            h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("households.role.coowner")), h("span", { class: "muted small" }, t("households.coowner.hint"))),
            h("button", {
              type: "button",
              role: "switch",
              class: "switch",
              "aria-checked": String(coowner),
              "aria-label": t("households.role.coowner"),
              "data-focus-key": "coowner",
              onClick: async () => {
                const next = await attempt(() => changeMember(id, person, { coowner: !coowner }), toast);
                if (next) {
                  data = next;
                  render();
                  box.querySelector('[data-focus-key="coowner"]')?.focus();
                }
              },
            }),
          ),
          h("button", { type: "button", class: "row row--link row--button", onClick: async () => {
            const ok = await confirmAction({ title: t("households.give.title", { name: current.name }), text: t("households.give.text", { name: current.name }), confirm: t("households.give.confirm") });
            if (!ok) return;
            if (await attempt(() => giveOwnership(id, person), toast)) {
              toast(t("households.given", { name: current.name }));
              location.hash = `${BASE}/${id}`;
            }
          } }, h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("households.give", { name: current.name })), h("span", { class: "muted small" }, t("households.give.hint"))), icon("chev-r", "muted")),
        ),
      editor && save,
      h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: async () => {
        const ok = await confirmAction({ title: t("households.remove.title", { name: current.name }), text: t("households.remove.text"), confirm: t("households.remove.confirm"), danger: true });
        if (!ok) return;
        if (await attempt(() => removeMember(id, person), toast)) {
          toast(t("households.removed", { name: current.name }));
          location.hash = `${BASE}/${id}`;
        }
      } }, t("households.remove", { name: current.name })),
    );
  }

  render();
  return [head(t("households.access.title", { name: member().name }), `${BASE}/${id}`, data.name), box];
}

export async function requestAccessView({ params, toast }) {
  const [id, person] = params.map(Number);
  const data = await getHousehold(id);
  const request = data.requests.find((r) => r.id === person);
  if (!request) return [head(t("households.title"), `${BASE}/${id}`, ""), h("p", { class: "card empty" }, t("error.notfound"))];
  const accept = h("button", { type: "button", class: "btn btn--primary btn--block btn--lg" }, t("households.request.accept", { name: request.name }));
  const editor = accessEditor({ stock: "none", cellar: "none", cellar_types: null, cellar_places: null }, data.cellar_types, data.cellar_places ?? [], (ok) => (accept.disabled = !ok));
  accept.addEventListener("click", async () => {
    if (await attempt(() => acceptRequest(id, person, editor.value()), toast)) {
      toast(t("households.request.accepted", { name: request.name }));
      location.hash = `${BASE}/${id}`;
    }
  });
  return [
    head(t("households.access.title", { name: request.name }), `${BASE}/${id}`, data.name),
    h("div", { class: "stack stack--lg" }, editor.node, accept),
  ];
}
