// Minuteurs du mode cuisine. Ils continuent quand on change d'étape ou de page,
// et survivent à un rechargement : l'heure de fin est gardée sur l'appareil.
// À l'échéance : trois bips répétés pendant 30 secondes au plus, et une vibration.

const KEY = "popote.timers";
const RING_MS = 30_000;
const KEEP_DONE_MS = 12 * 3600 * 1000;

let timers = new Map();
const listeners = new Set();
let alarmHandler = () => {};
let interval = null;
let audio = null;
let lastBeep = 0;

function save() {
  try {
    localStorage.setItem(KEY, JSON.stringify([...timers.values()]));
  } catch {
    // Stockage indisponible : les minuteurs vivent le temps de la page.
  }
}

function load() {
  try {
    const now = Date.now();
    const list = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    for (const timer of list) {
      // Fini pendant que l'application était fermée : marqué fini, sans sonnerie tardive.
      if (!timer.done && timer.endAt && timer.endAt <= now) Object.assign(timer, { done: true, doneAt: timer.endAt });
      if (timer.done && now - timer.doneAt > KEEP_DONE_MS) continue;
      timers.set(timer.id, timer);
    }
  } catch {
    timers = new Map();
  }
}

function notify() {
  for (const listener of listeners) listener();
}

// Le son n'est permis qu'après un geste : on prépare l'audio quand on lance un minuteur.
function unlockAudio() {
  try {
    audio ??= new AudioContext();
    if (audio.state === "suspended") audio.resume();
  } catch {
    audio = null;
  }
}

function beep() {
  navigator.vibrate?.([200, 100, 200, 100, 200]);
  if (!audio) return;
  const start = audio.currentTime;
  for (let i = 0; i < 3; i += 1) {
    const at = start + i * 0.3;
    const oscillator = audio.createOscillator();
    const gain = audio.createGain();
    oscillator.frequency.value = 880;
    gain.gain.setValueAtTime(0.0001, at);
    gain.gain.exponentialRampToValueAtTime(0.4, at + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.2);
    oscillator.connect(gain).connect(audio.destination);
    oscillator.start(at);
    oscillator.stop(at + 0.25);
  }
}

export function isRinging(timer, now = Date.now()) {
  return timer.done && now - timer.doneAt < RING_MS;
}

function tick() {
  const now = Date.now();
  let ringing = false;
  for (const timer of timers.values()) {
    if (!timer.done && timer.endAt && timer.endAt <= now) {
      Object.assign(timer, { done: true, doneAt: now });
      save();
      alarmHandler(timer);
    }
    ringing ||= isRinging(timer, now);
  }
  if (ringing && now - lastBeep >= 2000) {
    lastBeep = now;
    beep();
  }
  const active = [...timers.values()].some((timer) => (!timer.done && timer.endAt) || isRinging(timer, now));
  if (!active) {
    clearInterval(interval);
    interval = null;
  }
  notify();
}

function ensureTicking() {
  if (!interval) interval = setInterval(tick, 1000);
}

// Appelé une fois par l'application : que faire quand un minuteur arrive à zéro.
export function setAlarmHandler(handler) {
  alarmHandler = handler;
}

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function get(id) {
  return timers.get(id) ?? null;
}

export function list() {
  return [...timers.values()];
}

// Secondes restantes.
export function remaining(timer, now = Date.now()) {
  if (timer.done) return 0;
  if (timer.endAt) return Math.max(0, Math.ceil((timer.endAt - now) / 1000));
  return timer.remaining;
}

export function start(id, { seconds, label, recipeId, step }) {
  unlockAudio();
  timers.set(id, { id, label, recipeId, step, seconds, endAt: Date.now() + seconds * 1000, remaining: null, done: false, doneAt: null });
  save();
  ensureTicking();
  notify();
}

export function pause(id) {
  const timer = timers.get(id);
  if (!timer || timer.done || !timer.endAt) return;
  Object.assign(timer, { remaining: remaining(timer), endAt: null });
  save();
  notify();
}

export function resume(id) {
  const timer = timers.get(id);
  if (!timer || timer.done || timer.endAt) return;
  unlockAudio();
  Object.assign(timer, { endAt: Date.now() + timer.remaining * 1000, remaining: null });
  save();
  ensureTicking();
  notify();
}

// Arrête la sonnerie et retire le minuteur.
export function stop(id) {
  if (!timers.delete(id)) return;
  save();
  notify();
}

// « 15:00 », « 1:05:00 ».
export function formatClock(totalSeconds) {
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  const mm = String(minutes).padStart(hours ? 2 : 1, "0");
  const ss = String(seconds).padStart(2, "0");
  return hours ? `${hours}:${mm}:${ss}` : `${mm}:${ss}`;
}

load();
if (list().some((timer) => !timer.done && timer.endAt)) ensureTicking();
