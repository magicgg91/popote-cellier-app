// Import d'une recette : chercher sur les sites sources, depuis le lien d'une page, par copier-coller,
// ou par photos des pages. « #/importer?chercher=… » : la recherche seule, lancée tout de suite.
// Le serveur renvoie un brouillon, relu ensuite dans le formulaire (#/importer/relecture).
import { ApiError, importFromText, importFromUrl, recentImports } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { onlinePanel } from "./import-online.js";
import { scanPanel } from "./import-scan.js";

const DRAFT_KEY = "popote.import.draft";
const TAB_KEY = "popote.import.tab";
const ERROR_CODES = [
  "address", "private", "unknown_host", "refused", "http", "too_big", "timeout", "unreachable",
  "redirects", "not_html", "no_recipe", "incomplete", "empty", "nothing",
  // Photo ou PDF
  "nothing_read", "photo_invalid", "pdf_too_big", "pdf_invalid", "pdf_protected", "pdf_empty", "pdf_image_too_big",
  "vision_off", "vision_unavailable", "vision_limit_reached", "vision_local_failed", "vision_remote_failed",
  "vision_busy", "vision_key_rejected", "vision_model_unknown", "vision_local_unreachable", "vision_local_model_missing",
  "vision_local_timeout", "vision_local_unreadable", "vision_remote_timeout", "vision_url_private",
];
const TABS = ["search", "url", "text", "photo"];

// Brouillon gardé le temps de la relecture (onglet en cours seulement).
function storeDraft(draft) {
  try {
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
    return true;
  } catch {
    return false;
  }
}

export function loadDraft() {
  try {
    return JSON.parse(sessionStorage.getItem(DRAFT_KEY) ?? "null");
  } catch {
    return null;
  }
}

export function clearDraft() {
  try {
    sessionStorage.removeItem(DRAFT_KEY);
  } catch {
    // Stockage indisponible : rien à effacer.
  }
}

// Premier lien http(s) d'un texte partagé (« Regardez cette recette https://… »).
function firstLink(text) {
  return (text ?? "").match(/https?:\/\/[^\s<>"]+/i)?.[0] ?? "";
}

function errorMessage(error) {
  const code = error instanceof ApiError ? error.detail?.code : null;
  if (ERROR_CODES.includes(code)) return t(`import.error.${code}`, error.detail);
  // Envoi d'une page photographiée refusé (POST /api/photos).
  if (error instanceof ApiError && error.status === 413) return t("import.error.photo_too_big");
  if (error instanceof ApiError && error.status === 415) return t("import.error.photo_invalid");
  if (error instanceof ApiError && error.status === 422) return t("import.error.invalid");
  return t("error.server");
}

function remember(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Préférence d'affichage seulement.
  }
}

export async function importView({ query }) {
  const shared = firstLink(query.get("url")) || firstLink(query.get("text"));
  // Venue de la recherche des recettes : seulement la recherche en ligne.
  const online = query.has("chercher");
  let tab = shared ? "url" : "search";
  try {
    const saved = localStorage.getItem(TAB_KEY);
    if (!shared && TABS.includes(saved)) tab = saved;
  } catch {
    // Onglet par défaut.
  }
  let busy = false;

  const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
  const urlInput = h("input", {
    class: "field", id: "import-url", type: "url", inputmode: "url", autocomplete: "off", spellcheck: "false",
    placeholder: t("import.url.placeholder"), value: shared, enterkeyhint: "go",
  });
  const textArea = h("textarea", { class: "field import-text", id: "import-text", rows: "12", placeholder: t("import.text.placeholder") });
  const urlButton = h("button", { type: "submit", class: "btn btn--primary btn--block" }, t("import.url.read"));
  const textButton = h("button", { type: "submit", class: "btn btn--primary btn--block" }, t("import.text.read"));

  async function read(request, button, busyText = t("import.reading")) {
    if (busy) return;
    replaceChildren(status);
    busy = true;
    const label = button.textContent;
    button.disabled = true;
    button.textContent = busyText;
    try {
      const draft = await request();
      if (!storeDraft(draft)) throw new Error("storage");
      location.hash = "#/importer/relecture";
    } catch (error) {
      replaceChildren(status, h("p", {}, error.message === "storage" ? t("import.error.storage") : errorMessage(error)));
      status.focus();
    } finally {
      busy = false;
      button.disabled = false;
      button.textContent = label;
    }
  }

  const urlForm = h(
    "form",
    {
      class: "stack stack--sm",
      novalidate: true,
      onSubmit: (event) => {
        event.preventDefault();
        const url = urlInput.value.trim();
        if (!url) {
          replaceChildren(status, h("p", {}, t("import.error.address")));
          urlInput.focus();
          return;
        }
        read(() => importFromUrl(/^https?:\/\//i.test(url) ? url : `https://${url}`), urlButton);
      },
    },
    h("label", { class: "label", for: "import-url" }, t("import.url.label")),
    urlInput,
    urlButton,
  );
  const textForm = h(
    "form",
    {
      class: "stack stack--sm",
      novalidate: true,
      onSubmit: (event) => {
        event.preventDefault();
        if (!textArea.value.trim()) {
          replaceChildren(status, h("p", {}, t("import.error.empty")));
          textArea.focus();
          return;
        }
        read(() => importFromText(textArea.value), textButton);
      },
    },
    h("label", { class: "label", for: "import-text" }, t("import.text.label")),
    textArea,
    textButton,
  );

  const scan = scanPanel({ read, status });
  const search = onlinePanel({ read, errorText: errorMessage, query: online ? query.get("chercher") ?? "" : "" });
  const panel = h("div", { class: "card stack", role: "tabpanel", id: "import-panel" });
  const tabButton = (id, iconName) =>
    h("button", {
      type: "button",
      role: "tab",
      id: `import-tab-${id}`,
      "aria-controls": "import-panel",
      onClick: () => select(id, true),
    }, icon(iconName, "icon--sm"), t(`import.tab.${id}`));
  const tabs = h("div", { class: "segmented import-tabs", role: "tablist", "aria-label": t("import.title") },
    tabButton("search", "search"), tabButton("url", "link"), tabButton("text", "copy"), tabButton("photo", "camera"));
  const forms = { search: search.form, url: urlForm, text: textForm, photo: scan.form };

  function select(id, focus = false) {
    tab = id;
    remember(TAB_KEY, id);
    for (const button of tabs.children) {
      const on = button.id === `import-tab-${id}`;
      button.setAttribute("aria-selected", String(on));
      button.tabIndex = on ? 0 : -1;
    }
    panel.setAttribute("aria-labelledby", `import-tab-${id}`);
    replaceChildren(status);
    replaceChildren(panel, forms[id]);
    if (focus) {
      if (id === "photo") scan.focus();
      else if (id === "search") search.focus();
      else (id === "url" ? urlInput : textArea).focus();
    }
  }
  // Flèches gauche et droite entre les onglets.
  tabs.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const step = event.key === "ArrowRight" ? 1 : TABS.length - 1;
    select(TABS[(TABS.indexOf(tab) + step) % TABS.length]);
    tabs.querySelector('[aria-selected="true"]').focus();
  });
  if (online) {
    panel.removeAttribute("role");
    replaceChildren(panel, search.form);
  } else select(tab);

  const recentBox = h("section", { class: "stack stack--sm", hidden: true, "aria-labelledby": "import-recent" });
  if (!online) recentImports()
    .then(({ items }) => {
      if (!items.length) return;
      recentBox.hidden = false;
      replaceChildren(
        recentBox,
        h("h2", { class: "section-title", id: "import-recent" }, t("import.recent")),
        h(
          "div",
          { class: "group" },
          items.map((item) =>
            h(
              "a",
              { class: "row row--link", href: `#/recettes/${item.id}` },
              h("span", { class: "row__main" }, h("span", { class: "row__title" }, item.title), h("span", { class: "muted small" }, sourceLabel(item.source))),
              icon("chev-r", "icon--sm"),
            ),
          ),
        ),
      );
    })
    .catch(() => {});

  // Un lien partagé depuis une autre appli est lu tout de suite.
  if (shared) read(() => importFromUrl(shared), urlButton);

  return [
    h(
      "header",
      { class: "page-head" },
      h("a", { class: "icon-btn icon-btn--flat", href: "#/recettes", "aria-label": t("import.back") }, icon("chev-l")),
      h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, t("nav.recipes")), h("h1", { class: "title" }, t(online ? "import.online.title" : "import.title"))),
    ),
    h("div", { class: "stack import" }, !online && tabs, status, panel, recentBox),
  ];
}

// « https://www.site.fr/recette/… » → « site.fr » ; texte collé → « Texte collé ».
export function sourceLabel(source) {
  if (!source || source === "paste") return t("import.source.paste");
  if (source === "photo" || source === "pdf") return t(`import.source.${source}`);
  if (source.startsWith("assistant:")) return t("import.source.assistant", { name: source.slice(10) });
  try {
    return new URL(source).hostname.replace(/^www\./, "");
  } catch {
    return source;
  }
}
