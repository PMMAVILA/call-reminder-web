"""
Capa de acceso a Google Sheets para la web movil.

Replica (a proposito, sin importar el .py de escritorio para no arrastrar
tkinter/sounddevice/etc. que no existen en el entorno serverless de Vercel)
las mismas hojas, encabezados y reglas de rol/campana que ya usa
mdy_call_reminder.py, para que ambas apps lean/escriban exactamente los
mismos datos en el mismo libro de Google Sheets.
"""
import hashlib
import json
import os
import time
from datetime import datetime

import gspread
from google.oauth2.service_account import Credentials

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

# Mismo libro que usa la app de escritorio (mdy_call_reminder.py) para
# agentes/agenda/estado en vivo/campanas.
AGENTS_SPREADSHEET_ID = os.environ.get(
    "AGENTS_SPREADSHEET_ID", "1Uupi9Sq0xZckf9wojLUU3vJ3_p-B4X2PwinuYHL8w1I"
)

ROL_AGENTE = "Agente"
ROL_SUPERVISOR = "Supervisor"
ROL_EJECUTIVO = "Ejecutivo"
ROL_MASTER = "Master"
ROLES_ADMIN = (ROL_SUPERVISOR, ROL_EJECUTIVO, ROL_MASTER)

AGENDA_HEADERS = [
    "Usuario", "Nombre del agente", "Tipo de seguimiento",
    "Fecha y hora del evento", "Notas del evento",
    "Anticipacion (minutos)", "Fecha de creacion", "Notificado",
    "Status", "Enlace evidencia", "Titulo",
    "Customer ID", "Contacto", "Asunto", "Nro de SOT", "Motivo", "Detalle",
    "Prioridad", "Asignado por",
]

ESTADO_EN_VIVO_HEADERS = ["Usuario", "Nombre del agente", "Campana", "En mute",
                          "Ultima actualizacion", "Ultimo latido"]
UMBRAL_LATIDO_SEG = 60

DEFAULT_SEMAFORO = {"semaforo_verde_min": 30, "semaforo_amarillo_min": 0}

_CLIENT_CACHE = {"gc": None}


def _credentials():
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    if not raw:
        raise RuntimeError(
            "Falta la variable de entorno GOOGLE_SERVICE_ACCOUNT_JSON "
            "(contenido del call_reminder_auth.json, como un solo string JSON)."
        )
    info = json.loads(raw)
    return Credentials.from_service_account_info(info, scopes=SCOPES)


def _gc():
    if _CLIENT_CACHE["gc"] is None:
        _CLIENT_CACHE["gc"] = gspread.authorize(_credentials())
    return _CLIENT_CACHE["gc"]


# Cache de handles (el objeto Spreadsheet/Worksheet de gspread, NO los
# datos) por el tiempo de vida de la instancia serverless. abrir_by_key()
# y worksheet(nombre) son cada uno una llamada a la API de Sheets; sin
# este cache, cada hoja_agentes()/hoja_agenda()/etc. volvia a pagar esas
# llamadas aunque el proceso ya las hubiera hecho segundos antes (varias
# veces por request cuando el frontend pide /agentes + /estado +
# /campanas casi al mismo tiempo) - eso fue lo que agoto la cuota
# gratuita de Sheets (429 Quota exceeded) en el uso real.
_HANDLE_CACHE = {"libro": None, "hojas": {}}


def _libro():
    if _HANDLE_CACHE["libro"] is None:
        _HANDLE_CACHE["libro"] = _gc().open_by_key(AGENTS_SPREADSHEET_ID)
    return _HANDLE_CACHE["libro"]


def _hoja_por_nombre(nombre, indice=None):
    if nombre not in _HANDLE_CACHE["hojas"]:
        libro = _libro()
        _HANDLE_CACHE["hojas"][nombre] = libro.get_worksheet(indice) if indice is not None else libro.worksheet(nombre)
    return _HANDLE_CACHE["hojas"][nombre]


def hoja_agentes():
    return _hoja_por_nombre("__principal__", indice=0)


def hoja_agenda():
    return _hoja_por_nombre("AGENDA")


def hoja_estado_en_vivo():
    return _hoja_por_nombre("ESTADO_EN_VIVO")


def _worksheet_o_crear(nombre, headers):
    """Como las conectar_hoja_* de escritorio: si la pestana todavia no
    existe (nunca se uso esa funcion desde ningun lado) la crea con su
    encabezado, en vez de fallar."""
    if nombre in _HANDLE_CACHE["hojas"]:
        return _HANDLE_CACHE["hojas"][nombre]
    libro = _libro()
    try:
        ws = libro.worksheet(nombre)
    except gspread.exceptions.WorksheetNotFound:
        ws = libro.add_worksheet(title=nombre, rows=1000, cols=len(headers) + 2)
        ws.update("A1", [headers])
    _HANDLE_CACHE["hojas"][nombre] = ws
    return ws


# Cache de DATOS (get_all_records/col_values) con vencimiento corto: el
# frontend pollea cada 20s y a veces pide varios endpoints casi al mismo
# tiempo (Promise.all de /agentes + /estado + /campanas); sin esto cada
# uno vuelve a leer la hoja entera aunque otro request la haya leido
# hace 2 segundos. TTL corto a proposito (no es una cache "de verdad",
# es solo para absorber rafagas) para no mostrar datos viejos.
_DATOS_CACHE = {}
_DATOS_TTL_SEG = 12


def _leer_con_cache(clave, fn):
    entrada = _DATOS_CACHE.get(clave)
    ahora = time.time()
    if entrada and (ahora - entrada[0]) < _DATOS_TTL_SEG:
        return entrada[1]
    valor = fn()
    _DATOS_CACHE[clave] = (ahora, valor)
    return valor


def _invalidar_cache(clave):
    _DATOS_CACHE.pop(clave, None)


SEGUIMIENTO_HEADERS = ["Fila agenda", "Usuario", "Nombre del agente", "Fecha y hora", "Comentario"]
CONFIG_REMOTA_HEADERS = ["Usuario", "Config JSON", "Aplicado", "Fecha"]
CAMPANAS_HEADERS = ["Nombre"]
AGENTS_HEADERS = [
    "Usuario", "Nombre del Agente", "Campana", "Contrasena",
    "Fecha de Alta", "Debe Cambiar Clave", "Rol", "Campanas asignadas",
]


def hoja_seguimiento():
    return _worksheet_o_crear("AGENDA_SEGUIMIENTO", SEGUIMIENTO_HEADERS)


def hoja_config_remota():
    return _worksheet_o_crear("CONFIG_REMOTA", CONFIG_REMOTA_HEADERS)


def hoja_campanas():
    return _worksheet_o_crear("Campanas", CAMPANAS_HEADERS)


def hash_password(texto):
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def rol_de_registro(registro):
    valor = str(registro.get("Rol", "")).strip().lower()
    if valor.startswith("master"):
        return ROL_MASTER
    if valor.startswith("ejecut"):
        return ROL_EJECUTIVO
    if valor.startswith("super"):
        return ROL_SUPERVISOR
    return ROL_AGENTE


def campanas_asignadas_de_registro(registro):
    valor = str(registro.get("Campanas asignadas", "") or "").strip()
    if not valor:
        return []
    return [c.strip() for c in valor.split(",") if c.strip()]


def _filtro_campanas_normalizado(filtro):
    if not filtro:
        return None
    if isinstance(filtro, (list, set, tuple)):
        normalizado = {str(c).strip().lower() for c in filtro if str(c).strip()}
        return normalizado or None
    return {str(filtro).strip().lower()}


def campana_activa_para(sesion):
    """Misma logica que MDYCallReminderApp._campana_activa() en escritorio,
    a partir de los datos guardados en el token de sesion (rol, campana
    propia, campanas asignadas)."""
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


def _registros_cacheados(worksheet, clave):
    return _leer_con_cache(clave, worksheet.get_all_records)


def listar_agentes(worksheet, campana=None):
    if worksheet is None:
        return []
    registros = _registros_cacheados(worksheet, "agentes")
    permitidas = _filtro_campanas_normalizado(campana)
    if not permitidas:
        return registros
    return [r for r in registros if str(r.get("Campana", "")).strip().lower() in permitidas]


def usuarios_permitidos_para(sesion):
    campana = campana_activa_para(sesion)
    if not campana:
        return None
    agentes = listar_agentes(hoja_agentes(), campana=campana)
    return {str(a.get("Usuario", "")).strip() for a in agentes if str(a.get("Usuario", "")).strip()}


def buscar_agente(worksheet, usuario):
    registros = _registros_cacheados(worksheet, "agentes")
    usuario_norm = usuario.strip().lower()
    for i, registro in enumerate(registros):
        if str(registro.get("Usuario", "")).strip().lower() == usuario_norm:
            return i + 2, registro
    return None, None


def listar_recordatorios_todos(worksheet, fecha=None, status=None, usuarios_permitidos=None):
    if worksheet is None:
        return []
    registros = _registros_cacheados(worksheet, "agenda")
    status_norm = (status or "").strip().lower()
    permitidos_norm = ({u.strip().lower() for u in usuarios_permitidos}
                       if usuarios_permitidos is not None else None)
    resultado = []
    for i, r in enumerate(registros):
        if permitidos_norm is not None and str(r.get("Usuario", "")).strip().lower() not in permitidos_norm:
            continue
        if status_norm and str(r.get("Status", "")).strip().lower() != status_norm:
            continue
        r["_fila"] = i + 2
        try:
            r["_fecha_dt"] = datetime.strptime(
                str(r.get("Fecha y hora del evento", "")).strip()[:19], "%Y-%m-%d %H:%M:%S"
            )
        except Exception:
            r["_fecha_dt"] = None
        if fecha is not None and (r["_fecha_dt"] is None or r["_fecha_dt"].date() != fecha):
            continue
        resultado.append(r)
    resultado.sort(key=lambda r: r["_fecha_dt"] or datetime.max)
    return resultado


def reasignar_recordatorio(worksheet, fila, nuevo_usuario, nuevo_nombre_agente):
    worksheet.update_cell(fila, AGENDA_HEADERS.index("Usuario") + 1, nuevo_usuario.strip())
    worksheet.update_cell(fila, AGENDA_HEADERS.index("Nombre del agente") + 1, nuevo_nombre_agente.strip())
    worksheet.update_cell(fila, AGENDA_HEADERS.index("Notificado") + 1, "No")
    worksheet.update_cell(fila, AGENDA_HEADERS.index("Status") + 1, "Pendiente")
    _invalidar_cache("agenda")
    return True


def listar_estado_en_vivo(worksheet, campana=None):
    if worksheet is None:
        return []
    registros = _registros_cacheados(worksheet, "estado_en_vivo")
    permitidas = _filtro_campanas_normalizado(campana)
    if permitidas:
        registros = [r for r in registros if str(r.get("Campana", "")).strip().lower() in permitidas]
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
    latido = str(registro_estado.get("Ultimo latido", "") or "").strip()
    if not latido:
        return False
    try:
        dt = datetime.strptime(latido[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return False
    return (datetime.now() - dt).total_seconds() <= UMBRAL_LATIDO_SEG


# =====================================================
# SEGUIMIENTO (hilo de comentarios de un pendiente)
# =====================================================
def listar_seguimientos(worksheet, fila_agenda):
    if worksheet is None:
        return []
    registros = worksheet.get_all_records()
    fila_norm = str(fila_agenda)
    resultado = [r for r in registros if str(r.get("Fila agenda", "")).strip() == fila_norm]
    resultado.sort(key=lambda r: str(r.get("Fecha y hora", "")))
    return resultado


def agregar_seguimiento(worksheet, fila_agenda, usuario, nombre_agente, comentario):
    if worksheet is None or not (comentario or "").strip():
        return False
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    worksheet.append_row([str(fila_agenda), usuario or "", nombre_agente or "", ahora, comentario.strip()])
    return True


# =====================================================
# CAMPANAS (lista maestra)
# =====================================================
def listar_campanas(worksheet):
    if worksheet is None:
        return []
    valores = _leer_con_cache("campanas", lambda: worksheet.col_values(1))
    nombres = {v.strip() for v in valores[1:] if v and v.strip()}
    return sorted(nombres, key=str.lower)


def crear_campana(worksheet, nombre):
    if worksheet is None or not nombre or not nombre.strip():
        return False
    nombre = nombre.strip()
    existentes = {n.lower() for n in listar_campanas(worksheet)}
    if nombre.lower() in existentes:
        return False
    worksheet.append_row([nombre])
    _invalidar_cache("campanas")
    return True


# =====================================================
# GESTION DE AGENTES (alta / edicion de rol y campana)
# =====================================================
def crear_agente(worksheet, usuario, nombre, campana, password_plano, rol=ROL_AGENTE, campanas_asignadas=None):
    if worksheet is None:
        return False
    fecha_alta = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    worksheet.append_row([
        usuario.strip(), nombre.strip(), campana.strip(),
        hash_password(password_plano), fecha_alta, "Si", rol or ROL_AGENTE,
        ", ".join(c.strip() for c in (campanas_asignadas or []) if c.strip()),
    ])
    _invalidar_cache("agentes")
    return True


def actualizar_agente(worksheet, fila, nombre=None, campana=None, rol=None, campanas_asignadas=None):
    if worksheet is None or fila is None:
        return False
    if nombre is not None:
        worksheet.update_cell(fila, AGENTS_HEADERS.index("Nombre del Agente") + 1, nombre.strip())
    if campana is not None:
        worksheet.update_cell(fila, AGENTS_HEADERS.index("Campana") + 1, campana.strip())
    if rol is not None:
        worksheet.update_cell(fila, AGENTS_HEADERS.index("Rol") + 1, rol)
    if campanas_asignadas is not None:
        texto = ", ".join(c.strip() for c in campanas_asignadas if c.strip())
        worksheet.update_cell(fila, AGENTS_HEADERS.index("Campanas asignadas") + 1, texto)
    _invalidar_cache("agentes")
    return True


# =====================================================
# CONFIGURACION REMOTA (empujar ajustes a un agente conectado)
# =====================================================
def _fila_usuario_config_remota(worksheet, usuario):
    usuario_norm = (usuario or "").strip().lower()
    celdas_usuario = worksheet.col_values(1)
    for i, valor in enumerate(celdas_usuario):
        if i == 0:
            continue
        if str(valor).strip().lower() == usuario_norm:
            return i + 1
    return None


def enviar_config_remota(worksheet, usuario, config_parcial):
    if worksheet is None:
        return False
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    valores = [usuario or "", json.dumps(config_parcial), "No", ahora]
    fila_existente = _fila_usuario_config_remota(worksheet, usuario)
    if fila_existente:
        worksheet.update(f"A{fila_existente}:D{fila_existente}", [valores])
    else:
        worksheet.append_row(valores)
    return True


# =====================================================
# NOTIFICACIONES PUSH (suscripciones + control de ya-notificado)
# =====================================================
PUSH_SUBS_HEADERS = ["Usuario", "Endpoint", "Suscripcion JSON", "Fecha"]
PUSH_NOTIFICADOS_HEADERS = ["Clave", "Fecha"]


def hoja_push_subs():
    return _worksheet_o_crear("PUSH_SUBS", PUSH_SUBS_HEADERS)


def hoja_push_notificados():
    return _worksheet_o_crear("PUSH_NOTIFICADOS", PUSH_NOTIFICADOS_HEADERS)


def guardar_suscripcion(worksheet, usuario, suscripcion):
    """Upsert por Endpoint (un mismo endpoint = un mismo dispositivo/
    navegador ya suscripto no debe duplicarse aunque el usuario reinstale
    o vuelva a activar las notificaciones)."""
    if worksheet is None:
        return False
    endpoint = suscripcion.get("endpoint", "")
    if not endpoint:
        return False
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    valores = [usuario or "", endpoint, json.dumps(suscripcion), ahora]
    endpoints = worksheet.col_values(2)
    fila_existente = None
    for i, valor in enumerate(endpoints):
        if i == 0:
            continue
        if valor == endpoint:
            fila_existente = i + 1
            break
    if fila_existente:
        worksheet.update(f"A{fila_existente}:D{fila_existente}", [valores])
    else:
        worksheet.append_row(valores)
    return True


def eliminar_suscripcion(worksheet, endpoint):
    if worksheet is None or not endpoint:
        return False
    endpoints = worksheet.col_values(2)
    for i, valor in enumerate(endpoints):
        if i == 0:
            continue
        if valor == endpoint:
            worksheet.delete_rows(i + 1)
            return True
    return False


def listar_suscripciones(worksheet, usuarios=None):
    """Todas las suscripciones, o solo las de 'usuarios' (lista/set de
    nombres de usuario) si se pasa ese filtro."""
    if worksheet is None:
        return []
    registros = worksheet.get_all_records()
    filtro = ({u.strip().lower() for u in usuarios} if usuarios is not None else None)
    resultado = []
    for r in registros:
        if filtro is not None and str(r.get("Usuario", "")).strip().lower() not in filtro:
            continue
        try:
            sub = json.loads(r.get("Suscripcion JSON", "") or "{}")
        except Exception:
            continue
        if sub.get("endpoint"):
            resultado.append({"usuario": r.get("Usuario", ""), "suscripcion": sub})
    return resultado


def ya_notificado(worksheet, clave):
    if worksheet is None:
        return True  # ante la duda, no golpear el push service de mas
    claves = worksheet.col_values(1)
    return clave in claves[1:]


def marcar_notificado(worksheet, clave):
    if worksheet is None:
        return False
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    worksheet.append_row([clave, ahora])
    return True


def usuarios_admin_con_alcance(worksheet_agentes, campana):
    """Usuarios (Supervisor/Ejecutivo/Master) cuyo alcance de campana
    incluye 'campana': Master siempre; Ejecutivo/Supervisor si no tienen
    restriccion de campanas asignadas, o si 'campana' esta entre las
    suyas/la propia. Se usa para saber a quien avisarle un evento critico
    de una campana especifica."""
    if worksheet_agentes is None:
        return []
    campana_norm = (campana or "").strip().lower()
    resultado = []
    for r in worksheet_agentes.get_all_records():
        rol = rol_de_registro(r)
        if rol not in ROLES_ADMIN:
            continue
        usuario = str(r.get("Usuario", "")).strip()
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
        propia = str(r.get("Campana", "")).strip().lower()
        if rol == ROL_SUPERVISOR:
            if propia == campana_norm:
                resultado.append(usuario)
        else:  # Ejecutivo sin restriccion asignada: ve todas
            resultado.append(usuario)
    return resultado
