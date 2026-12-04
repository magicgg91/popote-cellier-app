// Lecture des codes-barres par la caméra. Le lecteur intégré du navigateur s'il lit
// les EAN (Android), sinon barcode-detector, servi par l'application (iPhone, ordinateur).
const FORMATS = ["ean_13", "ean_8", "upc_a"];
const VENDOR = "/vendor/barcode-detector/";
const INTERVAL_MS = 200;

// Clé de contrôle des codes EAN-8, UPC-A, EAN-13 et GTIN-14 (même règle que le serveur).
export function validBarcode(code) {
  if (!/^\d+$/.test(code) || ![8, 12, 13, 14].includes(code.length)) return false;
  const digits = [...code.slice(0, -1)].reverse().map(Number);
  const total = digits.reduce((sum, digit, index) => sum + digit * (index % 2 === 0 ? 3 : 1), 0);
  return (10 - (total % 10)) % 10 === Number(code.at(-1));
}

async function makeDetector() {
  if ("BarcodeDetector" in window) {
    try {
      const supported = await window.BarcodeDetector.getSupportedFormats();
      const formats = FORMATS.filter((format) => supported.includes(format));
      if (formats.length) return new window.BarcodeDetector({ formats });
    } catch {
      // Lecteur intégré inutilisable : on passe à la bibliothèque.
    }
  }
  const library = await import(`${VENDOR}ponyfill.js`);
  library.prepareZXingModule({
    overrides: { locateFile: (path, prefix) => (path.endsWith(".wasm") ? new URL(`${VENDOR}${path}`, location.href).href : prefix + path) },
  });
  return new library.BarcodeDetector({ formats: FORMATS });
}

let detector = null;
const getDetector = () => (detector ??= makeDetector().catch((error) => {
  detector = null;
  throw error;
}));

export const cameraAvailable = () => Boolean(navigator.mediaDevices?.getUserMedia);

// Démarre la caméra arrière dans `video` et appelle onCode une fois, avec le premier
// code valide lu deux fois de suite. Renvoie { stop, ready } : stop arrête tout, même
// pendant la demande d'accès à la caméra ; ready échoue si la caméra est refusée.
export function startScanner(video, onCode) {
  let stopped = false;
  let stream = null;
  let timer = null;
  const stop = () => {
    stopped = true;
    clearTimeout(timer);
    for (const track of stream?.getTracks() ?? []) track.stop();
    video.srcObject = null;
  };
  let previous = null;
  const tick = async (reader) => {
    if (stopped) return;
    try {
      if (video.readyState >= 2) {
        const code = (await reader.detect(video)).map((found) => found.rawValue).find(validBarcode) ?? null;
        if (code && code === previous && !stopped) {
          stop();
          onCode(code);
          return;
        }
        previous = code;
      }
    } catch {
      // Image illisible : on réessaie à l'image suivante.
    }
    timer = setTimeout(() => tick(reader), INTERVAL_MS);
  };
  const ready = (async () => {
    stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 } } });
    if (stopped) return stop();
    video.muted = true;
    video.setAttribute("playsinline", "");
    video.srcObject = stream;
    await video.play().catch(() => {});
    const reader = await getDetector();
    tick(reader);
  })();
  return { stop, ready };
}
