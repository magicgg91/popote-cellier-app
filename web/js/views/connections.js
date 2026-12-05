// Réglages › Connexions : services reliés au compte (Listo, GrapeMinds).
// La clé GrapeMinds appartient à la personne : le serveur la garde chiffrée et n'en renvoie
// que les 4 derniers caractères ; même l'administrateur ne peut pas la lire.
// Plus bas : réglages de la lecture des étiquettes (administration).
import { deleteGrapeMindsKey, getGrapeMindsKey, getVisionSettings, saveGrapeMindsKey, saveVisionSettings, testGrapeMindsKey } from "../api.js";
import { cellarErrorText, number } from "../cellar-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { confirmAction, formatDay } from "../recipe-ui.js";
import { linkRow, section, settingsHead } from "./settings.js";

const longDay = (iso) => formatDay(iso.slice(0, 10), { day: "numeric", month: "long", year: "numeric" });

export async function connectionsView({ profile, toast }) {
  const cellarOn = profile.modules.some((module) => module.id === "cellar" && module.allowed);
  let key = cellarOn ? await getGrapeMindsKey() : null;
  const listoHint = t(profile.listo?.status === "connected" ? "listo.hint.connected" : "listo.hint");
  const gmBox = h("div", { class: "card stack" });
  const problem = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });

  function showError(error) {
    replaceChildren(problem, h("p", {}, cellarErrorText(error)));
    problem.focus();
  }

  function drawKey() {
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
      gmBox,
      h("p", {}, t("connections.gm.intro")),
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

  return [
    settingsHead(t("connections.title"), "#/reglages/compte"),
    h(
      "div",
      { class: "stack stack--lg" },
      h("p", { class: "muted" }, t("connections.intro")),
      section("c-listo", t("listo.title"), h("div", { class: "group" }, linkRow("#/reglages/listo", "send", t("listo.title"), listoHint))),
      cellarOn && section("c-gm", t("connections.grapeminds"), gmBox),
    ),
  ];
}

// --- Lecture des étiquettes (administration) : mode, plafond mensuel de Claude, clé d'API.

const MODES = ["local_first", "local", "claude", "off"];

export async function visionSettingsView({ toast }) {
  let data = await getVisionSettings();
  const box = h("div", { class: "stack stack--lg" });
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
      box,
      h("p", { class: "muted" }, t("vision.intro")),
      problem,
      h("p", { class: data.available ? "notice notice--success" : "notice notice--warn", role: "status" }, t(data.available ? "vision.available" : "vision.unavailable")),
      h(
        "section",
        { class: "stack stack--sm", "aria-labelledby": "v-mode" },
        h("h2", { class: "section-title", id: "v-mode" }, t("vision.mode")),
        h("div", { class: "stack stack--xs", role: "radiogroup", "aria-label": t("vision.mode") }, MODES.map((mode) =>
          h("label", { class: "option option--tall" },
            h("input", { type: "radio", name: "v-mode", value: mode, checked: data.mode === mode, "data-focus-key": `mode:${mode}`, onChange: () => save({ mode }) }),
            h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t(`vision.mode.${mode}`)), h("span", { class: "muted small" }, t(`vision.mode.${mode}.hint`)))))),
      ),
      h(
        "section",
        { class: "stack stack--sm", "aria-labelledby": "v-local" },
        h("h2", { class: "section-title", id: "v-local" }, t("vision.local")),
        h("p", { class: "card small" }, data.ollama.configured ? t("vision.local.on", { model: data.ollama.model }) : t("vision.local.off")),
      ),
      h(
        "section",
        { class: "stack stack--sm", "aria-labelledby": "v-claude" },
        h("h2", { class: "section-title", id: "v-claude" }, t("vision.claude")),
        h("div", { class: "card stack" },
          h("p", { class: "small" }, t("vision.claude.intro", { model: data.claude.model })),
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
          h("p", { class: "muted small" }, t("vision.privacy"))),
      ),
    );
    if (focused) box.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }
  draw();
  return [settingsHead(t("vision.title")), box];
}
