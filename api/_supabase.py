"""
Capa de acceso a datos para la web movil - Supabase (Postgres).

Reemplaza a _sheets.py: el proyecto se migro de Google Sheets a Supabase
(ver MIGRACION_SUPABASE.md en el repo de escritorio, rama
`migracion-supabase`). Este modulo replica, con las MISMAS firmas y el
mismo comportamiento, las funciones de `datos_supabase.py` que ya usa
`mdy_call_reminder.py` - para que ambas apps (escritorio y web) hablen
exactamente la misma base de datos, con la misma logica de rol/campana
de siempre. No hay mas una "hoja" por dominio: un solo cliente de
Supabase sirve para las 8 tablas del esquema de escritorio + las 2
propias de la web (push_subs, push_notificados).
"""
import hashlib
import os
from datetime import datetime, timedelta

from supabase import create_client

ROL_AGENTE = "Agente"
ROL_SUPERVISOR = "Supervisor"
ROL_EJECUTIVO = "Ejecutivo"
ROL_MASTER = "Master"
ROLES_ADMIN = (ROL_SUPERVISOR, ROL_EJECUTIVO, ROL_MASTER)

DEFAULT_SEMAFORO = {"semaforo_verde_min": 30, "semaforo_amarillo_min": 0}
UMBRAL_LATIDO_SEG = 60

_CLIENTE_CACHE = {"c": None}


def cliente():
    """Cliente de Supabase compartido, cacheado por el tiempo que dure
    'caliente' la funcion serverless (mismo patron que
    datos_supabase.conectar_supabase() en escritorio)."""
    if _CLIENTE_CACHE["c"] is None:
        url = os.environ.get("SUPABASE_URL")
        key = os.environ.get("SUPABASE_KEY")
        if not url or not key:
            raise RuntimeError(
                "Faltan las variables de entorno SUPABASE_URL / SUPABASE_KEY "
                "(URL del proyecto y clave anon de Supabase)."
            )
        _CLIENTE_CACHE["c"] = create_client(url, key)
    return _CLIENTE_CACHE["c"]


def hash_password(texto):
    """Identico a hash_password() de escritorio (SHA-256 sin salt) - un
    hash calculado de un lado sigue siendo valido del otro."""
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def rol_de_registro(registro):
    valor = str(registro.get("rol", "")).strip().lower()
    if valor.startswith("master"):
        return ROL_MASTER
    if valor.startswith("ejecut"):
        return ROL_EJECUTIVO
    if valor.startswith("super"):
        return ROL_SUPERVISOR
    return ROL_AGENTE


def campanas_asignadas_de_registro(registro):
    """campanas_asignadas ya es un array real en Postgres (text[]), no un
    string separado por comas como en Sheets - no hace falta parsear."""
    return list(registro.get("campanas_asignadas") or [])


def _filtro_campanas_normalizado(filtro):
    if not filtro:
        return None
    if isinstance(filtro, (list, set, tuple)):
        normalizado = {str(c).strip().lower() for c in filtro if str(c).strip()}
        return normalizado or None
    return {str(filtro).strip().lower()}


def campana_activa_para(sesion):
    """Misma logica que campana_activa_para() de _sheets.py / _campana_activa()
    de escritorio, sin cambios: depende solo del rol/campana/campanas
    asignadas guardados en el token de sesion, no de donde viven los
    datos."""
    rol = sesion["rol"]
    if rol == ROL_MASTER:
        return None
    asignadas = sesion.get("campanas_asignadas") or []
    if rol == ROL_SUPERVISOR:
        if len(asignadas) > 1:
            return tuple(asignadas)
        if asignadas:
            return asignadas[0]
        return sesion.get("campana") or None
    if rol == ROL_EJECUTIVO:
        if asignadas:
            return tuple(asignadas)
        return None
    return None


def _parsear_fecha(valor):
    """Supabase devuelve timestamptz como texto ISO 8601 con offset (ej.
    '2026-09-16T01:00:21.754626+00:00'). Se parsea y se le saca el
    tzinfo: la sesion de Postgres asume UTC por defecto tanto al escribir
    (datetime.now() sin zona, de escritorio) como al leer, asi que son
    los mismos digitos "de reloj" - igual convencion de "hora local sin
    TZ" que ya usaba Sheets. Devuelve un datetime naive o None."""
    if not valor:
        return None
    try:
        dt = datetime.fromisoformat(str(valor))
    except Exception:
        return None
    if dt.tzinfo is not None:
        dt = dt.replace(tzinfo=None)
    return dt


def _fmt_fecha(valor):
    """Para mandarle al frontend el mismo formato de texto
    'YYYY-MM-DD HH:MM:SS' que ya esperaba (filtros de fecha, orden,
    etc.), en vez del ISO 8601 con offset que devuelve Supabase."""
    dt = _parsear_fecha(valor)
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else (valor or "")


# =====================================================
# AGENTES
# =====================================================
def listar_agentes(cliente_db, campana=None, incluir_inactivos=False):
    if cliente_db is None:
        return []
    try:
        query = cliente_db.table("agentes").select("*")
        if not incluir_inactivos:
            query = query.eq("activo", True)
        registros = query.execute().data or []
    except Exception:
        return []
    permitidas = _filtro_campanas_normalizado(campana)
    if not permitidas:
        return registros
    return [r for r in registros if str(r.get("campana", "")).strip().lower() in permitidas]


def buscar_agente(cliente_db, usuario, incluir_inactivos=False):
    usuario = (usuario or "").strip()
    if cliente_db is None or not usuario:
        return None, None
    try:
        query = cliente_db.table("agentes").select("*").ilike("usuario", usuario)
        if not incluir_inactivos:
            query = query.eq("activo", True)
        data = query.limit(1).execute().data
    except Exception:
        return None, None
    if not data:
        return None, None
    registro = data[0]
    return registro["usuario"], registro


def crear_agente(cliente_db, usuario, nombre, campana, password_plano, rol=ROL_AGENTE, campanas_asignadas=None):
    if cliente_db is None:
        return False
    try:
        cliente_db.table("agentes").insert({
            "usuario": usuario.strip(),
            "nombre_agente": nombre.strip(),
            "campana": campana.strip(),
            "contrasena_hash": hash_password(password_plano),
            "debe_cambiar_clave": True,
            "rol": rol or ROL_AGENTE,
            "campanas_asignadas": list(campanas_asignadas or []),
            "activo": True,
        }).execute()
        return True
    except Exception:
        return False


def actualizar_agente(cliente_db, usuario, nombre=None, campana=None, rol=None, campanas_asignadas=None):
    if cliente_db is None or not usuario:
        return False
    cambios = {}
    if nombre is not None:
        cambios["nombre_agente"] = nombre.strip()
    if campana is not None:
        cambios["campana"] = campana.strip()
    if rol is not None:
        cambios["rol"] = rol
    if campanas_asignadas is not None:
        cambios["campanas_asignadas"] = list(campanas_asignadas)
    if not cambios:
        return True
    try:
        cliente_db.table("agentes").update(cambios).eq("usuario", usuario).execute()
        return True
    except Exception:
        return False


def usuarios_permitidos_para(sesion):
    campana = campana_activa_para(sesion)
    if not campana:
        return None
    agentes = listar_agentes(cliente(), campana=campana)
    return {str(a.get("usuario", "")).strip() for a in agentes if str(a.get("usuario", "")).strip()}


def usuarios_admin_con_alcance(cliente_db, campana):
    """Usuarios (Supervisor/Ejecutivo/Master activos) cuyo alcance de
    campana incluye 'campana' - para saber a quien avisarle un evento
    critico de una campana especifica (notificaciones push)."""
    if cliente_db is None:
        return []
    campana_norm = (campana or "").strip().lower()
    resultado = []
    for r in listar_agentes(cliente_db):
        rol = rol_de_registro(r)
        if rol not in ROLES_ADMIN:
            continue
        usuario = str(r.get("usuario", "")).strip()
        if not usuario:
            continue
        if rol == ROL_MASTER:
            resultado.append(usuario)
            continue
        asignadas = {c.strip().lower() for c in campanas_asignadas_de_registro(r)}
        if asignadas:
            if campana_norm in asignadas:
                resultado.append(usuario)
            continue
        propia = str(r.get("campana", "")).strip().lower()
        if rol == ROL_SUPERVISOR:
            if propia == campana_norm:
                resultado.append(usuario)
        else:  # Ejecutivo sin restriccion asignada: ve todas
            resultado.append(usuario)
    return resultado


# =====================================================
# CAMPANAS
# =====================================================
def listar_campanas(cliente_db):
    if cliente_db is None:
        return []
    try:
        data = cliente_db.table("campanas").select("nombre").execute().data or []
    except Exception:
        return []
    nombres = [f["nombre"] for f in data if f.get("nombre")]
    return sorted(nombres, key=str.lower)


def crear_campana(cliente_db, nombre):
    nombre = (nombre or "").strip()
    if cliente_db is None or not nombre:
        return False
    existentes = {n.lower() for n in listar_campanas(cliente_db)}
    if nombre.lower() in existentes:
        return False
    try:
        cliente_db.table("campanas").upsert({"nombre": nombre}).execute()
        return True
    except Exception:
        return False


# =====================================================
# AGENDA (recordatorios/pendientes)
# =====================================================
def listar_recordatorios_todos(cliente_db, fecha=None, status=None, usuarios_permitidos=None):
    if cliente_db is None:
        return []
    try:
        query = cliente_db.table("agenda").select("*")
        if status:
            query = query.eq("status", status.strip())
        if usuarios_permitidos is not None:
            permitidos = list(usuarios_permitidos)
            if not permitidos:
                return []
            query = query.in_("usuario", permitidos)
        registros = query.execute().data or []
    except Exception:
        return []
    resultado = []
    for r in registros:
        r["_fila"] = r.get("id")
        r["_fecha_dt"] = _parsear_fecha(r.get("fecha_hora_evento"))
        if fecha is not None and (r["_fecha_dt"] is None or r["_fecha_dt"].date() != fecha):
            continue
        resultado.append(r)
    resultado.sort(key=lambda r: r["_fecha_dt"] or datetime.max)
    return resultado


def reasignar_recordatorio(cliente_db, fila, nuevo_usuario, nuevo_nombre_agente):
    cliente_db.table("agenda").update({
        "usuario": nuevo_usuario.strip(),
        "nombre_agente": nuevo_nombre_agente.strip(),
        "notificado": False,
        "status": "Pendiente",
    }).eq("id", fila).execute()
    return True


# =====================================================
# ESTADO EN VIVO
# =====================================================
def listar_estado_en_vivo(cliente_db, campana=None):
    if cliente_db is None:
        return []
    try:
        registros = cliente_db.table("estado_en_vivo").select("*").execute().data or []
    except Exception:
        return []
    permitidas = _filtro_campanas_normalizado(campana)
    if permitidas:
        registros = [r for r in registros if str(r.get("campana", "")).strip().lower() in permitidas]
    return registros


def clasificar_semaforo(fecha_evento_dt, status, cfg=None):
    cfg = cfg or DEFAULT_SEMAFORO
    if status and str(status).strip().lower().startswith("atenci"):
        return "gris", "Atendido"
    if fecha_evento_dt is None:
        return "amarillo", "Sin fecha"
    ahora = datetime.now()
    diff_min = (fecha_evento_dt - ahora).total_seconds() / 60.0
    verde_min = cfg.get("semaforo_verde_min", 30)
    amarillo_min = cfg.get("semaforo_amarillo_min", 0)
    if diff_min > verde_min:
        return "verde", f"Faltan {int(diff_min)} min"
    elif diff_min > amarillo_min:
        return "amarillo", f"Faltan {int(diff_min)} min"
    else:
        return "rojo", f"Vencido {-int(diff_min)} min"


def conectado_ahora(registro_estado):
    dt = _parsear_fecha(registro_estado.get("ultimo_latido"))
    if dt is None:
        return False
    return (datetime.now() - dt).total_seconds() <= UMBRAL_LATIDO_SEG


# =====================================================
# SEGUIMIENTO (hilo de comentarios de un pendiente)
# =====================================================
def listar_seguimientos(cliente_db, fila_agenda):
    if cliente_db is None:
        return []
    try:
        registros = (cliente_db.table("agenda_seguimiento").select("*")
                    .eq("fila_agenda", fila_agenda).execute().data or [])
    except Exception:
        return []
    registros.sort(key=lambda r: str(r.get("fecha_hora", "")))
    return registros


def agregar_seguimiento(cliente_db, fila_agenda, usuario, nombre_agente, comentario):
    if cliente_db is None or not (comentario or "").strip():
        return False
    try:
        cliente_db.table("agenda_seguimiento").insert({
            "fila_agenda": fila_agenda,
            "usuario": usuario or "",
            "nombre_agente": nombre_agente or "",
            "comentario": comentario.strip(),
        }).execute()
        return True
    except Exception:
        return False


# =====================================================
# CONFIGURACION REMOTA (empujar ajustes a un agente conectado)
# =====================================================
def enviar_config_remota(cliente_db, usuario, config_parcial):
    usuario = (usuario or "").strip()
    if cliente_db is None or not usuario:
        return False
    try:
        cliente_db.table("config_remota").upsert({
            "usuario": usuario,
            "config_json": config_parcial,
            "aplicado": False,
        }).execute()
        return True
    except Exception:
        return False


# =====================================================
# NOTIFICACIONES PUSH (suscripciones + control de ya-notificado)
# =====================================================
def guardar_suscripcion(cliente_db, usuario, suscripcion):
    endpoint = suscripcion.get("endpoint", "")
    if cliente_db is None or not endpoint:
        return False
    try:
        cliente_db.table("push_subs").upsert({
            "endpoint": endpoint,
            "usuario": usuario or "",
            "suscripcion": suscripcion,
        }).execute()
        return True
    except Exception:
        return False


def eliminar_suscripcion(cliente_db, endpoint):
    if cliente_db is None or not endpoint:
        return False
    try:
        cliente_db.table("push_subs").delete().eq("endpoint", endpoint).execute()
        return True
    except Exception:
        return False


def listar_suscripciones(cliente_db, usuarios=None):
    if cliente_db is None:
        return []
    try:
        registros = cliente_db.table("push_subs").select("usuario, suscripcion").execute().data or []
    except Exception:
        return []
    filtro = ({u.strip().lower() for u in usuarios} if usuarios is not None else None)
    resultado = []
    for r in registros:
        if filtro is not None and str(r.get("usuario", "")).strip().lower() not in filtro:
            continue
        sub = r.get("suscripcion") or {}
        if sub.get("endpoint"):
            resultado.append({"usuario": r.get("usuario", ""), "suscripcion": sub})
    return resultado


def ya_notificado(cliente_db, clave):
    if cliente_db is None:
        return True  # ante la duda, no golpear el push service de mas
    try:
        data = cliente_db.table("push_notificados").select("clave").eq("clave", clave).limit(1).execute().data
    except Exception:
        return True
    return bool(data)


def marcar_notificado(cliente_db, clave):
    if cliente_db is None:
        return False
    try:
        cliente_db.table("push_notificados").upsert({"clave": clave}).execute()
        return True
    except Exception:
        return False


# =====================================================================
# Avisos de desempeno (TNPS / TMG) y vista del agente
# =====================================================================
def puede_ver_campana(sesion, campana):
    """True si la sesion (rol, campana, campanas_asignadas) alcanza esa
    campana. Mismo criterio que campana_activa_para()."""
    alcance = campana_activa_para(sesion)
    if alcance is None:
        return sesion["rol"] in (ROL_MASTER, ROL_EJECUTIVO)
    if isinstance(alcance, tuple):
        return campana in alcance
    return campana == alcance


def usuario_de_token_supabase(token):
    """Valida un access_token de Supabase Auth (el del app de escritorio)
    preguntandole a Supabase quien es, y devuelve el usuario del app
    (app_metadata.usuario, que solo escribe el servidor) o None."""
    import json as _json
    import urllib.request
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_KEY", "")
    if not url or not key or not token:
        return None
    req = urllib.request.Request(f"{url}/auth/v1/user",
                                 headers={"apikey": key, "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            datos = _json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    usuario = ((datos or {}).get("app_metadata") or {}).get("usuario")
    return str(usuario).strip() if usuario else None


def mi_desempeno(cliente_db, usuario, campana):
    """Resumen del agente: su fila del ultimo ranking publicado de su
    campana, el resultado de la campana (TNPS ponderado por encuestas, TMG
    por llamadas) y sus medallas de los ultimos 30 dias."""
    out = {"ranking": None, "campana": None, "medallas": []}
    if not campana:
        return out
    meses = (cliente_db.table("kpi_ranking").select("mes").eq("campana", campana)
             .order("mes", desc=True).limit(1).execute().data or [])
    if meses:
        mes = meses[0]["mes"]
        filas = (cliente_db.table("kpi_ranking").select("usuario, puesto, total_agentes, tnps, tmg_seg, encuestas, "
                                                        "llamadas, racha_tnps, racha_tmg, corte")
                 .eq("campana", campana).eq("mes", mes).execute().data or [])
        mia = next((f for f in filas if str(f.get("usuario", "")).lower() == usuario.lower()), None)
        enc = sum(f.get("encuestas") or 0 for f in filas if f.get("tnps") is not None)
        llam = sum(f.get("llamadas") or 0 for f in filas if f.get("tmg_seg") is not None)
        out["campana"] = {
            "mes": mes, "corte": max((f.get("corte") or "" for f in filas), default=""),
            "tnps": (sum(float(f["tnps"]) * (f.get("encuestas") or 0) for f in filas if f.get("tnps") is not None) / enc)
            if enc else None,
            "tmg_seg": (sum(float(f["tmg_seg"]) * (f.get("llamadas") or 0) for f in filas
                            if f.get("tmg_seg") is not None) / llam) if llam else None,
        }
        if mia:
            out["ranking"] = {k: mia.get(k) for k in ("puesto", "total_agentes", "tnps", "tmg_seg", "encuestas",
                                                       "llamadas", "racha_tnps", "racha_tmg", "corte")}
    desde = (datetime.now() - timedelta(days=30)).date().isoformat()
    patron = usuario.replace("\\", "\\\\").replace("_", "\\_").replace("%", "\\%")   # sin comodines
    logros = (cliente_db.table("kpi_logros").select("medalla, fecha").ilike("usuario", patron)
              .gte("fecha", desde).order("fecha", desc=True).limit(10).execute().data or [])
    out["medallas"] = logros
    return out
