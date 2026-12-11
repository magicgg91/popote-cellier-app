// Repas partagés : un onglet de Recettes (ou une entrée de la barre sans ce module).
// Les hôtes (le foyer qui organise) créent le repas, partagent un seul lien d'invitation et
// voient les réponses. Les comptes d'autres foyers, invités par leur nom, répondent ici.
// Le nom affiché pour une réponse est toujours celui tapé par la personne.
import {
  addMealGuest,
  answerMeal,
  ApiError,
  createSharedMeal,
  deleteSharedMeal,
  getMealAccounts,
  getSharedMeal,
  getSharedMeals,
  removeMealGuest,
  removeMealResponse,
  updateSharedMeal,
  withdrawMealAnswer,
} from "../api.js";
import { fold, pickerField, segmentedChoice, selectBox } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { getLocale, t, tn } from "../i18n.js";
import { confirmAction, sheet, todayIso } from "../recipe-ui.js";
import { recipeTabs } from "../recipe-tabs.js";
import { shareControls } from "../share.js";
import { bringSection, missingList, needsEditor } from "./meal-bring.js";

const STATUSES = ["yes", "maybe", "no"];
const PEOPLE_MAX = 20;
const enabled = (profile, id) => profile.modules.some((module) => module.id === id && module.enabled);
const cap = (text) => text.charAt(0).toLocaleUpperCase() + text.slice(1);
const dateOf = (day) => new Date(`${day}T12:00:00`);

function errorText(error) {
  if (error instanceof TypeError) return t("offline.unavailable");
  const code = error instanceof ApiError ? error.detail?.code : null;
  const key = `meals.error.${code}`;
  return code && t(key) !== key ? t(key) : t("error.server");
}

async function attempt(action, toast) {
  try {
    return await action();
  } catch (error) {
    toast(errorText(error));
    return null;
  }
}

// « Samedi 19 décembre, 19 h 30 » (l'heure est facultative).
export function mealWhen(meal, month = "long") {
  const date = cap(new Intl.DateTimeFormat(getLocale(), { weekday: "long", day: "numeric", month }).format(dateOf(meal.day)));
  if (!meal.time) return date;
  const [hours, minutes] = meal.time.split(":");
  const time = minutes === "00" ? t("public.meal.time.hour", { h: Number(hours) }) : t("public.meal.time", { h: Number(hours), m: minutes });
  return t("public.meal.date.time", { date, time });
}

// « 6 viennent (9 pers.) · 1 peut-être », ou « pas encore de réponse ».
function countsText(counts) {
  const parts = [];
  if (counts.yes) parts.push(tn("meals.count.people", counts.yes_people, { n: counts.yes_people }));
  if (counts.maybe) parts.push(t("meals.count.maybe", { n: counts.maybe }));
  return parts.length ? parts.join(" · ") : t("meals.count.none");
}

function peopleText(response) {
  return tn("meals.people", response.people, { n: response.people });
}

function head(back, kicker, title, ...actions) {
  return h(
    "header",
    { class: "page-head" },
    h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
    h("div", { class: "page-head__text" }, kicker && h("p", { class: "muted small" }, kicker), h("h1", { class: "title" }, title)),
    ...actions,
  );
}

// --- La liste : à venir, puis les repas passés repliés.

function mealRow(meal) {
  const date = dateOf(meal.day);
  const month = new Intl.DateTimeFormat(getLocale(), { month: "short" }).format(date).replace(".", "");
  const where = [mealWhen(meal, "short"), meal.place].filter(Boolean).join(" · ");
  let state;
  if (meal.cancelled) state = h("span", { class: "badge badge--danger" }, t("meals.cancelled.badge"));
  else if (meal.role === "guest") {
    const mine = meal.my_response;
    state = h("span", { class: mine ? "muted small" : "small accent-text strong" },
      t("meals.list.invited", { name: meal.host_name }), " · ",
      mine ? (mine.status === "no" ? t("meals.list.mine.no") : t(`meals.list.mine.${mine.status}`, { n: mine.people })) : t("meals.list.answer"));
  } else {
    // Les hôtes voient ce qui manque encore, tant que le repas est à venir.
    const missing = !meal.past && meal.missing?.length ? t("meals.list.missing", { list: missingList(meal.missing) }) : "";
    state = h("span", { class: "muted small" }, [countsText(meal.counts), missing].filter(Boolean).join(" · "));
  }
  return h("a", { class: "row row--link meal-row", href: `#/repas/${meal.id}`, "data-focus-key": `meal:${meal.id}` },
    h("span", { class: `meal-date${meal.past ? " meal-date--past" : ""}`, "aria-hidden": "true" },
      h("span", { class: "meal-date__day" }, String(date.getDate())), h("span", { class: "meal-date__month" }, month)),
    h("span", { class: "row__main row__main--col" },
      h("span", { class: "row__title" }, meal.title),
      h("span", { class: "muted small" }, where),
      state),
    icon("chev-r", "muted"));
}

export async function mealsView({ profile, toast }) {
  const data = await getSharedMeals(todayIso());
  const withRecipes = enabled(profile, "recipes");
  const content = h("div", { class: "stack stack--lg" });
  const canCreate = data.households.length > 0;
  const past = fold("meals-past", "history", t("meals.past"));
  past.state.textContent = tn("meals.past.count", data.past.length, { n: data.past.length });
  past.body.append(h("div", { class: "group" }, data.past.map(mealRow)));
  replaceChildren(
    content,
    canCreate && h("a", { class: "btn btn--primary btn--block btn--lg", href: "#/repas/nouveau", "data-focus-key": "meal-new" }, icon("plus"), t("meals.new")),
    h("section", { class: "stack stack--sm" },
      h("h2", { class: "section-title" }, t("meals.upcoming")),
      data.upcoming.length
        ? h("div", { class: "group" }, data.upcoming.map(mealRow))
        : h("div", { class: "card empty" }, icon("users", "icon--lg"), h("p", {}, t("meals.upcoming.none")))),
    data.past.length > 0 && h("div", { class: "group" }, past.element),
    // Sans foyer, on peut être invité mais pas inviter.
    !canCreate && h("p", { class: "muted small center" }, t("meals.no.household"), " ", h("a", { href: "#/reglages/foyers" }, t("households.title"))),
  );
  return [
    h("header", { class: "page-head" }, h("h1", { class: "title page-head__text" }, t(withRecipes ? "recipes.title" : "meals.title"))),
    recipeTabs(profile, "meals"),
    content,
  ];
}

// --- Créer ou modifier un repas.

export async function mealEditView({ profile, params, mode, toast }) {
  const editing = mode === "edit";
  const today = todayIso();
  const meal = editing ? await getSharedMeal(params[0], today) : null;
  const households = editing ? [] : (await getSharedMeals(today)).households;
  if (editing && (meal.role !== "host" || meal.archived)) {
    location.hash = `#/repas/${meal.id}`;
    return [];
  }
  const back = editing ? `#/repas/${meal.id}` : "#/repas";
  const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
  const field = (id, label, element, help) => h("div", { class: "form-row" },
    h("label", { class: "label", for: id }, label), element, help && h("p", { class: "muted small", id: `${id}-help` }, help));
  const household = h("select", { class: "field", id: "meal-household" }, households.map((home) => h("option", { value: home.id }, home.name)));
  const title = h("input", { class: "field", id: "meal-title", maxlength: "100", autocomplete: "off", required: true, value: meal?.title ?? "", placeholder: t("meals.field.title.example") });
  const day = h("input", { class: "field", id: "meal-day", type: "date", required: true, value: meal?.day ?? "", min: editing ? null : today });
  const time = h("input", { class: "field", id: "meal-time", type: "time", value: meal?.time ?? "" });
  const place = h("input", { class: "field", id: "meal-place", maxlength: "100", autocomplete: "off", value: meal?.place ?? "", placeholder: t("meals.field.place.example") });
  const note = h("textarea", { class: "field", id: "meal-note", maxlength: "500", rows: "3" });
  note.value = meal?.note ?? "";
  const host = h("input", { class: "field", id: "meal-host", maxlength: "60", autocomplete: "off", required: true, value: meal?.host_name ?? profile.user.name ?? "", "aria-describedby": "meal-host-help" });
  let showResponses = meal?.show_responses ?? true;
  const showSwitch = h("button", {
    type: "button", role: "switch", class: "switch", "aria-checked": String(showResponses), "aria-labelledby": "meal-show-label", "aria-describedby": "meal-show-help",
    onClick: () => {
      showResponses = !showResponses;
      showSwitch.setAttribute("aria-checked", String(showResponses));
    },
  });
  const save = h("button", { type: "submit", class: "btn btn--primary btn--block btn--lg" }, t(editing ? "common.save" : "meals.create"));
  const needs = needsEditor(meal?.needs);

  async function cancelOrRestore() {
    const cancelling = !meal.cancelled;
    if (cancelling) {
      const ok = await confirmAction({ title: t("meals.cancel.title"), text: t("meals.cancel.text"), confirm: t("meals.cancel.confirm"), danger: true });
      if (!ok) return;
    }
    const done = await attempt(() => updateSharedMeal(meal.id, { cancelled: cancelling }, today), toast);
    if (!done) return;
    toast(t(cancelling ? "meals.cancelled" : "meals.restored"));
    location.hash = `#/repas/${meal.id}`;
  }

  async function remove() {
    const ok = await confirmAction({ title: t("meals.delete.title"), text: t("meals.delete.text"), confirm: t("meals.delete.confirm"), danger: true });
    if (!ok) return;
    try {
      await deleteSharedMeal(meal.id);
    } catch (error) {
      toast(errorText(error));
      return;
    }
    toast(t("meals.deleted"));
    location.hash = "#/repas";
  }

  const form = h(
    "form",
    { class: "stack", novalidate: true },
    status,
    households.length > 1 && field("meal-household", t("meals.field.household"), selectBox(household)),
    field("meal-title", t("meals.field.title"), title),
    h("div", { class: "grid-2" }, field("meal-day", t("meals.field.day"), pickerField(day)), field("meal-time", t("meals.field.time"), pickerField(time))),
    field("meal-place", t("meals.field.place"), place),
    field("meal-note", t("meals.field.note"), note),
    field("meal-host", t("meals.field.host"), host, t("meals.field.host.help")),
    h("div", { class: "group" }, h("div", { class: "row" },
      h("span", { class: "row__main row__main--col" },
        h("span", { class: "row__title", id: "meal-show-label" }, t("meals.field.show")),
        h("span", { class: "muted small", id: "meal-show-help" }, t("meals.field.show.help"))),
      showSwitch)),
    h("section", { class: "stack stack--sm", "aria-labelledby": "meal-needs-title" },
      h("h2", { class: "section-title", id: "meal-needs-title" }, t("meals.needs.title")),
      h("p", { class: "muted small" }, t("meals.needs.help")),
      needs.element),
    save,
    editing && h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: cancelOrRestore }, t(meal.cancelled ? "meals.restore" : "meals.cancel")),
    editing && h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: remove }, icon("trash"), t("meals.delete")),
  );

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    replaceChildren(status);
    const missing = [];
    if (!title.value.trim()) missing.push(t("meals.field.title"));
    if (!day.value) missing.push(t("meals.field.day"));
    if (!host.value.trim()) missing.push(t("meals.field.host"));
    if (missing.length) {
      replaceChildren(status, h("p", {}, t("meals.form.missing", { fields: missing.join(", ") })));
      status.focus();
      return;
    }
    const body = {
      title: title.value.trim(), day: day.value, time: time.value, place: place.value.trim(),
      note: note.value.trim(), host_name: host.value.trim(), show_responses: showResponses, needs: needs.value(),
    };
    save.disabled = true;
    try {
      const saved = editing
        ? await updateSharedMeal(meal.id, body, today)
        : await createSharedMeal({ ...body, household_id: Number(household.value || households[0]?.id) }, today);
      toast(t(editing ? "meals.saved" : "meals.created"));
      location.hash = `#/repas/${saved.id}`;
    } catch (error) {
      save.disabled = false;
      replaceChildren(status, h("p", {}, errorText(error)));
      status.focus();
    }
  });

  return [head(back, editing ? meal.title : t("meals.title"), t(editing ? "meals.edit" : "meals.new")), form];
}

// --- Un repas : inviter et voir les réponses (hôtes), ou répondre (compte invité).

export async function mealView({ profile, params, toast }) {
  const today = todayIso();
  let meal = await getSharedMeal(params[0], today);
  const content = h("div", { class: "stack stack--lg" });
  const host = meal.role === "host";
  const open = !meal.archived;
  // Le lien d'invitation : préparé une fois, gardé d'un rendu à l'autre.
  const share = host && open && !meal.cancelled
    ? shareControls({ kind: "meal", objectId: meal.id, title: meal.title, toast, label: t("meals.invite.share") })
    : null;

  async function reload() {
    const next = await attempt(() => getSharedMeal(meal.id, today), toast);
    if (next) {
      meal = next;
      draw();
    }
  }

  function banners() {
    if (meal.archived) return h("p", { class: "notice" }, icon("history"), h("span", {}, t("meals.archived")));
    if (meal.cancelled) return h("p", { class: "notice notice--danger" }, icon("close"), h("span", {}, t("meals.cancelled.banner")));
    return null;
  }

  function noteCard() {
    if (!meal.note) return null;
    return h("section", { class: "card meal-note" }, h("p", { class: "pre-line" }, meal.note));
  }

  function inviteCard() {
    if (!share) return null;
    return h("section", { class: "card stack stack--sm" },
      h("h2", { class: "meal-card__title" }, t("meals.invite")),
      h("p", { class: "muted small" }, t("meals.invite.text")),
      share.button,
      share.status);
  }

  async function removeResponse(response) {
    const ok = await confirmAction({
      title: t("meals.response.remove.title", { name: response.name }), text: t("meals.response.remove.text"), confirm: t("meals.response.remove.confirm"), danger: true,
    });
    if (!ok) return;
    if (await attempt(() => removeMealResponse(meal.id, response.id, today), toast)) {
      toast(t("meals.response.removed"));
      reload();
    }
  }

  function responseRow(response) {
    const detail = [response.status === "no" ? t("meals.response.not.coming") : peopleText(response)];
    if (host && response.account) detail.push(t("meals.response.account"));
    return h("div", { class: "row" },
      h("span", { class: "row__main row__main--col" },
        h("span", { class: "row__title" }, response.name),
        h("span", { class: "muted small" }, detail.join(" · ")),
        host && response.note && h("span", { class: "small meal-word" }, t("meals.response.word", { text: response.note }))),
      h("span", { class: `badge${response.status === "yes" ? " badge--success" : response.status === "maybe" ? " badge--warn" : ""}` }, t(`meals.status.${response.status}`)),
      host && open && h("button", {
        type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("meals.response.remove.label", { name: response.name }), onClick: () => removeResponse(response),
      }, icon("trash")));
  }

  function responsesSection() {
    const hidden = !host && !meal.show_responses;
    return h("section", { class: "stack stack--sm" },
      h("h2", { class: "section-title" }, t("meals.responses"), meal.counts.yes + meal.counts.maybe + meal.counts.no > 0 && ` · ${countsText(meal.counts)}`),
      hidden
        ? h("p", { class: "muted small" }, t("meals.responses.hidden"))
        : meal.responses.length
          ? h("div", { class: "group" }, meal.responses.map(responseRow))
          : h("p", { class: "muted small" }, t(host ? "meals.responses.none.host" : "meals.responses.none")),
      host && !meal.show_responses && meal.responses.length > 0 && h("p", { class: "muted small" }, t("meals.responses.private")));
  }

  // Comptes d'autres foyers : invités par leur nom, ils répondent dans l'appli.
  async function pickAccount() {
    const found = await attempt(() => getMealAccounts(meal.id), toast);
    if (!found) return;
    const dialog = sheet(
      t("meals.guests.add"),
      h("p", { class: "muted small" }, t("meals.guests.add.text")),
      found.accounts.length
        ? h("div", { class: "group" }, found.accounts.map((account) => h("button", {
          type: "button", class: "sheet-row",
          onClick: async () => {
            dialog.close();
            if (await attempt(() => addMealGuest(meal.id, account.id, today), toast)) {
              toast(t("meals.guests.added", { name: account.name }));
              reload();
            }
          },
        }, icon("user"), h("span", { class: "spacer" }, account.name), icon("plus"))))
        : h("p", { class: "muted" }, t("meals.guests.none")),
    );
  }

  async function removeGuest(guest) {
    const ok = await confirmAction({
      title: t("meals.guests.remove.title", { name: guest.name }), text: t("meals.guests.remove.text"), confirm: t("meals.guests.remove.confirm"), danger: true,
    });
    if (!ok) return;
    if (await attempt(() => removeMealGuest(meal.id, guest.id, today), toast)) reload();
  }

  function guestsSection() {
    if (!host || !open) return null;
    return h("section", { class: "stack stack--sm" },
      h("h2", { class: "section-title" }, t("meals.guests")),
      meal.guests.length > 0 && h("div", { class: "group" }, meal.guests.map((guest) => h("div", { class: "row" },
        icon("user", "muted"),
        h("span", { class: "row__main row__main--col" },
          h("span", { class: "row__title" }, guest.name),
          h("span", { class: "muted small" }, t(guest.responded ? "meals.guests.responded" : "meals.guests.waiting"))),
        h("button", { type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("meals.guests.remove.label", { name: guest.name }), onClick: () => removeGuest(guest) }, icon("close"))))),
      !meal.cancelled && h("button", { type: "button", class: "btn btn--secondary btn--block", "data-focus-key": "meal-guest-add", onClick: pickAccount }, icon("plus"), t("meals.guests.add")),
      h("p", { class: "muted small" }, t("meals.guests.help")));
  }

  // Ma réponse (compte invité) : le nom tapé est celui que verront les autres.
  function answerSection() {
    if (host) return null;
    const mine = meal.my_response;
    const header = h("p", { class: "muted" }, t("meals.invited.by", { name: meal.host_name }));
    if (!open) return h("section", { class: "card stack stack--sm" }, header,
      mine && h("p", { class: "strong" }, t(`meals.mine.${mine.status}`, { n: mine.people })));
    if (meal.cancelled && !mine) return h("section", { class: "card" }, header);
    const value = { status: mine?.status ?? "", people: mine?.people ?? 1 };
    const statusBox = h("div");
    const drawStatus = () => replaceChildren(statusBox, segmentedChoice(t("meals.answer.coming"),
      STATUSES.map((id) => ({ id, content: t(`meals.status.${id}`) })), value.status, (id) => {
        value.status = id;
        drawStatus();
        statusBox.querySelector('[aria-checked="true"]')?.focus();
      }));
    drawStatus();
    const errors = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
    const name = h("input", { class: "field", id: "answer-name", maxlength: "40", autocomplete: "given-name", value: mine?.name ?? (profile.user.name || "").split(" ")[0] });
    const people = h("input", { class: "field field--small", id: "answer-people", type: "number", min: "1", max: String(PEOPLE_MAX), inputmode: "numeric", value: String(value.people) });
    const word = h("textarea", { class: "field", id: "answer-word", maxlength: "280", rows: "2" });
    word.value = mine?.note ?? "";
    const send = h("button", { type: "submit", class: "btn btn--primary btn--block" }, t(mine ? "common.save" : "meals.answer.send"));
    const form = h("form", { class: "card stack", novalidate: true },
      header,
      mine && h("p", { class: "strong" }, t(`meals.mine.${mine.status}`, { n: mine.people })),
      errors,
      h("div", { class: "form-row" }, h("p", { class: "label" }, t("meals.answer.coming")), statusBox),
      h("div", { class: "form-row" }, h("label", { class: "label", for: "answer-name" }, t("meals.answer.name")), name, h("p", { class: "muted small" }, t("meals.answer.name.help"))),
      h("div", { class: "form-row" }, h("label", { class: "label", for: "answer-people" }, t("meals.answer.people")), people),
      h("div", { class: "form-row" }, h("label", { class: "label", for: "answer-word" }, t("meals.answer.word")), word),
      !meal.cancelled && send,
      mine && h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: withdraw }, t("meals.answer.withdraw")));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      replaceChildren(errors);
      const count = Number(people.value);
      let problem = "";
      if (!value.status) problem = t("public.meal.error.status_invalid");
      else if (!name.value.trim()) problem = t("public.meal.error.name_invalid");
      else if (!Number.isInteger(count) || count < 1 || count > PEOPLE_MAX) problem = t("public.meal.error.people_invalid");
      if (problem) {
        replaceChildren(errors, h("p", {}, problem));
        errors.focus();
        return;
      }
      send.disabled = true;
      try {
        await answerMeal(meal.id, { status: value.status, name: name.value.trim(), people: count, note: word.value.trim() }, today);
        toast(t("meals.answer.saved"));
        await reload();
      } catch (error) {
        send.disabled = false;
        replaceChildren(errors, h("p", {}, errorText(error)));
        errors.focus();
      }
    });
    return form;
  }

  async function withdraw() {
    const ok = await confirmAction({ title: t("meals.answer.withdraw.title"), text: t("meals.answer.withdraw.text"), confirm: t("meals.answer.withdraw"), danger: true });
    if (!ok) return;
    if (await attempt(() => withdrawMealAnswer(meal.id, today), toast)) {
      toast(t("meals.answer.withdrawn"));
      reload();
    }
  }

  function draw() {
    const focused = document.activeElement?.dataset?.focusKey;
    replaceChildren(content, banners(), noteCard(), inviteCard(), answerSection(),
      bringSection({ meal, profile, today, toast, reload }), responsesSection(), guestsSection());
    if (focused) content.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }
  draw();

  const kicker = [mealWhen(meal, "short"), meal.place].filter(Boolean).join(" · ");
  const edit = host && open && h("a", { class: "icon-btn icon-btn--flat", href: `#/repas/${meal.id}/modifier`, "aria-label": t("meals.edit") }, icon("pencil"));
  return [head("#/repas", kicker, meal.title, edit), content];
}
