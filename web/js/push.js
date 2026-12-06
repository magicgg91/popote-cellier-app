// Notifications du téléphone (Web Push) pour cet appareil : abonnement auprès du service de
// notification du navigateur, puis appareil enregistré sur le serveur (adresse et clés seules).
import { addPushDevice, removePushDevice } from "./api.js";

const isIos = () => /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const standalone = () => window.matchMedia?.("(display-mode: standalone)").matches || navigator.standalone === true;

// « ok », « ios_home » (iPhone : l'appli doit être ajoutée à l'écran d'accueil), « denied »
// (refusé dans le navigateur) ou « unsupported ».
export function pushSupport() {
  const ready = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  if (!ready) return isIos() && !standalone() ? "ios_home" : "unsupported";
  if (Notification.permission === "denied") return "denied";
  return "ok";
}

export async function currentSubscription() {
  if (pushSupport() !== "ok") return null;
  const registration = await navigator.serviceWorker.getRegistration();
  return registration ? registration.pushManager.getSubscription() : null;
}

function keyBytes(base64url) {
  const text = atob(base64url.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (base64url.length % 4)) % 4));
  return Uint8Array.from(text, (char) => char.charCodeAt(0));
}

const sameKey = (subscription, key) => {
  const current = subscription.options?.applicationServerKey;
  if (!current) return true;
  const expected = keyBytes(key);
  const bytes = new Uint8Array(current);
  return bytes.length === expected.length && bytes.every((byte, index) => byte === expected[index]);
};

// Demande l'accord (une seule fois, dans le navigateur), abonne l'appareil et l'enregistre.
// Renvoie les réglages à jour, ou lève Error("denied") si la personne refuse.
export async function enablePush(key) {
  const permission = await Notification.requestPermission();
  if (permission !== "granted") throw new Error("denied");
  const registration = await navigator.serviceWorker.ready;
  let subscription = await registration.pushManager.getSubscription();
  // Clé du serveur changée : l'ancien abonnement ne marche plus.
  if (subscription && !sameKey(subscription, key)) {
    await subscription.unsubscribe();
    subscription = null;
  }
  subscription ??= await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
  return addPushDevice(subscription.toJSON());
}

export async function disablePush() {
  const subscription = await currentSubscription();
  if (!subscription) return null;
  const endpoint = subscription.endpoint;
  await subscription.unsubscribe().catch(() => {});
  return removePushDevice(endpoint);
}
