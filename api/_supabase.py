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
import re
from datetime import datetime, timedelta, timezone

from supabase import create_client

ROL_AGENTE = "Agente"
ROL_SUPERVISOR = "Supervisor"
ROL_EJECUTIVO = "Ejecutivo"
ROL_MASTER = "Master"
ROLES_ADMIN = (ROL_SUPERVISOR, ROL_EJECUTIVO, ROL_MASTER)

DEFAULT_SEMAFORO = {"semaforo_verde_min": 30, "semaforo_amarillo_min": 0}
# El escritorio late cada 60 s y considera conectado hasta 120 s sin latido
# (datos_supabase.py / mdy_call_reminder.py): mismo umbral aca, para que un
# agente no aparezca desconectado por momentos entre dos latidos.
UMBRAL_LATIDO_SEG = 120
# Atendidos que se traen hacia atras: alcanza para las analiticas de SLA de
# los ultimos 7 dias (+1 de margen). Los pendientes se traen siempre, de
# cualquier fecha.
DIAS_ATENDIDOS = 8
LOTE = 1000   # PostgREST devuelve como maximo 1000 filas por pedido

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


# Zona horaria de la operacion. El escritorio guarda la hora local de la PC
# (datetime.now() sin zona) y Postgres la etiqueta como UTC; Vercel corre en
# UTC, asi que comparar contra datetime.now() del servidor adelantaba 5 h
# (agentes "desconectados", pendientes "vencidos" antes de tiempo).
ZONA_HORARIA = os.environ.get("ZONA_HORARIA", "America/Lima")
try:
    from zoneinfo import ZoneInfo
    _ZONA = ZoneInfo(ZONA_HORARIA)
except Exception:
    _ZONA = timezone(timedelta(hours=-5))  # Peru: UTC-5, sin horario de verano


def ahora_local():
    """Hora de reloj de la operacion, naive: misma convencion que los
    timestamps que escribe el escritorio."""
    return datetime.now(_ZONA).replace(tzinfo=None)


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


_USUARIO_VALIDO = re.compile(r"^[A-Za-z0-9._@-]+$")


def buscar_agente(cliente_db, usuario, incluir_inactivos=False):
    """Busca por usuario exacto (sin distinguir mayusculas). Se usa ilike
    para eso, asi que se rechazan los comodines (* %) y se escapa el _: si
    no, "*" en el login encontraba a cualquier agente."""
    usuario = (usuario or "").strip()
    if cliente_db is None or not usuario or not _USUARIO_VALIDO.match(usuario):
        return None, None
    try:
        query = cliente_db.table("agentes").select("*").ilike("usuario", usuario.replace("_", "\\_"))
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
    """Pendientes (no atendidos) de cualquier fecha + atendidos de los
    ultimos DIAS_ATENDIDOS dias, paginado de a LOTE filas. Antes se
    descargaba todo el historial en cada refresco (y se cortaba en silencio
    en la fila 1000)."""
    if usuarios_permitidos is not None:
        permitidos = list(usuarios_permitidos)
        if not permitidos:
            return []
    desde = (ahora_local() - timedelta(days=DIAS_ATENDIDOS)).replace(microsecond=0).isoformat()
    registros = []
    try:
        inicio = 0
        while True:
            query = cliente_db.table("agenda").select("*")
            if status:
                query = query.eq("status", status.strip())
            if usuarios_permitidos is not None:
                query = query.in_("usuario", permitidos)
            query = query.or_(f"status.is.null,status.not.ilike.atenci*,fecha_hora_evento.gte.{desde}")
            lote = query.order("id").range(inicio, inicio + LOTE - 1).execute().data or []
            registros.extend(lote)
            if len(lote) < LOTE:
                break
            inicio += LOTE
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
    ahora = ahora_local()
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
    return (ahora_local() - dt).total_seconds() <= UMBRAL_LATIDO_SEG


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
