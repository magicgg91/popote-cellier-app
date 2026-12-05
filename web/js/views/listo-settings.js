// Réglages › Listo : adresse du Listo de la personne, connexion et déconnexion.
// La connexion se donne une fois, sur l'écran « Autoriser un assistant IA » de Listo.
import { ApiError, connectListo, disconnectListo, getListo, getProfile, resumeListo, saveListoUrl } from "../api.js";
import { field } from "../auth-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { listoErrorText } from "../listo.js";
import { confirmAction, formatDay } from "../recipe-ui.js";

const RETURNS = ["connected", "denied", "session", "expired", "read_only", "failed", "unreachable"];

const errorOf = (error) => (error instanceof ApiError && error.detail && typeof error.detail === "object" ? error.detail : {});

export async function listoSettingsView({ query, state, toast, rerender }) {
  const data = await getListo();
  // Le profil garde l'état de la liaison : il décide où « Envoyer à Listo » apparaît.
  const refresh = async () => {
    state.profile = await getProfile();
    rerender();
  };
  const back = query.get("retour");
  const returned = RETURNS.includes(back) ? back : null;
  if (returned) {
    // Une seule fois : l'adresse perd son « ?retour= ».
    history.replaceState(null, "", "#/reglages/listo");
    state.profile = await getProfile();
  }

  const url = field("listo-url", t("listo.url"), {
    type: "url", inputmode: "url", autocomplete: "off", spellcheck: "false", value: data.url, placeholder: "https://listo.exemple.fr", maxlength: "300",
  }, t("listo.url.hint"));
  const urlProblem = h("p", { class: "small warn-text", role: "alert" });
  const save = h("button", { type: "button", class: "btn btn--secondary", onClick: async () => {
    const value = url.input.value.trim();
    if (value === data.url) return;
    if (data.status === "connected") {
      const ok = await confirmAction({ title: t("listo.url.change.title"), text: t("listo.url.change.text"), confirm: t("listo.url.change.confirm") });
      if (!ok) return;
    }
    save.disabled = true;
    urlProblem.textContent = "";
    try {
      await saveListoUrl(value);
      toast(t(value ? "listo.url.saved" : "listo.url.removed"));
      await refresh();
    } catch (error) {
      const { code, message } = errorOf(error);
      urlProblem.textContent = listoErrorText(code, message);
      url.input.setAttribute("aria-invalid", "true");
      save.disabled = false;
    }
  } }, t("listo.url.save"));

  // Application installée sur iPhone : Listo s'ouvre dans une fenêtre à part, qui revient sans
  // la session de Popote. La connexion se termine ici, quand on revient dans Popote.
  let watching = false;
  function watchReturn() {
    if (watching) return;
    watching = true;
    let busy = false;
    const stop = () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("focus", check);
    };
    async function check() {
      if (!body.isConnected) return stop();
      if (busy || document.visibilityState !== "visible") return;
      busy = true;
      try {
        const { result } = await resumeListo();
        if (result === "waiting") return;
        stop();
        if (result === "none") {
          // Terminée ailleurs (même session dans la fenêtre de Listo) : l'écran se met à jour.
          if ((await getListo()).status === "connected") location.hash = "#/reglages/listo?retour=connected";
          return;
        }
        location.hash = `#/reglages/listo?retour=${result}`;
      } catch {
        // Réseau coupé : nouvel essai au tour suivant.
      } finally {
        busy = false;
      }
    }
    const timer = setInterval(check, 2500);
    document.addEventListener("visibilitychange", check);
    window.addEventListener("focus", check);
  }

  async function connect() {
    try {
      const { authorize_url: target } = await connectListo();
      watchReturn();
      // Même onglet : Listo revient sur Popote après « Autoriser » ou « Refuser ».
      location.href = target;
    } catch (error) {
      const { code, message } = errorOf(error);
      toast(listoErrorText(code, message));
    }
  }

  async function disconnect() {
    const ok = await confirmAction({ title: t("listo.disconnect.title"), text: t("listo.disconnect.text"), confirm: t("listo.disconnect"), danger: true });
    if (!ok) return;
    await disconnectListo();
    toast(t("listo.disconnected"));
    await refresh();
  }

  const connectButton = (label) => h("button", { type: "button", class: "btn btn--primary btn--block btn--lg", onClick: connect }, icon("link"), t(label));
  const howTo = h("div", { class: "card stack stack--sm" },
    h("p", {}, t("listo.connect.before")),
    h("ol", { class: "listo-steps" }, ["1", "2", "3"].map((n) => h("li", {}, t(`listo.connect.step${n}`)))),
    h("p", { class: "muted small" }, t("listo.connect.device")));

  let connection = null;
  if (data.url && data.status === "connected") {
    connection = h("section", { class: "stack", "aria-labelledby": "listo-state" },
      h("h2", { class: "section-title", id: "listo-state" }, t("listo.connection")),
      h("p", { class: "notice notice--success", role: "status" }, icon("check"),
        h("span", {}, t("listo.connected", { date: formatDay(data.connected_at.slice(0, 10), { day: "numeric", month: "long", year: "numeric" }) }))),
      h("p", { class: "muted small" }, t("listo.connected.hint")),
      h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: disconnect }, t("listo.disconnect")));
  } else if (data.url) {
    connection = h("section", { class: "stack", "aria-labelledby": "listo-state" },
      h("h2", { class: "section-title", id: "listo-state" }, t("listo.connection")),
      data.status === "lost" && h("p", { class: "notice notice--warn", role: "alert" }, t("listo.lost")),
      data.pending && !returned && h("p", { class: "notice", role: "status" }, icon("clock"), h("span", {}, t("listo.pending"))),
      howTo,
      connectButton(data.status === "lost" ? "listo.reconnect" : "listo.connect"));
  }

  const body = h("div", { class: "stack stack--lg" });
  if (data.pending && data.status !== "connected" && !returned) watchReturn();
  return [
    h("header", { class: "page-head" },
      h("a", { class: "icon-btn icon-btn--flat", href: "#/reglages/connexions", "aria-label": t("common.back") }, icon("chev-l")),
      h("h1", { class: "title page-head__text" }, t("listo.title"))),
    replaceChildren(body,
      returned && h("p", { class: `notice ${returned === "connected" ? "notice--success" : "notice--warn"}`, role: "status" },
        t(`listo.return.${returned}`)),
      h("p", { class: "muted" }, t("listo.intro")),
      h("section", { class: "stack stack--sm", "aria-labelledby": "listo-address" },
        h("h2", { class: "section-title", id: "listo-address" }, t("listo.address")),
        h("div", { class: "card stack stack--sm" }, url.node, urlProblem, h("div", {}, save))),
      connection,
      h("p", { class: "muted small" }, h("a", { href: "#/aide/listo" }, t("listo.help")))),
  ];
}

// Fin de l'autorisation dans la fenêtre à part de Listo (sans la session de Popote).
export function listoElsewhereView() {
  return [
    h(
      "div",
      { class: "empty", style: "min-height: 70vh; align-content: center" },
      icon("check", "icon--lg"),
      h("h1", { class: "title" }, t("listo.elsewhere.title")),
      h("p", {}, t("listo.elsewhere.text")),
    ),
  ];
}
