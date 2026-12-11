// Import, onglet « Photo » : une photo par page (4 au plus) ou un PDF, lus par le service de
// lecture de la personne (le modèle de la maison ou son propre service), comme les étiquettes.
import { importFromPdf, importFromPhotos, importReading, uploadPhoto } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";

const MAX_PDF_BYTES = 20 * 1024 * 1024;
const isPdf = (file) => file.type === "application/pdf" || /\.pdf$/i.test(file.name);

function size(bytes) {
  return bytes < 1024 * 1024
    ? t("import.scan.kb", { n: Math.max(1, Math.round(bytes / 1024)) })
    : t("import.scan.mb", { n: (bytes / 1024 / 1024).toLocaleString(undefined, { maximumFractionDigits: 1 }) });
}

// Qui lira les pages, en une phrase.
function readerText(reading) {
  const service = reading.service_short || reading.service;
  let text;
  if (!reading.remote) text = t("import.scan.by.house");
  else if (reading.mode === "house_first" && reading.house) text = t("import.scan.by.both", { service });
  else text = t("import.scan.by.mine", { service });
  return reading.remote ? `${text} ${t("import.scan.used", { used: reading.used, limit: reading.limit })}` : text;
}

// read(request, button, busyText) : envoie, garde le brouillon et ouvre la relecture (import.js).
export function scanPanel({ read, status }) {
  let reading = null;
  let pages = []; // { file, url } dans l'ordre des pages
  let pdf = null;
  const max = () => reading?.max_pages ?? 4;
  const canRead = () => Boolean(reading?.available);

  const body = h("div", { class: "stack stack--sm" }, h("p", { class: "muted small" }, t("common.loading")));
  const button = h("button", { type: "submit", class: "btn btn--primary btn--block" }, t("import.scan.read"));
  const fileInput = (props) =>
    h("input", { type: "file", class: "visually-hidden", tabindex: "-1", "aria-hidden": "true", ...props, onChange: (event) => {
      add([...event.target.files]);
      event.target.value = "";
    } });
  const cameraInput = fileInput({ accept: "image/*", capture: "environment" });
  const chooseInput = fileInput({ accept: "image/*,application/pdf", multiple: true });

  function say(key, values) {
    replaceChildren(status, h("p", {}, t(key, values)));
  }

  function add(files) {
    replaceChildren(status);
    for (const file of files) {
      if (isPdf(file)) {
        if (file.size > MAX_PDF_BYTES) {
          say("import.error.pdf_too_big");
          continue;
        }
        clearPages();
        pdf = file;
      } else if (!canRead()) {
        say("import.scan.pdf_only");
      } else if (file.type.startsWith("image/")) {
        pdf = null;
        if (pages.length >= max()) {
          say("import.scan.too_many", { n: max() });
          break;
        }
        pages.push({ file, url: URL.createObjectURL(file) });
      } else {
        say("import.error.photo_invalid");
      }
    }
    draw();
  }

  function clearPages() {
    for (const page of pages) URL.revokeObjectURL(page.url);
    pages = [];
  }

  function removePage(index) {
    URL.revokeObjectURL(pages[index].url);
    pages.splice(index, 1);
    draw();
    (body.querySelector(".scan-page__remove") ?? body.querySelector(".scan-pick"))?.focus();
  }

  function pagesBlock() {
    if (pdf) {
      return h(
        "div",
        { class: "scan-pdf" },
        h("span", { class: "scan-pdf__badge", "aria-hidden": "true" }, "PDF"),
        h("span", { class: "scan-pdf__text" }, h("span", { class: "scan-pdf__name" }, pdf.name), h("span", { class: "muted small" }, size(pdf.size))),
        h("button", { type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("import.scan.remove_pdf"), onClick: () => {
          pdf = null;
          draw();
          body.querySelector(".scan-pick")?.focus();
        } }, icon("close")),
      );
    }
    if (!pages.length) return null;
    return h(
      "ol",
      { class: "scan-pages" },
      pages.map((page, index) =>
        h(
          "li",
          { class: "scan-page" },
          h("img", { src: page.url, alt: "", class: "scan-page__img" }),
          h("span", { class: "scan-page__label" }, t("import.scan.page", { n: index + 1 })),
          h("button", { type: "button", class: "scan-page__remove", "aria-label": t("import.scan.remove", { n: index + 1 }), onClick: () => removePage(index) }, icon("close", "icon--sm")),
        ),
      ),
      pages.length < max() &&
        h("li", {}, h("button", { type: "button", class: "scan-page scan-page--add", onClick: () => cameraInput.click() }, icon("plus"), t("import.scan.add"))),
    );
  }

  function draw() {
    if (!reading) return;
    const settings = h("a", { href: "#/reglages/connexions?ia" }, t("import.scan.settings_link"));
    if (!canRead()) {
      replaceChildren(
        body,
        h("div", { class: "notice notice--warn", role: "status" }, icon("info", "icon--sm"), h("p", {}, t(reading.mode === "off" ? "import.scan.off" : "import.scan.unavailable"))),
        h("p", { class: "muted small" }, t("import.scan.off.help")),
        h("a", { class: "btn btn--secondary btn--block", href: "#/reglages/connexions?ia" }, t("import.scan.settings")),
        h("p", { class: "label" }, t("import.scan.pdf_label")),
        pagesBlock(),
        h("p", { class: "muted small" }, t("import.scan.pdf_help")),
        !pdf && h("button", { type: "button", class: "btn btn--secondary btn--block scan-pick", onClick: () => chooseInput.click() }, icon("import"), t("import.scan.choose_pdf")),
        pdf && button,
      );
      return;
    }
    replaceChildren(
      body,
      h("p", { class: "label" }, t("import.scan.label")),
      pagesBlock(),
      h("p", { class: "muted small" }, t("import.scan.help", { n: max() })),
      h(
        "div",
        { class: "scan-actions" },
        h("button", { type: "button", class: "btn btn--secondary scan-pick", onClick: () => cameraInput.click() }, icon("camera"), t("import.scan.camera")),
        h("button", { type: "button", class: "btn btn--secondary", onClick: () => chooseInput.click() }, icon("image"), t("import.scan.choose")),
      ),
      h("p", { class: "muted small" }, readerText(reading), " ", settings),
      (pdf || pages.length > 0) && button,
    );
  }

  const form = h(
    "form",
    {
      class: "stack stack--sm",
      novalidate: true,
      onSubmit: (event) => {
        event.preventDefault();
        if (pdf) {
          const file = pdf;
          read(() => importFromPdf(file), button, t("import.scan.reading"));
        } else if (pages.length) {
          const files = pages.map((page) => page.file);
          read(async () => {
            const ids = [];
            for (const file of files) ids.push((await uploadPhoto(file)).id);
            return importFromPhotos(ids);
          }, button, t("import.scan.reading"));
        }
      },
    },
    body,
    cameraInput,
    chooseInput,
  );

  importReading()
    .then((data) => {
      reading = data;
      draw();
    })
    .catch(() => replaceChildren(body, h("p", { class: "muted small" }, t("error.server"))));

  return { form, focus: () => body.querySelector("button, a")?.focus() };
}
