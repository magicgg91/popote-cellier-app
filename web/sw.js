// Service worker : l'application s'ouvre sans réseau, avec la cave, le stock et les
// recettes gardés sur l'appareil (Réglages › Hors ligne).
// Le réseau passe toujours en premier : en ligne, on voit la dernière version ;
// le cache ne sert que si le réseau manque ou tarde trop. Une réponse tirée du cache
// porte l'en-tête X-Popote-Offline : la page sait qu'elle montre des données gardées.
// Les quelques modifications permises sans réseau sont mises en attente par la page
// (js/offline.js), pas ici : le service worker ne touche qu'aux lectures.

// Empreinte des pages, posée par le serveur : chaque version a ses propres caches,
// et l'activation efface ceux des versions précédentes.
const VERSION = "dev";
const SHELL_CACHE = `popote-shell-${VERSION}`;
const DATA_CACHE = `popote-data-${VERSION}`;
// Les photos ne changent jamais : leur cache survit aux mises à jour.
const PHOTO_CACHE = "popote-photos-v1";
const CACHES = [SHELL_CACHE, DATA_CACHE, PHOTO_CACHE];
const NETWORK_TIMEOUT_MS = 4000;
const MAX_PHOTOS = 1500;
// Photos téléchargées en même temps lors d'une mise à jour des données hors ligne.
const PHOTO_PARALLEL = 4;
// Liste complète des recettes (paquet hors ligne, entrée « /api/recipes#all ») : sans
// réseau, les filtres s'y appliquent. Clé hors de /api/ (le cache ignore ce qui suit « # »).
const ALL_RECIPES = "/offline/recipes";
// Date et contenu de la dernière mise à jour des données hors ligne.
const OFFLINE_META = "/offline-meta";

// Fichiers de l'application, mis en cache à l'installation.
// Un test vérifie que cette liste couvre tous les fichiers de web/.
const SHELL = [
  "/",
  "/manifest.webmanifest",
  "/changelog.json",
  "/css/popote.css",
  "/guide/fr/comptes.md",
  "/guide/fr/donnees.md",
  "/guide/fr/foyers.md",
  "/guide/fr/importer.md",
  "/guide/fr/index.md",
  "/guide/fr/listo.md",
  "/guide/fr/notifications.md",
  "/guide/fr/hors-ligne.md",
  "/guide/fr/cave.md",
  "/guide/fr/mode-cuisine.md",
  "/guide/fr/premiers-pas.md",
  "/guide/fr/recettes-et-stock.md",
  "/guide/fr/recettes.md",
  "/guide/fr/reglages.md",
  "/guide/fr/statistiques.md",
  "/guide/fr/planning.md",
  "/guide/fr/repas.md",
  "/guide/fr/stock.md",
  "/guide/fr/partage.md",
  "/guide/fr/assistants-ia.md",
  "/guide/en/comptes.md",
  "/guide/en/donnees.md",
  "/guide/en/foyers.md",
  "/guide/en/importer.md",
  "/guide/en/index.md",
  "/guide/en/listo.md",
  "/guide/en/notifications.md",
  "/guide/en/hors-ligne.md",
  "/guide/en/cave.md",
  "/guide/en/mode-cuisine.md",
  "/guide/en/premiers-pas.md",
  "/guide/en/recettes-et-stock.md",
  "/guide/en/recettes.md",
  "/guide/en/reglages.md",
  "/guide/en/statistiques.md",
  "/guide/en/planning.md",
  "/guide/en/repas.md",
  "/guide/en/stock.md",
  "/guide/en/partage.md",
  "/guide/en/assistants-ia.md",
  "/i18n/fr.json",
  "/i18n/en.json",
  "/icons/icon.svg",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-maskable-512.png",
  "/icons/apple-touch-icon.png",
  "/js/api.js",
  "/js/changelog.js",
  "/js/app.js",
  "/js/auth-ui.js",
  "/js/cellar-level.js",
  "/js/cellar-ui.js",
  "/js/components.js",
  "/js/dom.js",
  "/js/i18n.js",
  "/js/quantities.js",
  "/js/recipe-ui.js",
  "/js/scanner.js",
  "/js/listo.js",
  "/js/offline.js",
  "/js/push.js",
  "/js/share.js",
  "/js/translation.js",
  "/js/reorder.js",
  "/js/menu.js",
  "/js/filters.js",
  "/js/recipe-print.js",
  "/js/recipe-tabs.js",
  "/js/public-invite.js",
  "/js/shopping.js",
  "/js/stock-text.js",
  "/js/errors.js",
  "/js/timers.js",
  "/js/views/accounts.js",
  "/js/views/admin-security.js",
  "/js/views/admin-translation.js",
  "/js/views/assistants.js",
  "/js/views/preparations.js",
  "/js/views/restore.js",
  "/js/views/stats.js",
  "/js/views/meals.js",
  "/js/views/meal-bring.js",
  "/js/views/cellar-form.js",
  "/js/views/cellar-grapeminds.js",
  "/js/views/cellar-sites.js",
  "/js/views/cellar-places.js",
  "/js/views/cellar.js",
  "/js/views/cellar-common.js",
  "/js/views/cellar-item.js",
  "/js/views/cellar-settings.js",
  "/js/views/cellar-import.js",
  "/js/views/cellar-complete.js",
  "/js/views/changelog.js",
  "/js/views/connections.js",
  "/js/views/cooking.js",
  "/js/views/guide.js",
  "/js/views/home-edit.js",
  "/js/views/home.js",
  "/js/views/households.js",
  "/js/views/listo-settings.js",
  "/js/views/import.js",
  "/js/views/recipe-add.js",
  "/js/views/import-online.js",
  "/js/views/import-scan.js",
  "/js/views/login.js",
  "/js/views/notifications.js",
  "/js/views/offline.js",
  "/js/views/recipe-edit.js",
  "/js/views/pairing.js",
  "/js/views/planning.js",
  "/js/views/planning-shopping.js",
  "/js/views/planning-kcal.js",
  "/js/views/public-links.js",
  "/js/views/recipe-nutrition.js",
  "/js/views/recipe-stock.js",
  "/js/views/recipes-stock.js",
  "/js/views/recipe.js",
  "/js/views/recipes.js",
  "/js/views/security.js",
  "/js/views/settings.js",
  "/js/views/signed-out.js",
  "/js/views/stock.js",
  "/js/views/welcome.js",
];

// Fichiers lourds et rarement utiles, gardés au premier usage seulement : le lecteur
// de codes-barres pour les navigateurs qui n'en ont pas (iPhone, ordinateur), les
// captures du guide d'utilisation.
// Un test vérifie que SHELL et LAZY couvrent ensemble tous les fichiers de web/.
const LAZY = [
  "/vendor/barcode-detector/LICENSE.txt",
  "/vendor/barcode-detector/ponyfill.js",
  "/vendor/barcode-detector/zxing-exported.js",
  "/vendor/barcode-detector/zxing_reader.wasm",
  "/guide/fr/images/acces.webp",
  "/guide/fr/images/liens-publics.webp",
  "/guide/fr/images/partage-feuille.webp",
  "/guide/fr/images/partage-page.webp",
  "/guide/fr/images/accords.webp",
  "/guide/fr/images/recette-nutrition.webp",
  "/guide/fr/images/recette-nutrition-calcul.webp",
  "/guide/fr/images/recette-nutrition-details.webp",
  "/guide/fr/images/recette-nutrition-relier.webp",
  "/guide/fr/images/recettes-plus-leger.webp",
  "/guide/fr/images/recettes-equipement.webp",
  "/guide/fr/images/recette-cave.webp",
  "/guide/fr/images/choix-bouteille.webp",
  "/guide/fr/images/apres-recette.webp",
  "/guide/fr/images/cocktails.webp",
  "/guide/fr/images/avec-mon-stock.webp",
  "/guide/fr/images/preparations.webp",
  "/guide/fr/images/accueil.webp",
  "/guide/fr/images/accueil-ordinateur.webp",
  "/guide/fr/images/compte.webp",
  "/guide/fr/images/cuisine.webp",
  "/guide/fr/images/import.webp",
  "/guide/fr/images/import-photo.webp",
  "/guide/fr/images/import-search.webp",
  "/guide/fr/images/assistants-autoriser.webp",
  "/guide/fr/images/assistants-connexions.webp",
  "/guide/fr/images/listo-attente.webp",
  "/guide/fr/images/listo-envoi.webp",
  "/guide/fr/images/listo-tuile.webp",
  "/guide/fr/images/cave.webp",
  "/guide/fr/images/cave-grille.webp",
  "/guide/fr/images/cave-filtres.webp",
  "/guide/fr/images/cave-ordinateur.webp",
  "/guide/fr/images/cave-cartes.webp",
  "/guide/fr/images/cave-colonnes.webp",
  "/guide/fr/images/cave-fiche.webp",
  "/guide/fr/images/cave-fiche-ordinateur.webp",
  "/guide/fr/images/cave-quantite.webp",
  "/guide/fr/images/cave-ajout-etapes.webp",
  "/guide/fr/images/cave-ajout-onglets.webp",
  "/guide/fr/images/cave-biere.webp",
  "/guide/fr/images/cave-import.webp",
  "/guide/fr/images/cave-completer.webp",
  "/guide/fr/images/cave-biere-style.webp",
  "/guide/fr/images/a-racheter.webp",
  "/guide/fr/images/goute-ailleurs-fiche.webp",
  "/guide/fr/images/goute-ailleurs-formulaire.webp",
  "/guide/fr/images/cave-achat-ou-cadeau.webp",
  "/guide/fr/images/spiritueux-niveau.webp",
  "/guide/fr/images/chercher-en-ligne.webp",
  "/guide/fr/images/casier.webp",
  "/guide/fr/images/casier-liste.webp",
  "/guide/fr/images/connexions.webp",
  "/guide/fr/images/grapeminds.webp",
  "/guide/fr/images/listo-reglage.webp",
  "/guide/fr/images/notifications.webp",
  "/guide/fr/images/notifications-reglages.webp",
  "/guide/fr/images/hors-ligne.webp",
  "/guide/fr/images/hors-ligne-attente.webp",
  "/guide/fr/images/hors-ligne-reglages.webp",
  "/guide/fr/images/manque.webp",
  "/guide/fr/images/modele-maison.webp",
  "/guide/fr/images/recette-traduite.webp",
  "/guide/fr/images/recette-traduite-menu.webp",
  "/guide/fr/images/tout-traduire.webp",
  "/guide/fr/images/foyer-traduction.webp",
  "/guide/fr/images/mon-compte.webp",
  "/guide/fr/images/recette-saison.webp",
  "/guide/fr/images/recette-impression.webp",
  "/guide/fr/images/recette.webp",
  "/guide/fr/images/recettes-ordinateur.webp",
  "/guide/fr/images/reglages.webp",
  "/guide/fr/images/retrait.webp",
  "/guide/fr/images/equivalences.webp",
  "/guide/fr/images/restauration-apercu.webp",
  "/guide/fr/images/restauration.webp",
  "/guide/fr/images/statistiques-cave.webp",
  "/guide/fr/images/statistiques-garde.webp",
  "/guide/fr/images/statistiques-valeur.webp",
  "/guide/fr/images/statistiques-recettes.webp",
  "/guide/fr/images/repas-liste.webp",
  "/guide/fr/images/repas-hote.webp",
  "/guide/fr/images/repas-invitation.webp",
  "/guide/fr/images/repas-besoins.webp",
  "/guide/fr/images/repas-apports.webp",
  "/guide/fr/images/repas-japporte.webp",
  "/guide/fr/images/repas-invitation-apport.webp",
  "/guide/fr/images/planning-semaine.webp",
  "/guide/fr/images/planning-ajouter.webp",
  "/guide/fr/images/planning-repas.webp",
  "/guide/fr/images/planning-courses.webp",
  "/guide/fr/images/planning-courses-ingredient.webp",
  "/guide/fr/images/planning-calories.webp",
  "/guide/fr/images/planning-calories-jour.webp",
  "/guide/fr/images/saisie.webp",
  "/guide/fr/images/stock.webp",
  "/guide/fr/images/quoi-de-neuf.webp",
  "/guide/fr/images/quoi-de-neuf-accueil.webp",
  "/guide/fr/images/quoi-de-neuf-a-venir.webp",
  "/guide/en/images/acces.webp",
  "/guide/en/images/liens-publics.webp",
  "/guide/en/images/partage-feuille.webp",
  "/guide/en/images/partage-page.webp",
  "/guide/en/images/accords.webp",
  "/guide/en/images/recette-nutrition.webp",
  "/guide/en/images/recette-nutrition-calcul.webp",
  "/guide/en/images/recette-nutrition-details.webp",
  "/guide/en/images/recette-nutrition-relier.webp",
  "/guide/en/images/recettes-plus-leger.webp",
  "/guide/en/images/recettes-equipement.webp",
  "/guide/en/images/recette-cave.webp",
  "/guide/en/images/choix-bouteille.webp",
  "/guide/en/images/apres-recette.webp",
  "/guide/en/images/cocktails.webp",
  "/guide/en/images/avec-mon-stock.webp",
  "/guide/en/images/preparations.webp",
  "/guide/en/images/accueil.webp",
  "/guide/en/images/accueil-ordinateur.webp",
  "/guide/en/images/compte.webp",
  "/guide/en/images/cuisine.webp",
  "/guide/en/images/import.webp",
  "/guide/en/images/import-photo.webp",
  "/guide/en/images/import-search.webp",
  "/guide/en/images/assistants-autoriser.webp",
  "/guide/en/images/assistants-connexions.webp",
  "/guide/en/images/listo-attente.webp",
  "/guide/en/images/listo-envoi.webp",
  "/guide/en/images/listo-tuile.webp",
  "/guide/en/images/cave.webp",
  "/guide/en/images/cave-grille.webp",
  "/guide/en/images/cave-filtres.webp",
  "/guide/en/images/cave-ordinateur.webp",
  "/guide/en/images/cave-cartes.webp",
  "/guide/en/images/cave-colonnes.webp",
  "/guide/en/images/cave-fiche.webp",
  "/guide/en/images/cave-fiche-ordinateur.webp",
  "/guide/en/images/cave-quantite.webp",
  "/guide/en/images/cave-ajout-etapes.webp",
  "/guide/en/images/cave-ajout-onglets.webp",
  "/guide/en/images/cave-biere.webp",
  "/guide/en/images/cave-import.webp",
  "/guide/en/images/cave-completer.webp",
  "/guide/en/images/cave-biere-style.webp",
  "/guide/en/images/a-racheter.webp",
  "/guide/en/images/goute-ailleurs-fiche.webp",
  "/guide/en/images/goute-ailleurs-formulaire.webp",
  "/guide/en/images/cave-achat-ou-cadeau.webp",
  "/guide/en/images/spiritueux-niveau.webp",
  "/guide/en/images/chercher-en-ligne.webp",
  "/guide/en/images/casier.webp",
  "/guide/en/images/casier-liste.webp",
  "/guide/en/images/connexions.webp",
  "/guide/en/images/grapeminds.webp",
  "/guide/en/images/listo-reglage.webp",
  "/guide/en/images/notifications.webp",
  "/guide/en/images/notifications-reglages.webp",
  "/guide/en/images/hors-ligne.webp",
  "/guide/en/images/hors-ligne-attente.webp",
  "/guide/en/images/hors-ligne-reglages.webp",
  "/guide/en/images/manque.webp",
  "/guide/en/images/modele-maison.webp",
  "/guide/en/images/recette-traduite.webp",
  "/guide/en/images/recette-traduite-menu.webp",
  "/guide/en/images/tout-traduire.webp",
  "/guide/en/images/foyer-traduction.webp",
  "/guide/en/images/mon-compte.webp",
  "/guide/en/images/recette-saison.webp",
  "/guide/en/images/recette-impression.webp",
  "/guide/en/images/recette.webp",
  "/guide/en/images/recettes-ordinateur.webp",
  "/guide/en/images/reglages.webp",
  "/guide/en/images/retrait.webp",
  "/guide/en/images/equivalences.webp",
  "/guide/en/images/restauration-apercu.webp",
  "/guide/en/images/restauration.webp",
  "/guide/en/images/statistiques-cave.webp",
  "/guide/en/images/statistiques-garde.webp",
  "/guide/en/images/statistiques-valeur.webp",
  "/guide/en/images/statistiques-recettes.webp",
  "/guide/en/images/repas-liste.webp",
  "/guide/en/images/repas-hote.webp",
  "/guide/en/images/repas-invitation.webp",
  "/guide/en/images/repas-besoins.webp",
  "/guide/en/images/repas-apports.webp",
  "/guide/en/images/repas-japporte.webp",
  "/guide/en/images/repas-invitation-apport.webp",
  "/guide/en/images/planning-semaine.webp",
  "/guide/en/images/planning-ajouter.webp",
  "/guide/en/images/planning-repas.webp",
  "/guide/en/images/planning-courses.webp",
  "/guide/en/images/planning-courses-ingredient.webp",
  "/guide/en/images/planning-calories.webp",
  "/guide/en/images/planning-calories-jour.webp",
  "/guide/en/images/saisie.webp",
  "/guide/en/images/stock.webp",
  "/guide/en/images/quoi-de-neuf.webp",
  "/guide/en/images/quoi-de-neuf-accueil.webp",
  "/guide/en/images/quoi-de-neuf-a-venir.webp",
];

// Lectures de l'API gardées pour la consultation hors ligne, et leur clé dans le cache.
// key : une seule clé (l'accueil change de paramètre chaque jour).
// params : seuls ces paramètres comptent dans la clé (le jour, lui, change chaque jour) ;
// sinon le chemin et tous les paramètres.
const DATA = [
  { pattern: /^\/api\/me$/ },
  { pattern: /^\/api\/me\/tiles$/ },
  { pattern: /^\/api\/recipes\/meta$/ },
  { pattern: /^\/api\/recipes\/\d+$/ },
  { pattern: /^\/api\/recipes$/ },
  { pattern: /^\/api\/home$/, key: "/api/home" },
  // Stock et cave : chaque foyer, chaque fiche, chaque emplacement.
  { pattern: /^\/api\/stock$/, params: ["household"] },
  { pattern: /^\/api\/stock\/products\/\d+$/, params: [] },
  { pattern: /^\/api\/cellar$/, params: ["household"] },
  { pattern: /^\/api\/cellar\/items\/\d+$/, params: [] },
  { pattern: /^\/api\/cellar\/places\/\d+$/, params: [] },
  // Planning : chaque semaine consultée, par foyer.
  { pattern: /^\/api\/planning$/, params: ["household", "start"] },
];

// Clé de cache d'une adresse de l'API (null : lecture non gardée).
function keyFor(url) {
  const rule = DATA.find((r) => r.pattern.test(url.pathname));
  if (!rule) return null;
  if (rule.key) return rule.key;
  if (rule.params) {
    const kept = new URLSearchParams();
    for (const name of rule.params) if (url.searchParams.get(name)) kept.set(name, url.searchParams.get(name));
    return kept.size ? `${url.pathname}?${kept}` : url.pathname;
  }
  // Les recherches ne sont pas gardées une à une : sans réseau, elles se font sur la liste complète.
  if (url.searchParams.get("q")) return null;
  return url.pathname + url.search;
}

// Fichiers sans lesquels la nouvelle version ne peut pas s'ouvrir hors ligne.
const ESSENTIAL = ["/", "/js/app.js"];
const PRECACHE_PARALLEL = 6;

// Préchargement d'une version : six fichiers à la fois, et un fichier en échec ne bloque pas
// la mise à jour (cache.addAll refuserait tout pour un seul échec, et l'ancienne version
// resterait en place) ; il sera demandé au serveur, qui sert cette même version, à son premier
// usage. Seuls les fichiers essentiels doivent arriver.
async function precache() {
  const cache = await caches.open(SHELL_CACHE);
  const queue = [...SHELL];
  const failed = [];
  async function worker() {
    while (queue.length) {
      const url = queue.shift();
      try {
        // « reload » : on prend les fichiers au serveur, jamais dans le cache HTTP du navigateur.
        const response = await fetch(new Request(url, { cache: "reload" }));
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        await cache.put(url, response);
      } catch (error) {
        failed.push(url);
        console.warn("Popote : fichier non préchargé", url, error);
      }
    }
  }
  await Promise.all(Array.from({ length: PRECACHE_PARALLEL }, worker));
  if (ESSENTIAL.some((url) => failed.includes(url))) throw new Error("Popote : préchargement incomplet");
}

self.addEventListener("install", (event) => {
  event.waitUntil(precache().then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key.startsWith("popote-") && !CACHES.includes(key)).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (request.mode === "navigate") {
    // Navigation de l'application (routes après « # ») ; /auth/… va toujours au réseau.
    if (url.pathname === "/" || url.pathname === "/index.html") event.respondWith(networkFirst(request, SHELL_CACHE, "/"));
    return;
  }
  if (url.pathname.startsWith("/api/photos/")) {
    event.respondWith(cacheFirst(request, PHOTO_CACHE));
    return;
  }
  if (url.pathname === "/api/offline") {
    event.respondWith(saveOffline(event, url));
    return;
  }
  if (url.pathname === "/api/recipes") {
    event.respondWith(networkFirst(request, DATA_CACHE, keyFor(url), () => filteredRecipes(url)));
    return;
  }
  if (url.pathname.startsWith("/api/")) {
    const key = keyFor(url);
    if (key) event.respondWith(networkFirst(request, DATA_CACHE, key));
    return;
  }
  if (url.pathname.startsWith("/auth/")) return;
  // Pages publiques (/p/<jeton>) : toujours au serveur, jamais gardées (un lien retiré ne répond plus).
  if (url.pathname.startsWith("/p/")) return;
  if (LAZY.includes(url.pathname)) {
    event.respondWith(cacheFirst(request, SHELL_CACHE, Infinity));
    return;
  }
  // Fichiers de l'application (scripts, styles, textes, guide) : leur cache suit la version
  // (l'empreinte de web/), ils ne changent donc pas pour une version donnée. Le cache d'abord :
  // plus d'aller-retour de revalidation à chaque ouverture. Une nouvelle version arrive avec
  // un nouveau sw.js, qui reprend tout au serveur à l'installation.
  event.respondWith(cacheFirst(request, SHELL_CACHE, Infinity));
});

// Réseau d'abord ; s'il échoue ou tarde, la copie gardée, si elle existe (sinon fallback).
// key null : rien n'est gardé.
async function networkFirst(request, cacheName, key, fallback = null) {
  const cache = await caches.open(cacheName);
  const network = fetch(request, { cache: "no-cache" }).then(async (response) => {
    // On ne garde que les vraies réponses : ni erreur, ni redirection vers la connexion.
    if (key && response.ok && response.type === "basic" && !response.redirected) await cache.put(key, response.clone());
    // Plus connecté (session expirée ou fermée ailleurs) : les copies de données sont oubliées.
    if (response.status === 401 && cacheName === DATA_CACHE) await Promise.all([caches.delete(DATA_CACHE), caches.delete(PHOTO_CACHE)]);
    return response;
  });
  network.catch(() => {});
  const timeout = new Promise((resolve) => setTimeout(resolve, NETWORK_TIMEOUT_MS, null));
  const kept = async () => {
    const cached = key ? await cache.match(key) : null;
    if (cached) return cacheName === DATA_CACHE ? marked(cached) : cached;
    return fallback ? fallback() : null;
  };
  try {
    const first = await Promise.race([network, timeout]);
    if (first) return first;
    return (await kept()) ?? (await network);
  } catch {
    return (await kept()) ?? Response.error();
  }
}

// Copie gardée, marquée pour la page : X-Popote-Offline porte la date de la copie.
function marked(response) {
  const headers = new Headers(response.headers);
  headers.set("X-Popote-Offline", response.headers.get("date") || "");
  return new Response(response.body, { status: response.status, statusText: response.statusText, headers });
}

function jsonResponse(data, date = new Date().toUTCString()) {
  return new Response(JSON.stringify(data), { headers: { "Content-Type": "application/json", date } });
}

// Forme de comparaison, comme côté serveur : minuscules, sans accents (œ devient oe).
const fold = (text) => String(text ?? "").toLowerCase().replace(/œ/g, "oe").replace(/æ/g, "ae").normalize("NFKD").replace(/\p{M}/gu, "");

// Sans réseau : les filtres de la liste des recettes, appliqués à la liste complète gardée.
async function filteredRecipes(url) {
  const cache = await caches.open(DATA_CACHE);
  const all = await cache.match(ALL_RECIPES);
  if (!all) return null;
  const data = await all.clone().json();
  const p = url.searchParams;
  const words = fold(p.get("q")).split(/\s+/).filter(Boolean);
  const tag = fold(p.get("tag"));
  const keys = (name) => (p.get(name) || "").split(",").filter(Boolean);
  const [withKeys, withoutKeys] = [keys("with"), keys("without")];
  // « Seulement ce que je peux faire chez moi » : l'équipement de mes foyers, gardé avec /api/recipes/meta.
  let owned = null;
  if (p.get("can_make") === "true") {
    const meta = await cache.match("/api/recipes/meta");
    owned = meta ? (await meta.json()).my_equipment : null;
  }
  let items = data.items.filter((r) =>
    (!p.get("category") || r.category === p.get("category")) &&
    (!tag || r.tags.some((x) => fold(x) === tag)) &&
    (p.get("favorite") !== "true" || r.favorite) &&
    (p.get("season") !== "true" || r.in_season) &&
    withKeys.every((key) => (r.equipment ?? []).includes(key)) &&
    !withoutKeys.some((key) => (r.equipment ?? []).includes(key)) &&
    (!owned || (r.equipment ?? []).every((key) => owned.includes(key))) &&
    words.every((w) => r.search.includes(w)));
  const byTitle = (a, b) => fold(a.title).localeCompare(fold(b.title)) || a.id - b.id;
  const sort = p.get("sort") || "title";
  if (sort === "recent") items.sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)) || b.id - a.id);
  else if (sort === "rating") items.sort((a, b) => (a.rating == null) - (b.rating == null) || (b.rating ?? 0) - (a.rating ?? 0) || byTitle(a, b));
  else items.sort(byTitle);
  items = items.map(({ search, created_at, ...rest }) => rest);
  return marked(jsonResponse({ items, total: data.total }, all.headers.get("date") || ""));
}

// Mise à jour des données hors ligne : le serveur envoie {adresse : réponse} ; chaque
// entrée est rangée sous sa clé, les fiches disparues sont retirées. photos=1 : les
// photos sont aussi gardées, en tâche de fond. La page reçoit un résumé.
async function saveOffline(event, url) {
  const withPhotos = url.searchParams.get("photos") === "1";
  url.searchParams.delete("photos");
  let response;
  try {
    response = await fetch(url, { cache: "no-store", credentials: "same-origin" });
  } catch {
    return Response.error();
  }
  if (!response.ok || response.redirected) return response;
  const data = await response.json();
  const date = new Date(data.generated_at).toUTCString();
  const cache = await caches.open(DATA_CACHE);
  const keys = new Set();
  for (const [path, value] of Object.entries(data.entries)) {
    const key = path === "/api/recipes#all" ? ALL_RECIPES : keyFor(new URL(path, self.location.origin));
    if (!key) continue;
    keys.add(key);
    await cache.put(key, jsonResponse(value, date));
  }
  // Fiches supprimées depuis : leur copie s'en va (seulement pour les parties reçues).
  // Les listes de recettes filtrées, gardées au fil de l'usage, restent.
  const prefixes = data.parts.map((part) => `/api/${part}`);
  for (const request of await cache.keys()) {
    const key = new URL(request.url);
    const path = key.pathname + key.search;
    if (key.pathname === "/api/recipes") continue;
    if (prefixes.some((prefix) => path.startsWith(prefix)) && !keys.has(path)) await cache.delete(request);
  }
  const photos = withPhotos ? [...data.photos.thumb.map((id) => `/api/photos/${id}?size=thumb`), ...data.photos.full.map((id) => `/api/photos/${id}`)] : [];
  const summary = { generated_at: data.generated_at, parts: data.parts, counts: data.counts, entries: keys.size, photos: Math.min(photos.length, MAX_PHOTOS) };
  await cache.put(OFFLINE_META, jsonResponse(summary));
  if (photos.length) event.waitUntil(keepPhotos(photos.slice(0, MAX_PHOTOS)));
  return jsonResponse(summary);
}

async function keepPhotos(urls) {
  const cache = await caches.open(PHOTO_CACHE);
  const queue = [...urls];
  const worker = async () => {
    while (queue.length) {
      const url = queue.shift();
      if (await cache.match(url)) continue;
      try {
        const response = await fetch(url, { credentials: "same-origin" });
        if (response.ok && response.type === "basic") await cache.put(url, response);
      } catch {
        return;
      }
    }
  };
  await Promise.all(Array.from({ length: PHOTO_PARALLEL }, worker));
}

// Les photos ne changent jamais (nouvel identifiant à chaque envoi) : le cache d'abord.
// Les fichiers de LAZY non plus, pour une version donnée (leur cache suit la version).
async function cacheFirst(request, cacheName, limit = MAX_PHOTOS) {
  const cache = await caches.open(cacheName);
  const cached = await cache.match(request);
  if (cached) return cached;
  const response = await fetch(request);
  if (response.ok && response.type === "basic") {
    await cache.put(request, response.clone());
    const keys = await cache.keys();
    await Promise.all(keys.slice(0, Math.max(0, keys.length - limit)).map((old) => cache.delete(old)));
  }
  return response;
}

// --- Notifications du téléphone : le résumé du jour, chiffré pour cet appareil par le serveur.
self.addEventListener("push", (event) => {
  let message = {};
  try {
    message = event.data ? event.data.json() : {};
  } catch {
    message = {};
  }
  event.waitUntil(
    self.registration.showNotification(message.title || "Popote & Cellier", {
      body: message.body || "",
      tag: message.tag || "popote",
      icon: "/icons/icon-192.png",
      data: { url: message.url || "/#/notifications" },
    }),
  );
});

// Toucher la notification : ouvre l'appli (ou la ramène devant) sur la liste des notifications.
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL(event.notification.data?.url || "/#/notifications", self.location.origin);
  // Jamais d'adresse d'un autre site.
  const url = target.origin === self.location.origin ? target.href : new URL("/#/notifications", self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(async (windows) => {
      const open = windows.find((client) => new URL(client.url).origin === self.location.origin);
      if (open) {
        await open.focus();
        return open.navigate ? open.navigate(url).catch(() => null) : null;
      }
      return self.clients.openWindow(url);
    }),
  );
});
