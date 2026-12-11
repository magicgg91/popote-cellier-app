// Réglages › Liens publics : les recettes, bouteilles et invitations partagées par un lien, à retirer d'un geste.
// Administration › Réglages : l'interrupteur qui coupe tous les liens publics de l'instance.
import { deleteLink, getLinks, getLinksSetting, saveLinksSetting } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";
import { confirmAction, formatDay } from "../recipe-ui.js";
import { section, settingsHead } from "./settings.js";

const HREF = { recipe: (id) => `#/recettes/${id}`, bottle: (id) => `#/cave/${id}`, meal: (id) => `#/repas/${id}` };

export async function publicLinksView({ toast }) {
  let data = await getLinks();
  const box = h("div", { class: "stack stack--lg" });

  async function remove(link) {
    const ok = await confirmAction({ title: t("share.remove.title"), text: t("share.remove.text"), confirm: t("share.remove.confirm"), danger: true });
    if (!ok) return;
    try {
      await deleteLink(link.id);
      data = { ...data, links: data.links.filter((other) => other.id !== link.id) };
      toast(t("share.removed"));
      draw();
    } catch {
      toast(t("error.save"));
    }
  }

  const row = (link) => h("div", { class: "row" },
    h("a", { class: "row__main row__main--col row__link", href: HREF[link.kind](link.object_id) },
      h("span", { class: "row__title" }, link.title),
      h("span", { class: "muted small" }, [
        t(`links.kind.${link.kind}`),
        t("share.status.since", { date: formatDay(link.created_at.slice(0, 10)) }),
        tn("share.status.opened", link.opened, { n: link.opened }),
      ].join(" · "))),
    h("button", { type: "button", class: "btn btn--ghost btn--fit", "aria-label": t("links.remove.label", { title: link.title }), onClick: () => remove(link) }, t("share.remove")));

  function draw() {
    replaceChildren(
      box,
      h("p", { class: "muted" }, t("links.intro")),
      !data.enabled && h("p", { class: "notice notice--warn", role: "status" }, icon("info"), h("span", {}, t("links.off"))),
      data.links.length === 0
        ? h("p", { class: "muted" }, t("links.empty"))
        : h("div", { class: "group" }, data.links.map(row)),
      h("p", { class: "muted small" }, t("links.admin")),
    );
  }
  draw();
  return [settingsHead(t("links.title")), box];
}

// Administration › Réglages : un interrupteur, et le nombre de liens existants.
export async function adminLinksSection({ toast }) {
  let setting = await getLinksSetting();
  const toggle = h("button", { type: "button", role: "switch", class: "switch", "aria-labelledby": "admin-links-title" });
  const hint = h("span", { class: "muted small" });
  function draw() {
    toggle.setAttribute("aria-checked", String(setting.enabled));
    hint.textContent = setting.count ? tn("admin.links.count", setting.count, { n: setting.count }) : t("admin.links.hint");
  }
  toggle.addEventListener("click", async () => {
    try {
      setting = await saveLinksSetting(!setting.enabled);
      toast(t(setting.enabled ? "admin.links.on" : "admin.links.off"));
    } catch {
      toast(t("error.save"));
    }
    draw();
  });
  draw();
  return section(
    "acc-links",
    t("links.title"),
    h("div", { class: "group" },
      h("div", { class: "row" },
        h("span", { class: "module-icon module-icon--on" }, icon("send")),
        h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title", id: "admin-links-title" }, t("admin.links.title")), hint),
        toggle)),
    h("p", { class: "muted small section-help" }, t("admin.links.help")),
  );
}
