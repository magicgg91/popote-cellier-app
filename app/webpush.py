"""Notifications du téléphone (Web Push), sans dépendance de plus : `cryptography` et `httpx`.

- Le message est chiffré pour l'appareil seul (RFC 8291, « aes128gcm ») : le service de
  notification du navigateur (Google, Apple, Mozilla, Microsoft) le transmet sans pouvoir le lire.
- Chaque envoi est signé par la clé de l'instance (VAPID, RFC 8292), gardée chiffrée en base.
- Seules les adresses des services de notification connus sont acceptées : le serveur
  n'envoie jamais de requête vers une adresse choisie librement par un navigateur.
"""

from __future__ import annotations

import base64
import json
import os
import time
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import __version__

# Services de notification des navigateurs (Chrome, Edge, Firefox, Safari et leurs dérivés).
PUSH_HOSTS = ("fcm.googleapis.com", "push.services.mozilla.com", "push.apple.com", "notify.windows.com")
TIMEOUT = 10
# Un résumé non distribué dans la journée n'a plus de sens.
TTL = 24 * 3600
RECORD_SIZE = 4096
# Transport HTTP remplaçable par les tests (httpx.MockTransport).
transport: httpx.BaseTransport | None = None


class PushError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64url(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def check_subscription(endpoint: str, p256dh: str, auth: str) -> None:
    """Refuse un abonnement mal formé ou une adresse hors des services connus."""
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.port not in (None, 443) or parts.username or parts.password:
        raise PushError("endpoint_invalid")
    if not any(host == known or host.endswith("." + known) for known in PUSH_HOSTS):
        raise PushError("endpoint_invalid")
    try:
        key = unb64url(p256dh)
        secret = unb64url(auth)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key)
    except (ValueError, TypeError):
        raise PushError("keys_invalid") from None
    if len(key) != 65 or len(secret) != 16:
        raise PushError("keys_invalid")


def _private_key(pem: str) -> ec.EllipticCurvePrivateKey:
    return serialization.load_pem_private_key(pem.encode(), password=None)


def public_key(pem: str) -> str:
    """Clé publique de l'instance (applicationServerKey), donnée aux navigateurs pour s'abonner."""
    point = _private_key(pem).public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return b64url(point)


def vapid_header(pem: str, endpoint: str, subject: str, now: float | None = None) -> str:
    """En-tête Authorization signé (jeton ES256 valable 12 heures, pour ce service seulement)."""
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": subject}
    header = {"typ": "JWT", "alg": "ES256"}
    signing_input = f"{b64url(json.dumps(header, separators=(',', ':')).encode())}.{b64url(json.dumps(claims, separators=(',', ':')).encode())}"
    der = _private_key(pem).sign(signing_input.encode(), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    token = f"{signing_input}.{b64url(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
    return f"vapid t={token}, k={public_key(pem)}"


def encrypt(payload: bytes, p256dh: str, auth: str, salt: bytes | None = None, sender: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """Chiffre le message pour un appareil (RFC 8291) : en-tête aes128gcm puis un seul bloc."""
    receiver_bytes = unb64url(p256dh)
    receiver = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), receiver_bytes)
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    sender_bytes = sender.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    salt = salt or os.urandom(16)
    shared = sender.exchange(ec.ECDH(), receiver)
    ikm = HKDF(hashes.SHA256(), 32, unb64url(auth), b"WebPush: info\x00" + receiver_bytes + sender_bytes).derive(shared)
    key = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    # \x02 : fin du dernier (et seul) bloc, sans remplissage.
    if len(payload) + 1 + 16 > RECORD_SIZE:
        raise PushError("payload_too_large")
    body = AESGCM(key).encrypt(nonce, payload + b"\x02", None)
    return salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(sender_bytes)]) + sender_bytes + body


def send(pem: str, subject: str, subscription: dict, message: dict) -> int:
    """Envoie un message à un appareil ; renvoie le statut HTTP du service de notification.

    404 ou 410 : l'abonnement n'existe plus (appareil désabonné) et doit être retiré.
    Lève PushError("unreachable") si le service ne répond pas.
    """
    check_subscription(subscription["endpoint"], subscription["p256dh"], subscription["auth"])
    body = encrypt(json.dumps(message, ensure_ascii=False).encode(), subscription["p256dh"], subscription["auth"])
    headers = {
        "Authorization": vapid_header(pem, subscription["endpoint"], subject),
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": str(TTL),
        "Urgency": "normal",
        "User-Agent": f"PopoteCellier/{__version__}",
    }
    try:
        with httpx.Client(timeout=TIMEOUT, follow_redirects=False, transport=transport) as client:
            response = client.post(subscription["endpoint"], content=body, headers=headers)
    except httpx.HTTPError:
        raise PushError("unreachable") from None
    return response.status_code
