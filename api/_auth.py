"""Sesion firmada (JWT) para la web movil. No usa cookies de servidor con
estado (no hay servidor persistente en Vercel) - el token viaja en el
header Authorization y el frontend lo guarda en localStorage."""
import os
import time

import jwt

JWT_SECRET = os.environ.get("JWT_SECRET", "")
JWT_ALGO = "HS256"
SESSION_TTL_SEG = 12 * 60 * 60  # 12 horas


def crear_token(payload):
    if not JWT_SECRET:
        raise RuntimeError("Falta la variable de entorno JWT_SECRET.")
    data = dict(payload)
    data["exp"] = int(time.time()) + SESSION_TTL_SEG
    return jwt.encode(data, JWT_SECRET, algorithm=JWT_ALGO)


def verificar_token(token):
    if not JWT_SECRET:
        raise RuntimeError("Falta la variable de entorno JWT_SECRET.")
    return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGO])


def sesion_desde_request(request):
    """Extrae y valida el token Bearer del request. Devuelve el payload
    decodificado o None si no hay token / es invalido / expiro."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    token = auth[len("Bearer "):].strip()
    try:
        return verificar_token(token)
    except Exception:
        return None
