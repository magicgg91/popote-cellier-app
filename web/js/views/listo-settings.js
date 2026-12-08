// Bloc Listo de Réglages › Connexions : adresse du Listo de la personne, connexion et
// déconnexion. La connexion se donne une fois, sur l'écran « Autoriser un assistant IA » de Listo.
// Listo revient sur #/reglages/connexions?listo&retour=… : le bloc s'ouvre avec le résultat.
import { ApiError, connectListo, disconnectListo, getListo, getProfile, listoCancel, listoQueue, listoRetry, resumeListo, saveListoUrl } from "../api.js";
import { field } from "../auth-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";
import { listoErrorText } from "../listo.js";
import { confirmAction, formatDay } from "../recipe-ui.js";

const RETURNS = ["connected", "denied", "session", "expired", "read_only", "failed", "unreachable"];

export const LISTO_SETTINGS = "#/reglages/connexions?listo";

const errorOf = (error) => (error instanceof ApiError && error.detail && typeof error.detail === "object" ? error.detail : {});

const day = (iso) => formatDay(iso.slice(0, 10), { day: "numeric", month: "long" });
const namesOf = (entry) => entry.names.join(", ") + (entry.count > entry.names.length ? "…" : "");

// Envois gardés parce que Listo ne répondait pas : annuler, réessayer ; un envoi abandonné
// après 7 jours est signalé jusqu'à ce qu'on le masque.
function outboxBox(initial, toast, onChange) {
  const box = h("div", { class: "stack stack--sm" });
  function draw(queue) {
    onChange(queue);
    const cancel = (entry, label) => async () => {
      try {
        draw(await listoCancel(entry.id));
      } catch {
        draw(await listoQueue());
      }
      if (label) toast(label);
    };
    const retry = h("button", {
      type: "button", class: "btn btn--secondary btn--fit",
      onClick: async () => {
        retry.disabled = true;
        try {
          const result = await listoRetry();
          toast(result.sent ? tn("listo.sent", result.sent, { n: result.sent }) : t("listo.wait.still"));
          draw(result);
        } catch {
          retry.disabled = false;
          toast(t("error.server"));
        }
      },
    }, icon("refresh"), t("listo.wait.retry"));
    replaceChildren(box,
      queue.waiting.length > 0 && h("section", { class: "stack stack--sm", "aria-labelledby": "listo-wait" },
        h("h3", { class: "label", id: "listo-wait" }, t("listo.wait.title", { n: queue.waiting.length })),
        h("p", { class: "muted small" }, t("listo.wait.every")),
        h("div", { class: "group" }, queue.waiting.map((entry) => h("div", { class: "row" },
          h("span", { class: "row__main row__main--col" },
            h("span", { class: "row__title" }, tn("listo.wait.item", entry.count, { n: entry.count, names: namesOf(entry) })),
            h("span", { class: "muted small" }, t("listo.wait.dates", { date: day(entry.created_at), until: day(entry.expires_at) }))),
          h("button", {
            type: "button", class: "btn btn--ghost btn--danger-text btn--fit", "aria-label": t("listo.wait.cancel.of", { names: namesOf(entry) }),
            onClick: cancel(entry, t("listo.wait.cancelled")),
          }, t("common.cancel"))))),
        h("div", {}, retry)),
      queue.abandoned.map((entry) => h("p", { class: "notice notice--warn", role: "status" }, icon("info"),
        h("span", { class: "spacer" }, t("listo.wait.abandoned", { names: namesOf(entry), date: day(entry.created_at) })),
        h("button", { type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("listo.wait.dismiss"), onClick: cancel(entry) }, icon("close")))));
  }
  draw(initial);
  return box;
}

export async function listoPanel({ query, state, toast, rerender, onQueue = () => {} }) {
  const [data, queue] = await Promise.all([getListo(), listoQueue().catch(() => ({ waiting: [], abandoned: [] }))]);
  // Le profil garde l'état de la liaison : il décide où « Envoyer à Listo » apparaît.
  // La page se redessine : l'adresse garde « ?listo » pour que le bloc reste ouvert.
  const refresh = async () => {
    state.profile = await getProfile();
    history.replaceState(null, "", LISTO_SETTINGS);
    rerender();
  };
  const back = query.get("retour");
  const returned = RETURNS.includes(back) ? back : null;
  if (returned) {
    // Une seule fois : l'adresse perd son « ?retour= ».
    history.replaceState(null, "", LISTO_SETTINGS);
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
          if ((await getListo()).status === "connected") location.hash = `${LISTO_SETTINGS}&retour=connected`;
          return;
        }
        location.hash = `${LISTO_SETTINGS}&retour=${result}`;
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
    h("ol", { class: "listo-steps" }, ["1", "2", "3"].map((n) => h("li", {}, t(`listo.connect.step${n}`)))));

  let connection = null;
  if (data.url && data.status === "connected") {
    connection = h("div", { class: "stack stack--sm" },
      h("p", { class: "notice notice--success", role: "status" }, icon("check"),
        h("span", {}, t("listo.connected", { date: formatDay(data.connected_at.slice(0, 10), { day: "numeric", month: "long", year: "numeric" }) }))),
      h("div", {}, h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--fit", onClick: disconnect }, t("listo.disconnect"))));
  } else if (data.url) {
    connection = h("div", { class: "stack stack--sm" },
      data.status === "lost" && h("p", { class: "notice notice--warn", role: "alert" }, t("listo.lost")),
      data.pending && !returned && h("p", { class: "notice", role: "status" }, icon("clock"), h("span", {}, t("listo.pending"))),
      howTo,
      connectButton(data.status === "lost" ? "listo.reconnect" : "listo.connect"));
  }

  const body = h("div", { class: "stack" });
  if (data.pending && data.status !== "connected" && !returned) watchReturn();
  replaceChildren(body,
    returned && h("p", { class: `notice ${returned === "connected" ? "notice--success" : "notice--warn"}`, role: "status" },
      t(`listo.return.${returned}`)),
    h("div", { class: "stack stack--sm" }, url.node, urlProblem, h("div", {}, save)),
    connection,
    (queue.waiting.length > 0 || queue.abandoned.length > 0) && outboxBox(queue, toast, onQueue),
    h("p", { class: "muted small" }, h("a", { class: "link-tap", href: "#/aide/listo" }, t("listo.help"))));
  // returned : la page doit ouvrir le bloc pour montrer le résultat de la connexion.
  return { body, returned };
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
