// « Quoi de neuf » : règle du bandeau et des pastilles, numéros « vu » et « fermé ».
// Les numéros vivent sur le serveur (tous les appareils du compte) ; sans réseau, ils
// sont gardés sur l'appareil et envoyés au prochain démarrage.
import { markChangelog } from "./api.js";

const pendingKey = (userId) => `popote.changelog.pending.${userId}`;

// Bandeau de l'accueil si latest > max(seen, dismissed) ; pastilles si latest > seen.
export function changelogNews(state) {
  const { latest = 0, seen = 0, dismissed = 0 } = state ?? {};
  return { banner: latest > Math.max(seen, dismissed), badge: latest > seen };
}

function readPending(userId) {
  try {
    return JSON.parse(localStorage.getItem(pendingKey(userId)) || "null");
  } catch {
    return null;
  }
}

function writePending(userId, value) {
  try {
    if (value) localStorage.setItem(pendingKey(userId), JSON.stringify(value));
    else localStorage.removeItem(pendingKey(userId));
  } catch {
    // Stockage indisponible : le bandeau pourra revenir au prochain démarrage.
  }
}

const higher = (a = {}, b = {}) => ({
  ...(a.seen != null || b.seen != null ? { seen: Math.max(a.seen ?? 0, b.seen ?? 0) } : {}),
  ...(a.dismissed != null || b.dismissed != null ? { dismissed: Math.max(a.dismissed ?? 0, b.dismissed ?? 0) } : {}),
});

// Page ouverte ({ seen }) ou bandeau fermé ({ dismissed }) : appliqué tout de suite au profil.
export async function rememberChangelog(profile, change) {
  const current = profile.changelog ?? {};
  profile.changelog = { ...current, ...higher(current, change) };
  try {
    profile.changelog = await markChangelog(change);
  } catch {
    writePending(profile.user.id, higher(readPending(profile.user.id) ?? {}, change));
  }
}

// Au démarrage : envoie ce qui attendait sur l'appareil, et en tient compte tout de suite.
export function sendPendingChangelog(profile) {
  const waiting = readPending(profile.user.id);
  if (!waiting) return;
  profile.changelog = { ...profile.changelog, ...higher(profile.changelog, waiting) };
  markChangelog(waiting).then(
    (state) => {
      profile.changelog = state;
      writePending(profile.user.id, null);
    },
    () => {},
  );
}
