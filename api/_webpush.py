"""Envio de Web Push (RFC 8291 aes128gcm + RFC 8292 VAPID), implementado a
mano con 'cryptography' en vez de depender de pywebpush: esta ultima trae
'http-ece' como dependencia nativa, con build a veces fragil en entornos
serverless. El protocolo es publico y estable, asi que implementarlo aca
evita ese riesgo sin perder nada de compatibilidad con navegadores.
"""
import base64
import hashlib
import hmac
import json
import time
import urllib.request
import urllib.error
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

CURVA = ec.SECP256R1()


def _b64url_decode(s):
    s = s + "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s)


def _b64url_encode(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _hkdf_extract(salt, ikm):
    return hmac.new(salt, ikm, hashlib.sha256).digest()


def _hkdf_expand(prk, info, length):
    salida = b""
    bloque = b""
    contador = 1
    while len(salida) < length:
        bloque = hmac.new(prk, bloque + info + bytes([contador]), hashlib.sha256).digest()
        salida += bloque
        contador += 1
    return salida[:length]


def _cargar_clave_privada_vapid(b64url_raw):
    d = int.from_bytes(_b64url_decode(b64url_raw), "big")
    return ec.derive_private_key(d, CURVA)


def _clave_publica_vapid_bytes(b64url_raw):
    return _b64url_decode(b64url_raw)


def _firmar_jwt_vapid(endpoint, private_key_b64, public_key_b64, subject):
    """JWT ES256 firmado (RFC 8292): 'aud' es el origin del endpoint push
    (cada navegador exige que coincida exacto), 'sub' es un mailto/https de
    contacto del operador, como pide la especificacion."""
    partes = urlsplit(endpoint)
    aud = f"{partes.scheme}://{partes.netloc}"
    ahora = int(time.time())
    header = {"typ": "JWT", "alg": "ES256"}
    claims = {"aud": aud, "exp": ahora + 12 * 3600, "sub": subject}
    signing_input = (
        _b64url_encode(json.dumps(header, separators=(",", ":")).encode())
        + "." + _b64url_encode(json.dumps(claims, separators=(",", ":")).encode())
    ).encode("ascii")
    priv = _cargar_clave_privada_vapid(private_key_b64)
    firma_der = priv.sign(signing_input, ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(firma_der)
    firma_raw = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    jwt = signing_input.decode("ascii") + "." + _b64url_encode(firma_raw)
    return jwt, aud


def _cifrar_aes128gcm(plano, ua_public_b64, auth_secret_b64):
    """Cifra el payload segun RFC 8291. Devuelve el cuerpo binario listo
    para mandar como POST body (salt + parametros + clave publica efimera +
    texto cifrado, todo en un unico 'record')."""
    ua_public_bytes = _b64url_decode(ua_public_b64)
    auth_secret = _b64url_decode(auth_secret_b64)

    as_private = ec.generate_private_key(CURVA)
    as_public_bytes = as_private.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    ua_public = ec.EllipticCurvePublicKey.from_encoded_point(CURVA, ua_public_bytes)
    ecdh_secret = as_private.exchange(ec.ECDH(), ua_public)

    prk_key = _hkdf_extract(auth_secret, ecdh_secret)
    key_info = b"WebPush: info\x00" + ua_public_bytes + as_public_bytes
    ikm = _hkdf_expand(prk_key, key_info, 32)

    salt = __import__("os").urandom(16)
    prk = _hkdf_extract(salt, ikm)
    cek = _hkdf_expand(prk, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf_expand(prk, b"Content-Encoding: nonce\x00", 12)

    texto_con_delimitador = plano + b"\x02"  # 0x02 = ultimo (y unico) registro, RFC 8188
    cifrado = AESGCM(cek).encrypt(nonce, texto_con_delimitador, None)

    rs = (4096).to_bytes(4, "big")
    idlen = bytes([len(as_public_bytes)])
    return salt + rs + idlen + as_public_bytes + cifrado


class ErrorPush(Exception):
    def __init__(self, codigo, mensaje):
        super().__init__(mensaje)
        self.codigo = codigo


def enviar_push(subscripcion, payload_dict, *, vapid_private_b64, vapid_public_b64, subject, ttl=3600):
    """subscripcion: {"endpoint", "keys": {"p256dh", "auth"}} tal como lo
    entrega PushManager.subscribe() en el navegador. Lanza ErrorPush con el
    codigo HTTP si el push service rechaza el envio (410/404 = la
    suscripcion ya no es valida y hay que borrarla)."""
    endpoint = subscripcion["endpoint"]
    p256dh = subscripcion["keys"]["p256dh"]
    auth = subscripcion["keys"]["auth"]

    cuerpo = _cifrar_aes128gcm(json.dumps(payload_dict).encode("utf-8"), p256dh, auth)
    jwt, _aud = _firmar_jwt_vapid(endpoint, vapid_private_b64, vapid_public_b64, subject)

    headers = {
        "Authorization": f"vapid t={jwt}, k={vapid_public_b64}",
        "Content-Type": "application/octet-stream",
        "Content-Encoding": "aes128gcm",
        "TTL": str(ttl),
    }
    req = urllib.request.Request(endpoint, data=cuerpo, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        raise ErrorPush(e.code, f"El push service respondio {e.code}: {e.reason}")
