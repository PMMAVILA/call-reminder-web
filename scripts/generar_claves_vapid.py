#!/usr/bin/env python3
"""Genera un par de claves VAPID (RFC 8292) para firmar las notificaciones
push de este proyecto. Se corre UNA sola vez (o cuando se quieran rotar
las claves) y los dos valores que imprime se pegan como variables de
entorno en Vercel: VAPID_PUBLIC_KEY y VAPID_PRIVATE_KEY.

Uso:
    pip install cryptography
    python3 scripts/generar_claves_vapid.py
"""
import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def b64url(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def main():
    clave_privada = ec.generate_private_key(ec.SECP256R1())
    clave_publica = clave_privada.public_key()

    pub_bytes = clave_publica.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    priv_bytes = clave_privada.private_numbers().private_value.to_bytes(32, "big")

    print("Pega estas dos variables en Vercel (Settings -> Environment Variables):\n")
    print(f"VAPID_PUBLIC_KEY={b64url(pub_bytes)}")
    print(f"VAPID_PRIVATE_KEY={b64url(priv_bytes)}")
    print("\nNo hace falta guardarlas en ningun otro lado ni versionarlas en git.")


if __name__ == "__main__":
    main()
