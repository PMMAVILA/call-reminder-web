"""API para el panel movil de MDY Call Reminder.

Todas las rutas quedan bajo /api/* via el rewrite en vercel.json (todo el
trafico de /api/* llega a este mismo archivo). Lee y escribe el mismo libro
de Google Sheets que usa la app de escritorio (agentes, agenda, estado en
vivo), respetando las mismas reglas de rol/campana.
"""
import os
import sys
from datetime import datetime

from flask import Flask, jsonify, request

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import _sheets as sh
import _webpush as wp
from _auth import crear_token, sesion_desde_request

app = Flask(__name__)


def _cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, OPTIONS"
    return resp


@app.after_request
def _after(resp):
    return _cors(resp)


@app.route("/api/<path:_any>", methods=["OPTIONS"])
def _opciones(_any):
    return _cors(app.make_default_options_response())


def _error(msg, code=400):
    return jsonify({"ok": False, "error": msg}), code


@app.errorhandler(Exception)
def _error_no_manejado(e):
    """Red de seguridad: sin esto, cualquier excepcion no prevista devuelve
    la pagina de error HTML por defecto de Flask/Vercel en vez de JSON, y el
    frontend (que siempre espera JSON) la muestra como el generico "Error
    del servidor" sin decir cual fue el problema real."""
    return jsonify({"ok": False, "error": f"Error interno: {e}"}), 500


def _requerir_sesion():
    sesion = sesion_desde_request(request)
    if not sesion:
        return None, _error("Sesion invalida o expirada. Inicia sesion de nuevo.", 401)
    if sesion.get("rol") not in sh.ROLES_ADMIN:
        return None, _error("Este panel es solo para Supervisor, Ejecutivo o Master.", 403)
    return sesion, None


def _requerir_gestion():
    """Igual que _requerir_sesion, pero solo para Ejecutivo/Master: en
    escritorio el alta/edicion de agentes y campanas es 'acceso
    administrativo completo', reservado al login Ejecutivo (Master
    incluido); un Supervisor puede ver pero no dar de alta ni cambiar
    roles."""
    sesion, err = _requerir_sesion()
    if err:
        return None, err
    if sesion["rol"] not in (sh.ROL_EJECUTIVO, sh.ROL_MASTER):
        return None, _error("Solo Ejecutivo o Master pueden administrar agentes y campanas.", 403)
    return sesion, None


@app.route("/api/login", methods=["POST"])
def login():
    datos = request.get_json(silent=True) or {}
    usuario = str(datos.get("usuario", "")).strip()
    password = str(datos.get("password", "")).strip()
    if not usuario or not password:
        return _error("Usuario y contrasena son obligatorios.")
    try:
        _, registro = sh.buscar_agente(sh.hoja_agentes(), usuario)
    except Exception as e:
        return _error(f"No se pudo conectar con Google Sheets: {e}", 502)
    if not registro:
        return _error("Usuario o contrasena incorrectos.", 401)
    if str(registro.get("Contrasena", "")).strip() != sh.hash_password(password):
        return _error("Usuario o contrasena incorrectos.", 401)
    rol = sh.rol_de_registro(registro)
    if rol not in sh.ROLES_ADMIN:
        return _error("Este usuario no tiene permiso de Supervisor/Ejecutivo/Master.", 403)
    sesion = {
        "usuario": str(registro.get("Usuario", "")).strip(),
        "nombre": str(registro.get("Nombre del Agente", "")).strip(),
        "rol": rol,
        "campana": str(registro.get("Campana", "")).strip(),
        "campanas_asignadas": sh.campanas_asignadas_de_registro(registro),
    }
    try:
        token = crear_token(sesion)
    except Exception as e:
        return _error(f"Error de configuracion del servidor: {e}", 500)
    return jsonify({"ok": True, "token": token, "sesion": sesion})


@app.route("/api/pendientes", methods=["GET"])
def pendientes():
    sesion, err = _requerir_sesion()
    if err:
        return err
    try:
        usuarios_permitidos = sh.usuarios_permitidos_para(sesion)
        registros = sh.listar_recordatorios_todos(
            sh.hoja_agenda(), usuarios_permitidos=usuarios_permitidos
        )
    except Exception as e:
        return _error(f"No se pudo leer la agenda: {e}", 502)
    salida = []
    for r in registros:
        color, etiqueta = sh.clasificar_semaforo(r.get("_fecha_dt"), r.get("Status"))
        salida.append({
            "fila": r.get("_fila"),
            "usuario": r.get("Usuario", ""),
            "nombre_agente": r.get("Nombre del agente", ""),
            "tipo": r.get("Tipo de seguimiento", ""),
            "fecha_evento": r.get("Fecha y hora del evento", ""),
            "titulo": r.get("Titulo", ""),
            "asunto": r.get("Asunto", ""),
            "motivo": r.get("Motivo", ""),
            "detalle": r.get("Detalle", ""),
            "customer_id": r.get("Customer ID", ""),
            "sot": r.get("Nro de SOT", ""),
            "status": r.get("Status", ""),
            "prioridad": r.get("Prioridad", ""),
            "asignado_por": r.get("Asignado por", ""),
            "semaforo_color": color,
            "semaforo_etiqueta": etiqueta,
            "notas": r.get("Notas del evento", ""),
            "anticipacion_min": r.get("Anticipacion (minutos)", ""),
            "fecha_creacion": r.get("Fecha de creacion", ""),
            "notificado": r.get("Notificado", ""),
            "enlace_evidencia": r.get("Enlace evidencia", ""),
            # El telefono ("Contacto") se guarda cifrado con una clave que
            # solo tiene la PC de escritorio (crypto.key) - desde la web no
            # se puede descifrar, asi que solo se informa si hay uno cargado.
            "tiene_contacto": bool(str(r.get("Contacto", "")).strip()),
        })
    return jsonify({"ok": True, "pendientes": salida})


@app.route("/api/agentes", methods=["GET"])
def agentes():
    sesion, err = _requerir_sesion()
    if err:
        return err
    try:
        campana = sh.campana_activa_para(sesion)
        registros = sh.listar_agentes(sh.hoja_agentes(), campana=campana)
    except Exception as e:
        return _error(f"No se pudo leer los agentes: {e}", 502)
    salida = [{
        "usuario": r.get("Usuario", ""),
        "nombre": r.get("Nombre del Agente", ""),
        "campana": r.get("Campana", ""),
        "rol": sh.rol_de_registro(r),
    } for r in registros if sh.rol_de_registro(r) == sh.ROL_AGENTE]
    return jsonify({"ok": True, "agentes": salida})


@app.route("/api/estado", methods=["GET"])
def estado():
    sesion, err = _requerir_sesion()
    if err:
        return err
    try:
        campana = sh.campana_activa_para(sesion)
        registros = sh.listar_estado_en_vivo(sh.hoja_estado_en_vivo(), campana=campana)
    except Exception as e:
        return _error(f"No se pudo leer el estado en vivo: {e}", 502)
    salida = []
    for r in registros:
        conectado = sh.conectado_ahora(r)
        salida.append({
            "usuario": r.get("Usuario", ""),
            "nombre_agente": r.get("Nombre del agente", ""),
            "campana": r.get("Campana", ""),
            "en_mute": str(r.get("En mute", "")).strip().lower() == "si" and conectado,
            "conectado": conectado,
            "ultima_actualizacion": r.get("Ultima actualizacion", ""),
            "ultimo_latido": r.get("Ultimo latido", ""),
        })
    return jsonify({"ok": True, "estado": salida})


@app.route("/api/reasignar", methods=["POST"])
def reasignar():
    sesion, err = _requerir_sesion()
    if err:
        return err
    datos = request.get_json(silent=True) or {}
    fila = datos.get("fila")
    nuevo_usuario = str(datos.get("nuevo_usuario", "")).strip()
    if not fila or not nuevo_usuario:
        return _error("Faltan 'fila' y/o 'nuevo_usuario'.")
    try:
        ws_agentes = sh.hoja_agentes()
        _, agente = sh.buscar_agente(ws_agentes, nuevo_usuario)
        if not agente:
            return _error("El agente destino no existe.", 404)
        campana_activa = sh.campana_activa_para(sesion)
        permitidas = sh._filtro_campanas_normalizado(campana_activa)
        if permitidas and str(agente.get("Campana", "")).strip().lower() not in permitidas:
            return _error("Ese agente no pertenece a una campana que puedas administrar.", 403)
        sh.reasignar_recordatorio(
            sh.hoja_agenda(), int(fila), nuevo_usuario,
            str(agente.get("Nombre del Agente", "")).strip(),
        )
    except Exception as e:
        return _error(f"No se pudo reasignar: {e}", 502)
    return jsonify({"ok": True})


def _agente_en_alcance(sesion, agente):
    """True si 'agente' (registro de la hoja de agentes) cae dentro de la
    campana activa de la sesion (o si la sesion no tiene restriccion,
    ej. Master). Se usa para que un Supervisor/Ejecutivo con campanas
    asignadas no vea ni administre agentes de otra campana via la API,
    aunque conozca el usuario exacto."""
    campana_activa = sh.campana_activa_para(sesion)
    permitidas = sh._filtro_campanas_normalizado(campana_activa)
    if not permitidas:
        return True
    return str(agente.get("Campana", "")).strip().lower() in permitidas


# ---------------------------------------------------------------------
# SEGUIMIENTO (hilo de comentarios de un pendiente)
# ---------------------------------------------------------------------
@app.route("/api/seguimiento", methods=["GET"])
def seguimiento_get():
    sesion, err = _requerir_sesion()
    if err:
        return err
    fila = request.args.get("fila")
    if not fila:
        return _error("Falta el parametro 'fila'.")
    try:
        registros = sh.listar_seguimientos(sh.hoja_seguimiento(), fila)
    except Exception as e:
        return _error(f"No se pudo leer el seguimiento: {e}", 502)
    salida = [{
        "usuario": r.get("Usuario", ""),
        "nombre_agente": r.get("Nombre del agente", ""),
        "fecha_hora": r.get("Fecha y hora", ""),
        "comentario": r.get("Comentario", ""),
    } for r in registros]
    return jsonify({"ok": True, "seguimiento": salida})


@app.route("/api/seguimiento", methods=["POST"])
def seguimiento_post():
    sesion, err = _requerir_sesion()
    if err:
        return err
    datos = request.get_json(silent=True) or {}
    fila = datos.get("fila")
    comentario = str(datos.get("comentario", "")).strip()
    if not fila or not comentario:
        return _error("Faltan 'fila' y/o 'comentario'.")
    try:
        sh.agregar_seguimiento(
            sh.hoja_seguimiento(), fila, sesion["usuario"], sesion["nombre"], comentario
        )
    except Exception as e:
        return _error(f"No se pudo agregar el comentario: {e}", 502)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------
# CAMPANAS (lista maestra)
# ---------------------------------------------------------------------
@app.route("/api/campanas", methods=["GET"])
def campanas_get():
    sesion, err = _requerir_sesion()
    if err:
        return err
    try:
        nombres = sh.listar_campanas(sh.hoja_campanas())
    except Exception as e:
        return _error(f"No se pudo leer las campanas: {e}", 502)
    campana_activa = sh.campana_activa_para(sesion)
    permitidas = sh._filtro_campanas_normalizado(campana_activa)
    if permitidas:
        nombres = [n for n in nombres if n.strip().lower() in permitidas]
    return jsonify({"ok": True, "campanas": nombres})


@app.route("/api/campanas", methods=["POST"])
def campanas_post():
    sesion, err = _requerir_gestion()
    if err:
        return err
    datos = request.get_json(silent=True) or {}
    nombre = str(datos.get("nombre", "")).strip()
    if not nombre:
        return _error("Falta 'nombre'.")
    try:
        creada = sh.crear_campana(sh.hoja_campanas(), nombre)
    except Exception as e:
        return _error(f"No se pudo crear la campana: {e}", 502)
    if not creada:
        return _error("Esa campana ya existe.", 409)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------
# GESTION DE AGENTES (alta y edicion de rol/campana)
# ---------------------------------------------------------------------
@app.route("/api/gestion/agentes", methods=["GET"])
def gestion_agentes_get():
    sesion, err = _requerir_gestion()
    if err:
        return err
    try:
        campana = sh.campana_activa_para(sesion)
        registros = sh.listar_agentes(sh.hoja_agentes(), campana=campana)
    except Exception as e:
        return _error(f"No se pudo leer los agentes: {e}", 502)
    salida = [{
        "usuario": r.get("Usuario", ""),
        "nombre": r.get("Nombre del Agente", ""),
        "campana": r.get("Campana", ""),
        "rol": sh.rol_de_registro(r),
        "campanas_asignadas": sh.campanas_asignadas_de_registro(r),
    } for r in registros]
    return jsonify({"ok": True, "agentes": salida})


@app.route("/api/gestion/agentes", methods=["POST"])
def gestion_agentes_post():
    sesion, err = _requerir_gestion()
    if err:
        return err
    datos = request.get_json(silent=True) or {}
    usuario = str(datos.get("usuario", "")).strip()
    nombre = str(datos.get("nombre", "")).strip()
    campana = str(datos.get("campana", "")).strip()
    password = str(datos.get("password", "")).strip()
    rol = str(datos.get("rol", "")).strip() or sh.ROL_AGENTE
    if not usuario or not nombre or not campana or not password:
        return _error("Faltan datos: usuario, nombre, campana y password son obligatorios.")
    if rol not in (sh.ROL_AGENTE, sh.ROL_SUPERVISOR, sh.ROL_EJECUTIVO, sh.ROL_MASTER):
        return _error("Rol invalido.")
    campana_activa = sh.campana_activa_para(sesion)
    permitidas = sh._filtro_campanas_normalizado(campana_activa)
    if permitidas and campana.strip().lower() not in permitidas:
        return _error("No podes crear agentes fuera de tu(s) campana(s).", 403)
    try:
        ws = sh.hoja_agentes()
        _, existente = sh.buscar_agente(ws, usuario)
        if existente:
            return _error("Ese usuario ya existe.", 409)
        sh.crear_agente(ws, usuario, nombre, campana, password, rol=rol)
    except Exception as e:
        return _error(f"No se pudo crear el agente: {e}", 502)
    return jsonify({"ok": True})


@app.route("/api/gestion/agentes/<usuario>", methods=["PATCH"])
def gestion_agentes_patch(usuario):
    sesion, err = _requerir_gestion()
    if err:
        return err
    datos = request.get_json(silent=True) or {}
    try:
        ws = sh.hoja_agentes()
        fila, agente = sh.buscar_agente(ws, usuario)
        if not agente:
            return _error("Ese agente no existe.", 404)
        if not _agente_en_alcance(sesion, agente):
            return _error("Ese agente no pertenece a una campana que puedas administrar.", 403)
        nueva_campana = datos.get("campana")
        if nueva_campana is not None:
            permitidas = sh._filtro_campanas_normalizado(sh.campana_activa_para(sesion))
            if permitidas and str(nueva_campana).strip().lower() not in permitidas:
                return _error("No podes mover el agente fuera de tu(s) campana(s).", 403)
        sh.actualizar_agente(
            ws, fila,
            nombre=datos.get("nombre"),
            campana=nueva_campana,
            rol=datos.get("rol"),
            campanas_asignadas=datos.get("campanas_asignadas"),
        )
    except Exception as e:
        return _error(f"No se pudo actualizar el agente: {e}", 502)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------
# CONFIGURACION REMOTA (empujar ajustes a un agente conectado)
# ---------------------------------------------------------------------
@app.route("/api/gestion/config-remota", methods=["POST"])
def config_remota_post():
    sesion, err = _requerir_sesion()
    if err:
        return err
    datos = request.get_json(silent=True) or {}
    usuario = str(datos.get("usuario", "")).strip()
    config = datos.get("config")
    if not usuario or not isinstance(config, dict) or not config:
        return _error("Faltan 'usuario' y/o 'config' (objeto con los campos a empujar).")
    try:
        ws_agentes = sh.hoja_agentes()
        _, agente = sh.buscar_agente(ws_agentes, usuario)
        if not agente:
            return _error("Ese agente no existe.", 404)
        if not _agente_en_alcance(sesion, agente):
            return _error("Ese agente no pertenece a una campana que puedas administrar.", 403)
        sh.enviar_config_remota(sh.hoja_config_remota(), usuario, config)
    except Exception as e:
        return _error(f"No se pudo enviar la configuracion: {e}", 502)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------
# NOTIFICACIONES PUSH
# ---------------------------------------------------------------------
def _vapid_keys():
    pub = os.environ.get("VAPID_PUBLIC_KEY")
    priv = os.environ.get("VAPID_PRIVATE_KEY")
    subject = os.environ.get("VAPID_SUBJECT", "mailto:soporte@example.com")
    if not pub or not priv:
        raise RuntimeError(
            "Faltan VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY (variables de entorno "
            "para firmar los push). Ver README para generarlas."
        )
    return pub, priv, subject


@app.route("/api/push/public-key", methods=["GET"])
def push_public_key():
    sesion, err = _requerir_sesion()
    if err:
        return err
    try:
        pub, _priv, _sub = _vapid_keys()
    except Exception as e:
        return _error(str(e), 500)
    return jsonify({"ok": True, "publicKey": pub})


@app.route("/api/push/suscribir", methods=["POST"])
def push_suscribir():
    sesion, err = _requerir_sesion()
    if err:
        return err
    datos = request.get_json(silent=True) or {}
    suscripcion = datos.get("suscripcion")
    if not isinstance(suscripcion, dict) or not suscripcion.get("endpoint"):
        return _error("Falta 'suscripcion' (el objeto que entrega PushManager.subscribe()).")
    try:
        sh.guardar_suscripcion(sh.hoja_push_subs(), sesion["usuario"], suscripcion)
    except Exception as e:
        return _error(f"No se pudo guardar la suscripcion: {e}", 502)
    return jsonify({"ok": True})


@app.route("/api/push/desuscribir", methods=["POST"])
def push_desuscribir():
    sesion, err = _requerir_sesion()
    if err:
        return err
    datos = request.get_json(silent=True) or {}
    endpoint = str(datos.get("endpoint", "")).strip()
    if not endpoint:
        return _error("Falta 'endpoint'.")
    try:
        sh.eliminar_suscripcion(sh.hoja_push_subs(), endpoint)
    except Exception as e:
        return _error(f"No se pudo quitar la suscripcion: {e}", 502)
    return jsonify({"ok": True})


UMBRAL_MUTE_AVISO_MIN = 5  # avisar cuando un mute lleva mas de esto


def _autorizar_verificacion():
    """La verificacion periodica la dispara: (a) el Cron de Vercel, que
    manda Authorization: Bearer <CRON_SECRET> si esa env var esta
    configurada (convencion de Vercel Cron); o (b) un Master desde la app,
    con 'Verificar ahora' en Mas."""
    secreto = os.environ.get("CRON_SECRET")
    auth = request.headers.get("Authorization", "")
    if secreto and auth == f"Bearer {secreto}":
        return True, None
    sesion, err = _requerir_sesion()
    if err:
        return False, err
    if sesion["rol"] != sh.ROL_MASTER:
        return False, _error("Solo Master puede disparar la verificacion manual.", 403)
    return True, None


def _enviar_a_usuarios(usuarios, subs_todas, payload, vapid_pub, vapid_priv, vapid_sub, subs_ws):
    usuarios_norm = {u.strip().lower() for u in usuarios}
    enviados = 0
    for item in subs_todas:
        if item["usuario"].strip().lower() not in usuarios_norm:
            continue
        try:
            wp.enviar_push(
                item["suscripcion"], payload,
                vapid_private_b64=vapid_priv, vapid_public_b64=vapid_pub, subject=vapid_sub,
            )
            enviados += 1
        except wp.ErrorPush as e:
            if e.codigo in (404, 410):
                try:
                    sh.eliminar_suscripcion(subs_ws, item["suscripcion"].get("endpoint"))
                except Exception:
                    pass
        except Exception:
            pass  # un push que falla no debe frenar los demas
    return enviados


@app.route("/api/push/verificar", methods=["GET", "POST"])
def push_verificar():
    # GET: asi es como el Cron de Vercel invoca esta ruta (siempre manda
    # GET). POST queda disponible para el boton "Verificar ahora" manual.
    autorizado, err = _autorizar_verificacion()
    if err:
        return err

    try:
        pub, priv, subject = _vapid_keys()
    except Exception as e:
        return _error(str(e), 500)

    try:
        ws_agentes = sh.hoja_agentes()
        agentes = sh.listar_agentes(ws_agentes)
        campana_de_usuario = {a.get("Usuario", ""): a.get("Campana", "") for a in agentes}
        pendientes = sh.listar_recordatorios_todos(sh.hoja_agenda())
        estado = sh.listar_estado_en_vivo(sh.hoja_estado_en_vivo())
        subs_ws = sh.hoja_push_subs()
        subs_todas = sh.listar_suscripciones(subs_ws)
        notif_ws = sh.hoja_push_notificados()
    except Exception as e:
        return _error(f"No se pudo leer los datos para verificar: {e}", 502)

    avisos_enviados = 0

    for p in pendientes:
        color, _et = sh.clasificar_semaforo(p.get("_fecha_dt"), p.get("Status"))
        if color != "rojo":
            continue
        clave = f"vencido:{p.get('_fila')}"
        if sh.ya_notificado(notif_ws, clave):
            continue
        campana = campana_de_usuario.get(p.get("Usuario", ""), "")
        destinatarios = sh.usuarios_admin_con_alcance(ws_agentes, campana)
        payload = {
            "title": "Pendiente vencido",
            "body": f"{p.get('Titulo') or p.get('Tipo de seguimiento') or 'Pendiente'} · {p.get('Nombre del agente', '')}",
            "url": "/",
        }
        avisos_enviados += _enviar_a_usuarios(destinatarios, subs_todas, payload, pub, priv, subject, subs_ws)
        sh.marcar_notificado(notif_ws, clave)

    for e in estado:
        if str(e.get("En mute", "")).strip().lower() != "si" or not sh.conectado_ahora(e):
            continue
        try:
            inicio = datetime.strptime(str(e.get("Ultima actualizacion", ""))[:19], "%Y-%m-%d %H:%M:%S")
        except Exception:
            continue
        minutos = (datetime.now() - inicio).total_seconds() / 60.0
        if minutos < UMBRAL_MUTE_AVISO_MIN:
            continue
        clave = f"mute:{e.get('Usuario', '')}:{e.get('Ultima actualizacion', '')}"
        if sh.ya_notificado(notif_ws, clave):
            continue
        destinatarios = sh.usuarios_admin_con_alcance(ws_agentes, e.get("Campana", ""))
        payload = {
            "title": "Agente en mute",
            "body": f"{e.get('Nombre del agente', '')} lleva {int(minutos)} min en mute.",
            "url": "/",
        }
        avisos_enviados += _enviar_a_usuarios(destinatarios, subs_todas, payload, pub, priv, subject, subs_ws)
        sh.marcar_notificado(notif_ws, clave)

    return jsonify({"ok": True, "avisos_enviados": avisos_enviados})


@app.route("/api/salud", methods=["GET"])
def salud():
    return jsonify({"ok": True, "hora": datetime.now().isoformat()})
