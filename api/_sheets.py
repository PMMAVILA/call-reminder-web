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


def _libro():
    return _gc().open_by_key(AGENTS_SPREADSHEET_ID)


def hoja_agentes():
    return _libro().get_worksheet(0)


def hoja_agenda():
    return _libro().worksheet("AGENDA")


def hoja_estado_en_vivo():
    return _libro().worksheet("ESTADO_EN_VIVO")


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


def listar_agentes(worksheet, campana=None):
    if worksheet is None:
        return []
    registros = worksheet.get_all_records()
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
    registros = worksheet.get_all_records()
    usuario_norm = usuario.strip().lower()
    for i, registro in enumerate(registros):
        if str(registro.get("Usuario", "")).strip().lower() == usuario_norm:
            return i + 2, registro
    return None, None


def listar_recordatorios_todos(worksheet, fecha=None, status=None, usuarios_permitidos=None):
    if worksheet is None:
        return []
    registros = worksheet.get_all_records()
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
    return True


def listar_estado_en_vivo(worksheet, campana=None):
    if worksheet is None:
        return []
    registros = worksheet.get_all_records()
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
