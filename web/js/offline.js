// Hors ligne : données gardées sur l'appareil, modifications en attente du réseau.
//
// - Sans réseau, quatre modifications sont permises : sortir une bouteille, en ajouter
//   une, changer le niveau d'une entamée, changer la quantité d'un lot du stock. Elles
//   sont gardées sur l'appareil (par personne) et envoyées dans l'ordre au retour du
//   réseau. Une modification devenue impossible (bouteille déjà sortie par quelqu'un
//   d'autre) est signalée, sans rien changer.
// - Les écrans restent justes : chaque lecture de la cave ou du stock reçoit les
//   modifications en attente par-dessus la réponse (du réseau ou du cache).
// - Les données sont mises à jour à l'ouverture de l'appli et toutes les heures
//   (/api/offline, rangé par le service worker).

const SETTINGS_KEY = "popote.offline";
const HOUR = 3600 * 1000;
// À l'ouverture de l'appli : pas de nouvelle mise à jour si la dernière a moins de 5 minutes.
const OPENING_GAP = 5 * 60 * 1000;
export const OFFLINE_PARTS = ["cellar", "stock", "recipes"];

let userId = null;
// Dernière réponse lue pour chaque fiche ou vue d'ensemble, avant les modifications en attente.
const raw = new Map();
// Date (texte HTTP) des données gardées montrées, null si elles viennent du réseau.
let stale = null;
const listeners = new Set();
// Réponses calculées sur l'appareil (modification mise en attente) : les écrans le disent.
const queuedResults = new WeakSet();

// --- Stockage de l'appareil

function read(key, fallback) {
  try {
    const value = JSON.parse(localStorage.getItem(key));
    return value ?? fallback;
  } catch {
    return fallback;
  }
}

function write(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Stockage plein ou indisponible : la modification reste en mémoire pour cette visite.
  }
}

const queueKey = () => `popote.offline.queue.${userId}`;
const conflictsKey = () => `popote.offline.conflicts.${userId}`;
let memoryQueue = null;

export function pending() {
  if (!userId) return [];
  return memoryQueue ?? read(queueKey(), []);
}

function saveQueue(queue) {
  memoryQueue = queue;
  write(queueKey(), queue);
  changed();
}

export function conflicts() {
  return userId ? read(conflictsKey(), []) : [];
}

export function clearConflicts() {
  write(conflictsKey(), []);
  changed();
}

// Réglages de cet appareil : ce qu'on garde, et la dernière mise à jour.
export function offlineSettings() {
  const saved = read(SETTINGS_KEY, {});
  return {
    parts: { cellar: true, stock: true, recipes: true, ...saved.parts },
    photos: Boolean(saved.photos),
    updated: saved.updated ?? null,
  };
}

export function saveOfflineSettings(changes) {
  write(SETTINGS_KEY, { ...offlineSettings(), ...changes });
  changed();
}

export function onOfflineChange(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function changed() {
  const current = offlineStatus();
  for (const listener of listeners) listener(current);
}

export function offlineStatus() {
  return { online: navigator.onLine, stale, pending: pending().length, conflicts: conflicts().length };
}

export const wasQueued = (result) => Boolean(result && typeof result === "object" && queuedResults.has(result));

// --- Lectures : clé de chaque fiche ou vue d'ensemble suivie (comme le service worker).

function readKey(path) {
  const url = new URL(path, location.origin);
  if (/^\/api\/(cellar\/items|stock\/products)\/\d+$/.test(url.pathname)) return url.pathname;
  if (/^\/api\/(cellar|stock)$/.test(url.pathname)) {
    const household = url.searchParams.get("household");
    return household ? `${url.pathname}?household=${household}` : url.pathname;
  }
  return null;
}

// Réponse d'une écriture réussie : c'est la fiche à jour.
function remember(data) {
  if (!data || typeof data !== "object") return;
  if (Array.isArray(data.bottles) && Array.isArray(data.places_list)) raw.set(`/api/cellar/items/${data.id}`, data);
  else if (Array.isArray(data.lots) && Array.isArray(data.locations)) raw.set(`/api/stock/products/${data.id}`, data);
}

// Appelé par api() pour chaque réponse reçue.
export function received(path, method, response, data) {
  if (method !== "GET") {
    remember(data);
    return data;
  }
  const kept = response.headers.get("X-Popote-Offline");
  const next = kept === null ? null : kept || "?";
  if (next !== stale) {
    stale = next;
    changed();
  }
  if (!kept && pending().length) sync();
  const key = readKey(path);
  if (!key || !data) return data;
  raw.set(key, data);
  return overlay(key, data);
}

// --- Modifications en attente

const WRITES = [
  { kind: "out", method: "POST", pattern: /^\/api\/cellar\/bottles\/(-?\d+)\/out$/ },
  { kind: "add", method: "POST", pattern: /^\/api\/cellar\/items\/(\d+)\/bottles$/ },
  { kind: "level", method: "PUT", pattern: /^\/api\/cellar\/bottles\/(-?\d+)\/level$/ },
  { kind: "lot", method: "PUT", pattern: /^\/api\/stock\/lots\/(\d+)$/ },
];
const PRESENT = ["cellar", "opened"];
// Bouteille ajoutée sans réseau : identifiant négatif, tiré de celui de la modification.
const localBottle = (opId, index) => -(opId * 100 + index);
const localOp = (bottleId) => Math.floor(-bottleId / 100);

function itemWithBottle(bottleId) {
  for (const [key, data] of raw) {
    if (!key.startsWith("/api/cellar/items/")) continue;
    const item = overlay(key, data);
    const bottle = item.bottles.find((b) => b.id === bottleId);
    if (bottle) return { key, item, bottle };
  }
  return null;
}

function productWithLot(lotId) {
  for (const [key, data] of raw) {
    if (!key.startsWith("/api/stock/products/")) continue;
    const product = overlay(key, data);
    const lot = product.lots.find((l) => l.id === lotId);
    if (lot) return { key, product, lot };
  }
  return null;
}

const itemName = (item) => [item.name, item.vintage].filter(Boolean).join(" ");

function result(key) {
  const data = overlay(key, raw.get(key));
  queuedResults.add(data);
  return data;
}

// Avant tout envoi : annuler une modification encore en attente se fait sur l'appareil
// (« Annuler » d'une sortie, « − » ou suppression d'une bouteille ajoutée sans réseau).
export function cancelLocally(path, method) {
  const { pathname } = new URL(path, location.origin);
  const restore = pathname.match(/^\/api\/cellar\/bottles\/(-?\d+)\/restore$/);
  if (restore && method === "POST") {
    const bottleId = Number(restore[1]);
    const queue = pending();
    const index = queue.findLastIndex((op) => op.kind === "out" && op.bottle === bottleId);
    if (index < 0) return null;
    const [op] = queue.splice(index, 1);
    saveQueue(queue);
    return result(`/api/cellar/items/${op.item}`);
  }
  const local = pathname.match(/^\/api\/cellar\/bottles\/(-\d+)(\/out)?$/);
  if (local && ((method === "DELETE" && !local[2]) || (method === "POST" && local[2]))) {
    const bottleId = Number(local[1]);
    const queue = pending();
    const op = queue.find((o) => o.id === localOp(bottleId) && o.kind === "add");
    if (!op) return null;
    op.removed = [...(op.removed ?? []), bottleId];
    saveQueue(op.removed.length >= op.body.bottles.length ? queue.filter((o) => o !== op) : queue);
    return result(`/api/cellar/items/${op.item}`);
  }
  return null;
}

// fetch a échoué (pas de réseau) : la modification est gardée si elle fait partie des
// permises et que la fiche concernée est connue. Renvoie la fiche à jour, sinon null.
export function queueWrite(path, method, body) {
  if (!userId) return null;
  const url = new URL(path, location.origin);
  const rule = WRITES.find((r) => r.method === method && r.pattern.test(url.pathname));
  if (!rule) return null;
  const target = Number(url.pathname.match(rule.pattern)[1]);
  const queue = pending();
  const op = { id: Math.max(0, ...queue.map((o) => o.id)) + 1, kind: rule.kind, path, method, body, created_at: new Date().toISOString() };
  let key;
  if (rule.kind === "out" || rule.kind === "level") {
    const found = itemWithBottle(target);
    if (!found || !PRESENT.includes(found.bottle.status)) return null;
    if (rule.kind === "level" && found.bottle.status !== "opened") return null;
    key = found.key;
    Object.assign(op, {
      item: found.item.id, type: found.item.type, bottle: target, name: itemName(found.item), opened_on: found.bottle.opened_on,
      was_opened: found.bottle.status === "opened", old_level: found.bottle.level,
    });
  } else if (rule.kind === "add") {
    key = `/api/cellar/items/${target}`;
    if (!raw.has(key)) return null;
    const item = overlay(key, raw.get(key));
    // Sans réseau, on ne choisit pas de case : la bouteille va dans l'emplacement, sans case.
    op.body = { bottles: body.bottles.map((b) => ({ ...b, slot_row: null, slot_col: null })) };
    Object.assign(op, { item: target, type: item.type, name: itemName(item) });
  } else {
    const found = productWithLot(target);
    if (!found) return null;
    key = found.key;
    Object.assign(op, { product: found.product.id, lot: target, name: found.product.name, unit: found.product.unit, old_quantity: found.lot.quantity });
  }
  saveQueue([...queue, op]);
  return result(key);
}

export function cancelPending(id) {
  saveQueue(pending().filter((op) => op.id !== id));
}

// --- Modifications en attente appliquées aux lectures

const today = () => {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};

function overlay(key, data) {
  const queue = pending();
  if (!queue.length || !data) return data;
  const copy = structuredClone(data);
  if (key.startsWith("/api/cellar/items/")) return overlayItem(copy, queue.filter((op) => op.item === copy.id));
  if (key.startsWith("/api/stock/products/")) return overlayProduct(copy, queue.filter((op) => op.product === copy.id));
  if (key.startsWith("/api/cellar")) return overlayCellar(copy, queue.filter((op) => op.item));
  if (key.startsWith("/api/stock")) return overlayStock(copy, queue.filter((op) => op.product));
  return copy;
}

function overlayItem(item, ops) {
  if (!ops.length) return item;
  for (const op of ops) {
    const bottle = item.bottles.find((b) => b.id === op.bottle);
    if (op.kind === "out" && bottle && PRESENT.includes(bottle.status)) {
      Object.assign(bottle, { status: op.body.status, out_on: today(), slot_row: null, slot_col: null, pending: true });
    } else if (op.kind === "level" && bottle) {
      Object.assign(bottle, { level: op.body.level, pending: true });
    } else if (op.kind === "add") {
      op.body.bottles.forEach((b, index) => {
        const id = localBottle(op.id, index);
        if (op.removed?.includes(id)) return;
        const place = item.places_list.find((p) => p.id === b.place_id);
        item.bottles.push({
          ...b, id, status: "cellar", opened_on: null, level: null, out_on: null, created_at: op.created_at, pending: true,
          place: place ? { room: place.room, name: place.name } : null,
        });
      });
    }
  }
  const present = item.bottles.filter((b) => PRESENT.includes(b.status));
  item.count = present.length;
  item.opened = present.filter((b) => b.status === "opened").length;
  item.open_bottles = present.filter((b) => b.status === "opened").map((b) => ({ opened_on: b.opened_on, level: b.level }));
  item.out = item.bottles.length - present.length;
  if (!item.count) item.window = null;
  return item;
}

// Vue d'ensemble : sans la fiche complète, on applique l'effet de chaque modification.
function overlayCellar(data, ops) {
  if (!ops.length || !Array.isArray(data.items)) return data;
  for (const op of ops) {
    const item = data.items.find((i) => i.id === op.item);
    if (!item) continue;
    let delta = 0;
    if (op.kind === "out") {
      delta = -1;
      if (op.was_opened) {
        item.opened = Math.max(0, item.opened - 1);
        const index = item.open_bottles.findIndex((b) => b.opened_on === op.opened_on);
        if (index >= 0) item.open_bottles.splice(index, 1);
      }
      item.out += 1;
    } else if (op.kind === "add") {
      delta = op.body.bottles.length - (op.removed?.length ?? 0);
    } else if (op.kind === "level") {
      const open = item.open_bottles.find((b) => b.opened_on === op.opened_on && b.level === op.old_level) ?? item.open_bottles.find((b) => b.opened_on === op.opened_on);
      if (open) open.level = op.body.level;
    }
    item.count = Math.max(0, item.count + delta);
    if (!item.count) item.window = null;
    if (data.counts && item.type in data.counts) data.counts[item.type] = Math.max(0, data.counts[item.type] + delta);
    if (typeof data.bottles === "number") data.bottles = Math.max(0, data.bottles + delta);
  }
  return data;
}

function overlayProduct(product, ops) {
  if (!ops.length) return product;
  for (const op of ops) {
    const lot = product.lots.find((l) => l.id === op.lot);
    if (lot) Object.assign(lot, { quantity: op.body.quantity, purchased_on: op.body.purchased_on ?? null, use_by: op.body.use_by ?? null, best_before: op.body.best_before ?? null });
  }
  product.quantity = product.lots.reduce((sum, lot) => sum + lot.quantity, 0);
  product.below = product.threshold != null && product.quantity < product.threshold;
  return product;
}

function overlayStock(data, ops) {
  if (!ops.length || !Array.isArray(data.products)) return data;
  for (const op of ops) {
    const product = data.products.find((p) => p.id === op.product);
    if (!product) continue;
    product.quantity = Math.max(0, product.quantity + op.body.quantity - op.old_quantity);
    product.below = product.threshold != null && product.quantity < product.threshold;
  }
  if (data.counts) data.counts.below = data.products.filter((p) => p.below).length;
  return data;
}

// --- Envoi au retour du réseau, dans l'ordre

let syncing = null;

export function sync() {
  syncing ??= send().finally(() => {
    syncing = null;
  });
  return syncing;
}

async function send() {
  let sent = 0;
  let failed = 0;
  for (const op of pending()) {
    let response;
    try {
      response = await fetch(op.path, {
        method: op.method,
        credentials: "same-origin",
        headers: { Accept: "application/json", "Content-Type": "application/json" },
        body: JSON.stringify(op.body),
      });
    } catch {
      break;
    }
    // Pas connecté, ou serveur en panne : on réessaiera plus tard, sans rien perdre.
    if (response.status === 401 || response.status >= 500) break;
    const data = await response.json().catch(() => null);
    saveQueue(pending().filter((o) => o.id !== op.id));
    if (response.ok) {
      sent += 1;
      remember(data);
    } else {
      failed += 1;
      write(conflictsKey(), [...conflicts(), { ...op, status: response.status, code: data?.detail?.code ?? null }]);
    }
  }
  if (sent || failed) {
    changed();
    window.dispatchEvent(new CustomEvent("popote:synced", { detail: { sent, failed } }));
  }
  return { sent, failed };
}

// --- Données gardées : mise à jour à l'ouverture et toutes les heures

// Le service worker tient-il la page ? Au premier lancement, il la prend un peu plus tard.
async function controlled() {
  const workers = navigator.serviceWorker;
  if (!workers) return false;
  if (workers.controller) return true;
  await Promise.race([workers.ready, new Promise((resolve) => setTimeout(resolve, 10000))]);
  if (!workers.controller) {
    await new Promise((resolve) => {
      workers.addEventListener("controllerchange", resolve, { once: true });
      setTimeout(resolve, 5000);
    });
  }
  return Boolean(workers.controller);
}

// maxAge : rien à faire si la dernière mise à jour est plus récente (0 : toujours).
// Une seule mise à jour à la fois.
let refreshing = null;
export function refreshOfflineData(options = {}) {
  refreshing ??= refresh(options).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function refresh({ maxAge = 0 }) {
  if (!userId || !navigator.onLine || !(await controlled())) return null;
  const settings = offlineSettings();
  // Après une mise à jour de l'appli, le service worker repart d'un cache vide : on
  // reprend les données sans attendre (sa fiche « /offline-meta » a disparu).
  const kept = await caches.match("/offline-meta").catch(() => null);
  if (kept && settings.updated && Date.now() - Date.parse(settings.updated.generated_at) < maxAge) return null;
  const parts = OFFLINE_PARTS.filter((part) => settings.parts[part]);
  if (!parts.length) return null;
  // Les modifications en attente partent d'abord : les données reçues les contiennent.
  await sync();
  const query = new URLSearchParams({ parts: parts.join(","), day: today() });
  if (settings.photos) query.set("photos", "1");
  try {
    const response = await fetch(`/api/offline?${query}`, { credentials: "same-origin", headers: { Accept: "application/json" } });
    if (!response.ok) return null;
    const updated = await response.json();
    saveOfflineSettings({ updated });
    return updated;
  } catch {
    return null;
  }
}

let timer = null;

// Appelé une fois la personne connue (les modifications en attente sont à elle).
export function startOffline(id) {
  if (userId !== id) memoryQueue = null;
  userId = id;
  changed();
  if (timer) return;
  timer = setInterval(() => refreshOfflineData({ maxAge: HOUR - OPENING_GAP }), HOUR);
  window.addEventListener("online", () => {
    // Les prochaines lectures viendront du réseau.
    stale = null;
    changed();
    sync().then(() => refreshOfflineData({ maxAge: HOUR }));
  });
  window.addEventListener("offline", changed);
  // Premier lancement : le service worker peut ne tenir la page que bien plus tard.
  navigator.serviceWorker?.addEventListener("controllerchange", () => refreshOfflineData({ maxAge: OPENING_GAP }));
  sync().then(() => refreshOfflineData({ maxAge: OPENING_GAP }));
}
