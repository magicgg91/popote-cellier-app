// Réglages › Connexions : les services reliés au compte (Listo, GrapeMinds) et, pour
// l'administrateur, ceux de toute l'installation (lecture des étiquettes : Ollama, Claude).
// Chaque service est un bloc repliable : fermé, il tient sur une ligne qui dit son état.
// La clé GrapeMinds appartient à la personne : le serveur la garde chiffrée et n'en renvoie
// que les 4 derniers caractères ; même l'administrateur ne peut pas la lire.
import { deleteGrapeMindsKey, getGrapeMindsKey, getVisionSettings, saveGrapeMindsKey, saveVisionSettings, testGrapeMindsKey } from "../api.js";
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
  const adminVision = cellarOn && profile.user.is_admin;
  let key = cellarOn ? await getGrapeMindsKey() : null;
  const vision = adminVision ? await visionFolds(toast) : null;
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
  if (query?.has("etiquettes") && vision) vision.open();

  return [
    settingsHead(t("connections.title"), "#/reglages/compte"),
    h(
      "div",
      { class: "stack stack--lg" },
      section("c-mine", t("connections.mine"), h("div", { class: "group" },
        linkRow("#/reglages/listo", "send", t("listo.title"), listoState),
        cellarOn && gm.element)),
      vision && section("c-shared", t("connections.shared"), vision.group, h("p", { class: "muted small section-help" }, t("connections.shared.hint"))),
    ),
  ];
}

// --- Lecture des étiquettes (administration) : qui lit (mode), le modèle local (Ollama),
// Claude (clé d'API, plafond mensuel). Trois blocs qui partagent les mêmes réglages.

const MODES = ["local_first", "local", "claude", "off"];

async function visionFolds(toast) {
  let data = await getVisionSettings();
  const mode = fold("c-vision", "camera", t("vision.title"));
  const ollama = fold("c-ollama", "layers", t("vision.local"));
  const claude = fold("c-claude", "ext-link", t("vision.claude"));
  const problem = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });

  async function save(changes, message) {
    replaceChildren(problem);
    try {
      data = await saveVisionSettings(changes);
      toast(message ?? t("common.saved"));
      draw();
      return true;
    } catch (error) {
      replaceChildren(problem, h("p", {}, cellarErrorText(error)));
      problem.focus();
      return false;
    }
  }

  function draw() {
    const focused = document.activeElement?.dataset?.focusKey;
    // Une seule zone d'erreur, dans le bloc où l'on vient d'agir.
    const errorsIn = claude.element.open && !mode.element.open ? claude.body : mode.body;

    mode.state.textContent = data.mode !== "off" && !data.available
      ? t("vision.state.unavailable")
      : t(`vision.mode.${data.mode}`);
    replaceChildren(
      mode.body,
      h("p", { class: "small" }, t("vision.intro")),
      errorsIn === mode.body && problem,
      h("p", { class: data.available ? "notice notice--success" : "notice notice--warn", role: "status" }, t(data.available ? "vision.available" : "vision.unavailable")),
      h("div", { class: "stack stack--xs", role: "radiogroup", "aria-label": t("vision.mode") }, MODES.map((value) =>
        h("label", { class: "option option--tall" },
          h("input", { type: "radio", name: "v-mode", value, checked: data.mode === value, "data-focus-key": `mode:${value}`, onChange: () => save({ mode: value }) }),
          h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t(`vision.mode.${value}`)), h("span", { class: "muted small" }, t(`vision.mode.${value}.hint`)))))),
    );

    ollama.state.textContent = data.ollama.configured ? t("vision.local.state.on", { model: data.ollama.model }) : t("vision.local.state.off");
    replaceChildren(ollama.body, h("p", { class: "small" }, data.ollama.configured ? t("vision.local.on", { model: data.ollama.model }) : t("vision.local.off")));

    claude.state.textContent = data.claude.key_set
      ? t("vision.claude.state.on", { hint: data.claude.key_hint || "····", used: data.claude.used, limit: data.claude.limit })
      : t("vision.claude.state.off");
    const keyInput = h("input", { class: "field secret-text", id: "v-key", type: "password", autocomplete: "off", spellcheck: "false", maxlength: "300" });
    const keyForm = h("form", { class: "stack stack--sm", novalidate: true },
      h("label", { class: "label", for: "v-key" }, t(data.claude.key_set ? "vision.key.replace" : "vision.key")),
      keyInput,
      h("div", {}, h("button", { type: "submit", class: "btn btn--primary btn--fit" }, t("common.save"))));
    keyForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const value = keyInput.value.trim();
      keyInput.value = "";
      if (value) await save({ api_key: value }, t("vision.key.saved"));
    });
    const limit = h("input", { class: "field field--small", id: "v-limit", inputmode: "numeric", maxlength: "5", value: String(data.claude.limit) });
    const limitForm = h("form", { class: "row row--bare", novalidate: true },
      h("label", { class: "row__main", for: "v-limit" }, t("vision.limit")), limit,
      h("button", { type: "submit", class: "btn btn--secondary btn--fit" }, t("common.save")));
    limitForm.addEventListener("submit", (event) => {
      event.preventDefault();
      save({ limit: Number(limit.value) });
    });
    replaceChildren(
      claude.body,
      h("p", { class: "small" }, t("vision.claude.intro", { model: data.claude.model })),
      errorsIn === claude.body && problem,
      data.claude.key_set
        ? h("p", { class: "notice notice--success", role: "status" }, icon("lock"), h("span", {}, t("vision.key.set", { hint: data.claude.key_hint || "····" })))
        : h("p", { class: "notice", role: "status" }, t("vision.key.none")),
      keyForm,
      data.claude.key_set && h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--fit", onClick: async () => {
        const ok = await confirmAction({ title: t("vision.key.delete.title"), confirm: t("vision.key.delete"), danger: true });
        if (ok) await save({ api_key: "" }, t("vision.key.deleted"));
      } }, t("vision.key.delete")),
      limitForm,
      h("p", { class: "muted small" }, t("vision.used", { used: data.claude.used, limit: data.claude.limit })),
      h("p", { class: "muted small" }, t("vision.privacy")),
    );
    if (focused) mode.body.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }
  draw();
  return {
    group: h("div", { class: "group" }, mode.element, ollama.element, claude.element),
    open: () => { mode.element.open = true; },
  };
}
