// Administration › Réglages › Sécurité : noms du réseau local que les services de chacun peuvent joindre.
import { ApiError, getLocalHosts, saveLocalHosts } from "../api.js";
import { fold } from "../components.js";
import { h, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";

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
