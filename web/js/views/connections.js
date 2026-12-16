// Réglages › Connexions : les services reliés au compte (Listo, GrapeMinds, lecture par IA,
// assistants IA), chacun dans un bloc qui se déplie sur place. Le modèle de la maison (serveur
// Ollama), commun à tous, se règle par l'administrateur dans le bloc « Lecture par IA ».
// Chaque service est un bloc repliable : fermé, il tient sur une ligne qui dit son état.
// La clé GrapeMinds appartient à la personne : le serveur la garde chiffrée et n'en renvoie
// que les 4 derniers caractères ; même l'administrateur ne peut pas la lire. Il en va de même
// pour la clé du service d'IA.
import {
  deleteGrapeMindsKey, getAiService, getGrapeMindsKey, getHouseModel, saveAiService, saveGrapeMindsKey, saveHouseModel, testAiService, testGrapeMindsKey, testHouseModel,
} from "../api.js";
import { cellarErrorText, number } from "../cellar-ui.js";
import { choiceList, fold, selectBox } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";
import { confirmAction, formatDay } from "../recipe-ui.js";
import { assistantsFold } from "./assistants.js";
import { listoPanel } from "./listo-settings.js";
import { section, settingsHead } from "./settings.js";

const longDay = (iso) => formatDay(iso.slice(0, 10), { day: "numeric", month: "long", year: "numeric" });

// Bloc repliable : partagé avec la fiche de la cave (components.js).
export { fold };

export async function connectionsView({ profile, toast, query, state, rerender }) {
  const cellarOn = profile.modules.some((module) => module.id === "cellar" && module.allowed);
  let key = cellarOn ? await getGrapeMindsKey() : null;
  const recipesOn = profile.modules.some((module) => module.id === "recipes" && module.allowed);
  // Les mêmes lecteurs lisent les étiquettes de la cave et les recettes en photo ou en PDF.
  const reading = cellarOn || recipesOn ? await readingFold({ toast, isAdmin: profile.user.is_admin, query }) : null;
  const listo = fold("c-listo", "send", t("listo.title"));
  const listoState = (queue) => {
    const waiting = queue?.waiting.length ?? 0;
    listo.state.textContent = waiting
      ? tn("listo.wait.state", waiting, { n: waiting })
      : t(state.profile.listo?.status === "connected" ? "connections.listo.on" : "connections.listo.off");
  };
  listoState(null);
  const listoContent = await listoPanel({ query, state, toast, rerender, onQueue: listoState });
  replaceChildren(listo.body, listoContent.body);
  if (query?.has("listo") || listoContent.returned) listo.element.open = true;
  const gm = fold("c-gm", "wine", t("connections.grapeminds"));
  // Assistants IA : seulement quand l'administrateur a ouvert la porte MCP et la permet au compte.
  const assistants = await assistantsFold({ toast });
  if (assistants && query?.has("assistants")) assistants.element.open = true;
  const problem = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });

  function showError(error) {
    replaceChildren(problem, h("p", {}, cellarErrorText(error)));
    problem.focus();
  }

  function drawKey() {
    gm.state.textContent = key.set
      ? t("connections.gm.state", { hint: key.hint, remaining: number(key.remaining, 0) })
      : t("connections.gm.state.none");
    const input = h("input", {
      class: "field secret-text", id: "gm-key", type: "password", autocomplete: "off", spellcheck: "false", maxlength: "300",
      placeholder: key.set ? t("connections.gm.replace.placeholder") : "",
    });
    const save = h("button", { type: "submit", class: "btn btn--primary btn--fit" }, t(key.set ? "connections.gm.replace" : "connections.gm.save"));
    const form = h("form", { class: "stack stack--sm", novalidate: true },
      h("label", { class: "label", for: "gm-key" }, t(key.set ? "connections.gm.new_key" : "connections.gm.key")),
      input,
      h("div", {}, save));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      replaceChildren(problem);
      if (!input.value.trim()) return;
      save.disabled = true;
      try {
        key = await saveGrapeMindsKey(input.value);
        input.value = "";
        toast(t("connections.gm.saved"));
        drawKey();
      } catch (error) {
        input.value = "";
        showError(error);
        save.disabled = false;
      }
    });
    const test = async (button) => {
      replaceChildren(problem);
      button.disabled = true;
      try {
        key = await testGrapeMindsKey();
        toast(t("connections.gm.ok"));
        drawKey();
      } catch (error) {
        showError(error);
        button.disabled = false;
      }
    };
    replaceChildren(
      gm.body,
      h("p", { class: "small" }, t("connections.gm.intro")),
      key.set
        ? h("div", { class: "stack stack--xs" },
            h("p", { class: "notice notice--success", role: "status" }, icon("lock"), h("span", {}, t("connections.gm.set", { hint: key.hint }))),
            h("p", { class: "small" }, t("connections.gm.quota", { used: number(key.used, 0), quota: number(key.quota, 0), remaining: number(key.remaining, 0) })),
            key.checked_at && h("p", { class: "muted small" }, t("connections.gm.checked", { date: longDay(key.checked_at) })))
        : h("p", { class: "notice", role: "status" }, t("connections.gm.none")),
      problem,
      form,
      key.set && h("div", { class: "row-actions row-actions--wrap" },
        h("button", { type: "button", class: "btn btn--secondary btn--fit", onClick: (event) => test(event.currentTarget) }, t("connections.gm.test")),
        h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--fit", onClick: async () => {
          const ok = await confirmAction({ title: t("connections.gm.delete.title"), text: t("connections.gm.delete.text"), confirm: t("connections.gm.delete"), danger: true });
          if (!ok) return;
          key = await deleteGrapeMindsKey();
          toast(t("connections.gm.deleted"));
          drawKey();
        } }, t("connections.gm.delete"))),
      h("p", { class: "muted small" }, t("connections.gm.where"), " ", h("a", { href: "https://grapeminds.eu/fr/developpeur/authentification", target: "_blank", rel: "noopener noreferrer" }, "grapeminds.eu")),
    );
  }
  if (key) drawKey();
  // Arrivée par un lien vers un service précis (#/reglages/connexions?grapeminds) : son bloc s'ouvre.
  if (query?.has("grapeminds") && key) gm.element.open = true;

  return [
    settingsHead(t("connections.title"), "#/reglages/compte"),
    h(
      "div",
      { class: "stack stack--lg" },
      section("c-mine", t("connections.mine"), h("div", { class: "group" },
        listo.element,
        cellarOn && gm.element,
        reading,
        assistants?.element)),
    ),
  ];
}

// --- Lecture par IA : qui lit les photos (étiquettes de la cave, recettes en photo ou en PDF),
// le service d'IA de la personne et, pour l'administrateur, le modèle de la maison. Un seul
// bloc, au lieu de trois endroits (Connexions, réglages de la cave, administration).

// Lecteur réellement utilisé : le choix enregistré, ramené à ce qui existe aujourd'hui.
function effectiveMode(data) {
  const house = data.house.configured;
  const mine = data.ready;
  if (data.mode === "off") return "off";
  if (data.mode === "house_first") return house && mine ? "house_first" : house ? "house" : mine ? "mine" : "none";
  if (data.mode === "house") return house ? "house" : "none";
  return mine ? "mine" : "none";
}

// Qui lit, en quelques mots (bloc fermé, réglages de la cave).
export function readingStateText(data) {
  const mode = effectiveMode(data);
  if (mode === "off") return t("reading.state.off");
  if (mode === "none") return t("reading.state.none");
  return t(`vision.mode.${mode}`, { service: data.service_short || data.service });
}

async function readingFold({ toast, isAdmin, query }) {
  let data = await getAiService();
  const reading = fold("c-ai", "camera", t("reading.title"));
  const problem = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
  const whoPart = h("div", { class: "stack stack--sm fold__part" });
  const minePart = h("div", { class: "stack stack--sm fold__part" });
  const housePart = isAdmin ? h("div", { class: "stack stack--sm fold__part", id: "c-house" }) : null;
  let editing = false;

  // Une seule zone d'erreur, placée dans la partie où l'on vient d'agir.
  function fail(part, error) {
    replaceChildren(problem, h("p", {}, cellarErrorText(error)));
    part.prepend(problem);
    problem.focus();
  }

  async function run(part, action, message) {
    replaceChildren(problem);
    try {
      const result = await action();
      if (message) toast(typeof message === "function" ? message(result) : message);
      return result;
    } catch (error) {
      fail(part, error);
      return null;
    }
  }

  const service = () => data.service_short || data.service;
  const providerName = (id) => (id === "custom" ? t("ai.provider.custom") : data.providers.find((p) => p.id === id)?.name ?? "");
  const usedText = () => t("ai.state.used", { used: data.used, limit: data.limit });

  function drawState() {
    reading.state.textContent = [readingStateText(data), data.provider && usedText()].filter(Boolean).join(" · ");
  }

  async function changed() {
    drawState();
    drawWho();
    drawMine();
  }

  // Qui lit : les seuls choix possibles aujourd'hui, et « Personne ».
  function drawWho() {
    const house = data.house.configured;
    const mine = data.ready;
    const mode = effectiveMode(data);
    const choices = [house && mine && "house_first", house && "house", mine && "mine", "off"].filter(Boolean);
    const houseLine = house
      ? [t("vision.house.on", { model: data.house.model }), data.house.trial_seconds != null && t("reading.house.trial", { seconds: number(data.house.trial_seconds) })].filter(Boolean).join(" ")
      : t("reading.house.none");
    replaceChildren(
      whoPart,
      h("h3", { class: "fold__subtitle", id: "c-who" }, t("reading.who")),
      choices.length > 1
        ? choiceList(t("reading.who"), choices.map((id) => ({
            id, title: t(`vision.mode.${id}`, { service: service() }), detail: t(`vision.mode.${id}.hint`, { service: service() }),
          })), mode, async (id) => {
            const result = await run(whoPart, () => saveAiService({ mode: id }), t("common.saved"));
            if (result) { data = result; changed(); }
          })
        : h("p", { class: "notice notice--warn", role: "status" }, t("vision.unavailable")),
      choices.length > 1 && mode === "none" && h("p", { class: "notice notice--warn", role: "status" }, t(data.mode === "house" ? "reading.no_house" : "reading.no_service")),
      !isAdmin && h("p", { class: "muted small" }, houseLine),
    );
  }

  // Le service de la personne : une ligne, « Modifier » ouvre le formulaire.
  function drawMine() {
    const summary = data.provider
      ? [data.key_set ? t("ai.state.key", { hint: data.key_hint }) : data.provider === "custom" ? "" : t("ai.state.no_key"), usedText()].filter(Boolean).join(" · ")
      : t("reading.mine.none.hint");
    const toggle = h("button", {
      type: "button", class: "btn btn--secondary btn--fit", "aria-expanded": String(editing), "aria-controls": "c-ai-edit",
      onClick: () => { editing = !editing; drawMine(); if (editing) minePart.querySelector("#ai-provider")?.focus(); },
    }, t(editing ? "reading.mine.close" : data.provider ? "reading.mine.edit" : "reading.mine.add"));
    replaceChildren(
      minePart,
      h("h3", { class: "fold__subtitle" }, t("ai.title")),
      h("div", { class: "row row--bare" },
        h("span", { class: "row__main row__main--col" },
          h("span", { class: "row__title" }, data.provider ? data.service : t("ai.state.none")),
          h("span", { class: "muted small" }, summary)),
        toggle),
      editing && h("div", { class: "stack stack--sm", id: "c-ai-edit" }, ...editForm()),
      h("p", { class: "muted small" }, t("ai.privacy")),
    );
  }

  function editForm() {
    let chosen = data.provider ?? "";
    const select = h("select", { class: "field", id: "ai-provider" },
      h("option", { value: "" }, t("ai.provider.none")),
      data.providers.map((p) => h("option", { value: p.id, selected: p.id === chosen }, providerName(p.id))));
    const url = h("input", { class: "field", id: "ai-url", type: "url", inputmode: "url", autocomplete: "off", spellcheck: "false", maxlength: "300", value: data.base_url, placeholder: "http://mon-ordinateur:11434/v1" });
    const model = h("input", { class: "field", id: "ai-model", autocomplete: "off", spellcheck: "false", maxlength: "120", value: data.model });
    const key = h("input", { class: "field secret-text", id: "ai-key", type: "password", autocomplete: "off", spellcheck: "false", maxlength: "300" });
    const urlRow = h("div", { class: "stack stack--xs" }, h("label", { class: "label", for: "ai-url" }, t("ai.url")), url, h("p", { class: "muted small" }, t("ai.url.hint")));
    const modelRow = h("div", { class: "stack stack--xs" }, h("label", { class: "label", for: "ai-model" }, t("ai.model")), model);
    const keyLabel = h("label", { class: "label", for: "ai-key" });
    const keyRow = h("div", { class: "stack stack--xs" }, keyLabel, key);
    const sameService = () => chosen === (data.provider ?? "");

    function shape() {
      const suggested = data.providers.find((p) => p.id === chosen)?.model ?? "";
      urlRow.hidden = chosen !== "custom";
      modelRow.hidden = keyRow.hidden = !chosen;
      model.placeholder = suggested;
      if (!sameService()) model.value = suggested;
      keyLabel.textContent = t(data.key_set && sameService() ? "ai.key.new" : chosen === "custom" ? "ai.key.optional" : "ai.key");
      key.placeholder = data.key_set && sameService() ? t("connections.gm.replace.placeholder") : "";
    }
    select.addEventListener("change", () => { chosen = select.value; shape(); });
    shape();

    const form = h("form", { class: "stack stack--sm", novalidate: true },
      h("div", { class: "stack stack--xs" }, h("label", { class: "label", for: "ai-provider" }, t("ai.provider")), selectBox(select)),
      urlRow, modelRow, keyRow,
      h("div", {}, h("button", { type: "submit", class: "btn btn--primary btn--fit" }, t("common.save"))));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const body = { provider: chosen };
      if (chosen === "custom") body.base_url = url.value;
      if (chosen && model.value.trim()) body.model = model.value.trim();
      if (key.value.trim()) body.api_key = key.value;
      key.value = "";
      const result = await run(minePart, () => saveAiService(body), t(chosen ? "ai.saved" : "ai.removed"));
      if (result) { data = result; changed(); }
    });
    const limit = h("input", { class: "field field--small", id: "ai-limit", inputmode: "numeric", maxlength: "5", value: String(data.limit) });
    const limitForm = h("form", { class: "row row--bare", novalidate: true },
      h("label", { class: "row__main", for: "ai-limit" }, t("ai.limit")), limit,
      h("button", { type: "submit", class: "btn btn--secondary btn--fit" }, t("common.save")));
    limitForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const result = await run(minePart, () => saveAiService({ limit: Number(limit.value) }), t("common.saved"));
      if (result) { data = result; changed(); }
    });
    return [
      data.provider && (data.key_set
        ? h("p", { class: "notice notice--success", role: "status" }, icon("lock"), h("span", {}, t("connections.gm.set", { hint: data.key_hint })))
        : data.provider !== "custom" && h("p", { class: "notice notice--warn", role: "status" }, t("ai.key.missing"))),
      data.checked_at && h("p", { class: "muted small" }, t("connections.gm.checked", { date: longDay(data.checked_at) })),
      form,
      data.provider && h("div", { class: "row-actions row-actions--wrap" },
        h("button", { type: "button", class: "btn btn--secondary btn--fit", onClick: async (event) => {
          event.currentTarget.disabled = true;
          const result = await run(minePart, testAiService, (r) => t(r.model_found === false ? "ai.test.no_model" : "ai.test.ok", { model: r.model }));
          if (result) { data = result; changed(); } else event.target.disabled = false;
        } }, t("connections.gm.test")),
        h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--fit", onClick: async () => {
          const ok = await confirmAction({ title: t("ai.remove.title"), text: t("ai.remove.text"), confirm: t("ai.remove"), danger: true });
          if (!ok) return;
          const result = await run(minePart, () => saveAiService({ provider: "" }), t("ai.removed"));
          if (result) { data = result; changed(); }
        } }, t("ai.remove"))),
      limitForm,
      h("p", { class: "muted small" }, t("ai.used", { used: data.used, limit: data.limit })),
    ];
  }

  if (housePart) {
    // Un changement du modèle de la maison change aussi les choix de lecture.
    const panel = await housePanel({ toast, onChange: async () => { data = await getAiService(); changed(); } });
    replaceChildren(housePart,
      h("h3", { class: "fold__subtitle" }, t("house.title"), " ", h("span", { class: "badge" }, t("reading.admin"))),
      panel);
  }
  replaceChildren(reading.body, h("p", { class: "small" }, t("reading.intro")), whoPart, minePart, housePart);
  changed();
  if (query?.has("ia") || query?.has("modele")) reading.element.open = true;
  // La page n'est montée qu'après les autres blocs : on attend qu'elle le soit.
  const reveal = (tries) => {
    if (housePart.isConnected) housePart.scrollIntoView({ block: "start" });
    else if (tries) requestAnimationFrame(() => reveal(tries - 1));
  };
  if (query?.has("modele") && housePart) requestAnimationFrame(() => reveal(60));
  return reading.element;
}


// --- Modèle de la maison : le serveur Ollama de la famille, commun à tous les comptes, sans clé.
// Réglé par l'administrateur dans le bloc « Lecture par IA » plutôt que dans le fichier compose ;
// une valeur posée par l'environnement sert tant que rien n'est enregistré ici.
// Au-delà, l'essai sur une petite image annonce une lecture d'étiquette pénible.
const SLOW_TRIAL = 30;
// Usages du modèle de la maison qui peuvent avoir leur propre modèle.
const HOUSE_USAGES = ["label", "recipe", "translation"];

async function housePanel({ toast, onChange }) {
  let home = await getHouseModel();
  const box = h("div", { class: "stack stack--sm" });
  const problem = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });

  // Résultat du dernier test : le serveur, le modèle, puis l'essai de lecture et son temps.
  const tested = h("div", { class: "stack stack--xs", role: "status" });
  let lastTest = [];

  // Un usage (étiquettes, recettes, traduction) : son modèle et l'essai fait avec.
  function usageLine(entry) {
    const params = { usage: t(`house.usage.short.${entry.usage}`), model: entry.model };
    if (!entry.model_found) return t("house.test.usage.no_model", params);
    const trial = entry.trial;
    if (!trial?.ok) {
      const reason = t(`vision.cause.${trial?.code}`, trial ?? {});
      return t("house.test.usage.failed", { ...params, reason: reason.startsWith("vision.cause.") ? t("vision.cause.vision_local_failed") : reason });
    }
    return t(entry.usage === "translation" ? "house.test.usage.translated" : "house.test.usage.read", { ...params, seconds: number(trial.seconds) });
  }

  function testText(result) {
    // Des modèles propres à certains usages : une ligne par usage.
    if (result.usages?.some((entry) => entry.own)) {
      const lines = [t("house.test.ok"), ...result.usages.map(usageLine)];
      const slow = result.usages.find((entry) => entry.usage === "label" && entry.trial?.ok && entry.trial.seconds > SLOW_TRIAL);
      if (slow) lines.push(t("house.test.slow"));
      return lines;
    }
    const trial = result.trial;
    if (!result.model_found) {
      const base = result.model.split(":")[0];
      const similar = (result.installed ?? []).filter((name) => name.split(":")[0] === base);
      return [t("house.test.no_model", { model: result.model }), similar.length && t("house.test.similar", { names: similar.join(", ") })].filter(Boolean);
    }
    if (!trial?.ok) {
      const reason = t(`vision.cause.${trial?.code}`, trial ?? {});
      return [t("house.test.trial_failed", { model: result.model, reason: reason.startsWith("vision.cause.") ? t("vision.cause.vision_local_failed") : reason })];
    }
    const lines = [t("house.test.read", { model: result.model, seconds: number(trial.seconds), text: trial.text })];
    // La traduction essayée à part (même modèle, sans image) : son échec se dit aussi.
    const translating = result.usages?.find((entry) => entry.usage === "translation");
    if (translating && !translating.trial?.ok) lines.push(usageLine(translating));
    if (trial.seconds > SLOW_TRIAL) lines.push(t("house.test.slow"));
    return lines;
  }

  async function run(action, message) {
    replaceChildren(problem);
    try {
      const result = await action();
      if (message) toast(typeof message === "function" ? message(result) : message);
      return result;
    } catch (error) {
      replaceChildren(problem, h("p", {}, cellarErrorText(error)));
      problem.focus();
      return null;
    }
  }

  function draw() {
    tested.replaceChildren(...lastTest.map((line) => h("p", { class: "small" }, line)));
    const url = h("input", { class: "field", id: "h-url", type: "url", inputmode: "url", autocomplete: "off", spellcheck: "false", maxlength: "300", value: home.url, placeholder: "http://ollama:11434" });
    const model = h("input", { class: "field", id: "h-model", autocomplete: "off", spellcheck: "false", maxlength: "120", value: home.model });
    // Un modèle par usage, facultatif : vide, l'usage prend le modèle par défaut.
    const usageInputs = HOUSE_USAGES.map((usage) => ({
      usage,
      input: h("input", {
        class: "field", id: `h-model-${usage}`, autocomplete: "off", spellcheck: "false", maxlength: "120",
        value: home.models?.[usage] ?? "", placeholder: t("house.usage.placeholder"), "aria-describedby": `h-model-${usage}-hint`,
      }),
    }));
    const save = h("button", { type: "submit", class: "btn btn--primary btn--fit" }, t("common.save"));
    const form = h("form", { class: "stack stack--sm", novalidate: true },
      h("div", { class: "stack stack--xs" }, h("label", { class: "label", for: "h-url" }, t("house.url")), url, h("p", { class: "muted small" }, t("house.url.hint"))),
      h("div", { class: "stack stack--xs" }, h("label", { class: "label", for: "h-model" }, t("house.model")), model, h("p", { class: "muted small" }, t("house.model.hint"))),
      h("fieldset", { class: "fieldset stack stack--sm" },
        h("legend", { class: "label" }, t("house.usages")),
        h("p", { class: "muted small" }, t("house.usages.hint")),
        usageInputs.map(({ usage, input }) => h("div", { class: "stack stack--xs" },
          h("label", { class: "label label--sub", for: input.id }, t(`house.usage.${usage}`)), input,
          h("p", { class: "muted small", id: `h-model-${usage}-hint` }, t(`house.usage.${usage}.hint`))))),
      h("div", {}, save));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      save.disabled = true;
      const models = Object.fromEntries(usageInputs.map(({ usage, input }) => [usage, input.value.trim()]));
      const result = await run(() => saveHouseModel({ url: url.value, model: model.value.trim() || home.model, models }), t("common.saved"));
      if (result) { home = result; draw(); onChange(); } else save.disabled = false;
    });
    replaceChildren(
      box,
      home.from_env && h("p", { class: "muted small" }, t("house.from_env")),
      home.checked_at && h("p", { class: "muted small" }, t("connections.gm.checked", { date: longDay(home.checked_at) })),
      problem,
      form,
      tested,
      home.configured && h("div", { class: "row-actions row-actions--wrap" },
        h("button", { type: "button", class: "btn btn--secondary btn--fit", onClick: async (event) => {
          const button = event.currentTarget;
          button.disabled = true;
          replaceChildren(tested, t("house.test.running"));
          const result = await run(testHouseModel);
          if (result) { home = result; lastTest = testText(result); draw(); onChange(); } else { replaceChildren(tested); button.disabled = false; }
        } }, t("connections.gm.test")),
        h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--fit", onClick: async () => {
          const ok = await confirmAction({ title: t("house.remove.title"), text: t("house.remove.text"), confirm: t("house.remove"), danger: true });
          if (!ok) return;
          const result = await run(() => saveHouseModel({ url: "" }), t("house.removed"));
          if (result) { home = result; lastTest = []; draw(); onChange(); }
        } }, t("house.remove"))),
    );
  }
  draw();
  return box;
}
