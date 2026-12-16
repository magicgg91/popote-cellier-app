// Administration › Réglages › Sécurité : noms du réseau local que les services de chacun peuvent
// joindre, nom de navigateur envoyé aux sites de recettes, et journal de sécurité (connexions,
// comptes, double authentification…).
import { ApiError, getAuditLog, getBrowserName, getLocalHosts, saveBrowserName, saveLocalHosts } from "../api.js";
import { fold } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { getLocale, t, tn } from "../i18n.js";

export async function localHostsFold({ toast }) {
  const box = fold("a-local", "layers", t("admin.local.title"));
  let data = await getLocalHosts();
  const problem = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });

  function draw() {
    box.state.textContent = data.hosts.length ? tn("admin.local.state", data.hosts.length, { count: data.hosts.length }) : t("admin.local.state.none");
    const input = h("textarea", {
      class: "field", id: "local-hosts", rows: "4", autocomplete: "off", spellcheck: "false", autocapitalize: "none",
      placeholder: t("admin.local.placeholder"), "aria-describedby": "local-hosts-help",
    });
    input.value = data.hosts.join("\n");
    const submit = h("button", { type: "submit", class: "btn btn--primary btn--fit" }, t("common.save"));
    const form = h("form", { class: "stack stack--sm", novalidate: true },
      h("label", { class: "label", for: "local-hosts" }, t("admin.local.label")), input, h("div", {}, submit));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      replaceChildren(problem);
      submit.disabled = true;
      try {
        data = await saveLocalHosts(input.value.split(/[\s,]+/).filter(Boolean));
        toast(t("common.saved"));
        draw();
      } catch (error) {
        const code = error instanceof ApiError && error.detail?.code;
        replaceChildren(problem, h("p", {}, t(code === "local_host_invalid" || code === "local_hosts_too_many" ? `admin.local.error.${code}` : "error.server")));
        problem.focus();
      } finally {
        submit.disabled = false;
      }
    });
    replaceChildren(box.body, h("p", { class: "muted small", id: "local-hosts-help" }, t("admin.local.help")), problem, form);
  }
  draw();
  return box.element;
}

// Même règle que le serveur : 8 à 200 caractères simples, sans espace au début ni à la fin.
const BROWSER_NAME = /^[\x20-\x7e]{8,200}$/;

export async function browserNameFold({ toast }) {
  const box = fold("a-browser", "search", t("admin.browser.title"));
  let data = await getBrowserName();
  const problem = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });

  function draw() {
    box.state.textContent = t(data.user_agent ? "admin.browser.state.custom" : "admin.browser.state.default");
    const input = h("textarea", {
      class: "field field--mono", id: "browser-name", rows: "5", autocomplete: "off", spellcheck: "false", autocapitalize: "none",
      placeholder: data.default, "aria-describedby": "browser-name-help browser-name-note",
    });
    input.value = data.user_agent || "";
    const mine = h("button", { type: "button", class: "btn btn--secondary btn--fit" }, icon("phone"), t("admin.browser.use"));
    mine.addEventListener("click", () => {
      input.value = navigator.userAgent;
      input.focus();
    });
    const reset = h("button", { type: "button", class: "btn btn--ghost btn--fit" }, icon("reset"), t("admin.browser.reset"));
    reset.addEventListener("click", () => {
      input.value = "";
      input.focus();
    });
    const submit = h("button", { type: "submit", class: "btn btn--primary btn--fit" }, t("common.save"));
    const form = h("form", { class: "stack stack--sm", novalidate: true },
      h("label", { class: "label", for: "browser-name" }, t("admin.browser.label")), input,
      h("div", { class: "filter-row filter-row--wrap" }, mine, reset),
      h("p", { class: "muted small", id: "browser-name-note" }, t("admin.browser.note")),
      h("div", {}, submit));
    const invalid = () => {
      replaceChildren(problem, h("p", {}, t("admin.browser.error.browser_name_invalid")));
      problem.focus();
    };
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      replaceChildren(problem);
      const value = input.value.trim();
      if (value && !BROWSER_NAME.test(value)) {
        invalid();
        return;
      }
      submit.disabled = true;
      try {
        data = await saveBrowserName(value);
        toast(t("common.saved"));
        draw();
      } catch (error) {
        if (error instanceof ApiError && error.detail?.code === "browser_name_invalid") {
          invalid();
        } else {
          replaceChildren(problem, h("p", {}, t("error.server")));
          problem.focus();
        }
      } finally {
        submit.disabled = false;
      }
    });
    replaceChildren(box.body, h("p", { class: "muted small", id: "browser-name-help" }, t("admin.browser.help")), problem, form);
  }
  draw();
  return box.element;
}

function formatDateTime(iso) {
  return new Intl.DateTimeFormat(getLocale(), { dateStyle: "short", timeStyle: "short" }).format(new Date(iso));
}

// Le nom de navigateur n'est jamais journalisé : seulement « personnalisé » ou « par défaut ».
function detail(entry) {
  return entry.action === "browser_name" && ["custom", "default"].includes(entry.detail) ? t(`admin.browser.state.${entry.detail}`) : entry.detail;
}

// Une ligne du journal : quoi, qui (et sur quel compte), quand, depuis quelle adresse.
function auditRow(entry) {
  const who = entry.actor && entry.target && entry.actor !== entry.target
    ? t("admin.audit.by_on", { actor: entry.actor, target: entry.target })
    : entry.actor || entry.target || t("admin.audit.nobody");
  const meta = [formatDateTime(entry.at), entry.ip].filter(Boolean).join(" · ");
  return h("li", { class: "row" },
    h("span", { class: "row__main row__main--col" },
      h("span", { class: "row__title" }, t(`admin.audit.action.${entry.action}`), entry.detail && h("span", { class: "muted small" }, ` (${detail(entry)})`)),
      h("span", { class: "muted small" }, who),
      h("span", { class: "muted small" }, meta)));
}

export function auditFold() {
  const box = fold("a-audit", "shield", t("admin.audit.title"));
  box.state.textContent = t("admin.audit.state");
  const list = h("ul", { class: "group group--flat", "aria-label": t("admin.audit.title") });
  const more = h("button", { type: "button", class: "btn btn--secondary btn--fit" }, t("admin.audit.more"));
  const problem = h("p", { class: "muted small", role: "status" });
  let last = null;
  let loaded = false;

  async function load() {
    more.disabled = true;
    try {
      const page = await getAuditLog(last);
      list.append(...page.entries.map(auditRow));
      last = page.entries.at(-1)?.id ?? last;
      more.hidden = !page.more;
      if (!list.children.length) problem.textContent = t("admin.audit.empty");
    } catch {
      problem.textContent = t("error.server");
    } finally {
      more.disabled = false;
    }
  }
  more.addEventListener("click", load);
  // Chargé à la première ouverture seulement.
  box.element.addEventListener("toggle", () => {
    if (box.element.open && !loaded) {
      loaded = true;
      load();
    }
  });
  replaceChildren(box.body, problem, list, h("div", {}, more));
  return box.element;
}
