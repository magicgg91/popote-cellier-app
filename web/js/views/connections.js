// Réglages › Connexions : les services reliés au compte (Listo, GrapeMinds, service d'IA et
// lecture des étiquettes). Le modèle de la maison (serveur Ollama), commun à tous, se règle
// dans l'administration : Réglages › Modèle de la maison.
// Chaque service est un bloc repliable : fermé, il tient sur une ligne qui dit son état.
// La clé GrapeMinds appartient à la personne : le serveur la garde chiffrée et n'en renvoie
// que les 4 derniers caractères ; même l'administrateur ne peut pas la lire. Il en va de même
// pour la clé du service d'IA.
import {
  deleteGrapeMindsKey, getAiService, getGrapeMindsKey, getHouseModel, saveAiService, saveGrapeMindsKey, saveHouseModel, testAiService, testGrapeMindsKey, testHouseModel,
} from "../api.js";
import { cellarErrorText, number } from "../cellar-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { confirmAction, formatDay } from "../recipe-ui.js";
import { linkRow, section, settingsHead } from "./settings.js";

const longDay = (iso) => formatDay(iso.slice(0, 10), { day: "numeric", month: "long", year: "numeric" });

// Bloc repliable : l'en-tête (icône, nom, état sur une ligne) reste, le contenu se redessine
// sans refermer le bloc.
function fold(id, iconName, title) {
  const state = h("span", { class: "muted small fold__state" });
  const body = h("div", { class: "fold__body stack" });
  const element = h(
    "details",
    { class: "fold", id },
    h("summary", { class: "row fold__head" },
      h("span", { class: "module-icon module-icon--on" }, icon(iconName)),
      h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, title), state),
      icon("chev-d", "muted fold__chev")),
    body,
  );
  return { element, state, body };
}

export async function connectionsView({ profile, toast, query }) {
  const cellarOn = profile.modules.some((module) => module.id === "cellar" && module.allowed);
  let key = cellarOn ? await getGrapeMindsKey() : null;
  const reading = cellarOn ? await readingFolds(toast, profile.user.is_admin) : null;
  const listoState = t(profile.listo?.status === "connected" ? "connections.listo.on" : "connections.listo.off");
  const gm = fold("c-gm", "wine", t("connections.grapeminds"));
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
      h("p", { class: "muted small" }, t("connections.gm.privacy")),
      h("p", { class: "muted small" }, t("connections.gm.where"), " ", h("a", { href: "https://grapeminds.eu/fr/developpeur/authentification", target: "_blank", rel: "noopener noreferrer" }, "grapeminds.eu")),
    );
  }
  if (key) drawKey();
  // Arrivée par un lien vers un service précis (#/reglages/connexions?grapeminds) : son bloc s'ouvre.
  if (query?.has("grapeminds") && key) gm.element.open = true;
  if (query?.has("etiquettes") && reading) reading.open();

  return [
    settingsHead(t("connections.title"), "#/reglages/compte"),
    h(
      "div",
      { class: "stack stack--lg" },
      section("c-mine", t("connections.mine"), h("div", { class: "group" },
        linkRow("#/reglages/listo", "send", t("listo.title"), listoState),
        cellarOn && gm.element,
        reading?.mine)),
    ),
  ];
}

// --- Lecture des étiquettes : le service d'IA de la personne et son mode de lecture. Le modèle
// de la maison n'est que rappelé ici : l'administrateur le règle dans sa propre page.

const MODES = ["house_first", "house", "mine", "off"];

async function readingFolds(toast, isAdmin) {
  let data = await getAiService();
  const ai = fold("c-ai", "ext-link", t("ai.title"));
  const mode = fold("c-vision", "camera", t("vision.title"));
  const problem = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });

  // Une seule zone d'erreur, placée dans le bloc où l'on vient d'agir.
  function fail(body, error) {
    replaceChildren(problem, h("p", {}, cellarErrorText(error)));
    body.prepend(problem);
    problem.focus();
  }

  async function run(body, action, message) {
    replaceChildren(problem);
    try {
      const result = await action();
      if (message) toast(typeof message === "function" ? message(result) : message);
      return result;
    } catch (error) {
      fail(body, error);
      return null;
    }
  }

  const providerName = (id) => (id === "custom" ? t("ai.provider.custom") : data.providers.find((p) => p.id === id)?.name ?? "");

  function drawAi() {
    ai.state.textContent = !data.provider
      ? t("ai.state.none")
      : [data.service, data.key_set ? t("ai.state.key", { hint: data.key_hint }) : data.provider === "custom" ? "" : t("ai.state.no_key"),
        t("ai.state.used", { used: data.used, limit: data.limit })].filter(Boolean).join(" · ");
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
      h("div", { class: "stack stack--xs" }, h("label", { class: "label", for: "ai-provider" }, t("ai.provider")), select),
      urlRow, modelRow, keyRow,
      h("div", {}, h("button", { type: "submit", class: "btn btn--primary btn--fit" }, t("common.save"))));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const body = { provider: chosen };
      if (chosen === "custom") body.base_url = url.value;
      if (chosen && model.value.trim()) body.model = model.value.trim();
      if (key.value.trim()) body.api_key = key.value;
      key.value = "";
      const result = await run(ai.body, () => saveAiService(body), t(chosen ? "ai.saved" : "ai.removed"));
      if (result) { data = result; drawAi(); drawMode(); }
    });
    const limit = h("input", { class: "field field--small", id: "ai-limit", inputmode: "numeric", maxlength: "5", value: String(data.limit) });
    const limitForm = h("form", { class: "row row--bare", novalidate: true },
      h("label", { class: "row__main", for: "ai-limit" }, t("ai.limit")), limit,
      h("button", { type: "submit", class: "btn btn--secondary btn--fit" }, t("common.save")));
    limitForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const result = await run(ai.body, () => saveAiService({ limit: Number(limit.value) }), t("common.saved"));
      if (result) { data = result; drawAi(); drawMode(); }
    });

    replaceChildren(
      ai.body,
      h("p", { class: "small" }, t("ai.intro")),
      data.provider && (data.key_set
        ? h("p", { class: "notice notice--success", role: "status" }, icon("lock"), h("span", {}, t("connections.gm.set", { hint: data.key_hint })))
        : data.provider !== "custom" && h("p", { class: "notice notice--warn", role: "status" }, t("ai.key.missing"))),
      data.checked_at && h("p", { class: "muted small" }, t("connections.gm.checked", { date: longDay(data.checked_at) })),
      form,
      data.provider && h("div", { class: "row-actions row-actions--wrap" },
        h("button", { type: "button", class: "btn btn--secondary btn--fit", onClick: async (event) => {
          event.currentTarget.disabled = true;
          const result = await run(ai.body, testAiService, (r) => t(r.model_found === false ? "ai.test.no_model" : "ai.test.ok", { model: r.model }));
          if (result) { data = result; drawAi(); } else event.target.disabled = false;
        } }, t("connections.gm.test")),
        h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--fit", onClick: async () => {
          const ok = await confirmAction({ title: t("ai.remove.title"), text: t("ai.remove.text"), confirm: t("ai.remove"), danger: true });
          if (!ok) return;
          const result = await run(ai.body, () => saveAiService({ provider: "" }), t("ai.removed"));
          if (result) { data = result; drawAi(); drawMode(); }
        } }, t("ai.remove"))),
      limitForm,
      h("p", { class: "muted small" }, t("ai.used", { used: data.used, limit: data.limit })),
      h("p", { class: "muted small" }, t("ai.subscription")),
      h("p", { class: "muted small" }, t("ai.privacy")),
    );
  }

  function drawMode() {
    const focused = document.activeElement?.dataset?.focusKey;
    mode.state.textContent = data.mode !== "off" && !data.available ? t("vision.state.unavailable") : t(`vision.mode.${data.mode}`);
    const blocked = { house_first: !data.house.configured && !data.ready, house: !data.house.configured, mine: !data.ready, off: false };
    replaceChildren(
      mode.body,
      h("p", { class: "small" }, t("vision.intro")),
      h("p", { class: data.available ? "notice notice--success" : "notice notice--warn", role: "status" },
        data.available ? t("vision.available") : t("vision.unavailable")),
      h("p", { class: "muted small" }, data.house.configured ? t("vision.house.on", { model: data.house.model }) : t("vision.house.off"),
        isAdmin && " ", isAdmin && h("a", { href: "#/reglages/modele-maison" }, t("vision.house.admin"))),
      h("div", { class: "stack stack--xs", role: "radiogroup", "aria-label": t("vision.mode") }, MODES.map((value) =>
        h("label", { class: "option option--tall" },
          h("input", { type: "radio", name: "v-mode", value, checked: data.mode === value, "data-focus-key": `mode:${value}`, onChange: async () => {
            const result = await run(mode.body, () => saveAiService({ mode: value }), t("common.saved"));
            if (result) { data = result; drawAi(); drawMode(); }
          } }),
          h("span", { class: "row__main row__main--col" },
            h("span", { class: "row__title" }, t(`vision.mode.${value}`)),
            h("span", { class: "muted small" }, t(`vision.mode.${value}.hint`, { service: data.service || t("ai.your_service") })),
            blocked[value] && data.mode !== value && h("span", { class: "muted small" }, t(value === "mine" ? "vision.mode.needs_service" : "vision.mode.needs_house")))))),
    );
    if (focused) mode.body.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }

  drawAi();
  drawMode();
  return {
    mine: [ai.element, mode.element],
    open: () => { mode.element.open = true; },
  };
}


// --- Réglages › Modèle de la maison (administrateur) : le serveur Ollama de la famille, commun
// à tous les comptes, sans clé. Réglé ici plutôt que dans le fichier compose ; une valeur posée
// par l'environnement sert tant que rien n'est enregistré ici.
export async function houseModelView({ toast }) {
  let home = await getHouseModel();
  const box = h("div", { class: "stack stack--lg" });
  const problem = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });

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
    const url = h("input", { class: "field", id: "h-url", type: "url", inputmode: "url", autocomplete: "off", spellcheck: "false", maxlength: "300", value: home.url, placeholder: "http://ollama:11434" });
    const model = h("input", { class: "field", id: "h-model", autocomplete: "off", spellcheck: "false", maxlength: "120", value: home.model });
    const save = h("button", { type: "submit", class: "btn btn--primary btn--fit" }, t("common.save"));
    const form = h("form", { class: "card stack stack--sm", novalidate: true },
      h("div", { class: "stack stack--xs" }, h("label", { class: "label", for: "h-url" }, t("house.url")), url, h("p", { class: "muted small" }, t("house.url.hint"))),
      h("div", { class: "stack stack--xs" }, h("label", { class: "label", for: "h-model" }, t("house.model")), model, h("p", { class: "muted small" }, t("house.model.hint"))),
      h("div", {}, save));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      save.disabled = true;
      const result = await run(() => saveHouseModel({ url: url.value, model: model.value.trim() || home.model }), t("common.saved"));
      if (result) { home = result; draw(); } else save.disabled = false;
    });
    replaceChildren(
      box,
      h("p", { class: "muted" }, t("house.intro")),
      h("p", { class: home.configured ? "notice notice--success" : "notice", role: "status" },
        home.configured ? t("house.state.on", { model: home.model }) : t("house.state.off")),
      home.from_env && h("p", { class: "muted small" }, t("house.from_env")),
      home.checked_at && h("p", { class: "muted small" }, t("connections.gm.checked", { date: longDay(home.checked_at) })),
      problem,
      form,
      home.configured && h("div", { class: "row-actions row-actions--wrap" },
        h("button", { type: "button", class: "btn btn--secondary btn--fit", onClick: async (event) => {
          const button = event.currentTarget;
          button.disabled = true;
          const result = await run(testHouseModel, (r) => t(r.model_found ? "house.test.ok" : "house.test.no_model", { model: r.model }));
          if (result) { home = result; draw(); } else button.disabled = false;
        } }, t("connections.gm.test")),
        h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--fit", onClick: async () => {
          const ok = await confirmAction({ title: t("house.remove.title"), text: t("house.remove.text"), confirm: t("house.remove"), danger: true });
          if (!ok) return;
          const result = await run(() => saveHouseModel({ url: "" }), t("house.removed"));
          if (result) { home = result; draw(); }
        } }, t("house.remove"))),
      h("p", { class: "muted small section-help" }, t("house.privacy")),
    );
  }
  draw();
  return [settingsHead(t("house.title")), box];
}
