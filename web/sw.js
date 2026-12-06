// Service worker : l'application s'ouvre sans réseau et les recettes déjà
// consultées restent lisibles (exigence « hors ligne » de la phase 1).
// Le réseau passe toujours en premier : en ligne, on voit la dernière version ;
// le cache ne sert que si le réseau manque ou tarde trop.
// Les modifications hors ligne ne sont pas prises en charge : elles échouent et le disent.

// Empreinte des pages, posée par le serveur : chaque version a ses propres caches,
// et l'activation efface ceux des versions précédentes.
const VERSION = "dev";
const SHELL_CACHE = `popote-shell-${VERSION}`;
const DATA_CACHE = `popote-data-${VERSION}`;
// Les photos ne changent jamais : leur cache survit aux mises à jour.
const PHOTO_CACHE = "popote-photos-v1";
const CACHES = [SHELL_CACHE, DATA_CACHE, PHOTO_CACHE];
const NETWORK_TIMEOUT_MS = 4000;
const MAX_PHOTOS = 400;

// Fichiers de l'application, mis en cache à l'installation.
// Un test vérifie que cette liste couvre tous les fichiers de web/.
const SHELL = [
  "/",
  "/manifest.webmanifest",
  "/css/popote.css",
  "/guide/fr/comptes.md",
  "/guide/fr/foyers.md",
  "/guide/fr/importer.md",
  "/guide/fr/index.md",
  "/guide/fr/listo.md",
  "/guide/fr/notifications.md",
  "/guide/fr/cave.md",
  "/guide/fr/mode-cuisine.md",
  "/guide/fr/premiers-pas.md",
  "/guide/fr/recettes-et-stock.md",
  "/guide/fr/recettes.md",
  "/guide/fr/reglages.md",
  "/guide/fr/stock.md",
  "/guide/en/comptes.md",
  "/guide/en/foyers.md",
  "/guide/en/importer.md",
  "/guide/en/index.md",
  "/guide/en/listo.md",
  "/guide/en/notifications.md",
  "/guide/en/cave.md",
  "/guide/en/mode-cuisine.md",
  "/guide/en/premiers-pas.md",
  "/guide/en/recettes-et-stock.md",
  "/guide/en/recettes.md",
  "/guide/en/reglages.md",
  "/guide/en/stock.md",
  "/i18n/fr.json",
  "/i18n/en.json",
  "/icons/icon.svg",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-maskable-512.png",
  "/icons/apple-touch-icon.png",
  "/js/api.js",
  "/js/app.js",
  "/js/auth-ui.js",
  "/js/cellar-ui.js",
  "/js/components.js",
  "/js/dom.js",
  "/js/i18n.js",
  "/js/quantities.js",
  "/js/recipe-ui.js",
  "/js/scanner.js",
  "/js/listo.js",
  "/js/push.js",
  "/js/shopping.js",
  "/js/timers.js",
  "/js/views/accounts.js",
  "/js/views/preparations.js",
  "/js/views/cellar-form.js",
  "/js/views/cellar-grapeminds.js",
  "/js/views/cellar-lmdw.js",
  "/js/views/cellar-places.js",
  "/js/views/cellar.js",
  "/js/views/connections.js",
  "/js/views/cooking.js",
  "/js/views/guide.js",
  "/js/views/home-edit.js",
  "/js/views/home.js",
  "/js/views/households.js",
  "/js/views/listo-settings.js",
  "/js/views/import.js",
  "/js/views/login.js",
  "/js/views/notifications.js",
  "/js/views/recipe-edit.js",
  "/js/views/pairing.js",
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
  "/guide/fr/images/accords.webp",
  "/guide/fr/images/avec-mon-stock.webp",
  "/guide/fr/images/preparations.webp",
  "/guide/fr/images/accueil.webp",
  "/guide/fr/images/compte.webp",
  "/guide/fr/images/cuisine.webp",
  "/guide/fr/images/import.webp",
  "/guide/fr/images/listo-attente.webp",
  "/guide/fr/images/listo-envoi.webp",
  "/guide/fr/images/cave.webp",
  "/guide/fr/images/cave-fiche.webp",
  "/guide/fr/images/cave-fiche-ordinateur.webp",
  "/guide/fr/images/cave-quantite.webp",
  "/guide/fr/images/a-racheter.webp",
  "/guide/fr/images/spiritueux-niveau.webp",
  "/guide/fr/images/casier.webp",
  "/guide/fr/images/connexions.webp",
  "/guide/fr/images/grapeminds.webp",
  "/guide/fr/images/listo-reglage.webp",
  "/guide/fr/images/notifications.webp",
  "/guide/fr/images/notifications-reglages.webp",
  "/guide/fr/images/manque.webp",
  "/guide/fr/images/modele-maison.webp",
  "/guide/fr/images/mon-compte.webp",
  "/guide/fr/images/recette.webp",
  "/guide/fr/images/reglages.webp",
  "/guide/fr/images/retrait.webp",
  "/guide/fr/images/saisie.webp",
  "/guide/fr/images/stock.webp",
  "/guide/en/images/acces.webp",
  "/guide/en/images/accords.webp",
  "/guide/en/images/avec-mon-stock.webp",
  "/guide/en/images/preparations.webp",
  "/guide/en/images/accueil.webp",
  "/guide/en/images/compte.webp",
  "/guide/en/images/cuisine.webp",
  "/guide/en/images/import.webp",
  "/guide/en/images/listo-attente.webp",
  "/guide/en/images/listo-envoi.webp",
  "/guide/en/images/cave.webp",
  "/guide/en/images/cave-fiche.webp",
  "/guide/en/images/cave-fiche-ordinateur.webp",
  "/guide/en/images/cave-quantite.webp",
  "/guide/en/images/a-racheter.webp",
  "/guide/en/images/spiritueux-niveau.webp",
  "/guide/en/images/casier.webp",
  "/guide/en/images/connexions.webp",
  "/guide/en/images/grapeminds.webp",
  "/guide/en/images/listo-reglage.webp",
  "/guide/en/images/notifications.webp",
  "/guide/en/images/notifications-reglages.webp",
  "/guide/en/images/manque.webp",
  "/guide/en/images/modele-maison.webp",
  "/guide/en/images/mon-compte.webp",
  "/guide/en/images/recette.webp",
  "/guide/en/images/reglages.webp",
  "/guide/en/images/retrait.webp",
  "/guide/en/images/saisie.webp",
  "/guide/en/images/stock.webp",
];

// Lectures de l'API gardées pour la consultation hors ligne.
// L'accueil change de paramètre chaque jour : on le range sous une seule clé.
// byPath : rangé sous le chemin seul, sans les paramètres.
const DATA = [
  { pattern: /^\/api\/me$/ },
  { pattern: /^\/api\/me\/tiles$/ },
  { pattern: /^\/api\/recipes\/meta$/ },
  { pattern: /^\/api\/recipes\/\d+$/ },
  { pattern: /^\/api\/recipes$/ },
  { pattern: /^\/api\/home$/, key: "/api/home" },
  // Stock : le dernier foyer affiché, et chaque fiche produit ouverte (le jour change chaque jour).
  { pattern: /^\/api\/stock$/, key: "/api/stock" },
  { pattern: /^\/api\/stock\/products\/\d+$/, byPath: true },
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      // « reload » : on prend les fichiers au serveur, jamais dans le cache HTTP du navigateur.
      .then((cache) => cache.addAll(SHELL.map((url) => new Request(url, { cache: "reload" }))))
      .then(() => self.skipWaiting()),
  );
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
  if (url.pathname.startsWith("/api/")) {
    const rule = DATA.find((r) => r.pattern.test(url.pathname));
    // Les recherches ne sont pas gardées : seule la liste sans texte cherché l'est.
    if (!rule || url.searchParams.has("q")) return;
    event.respondWith(networkFirst(request, DATA_CACHE, rule.key ?? (rule.byPath ? url.pathname : url.pathname + url.search)));
    return;
  }
  if (url.pathname.startsWith("/auth/")) return;
  if (LAZY.includes(url.pathname)) {
    event.respondWith(cacheFirst(request, SHELL_CACHE, Infinity));
    return;
  }
  event.respondWith(networkFirst(request, SHELL_CACHE, url.pathname));
});

// Réseau d'abord ; s'il échoue ou tarde, la copie gardée, si elle existe.
async function networkFirst(request, cacheName, key) {
  const cache = await caches.open(cacheName);
  const network = fetch(request, { cache: "no-cache" }).then(async (response) => {
    // On ne garde que les vraies réponses : ni erreur, ni redirection vers la connexion.
    if (response.ok && response.type === "basic" && !response.redirected) await cache.put(key, response.clone());
    return response;
  });
  network.catch(() => {});
  const timeout = new Promise((resolve) => setTimeout(resolve, NETWORK_TIMEOUT_MS, null));
  try {
    const first = await Promise.race([network, timeout]);
    if (first) return first;
    return (await cache.match(key)) ?? (await network);
  } catch {
    return (await cache.match(key)) ?? Response.error();
  }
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
