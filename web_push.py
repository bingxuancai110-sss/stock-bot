"""Web Push (RFC 8030) with aes128gcm payload encryption (RFC 8291) and VAPID (RFC 8292).

Only the `cryptography` and `PyJWT` packages already in requirements.txt are used,
so no extra dependency (and no extra memory) is needed on the 512 MiB server.
"""
import base64
import json
import os
import struct
import time
from urllib.parse import urlparse

import jwt
from cryptography.hazmat.primitives import hashes, hmac, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

RECORD_SIZE = 4096
MAX_PAYLOAD = 3000  # well under the 4 KiB push-service limit after encryption


def b64url_encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(text):
    text = str(text or "").strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hmac_sha256(key, data):
    mac = hmac.HMAC(key, hashes.SHA256())
    mac.update(data)
    return mac.finalize()


def _public_bytes(public_key):
    return public_key.public_bytes(serialization.Encoding.X962,
                                   serialization.PublicFormat.UncompressedPoint)


def generate_vapid_private_pem():
    key = ec.generate_private_key(ec.SECP256R1())
    return key.private_bytes(serialization.Encoding.PEM,
                             serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode("ascii")


def load_private_key(pem):
    return serialization.load_pem_private_key(str(pem).encode("ascii"), password=None)


def vapid_public_key_b64(private_key):
    """applicationServerKey for PushManager.subscribe (65-byte uncompressed point)."""
    return b64url_encode(_public_bytes(private_key.public_key()))


def encrypt_payload(payload, p256dh, auth, *, salt=None, sender_private=None):
    """Encrypt one record per RFC 8291 and return the aes128gcm message body."""
    ua_public = b64url_decode(p256dh)
    auth_secret = b64url_decode(auth)
    if len(ua_public) != 65 or ua_public[0] != 4 or len(auth_secret) < 16:
        raise ValueError("invalid subscription keys")
    sender_private = sender_private or ec.generate_private_key(ec.SECP256R1())
    as_public = _public_bytes(sender_private.public_key())
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    ecdh_secret = sender_private.exchange(ec.ECDH(), ua_key)

    prk_key = _hmac_sha256(auth_secret, ecdh_secret)
    ikm = _hmac_sha256(prk_key, b"WebPush: info\x00" + ua_public + as_public + b"\x01")
    salt = salt or os.urandom(16)
    prk = _hmac_sha256(salt, ikm)
    cek = _hmac_sha256(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = _hmac_sha256(prk, b"Content-Encoding: nonce\x00\x01")[:12]

    ciphertext = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    header = salt + struct.pack(">IB", RECORD_SIZE, len(as_public)) + as_public
    return header + ciphertext


def vapid_authorization(endpoint, private_key, subject, now=None):
    parsed = urlparse(endpoint)
    claims = {
        "aud": f"{parsed.scheme}://{parsed.netloc}",
        "exp": int(now or time.time()) + 12 * 3600,
        "sub": subject,
    }
    token = jwt.encode(claims, private_key, algorithm="ES256")
    return f"vapid t={token}, k={vapid_public_key_b64(private_key)}"


def build_payload(title, body, url="/web/notifications", tag=None, site=None):
    """JSON the service worker turns into a notification; trimmed to fit the limit.

    With `site` (https origin) the message is also a Declarative Web Push message:
    iOS 18.4+ then shows it itself, even when it cannot start the service worker.
    Older systems ignore those members and use the plain ones.
    """
    data = {"title": str(title or "台股 BOT")[:80], "body": str(body or "")[:1200],
            "url": url if str(url or "").startswith("/") else "/web/notifications"}
    if tag:
        data["tag"] = str(tag)[:64]

    def encode():
        message = dict(data)
        if site:
            message["web_push"] = 8030
            message["notification"] = {"title": data["title"], "body": data["body"], "silent": False,
                                       "navigate": str(site).rstrip("/") + data["url"],
                                       **({"tag": data["tag"]} if tag else {})}
        return json.dumps(message, ensure_ascii=False).encode("utf-8")

    raw = encode()
    while len(raw) > MAX_PAYLOAD and data["body"]:
        data["body"] = data["body"][: max(0, len(data["body"]) - 200)] + "…"
        raw = encode()
    return raw


def send(subscription, payload, private_key, subject, *, session, ttl=86400,
         urgency="normal", timeout=10):
    """POST one encrypted message. Returns the push service's HTTP status code."""
    endpoint = subscription["endpoint"]
    if urlparse(endpoint).scheme != "https":
        raise ValueError("push endpoint must be https")
    body = encrypt_payload(payload, subscription["p256dh"], subscription["auth"])
    headers = {
        "Authorization": vapid_authorization(endpoint, private_key, subject),
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": str(int(ttl)),
        "Urgency": urgency,
    }
    response = session.post(endpoint, data=body, headers=headers, timeout=timeout)
    return response.status_code
