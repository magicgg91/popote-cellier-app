// Assistants IA (porte MCP) : l'écran « Autoriser » ouvert depuis l'assistant, le bloc
// « Assistants IA » de Réglages › Connexions et le journal de chaque connexion.
// L'accord demande le mot de passe (et le code de double authentification s'il est actif),
// ou, pour une session ouverte par OIDC, une connexion récente auprès du fournisseur.
import { ApiError, approveAssistant, disconnectAllAssistants, disconnectAssistant, getAssistantLog, getAssistantRequest, getAssistants, refuseAssistant, updateAssistant } from "../api.js";
import { choiceList, fold, MODULE_ICONS } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { getLocale, t, tn } from "../i18n.js";
import { confirmAction, formatDay, sheet } from "../recipe-ui.js";

// Après une connexion, on revient sur la page demandée : l'écran « Autoriser » d'un assistant,
// ou la page en cours quand la session a expiré (app.js lit cette clé).
export const NEXT_KEY = "popote.next";

export function rememberNext(hash) {
  if (!/^#\/[A-Za-z0-9_\/?=&%.-]+$/.test(hash) || /^#\/(connexion|deconnecte)\b/.test(hash)) return;
  try {
    sessionStorage.setItem(NEXT_KEY, hash);
  } catch {
    // Sans stockage, la personne rouvrira la demande depuis son assistant.
  }
}

export function takeNext() {
  try {
    const next = sessionStorage.getItem(NEXT_KEY);
    sessionStorage.removeItem(NEXT_KEY);
    return next;
  } catch {
    return null;
  }
}

// Choix faits avant la reconnexion OIDC : la page se recharge au retour, on les reprend.
const CHOICE_KEY = "popote.assistant.choice";

function saveChoice(id, access, modules) {
  try {
    sessionStorage.setItem(CHOICE_KEY, JSON.stringify({ id, access, modules }));
  } catch {
    // Sans stockage, la personne refera son choix.
  }
}

function takeChoice(id) {
  try {
    const saved = JSON.parse(sessionStorage.getItem(CHOICE_KEY) ?? "null");
    sessionStorage.removeItem(CHOICE_KEY);
    return saved?.id === id ? saved : null;
  } catch {
    return null;
  }
}

// Accès (lecture seule ou lecture et écriture) et fonctions partagées : écran « Autoriser » et feuille « Modifier ».
function accessPicker(initial) {
  let access = initial;
  const box = h("div");
  const draw = () => replaceChildren(box, choiceList(t("assistants.access"), [
    { id: "read", title: t("assistants.access.read"), detail: t("assistants.access.read.detail") },
    { id: "write", title: t("assistants.access.write"), detail: t("assistants.access.write.detail") },
  ], access, (value) => { access = value; draw(); box.querySelector("[aria-checked=true]")?.focus(); }));
  draw();
  return { node: box, value: () => access };
}

function moduleRows(modules, chosen, onChange) {
  return modules.map((module) => {
    const mark = h("span", { class: `module-icon ${chosen.has(module) ? "module-icon--on" : ""}` }, icon(MODULE_ICONS[module]));
    const toggle = h("button", { type: "button", role: "switch", class: "switch", "aria-checked": String(chosen.has(module)), "aria-label": t(`module.${module}`) });
    toggle.addEventListener("click", () => {
      if (chosen.has(module)) chosen.delete(module);
      else chosen.add(module);
      toggle.setAttribute("aria-checked", String(chosen.has(module)));
      mark.classList.toggle("module-icon--on", chosen.has(module));
      onChange();
    });
    return h("div", { class: "row" }, mark, h("span", { class: "row__main row__title" }, t(`module.${module}`)), toggle);
  });
}

const ERRORS = ["credentials", "code_invalid", "blocked", "expired", "reauthenticate", "modules_invalid", "assistants_forbidden"];

function errorText(error) {
  const code = error instanceof ApiError ? error.detail?.code : null;
  return t(ERRORS.includes(code) ? `assistants.error.${code}` : "error.save");
}

function infoRow(label, value) {
  return h("div", { class: "row" }, h("span", { class: "row__main row__main--col" }, h("span", { class: "muted small" }, label), h("span", { class: "row__title" }, value)));
}

function clientName(client, host) {
  return client.verified ? t("assistants.client.document", { name: client.name, host }) : t("assistants.client.declared", { name: client.name });
}

// --- Écran « Autoriser un assistant IA » (#/autoriser/<id>).

export async function authorizeView({ params }) {
  let data;
  try {
    data = await getAssistantRequest(params[0]);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) throw error;
    return [
      h("header", { class: "page-head" }, h("div", { class: "page-head__text" }, h("h1", { class: "title" }, t("assistants.authorize.title")))),
      h("div", { class: "empty stack" }, h("p", {}, errorText(error)), h("a", { class: "btn btn--secondary", href: "#/" }, t("assistants.authorize.home"))),
    ];
  }
  const saved = takeChoice(params[0]);
  const access = accessPicker(saved?.access === "write" ? "write" : "read");
  const chosen = new Set(saved ? data.modules.filter((m) => saved.modules?.includes(m)) : data.modules);
  const problem = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
  const password = h("input", { class: "field", id: "a-password", type: "password", autocomplete: "current-password", maxlength: "500" });
  const code = h("input", { class: "field", id: "a-code", inputmode: "numeric", autocomplete: "one-time-code", maxlength: "40" });
  const approve = h("button", { type: "submit", class: "btn btn--primary btn--block btn--lg", disabled: chosen.size === 0 }, t("assistants.authorize.allow"));
  const refuse = h("button", { type: "button", class: "btn btn--secondary btn--block" }, t("assistants.authorize.refuse"));

  let proof = null;
  if (data.proof === "password") {
    proof = h("div", { class: "stack stack--sm" },
      h("div", { class: "form-row" }, h("label", { class: "label", for: "a-password" }, t("assistants.authorize.password")), password),
      data.totp && h("div", { class: "form-row" }, h("label", { class: "label", for: "a-code" }, t("assistants.authorize.code")), code));
  } else if (data.proof === "oidc" && !data.fresh) {
    approve.disabled = true;
    proof = h("div", { class: "stack stack--sm" },
      h("p", { class: "small" }, t("assistants.authorize.reconnect.text", { name: data.oidc?.name ?? "" })),
      h("a", { class: "btn btn--secondary btn--block", href: "/auth/oidc", onClick: () => {
        rememberNext(location.hash);
        saveChoice(params[0], access.value(), [...chosen]);
      } }, icon("user"), t("auth.oidc.button", { name: data.oidc?.name ?? "" })));
  }

  const form = h("form", { class: "stack", novalidate: true },
    h("p", { class: "notice notice--warn" }, icon("info", "icon--sm"), h("span", {}, t("assistants.authorize.warning"))),
    h("div", { class: "group" },
      infoRow(t("assistants.authorize.app"), clientName(data.client, data.redirect_host)),
      infoRow(t("assistants.authorize.return"), data.redirect_host),
      infoRow(t("assistants.authorize.account"), data.account.name || data.account.username)),
    h("p", { class: "muted small" }, t("assistants.authorize.check", { host: data.redirect_host })),
    h("div", { class: "card stack stack--sm" }, h("p", { class: "label" }, t("assistants.access")), access.node),
    h("div", { class: "card stack stack--sm" },
      h("p", { class: "label" }, t("assistants.authorize.sees")),
      data.modules.length
        ? h("div", { class: "group group--flat" }, moduleRows(data.modules, chosen, () => { approve.disabled = chosen.size === 0; }))
        : h("p", { class: "muted small" }, t("assistants.authorize.no_module")),
      h("p", { class: "muted small" }, t("assistants.authorize.households"))),
    proof,
    problem,
    approve,
    refuse);

  async function leave(action) {
    replaceChildren(problem);
    approve.disabled = refuse.disabled = true;
    try {
      const { redirect } = await action();
      location.href = redirect;
    } catch (error) {
      replaceChildren(problem, h("p", {}, errorText(error)));
      problem.focus();
      approve.disabled = chosen.size === 0;
      refuse.disabled = false;
      password.value = "";
      code.value = "";
    }
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (data.proof === "password" && !password.value) {
      replaceChildren(problem, h("p", {}, t("assistants.error.credentials")));
      password.focus();
      return;
    }
    leave(() => approveAssistant(params[0], { access: access.value(), modules: data.modules.filter((m) => chosen.has(m)), password: password.value, code: code.value.trim() }));
  });
  refuse.addEventListener("click", () => leave(() => refuseAssistant(params[0])));
  return [
    h("header", { class: "page-head" },
      h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, t("app.name")), h("h1", { class: "title" }, t("assistants.authorize.title")))),
    form,
  ];
}

// --- Réglages › Connexions › Assistants IA.

function since(iso) {
  const minutes = Math.round((Date.now() - Date.parse(iso)) / 60000);
  const format = new Intl.RelativeTimeFormat(getLocale(), { numeric: "auto", style: "short" });
  if (!(minutes >= 1)) return format.format(0, "minute");
  if (minutes < 60) return format.format(-minutes, "minute");
  const hours = Math.round(minutes / 60);
  return hours < 24 ? format.format(-hours, "hour") : format.format(-Math.round(hours / 24), "day");
}

const day = (iso) => formatDay(iso.slice(0, 10), { day: "numeric", month: "long" });
const LINKS = { recipe: (id) => `#/recettes/${id}`, bottle: (id) => `#/cave/${id}`, product: (id) => `#/stock/${id}`, meal: () => "#/semaine" };

function when(iso) {
  const moment = new Date(iso);
  const time = new Intl.DateTimeFormat(getLocale(), { hour: "2-digit", minute: "2-digit" }).format(moment);
  return t("assistants.log.when", { day: day(iso), time });
}

async function logSheet(connection, onDisconnect) {
  const { entries } = await getAssistantLog(connection.id);
  const items = entries.map((entry) => {
    const text = entry.kind === "write"
      ? t(`assistants.log.${entry.tool}`, { what: entry.summary })
      : tn("assistants.log.read", entry.count, { tool: t(`assistants.tool.${entry.tool}`), n: entry.count });
    const link = entry.kind === "write" && entry.target_id && LINKS[entry.target_type];
    return h("li", { class: "assistant-log__item" },
      h("p", { class: "small" }, text, link && " ", link && h("a", { href: LINKS[entry.target_type](entry.target_id), onClick: () => dialog.close() }, t("assistants.log.open"))),
      h("p", { class: "muted small" }, when(entry.at)));
  });
  const dialog = sheet(t("assistants.log.title", { name: connection.client.name }),
    h("p", { class: "muted small" }, t("assistants.log.intro", { name: connection.client.name })),
    items.length ? h("ul", { class: "assistant-log" }, items) : h("p", { class: "muted" }, t("assistants.log.empty")),
    h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: async () => {
      dialog.close();
      await onDisconnect();
    } }, t("assistants.disconnect.named", { name: connection.client.name })));
}

function editSheet(connection, modules, onSaved) {
  const access = accessPicker(connection.access);
  const shown = modules.length ? modules : connection.modules;
  const chosen = new Set(connection.modules.filter((m) => shown.includes(m)));
  const problem = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
  const save = h("button", { type: "submit", class: "btn btn--primary", disabled: chosen.size === 0 }, t("common.save"));
  const form = h("form", { class: "stack", novalidate: true },
    access.node,
    h("div", { class: "stack stack--xs" },
      h("p", { class: "label" }, t("assistants.authorize.sees")),
      h("div", { class: "group group--flat" }, moduleRows(shown, chosen, () => { save.disabled = chosen.size === 0; }))),
    h("p", { class: "muted small" }, t("assistants.edit.hint", { name: connection.client.name })),
    problem,
    h("div", { class: "sheet__actions" },
      h("button", { type: "button", class: "btn btn--secondary", onClick: () => dialog.close() }, t("common.cancel")),
      save));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    save.disabled = true;
    replaceChildren(problem);
    try {
      const data = await updateAssistant(connection.id, { access: access.value(), modules: shown.filter((m) => chosen.has(m)) });
      dialog.close();
      onSaved(data);
    } catch (error) {
      replaceChildren(problem, h("p", {}, errorText(error)));
      problem.focus();
      save.disabled = chosen.size === 0;
    }
  });
  const dialog = sheet(t("assistants.edit.title", { name: connection.client.name }), form);
}

export async function assistantsFold({ toast }) {
  let data = await getAssistants();
  if (!data.enabled) return null;
  const box = fold("c-assistants", "sparkle", t("assistants.title"));

  async function disconnect(connection) {
    const ok = await confirmAction({
      title: t("assistants.disconnect.title", { name: connection.client.name }), text: t("assistants.disconnect.text"),
      confirm: t("assistants.disconnect"), danger: true,
    });
    if (!ok) return;
    data = await disconnectAssistant(connection.id);
    toast(t("assistants.disconnected"));
    draw();
  }

  function connectionItem(connection) {
    const chips = [
      h("span", { class: `chip ${connection.access === "write" ? "chip--accent" : ""}` }, t(`assistants.access.${connection.access}`)),
      ...connection.modules.map((module) => h("span", { class: "chip" }, t(`module.${module}`))),
    ];
    const used = connection.last_used_at ? t("assistants.used", { when: since(connection.last_used_at) }) : t("assistants.unused");
    return h("div", { class: "assistant-conn" },
      h("span", { class: "module-icon module-icon--on" }, icon("shield")),
      h("div", { class: "row__main row__main--col assistant-conn__main" },
        h("span", { class: "row__title" }, connection.client.name),
        h("span", { class: "muted small" }, t(connection.client.verified ? "assistants.host.document" : "assistants.host.declared", { host: connection.redirect_host })),
        h("div", { class: "assistant-conn__chips" }, chips),
        h("span", { class: "muted small" }, t("assistants.connected", { day: day(connection.created_at), used }))),
      h("div", { class: "assistant-conn__actions" },
        h("div", { class: "grid-2" },
          h("button", { type: "button", class: "btn btn--secondary", onClick: () => logSheet(connection, () => disconnect(connection)) }, t("assistants.log.button")),
          h("button", { type: "button", class: "btn btn--secondary", "aria-label": t("assistants.edit.named", { name: connection.client.name }), onClick: () => editSheet(connection, data.modules ?? [], (next) => {
            data = next;
            toast(t("assistants.edit.done"));
            draw();
          }) }, icon("pencil", "icon--sm"), t("assistants.edit"))),
        h("div", { class: "row-actions row-actions--wrap" },
          h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--fit", "aria-label": t("assistants.disconnect.named", { name: connection.client.name }), onClick: () => disconnect(connection) }, t("assistants.disconnect")))));
  }

  function draw() {
    const count = data.connections.length;
    box.state.textContent = count ? tn("assistants.state", count, { n: count }) : t("assistants.state.none");
    replaceChildren(box.body,
      h("p", { class: "small" }, t("assistants.intro")),
      h("div", { class: "stack stack--xs" },
        h("p", { class: "label" }, t("assistants.address")),
        h("p", { class: "assistant-url" }, data.address),
        h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: async () => {
          try {
            await navigator.clipboard.writeText(data.address);
            toast(t("assistants.copied"));
          } catch {
            toast(t("shopping.copy_failed"));
          }
        } }, icon("copy", "icon--sm"), t("assistants.copy"))),
      h("p", { class: "label" }, t("assistants.connections", { n: count })),
      count ? h("div", { class: "stack stack--sm" }, data.connections.map(connectionItem)) : h("p", { class: "muted small" }, t("assistants.none")),
      count > 1 && h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: async () => {
        const ok = await confirmAction({ title: t("assistants.disconnect_all.title"), text: t("assistants.disconnect.text"), confirm: t("assistants.disconnect_all"), danger: true });
        if (!ok) return;
        data = await disconnectAllAssistants();
        toast(t("assistants.disconnected"));
        draw();
      } }, t("assistants.disconnect_all")),
      h("p", { class: "muted small" }, h("a", { class: "link-tap", href: "#/aide/assistants-ia" }, t("assistants.guide"))));
  }
  draw();
  return box;
}
