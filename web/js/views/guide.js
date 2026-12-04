// Guide d'utilisation : pages Markdown de web/guide/<langue>/, lisibles aussi sur GitHub.
// Rendu d'un petit sous-ensemble (titres, paragraphes, listes, encadrés, images, liens,
// gras, code), construit avec textContent : aucun HTML du fichier n'est interprété.

import { h, icon } from "../dom.js";
import { getLanguage, LANGUAGES, t } from "../i18n.js";

const PAGE = /^[a-z0-9-]+$/;
const INLINE = /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)/g;

// Lien d'une page du guide : « stock.md » mène à #/aide/stock, « index.md » au sommaire ;
// un lien « #/… » ouvre l'écran de l'application ; https ouvre un nouvel onglet.
function link(text, href) {
  const page = href.match(/^([a-z0-9-]+)\.md(?:#[a-z0-9-]+)?$/);
  if (page) return h("a", { href: page[1] === "index" ? "#/aide" : `#/aide/${page[1]}` }, inline(text));
  if (href.startsWith("#/")) return h("a", { href }, inline(text));
  if (href.startsWith("https://")) return h("a", { href, target: "_blank", rel: "noopener noreferrer" }, inline(text));
  return inline(text);
}

export function inline(text) {
  const nodes = [];
  let last = 0;
  for (const match of text.matchAll(INLINE)) {
    if (match.index > last) nodes.push(text.slice(last, match.index));
    if (match[1] !== undefined) nodes.push(h("strong", {}, inline(match[1])));
    else if (match[2] !== undefined) nodes.push(h("code", {}, match[2]));
    else nodes.push(link(match[3], match[4]));
    last = match.index + match[0].length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

// Image seule sur sa ligne ; seules les images du guide sont acceptées.
function figure(alt, src, base) {
  const url = new URL(src, location.origin + base);
  if (url.origin !== location.origin || !url.pathname.startsWith("/guide/")) return null;
  return h("figure", { class: "guide__figure" }, h("img", { src: url.pathname, alt, loading: "lazy", decoding: "async" }));
}

// Markdown → nœuds. Renvoie aussi le titre (le premier « # »).
export function render(markdown, base) {
  const blocks = [];
  let title = null;
  let paragraph = [];
  let list = null;
  let note = null;
  const flush = () => {
    if (paragraph.length) blocks.push(h("p", {}, inline(paragraph.join(" "))));
    paragraph = [];
    list = null;
    note = null;
  };
  for (const raw of markdown.split(/\r?\n/)) {
    // Typographie française : espace insécable avant : ; ! ? et », et après «.
    const line = raw.trimEnd().replace(/ ([:;!?»])/g, "\u00a0$1").replace(/« /g, "«\u00a0");
    let match;
    if (!line.trim()) {
      flush();
    } else if ((match = line.match(/^(#{1,3}) (.+)$/))) {
      flush();
      if (match[1] === "#" && title === null) title = match[2];
      else blocks.push(h(match[1] === "#" || match[1] === "##" ? "h2" : "h3", { class: "guide__title" }, inline(match[2])));
    } else if ((match = line.match(/^!\[([^\]]*)\]\(([^)\s]+)\)$/))) {
      flush();
      const node = figure(match[1], match[2], base);
      if (node) blocks.push(node);
    } else if ((match = line.match(/^(?:([-*])|\d+\.) (.+)$/))) {
      if (paragraph.length || note) flush();
      const tag = match[1] ? "ul" : "ol";
      if (!list || list.tagName.toLowerCase() !== tag) {
        list = h(tag, { class: "guide__list" });
        blocks.push(list);
      }
      list.append(h("li", {}, inline(match[2])));
    } else if (list && /^\s+\S/.test(line)) {
      list.lastChild.append(" ", ...inline(line.trim()));
    } else if ((match = line.match(/^> ?(.*)$/))) {
      if (paragraph.length || list) flush();
      if (!note) {
        note = h("p", { class: "guide__note" });
        blocks.push(note);
      } else note.append(" ");
      note.append(...inline(match[1]));
    } else {
      if (list || note) flush();
      paragraph.push(line.trim());
    }
  }
  flush();
  return { title, blocks };
}

export async function guideView({ params }) {
  const page = params[0] ?? "index";
  const back = page === "index" ? "#/reglages" : "#/aide";
  let text = null;
  let base = null;
  // Le guide dans la langue de l'interface, sinon en français.
  for (const lang of new Set([getLanguage(), LANGUAGES[0]])) {
    if (!PAGE.test(page) || text !== null) break;
    base = `/guide/${lang}/`;
    const response = await fetch(`${base}${page}.md`).catch(() => null);
    if (response?.ok) text = await response.text();
  }
  const { title, blocks } = text === null ? { title: t("help.title"), blocks: [h("p", { class: "muted" }, t("help.unavailable"))] } : render(text, base);
  return [
    h(
      "header",
      { class: "page-head" },
      h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": page === "index" ? t("settings.back") : t("help.contents") }, icon("chev-l")),
      h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, t("help.title")), h("h1", { class: "title" }, title ?? t("help.title"))),
    ),
    h("article", { class: "guide" }, blocks),
    page !== "index" && h("p", { class: "guide__footer" }, h("a", { class: "btn btn--ghost", href: "#/aide" }, icon("chev-l"), t("help.contents"))),
  ];
}
