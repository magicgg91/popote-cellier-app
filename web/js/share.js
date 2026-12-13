// Partager une recette, une bouteille ou une invitation à un repas : un lien public, ouvert sans compte.
// Toucher « Partager » ouvre le menu de partage du téléphone (messageries, Copier…), avec un
// message pré-rédigé. La première fois seulement, une feuille dit ce qui sera montré et demande
// confirmation (créer un lien public est une action à valider). Sans menu de partage
// (certains ordinateurs), le lien est copié.
import { createLink, deleteLink, findLink } from "./api.js";
import { h, icon, replaceChildren } from "./dom.js";
import { t, tn } from "./i18n.js";
import { confirmAction, formatDay, sheet } from "./recipe-ui.js";

// kind : « recipe », « bottle » ou « meal ». Renvoie le bouton (de l'en-tête, ou un grand bouton
// libellé avec « label ») et la ligne d'état du lien (« Lien public actif · ouvert 3 fois ·
// Retirer »), cachés tant qu'ils ne servent pas.
export function shareControls({ kind, objectId, title, toast, flat = false, label = "" }) {
  let state = { enabled: false, link: null };
  const button = h("button", {
    type: "button",
    class: label ? "btn btn--primary btn--block btn--lg" : flat ? "icon-btn icon-btn--flat" : "icon-btn icon-btn--glass",
    "aria-label": label ? null : t("share.button"),
    "data-focus-key": "share",
    onClick: () => (state.link ? send(state.link) : confirmFirst()),
  }, icon("send"), label || null);
  const status = h("div", { class: "share-status" });

  function draw() {
    button.hidden = !state.enabled;
    status.hidden = !(state.enabled && state.link);
    if (status.hidden) return replaceChildren(status);
    const link = state.link;
    replaceChildren(
      status,
      icon("link", "muted"),
      h("span", { class: "share-status__text small" },
        h("span", { class: "strong" }, t("share.status")),
        " · ",
        h("span", { class: "muted" }, t("share.status.since", { date: formatDay(link.created_at.slice(0, 10)) }), " · ", tn("share.status.opened", link.opened, { n: link.opened }))),
      h("button", { type: "button", class: "btn btn--ghost btn--fit", "aria-label": t("share.remove.label"), onClick: remove }, t("share.remove")),
    );
  }

  findLink(kind, objectId).then((found) => {
    state = found;
    draw();
  }).catch(() => {});
  draw();

  // Menu de partage du téléphone ; s'il manque, le lien est copié.
  // note : avertissement à montrer avec le partage (adresse publique différente).
  function send(link, note = "") {
    const text = t(`share.message.${kind}`, { title });
    if (navigator.share) {
      if (note) toast(note);
      navigator.share({ title, text, url: link.url }).catch((error) => {
        if (error?.name === "AbortError") return;
        // Le navigateur exige un geste récent (après la création du lien) : un second toucher suffit.
        if (error?.name === "NotAllowedError") readySheet(link);
        else copy(link, note);
      });
      return;
    }
    copy(link, note);
  }

  function copy(link, note = "") {
    if (!navigator.clipboard) return readySheet(link, false, note);
    navigator.clipboard.writeText(link.url).then(() => toast([t("share.copied"), note].filter(Boolean).join(" "))).catch(() => readySheet(link, false, note));
  }

  // Le lien est prêt : un bouton pour ouvrir le menu, et l'adresse à sélectionner au besoin.
  function readySheet(link, canShare = true, note = "") {
    const dialog = sheet(
      t("share.ready.title"),
      h("div", { class: "stack" },
        h("p", { class: "share-url" }, link.url),
        note && h("p", { class: "muted small" }, note),
        canShare && h("button", { type: "button", class: "btn btn--primary btn--block btn--lg", onClick: () => {
          dialog.close();
          send(link);
        } }, icon("send"), t("share.go"))),
    );
  }

  // Le lien est bâti sur l'adresse publique réglée sur le serveur : si elle diffère de celle
  // du site ouvert, le lien peut mener ailleurs. On le dit, sans empêcher l'envoi.
  function otherAddress(link) {
    let host = "";
    try {
      host = new URL(link.url).host;
    } catch {
      return "";
    }
    return host && host !== location.host ? t("share.other_address", { address: host }) : "";
  }

  function confirmFirst() {
    const go = h("button", { type: "button", class: "btn btn--primary btn--block btn--lg" }, icon("send"), t("share.go"));
    const dialog = sheet(
      t(`share.title.${kind}`),
      h("div", { class: "stack" },
        h("p", {}, t(`share.intro.${kind}`)),
        h("div", { class: "card stack stack--sm" },
          h("p", { class: "share-check" }, icon("check", "accent-text"), h("span", {}, t(`share.shown.${kind}`))),
          h("p", { class: "share-check muted" }, icon("lock"), h("span", {}, t(`share.never.${kind}`)))),
        h("p", { class: "muted small" }, t(kind === "meal" ? "share.follow.meal" : "share.follow")),
        go),
    );
    go.addEventListener("click", async () => {
      go.disabled = true;
      try {
        const link = await createLink(kind, objectId);
        state = { enabled: true, link };
        draw();
        dialog.close();
        send(link, otherAddress(link));
      } catch (error) {
        go.disabled = false;
        toast(t({ links_disabled: "share.disabled", read_only: "share.read_only", meal_archived: "share.meal_archived" }[error?.detail?.code] ?? "share.error"));
      }
    });
  }

  async function remove() {
    const ok = await confirmAction({ title: t("share.remove.title"), text: t("share.remove.text"), confirm: t("share.remove.confirm"), danger: true });
    if (!ok) return;
    try {
      await deleteLink(state.link.id);
      state = { ...state, link: null };
      draw();
      toast(t("share.removed"));
    } catch (error) {
      toast(t(error?.detail?.code === "read_only" ? "share.read_only" : "error.save"));
    }
  }

  return { button, status };
}
