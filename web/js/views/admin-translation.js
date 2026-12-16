// Administration › Réglages › Traduction du contenu : « Tout traduire ». Choix de la langue
// (« Tout », « Français », « Anglais »), simulation (rien n'est envoyé), confirmation, puis
// traduction en arrière-plan avec l'IA de l'administrateur, qu'on peut arrêter.
import { getTranslationJob, simulateTranslation, startTranslation, stopTranslation } from "../api.js";
import { fold, segmentedChoice } from "../components.js";
import { h, replaceChildren } from "../dom.js";
import { apiErrorText } from "../errors.js";
import { getLocale, t, tn } from "../i18n.js";
import { confirmAction } from "../recipe-ui.js";

const TARGETS = ["all", "fr", "en"];
const POLL = 3000;

const errorText = (error) => apiErrorText(error, "translation", { fallback: "translation.error.default" });
// Code d'erreur d'un travail arrêté (pas une ApiError) : même message que pour une traduction seule.
const codeText = (code) => (t(`translation.error.${code}`) !== `translation.error.${code}` ? t(`translation.error.${code}`) : t("translation.error.default"));

function when(iso) {
  return new Intl.DateTimeFormat(getLocale(), { day: "numeric", month: "long", hour: "numeric", minute: "2-digit" }).format(new Date(iso));
}

// « au modèle de la maison » ou « à Claude » : où partiraient les textes.
const destination = (reader) => (reader.house ? t("admin.translation.to.house") : t("admin.translation.to.service", { service: reader.service }));

export async function translationFold({ toast }) {
  const box = fold("a-translation", "sparkle", t("admin.translation.all"));
  let target = "all";
  let planned = null;
  let job = await getTranslationJob().catch(() => ({ running: false }));
  let timer = null;

  const count = (label, n, muted = false) =>
    h("div", { class: `count-row${muted ? " muted" : ""}` }, h("span", {}, label), h("strong", {}, String(n)));

  function counts(plan) {
    const kinds = (lang) => [count(t("admin.translation.recipes"), plan.recipes[lang]), count(t("admin.translation.cellar"), plan.cellar[lang])];
    const groups = plan.target === "all"
      ? [h("p", { class: "count-head" }, t("admin.translation.to.en")), kinds("en"), h("p", { class: "count-head" }, t("admin.translation.to.fr")), kinds("fr")]
      : kinds(plan.target);
    return h("div", { class: "count-list" }, groups,
      h("div", { class: "count-list__end" }, count(t("admin.translation.redo"), plan.redo), count(t("admin.translation.done"), plan.done, true)));
  }

  async function simulate(button) {
    button.disabled = true;
    try {
      planned = await simulateTranslation(target);
    } catch (error) {
      toast(errorText(error));
    }
    draw();
    box.body.querySelector("[data-focus-key='translation-start'], [data-focus-key='translation-simulate']")?.focus();
  }

  async function start() {
    const titleKey = target === "all" ? "admin.translation.confirm.title" : `admin.translation.confirm.title.${target}`;
    const ok = await confirmAction({
      title: tn(titleKey, planned.total, { n: planned.total }),
      text: `${t(target === "all" ? "admin.translation.confirm.all" : `admin.translation.confirm.${target}`, { to: destination(planned.reader) })} ${t("admin.translation.confirm.kept")}`,
      confirm: t("admin.translation.confirm"),
    });
    if (!ok) return;
    try {
      job = await startTranslation(target);
      planned = null;
    } catch (error) {
      toast(errorText(error));
    }
    draw();
  }

  async function stop(button) {
    button.disabled = true;
    try {
      job = await stopTranslation();
    } catch (error) {
      toast(errorText(error));
    }
    draw();
  }

  // Pendant le travail : relu toutes les 3 s tant que le bloc est à l'écran.
  function watch() {
    clearTimeout(timer);
    if (!job.running) return;
    timer = setTimeout(async () => {
      if (!box.element.isConnected) return;
      try {
        job = await getTranslationJob();
      } catch {
        // Réseau coupé un instant : on réessaie au tour suivant.
      }
      draw();
    }, POLL);
  }

  function running() {
    const progress = h("progress", { class: "restore-progress", max: String(job.total || 1), value: String(job.done + job.failed), "aria-label": t("admin.translation.progress.label") });
    const stopButton = h("button", { type: "button", class: "btn btn--secondary btn--block", "data-focus-key": "translation-stop", onClick: (event) => stop(event.currentTarget) }, t("admin.translation.stop"));
    const key = job.target === "all" ? "admin.translation.progress" : `admin.translation.progress.${job.target}`;
    return [
      h("p", { role: "status" }, t(key, { done: job.done, total: job.total })),
      progress,
      h("p", { class: "muted small" }, t("admin.translation.running.hint"),
        job.retrying > 0 ? ` ${tn("admin.translation.retrying", job.retrying, { n: job.retrying })}` : ""),
      stopButton,
    ];
  }

  // Fin du dernier travail : terminé, arrêté ou interrompu par une erreur de l'IA.
  function finished() {
    if (!job.finished_at) return null;
    if (job.error) return h("p", { class: "notice notice--warn", role: "status" }, t("admin.translation.failed", { reason: codeText(job.error), done: job.done, total: job.total }));
    if (job.stopped) return h("p", { class: "muted small", role: "status" }, t("admin.translation.stopped", { done: job.done, total: job.total }));
    return h("p", { class: "muted small", role: "status" },
      tn("admin.translation.finished", job.done, { n: job.done }), job.failed > 0 ? ` ${tn("admin.translation.finished.failed", job.failed, { n: job.failed })}` : "");
  }

  function idle() {
    const simulateButton = h("button", { type: "button", class: "btn btn--secondary btn--block", "data-focus-key": "translation-simulate" },
      t(planned ? "admin.translation.simulate.again" : "admin.translation.simulate"));
    simulateButton.addEventListener("click", () => simulate(simulateButton));
    const choice = segmentedChoice(t("admin.translation.target"), TARGETS.map((id) => ({ id, content: t(`admin.translation.target.${id}`) })), target, (id) => {
      target = id;
      planned = null;
      draw();
      box.body.querySelector(`[data-value="${id}"]`)?.focus();
    });
    const result = planned && [
      h("p", { class: "muted small" }, t("admin.translation.simulated", { date: when(planned.at) })),
      counts(planned),
      planned.total === 0
        ? h("p", { class: "muted small" }, t("admin.translation.nothing"))
        : planned.reader.available
          ? [
            h("p", { class: "muted small" }, tn("admin.translation.estimate", planned.total, { n: planned.total, to: destination(planned.reader), minutes: planned.minutes })),
            h("button", { type: "button", class: "btn btn--primary btn--block", "data-focus-key": "translation-start", onClick: start },
              tn("admin.translation.start", planned.total, { n: planned.total })),
          ]
          : h("p", { class: "notice notice--warn" }, t("admin.translation.no_reader")),
    ];
    return [
      finished(),
      h("div", { class: "stack stack--xs" }, h("p", { class: "label" }, t("admin.translation.target")), choice),
      !planned && h("p", { class: "muted small" }, t(`admin.translation.intro.${target}`)),
      result,
      simulateButton,
    ];
  }

  function draw() {
    box.state.textContent = job.running
      ? t("admin.translation.state.running")
      : planned ? tn("admin.translation.state.simulated", planned.total, { n: planned.total }) : t("admin.translation.state.idle");
    replaceChildren(box.body, job.running ? running() : idle());
    watch();
  }

  draw();
  if (job.running) box.element.open = true;
  return box.element;
}
