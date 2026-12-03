<p align="center"><img src="docs/readme/banner.svg" alt="Call Reminder Admin" width="100%"></p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-Flask-000000?logo=flask&logoColor=white" alt="Flask">
  <img src="https://img.shields.io/badge/Vercel-serverless-000000?logo=vercel&logoColor=white" alt="Vercel">
  <img src="https://img.shields.io/badge/Supabase-Postgres%20%2B%20RLS-3ECF8E?logo=supabase&logoColor=white" alt="Supabase">
  <img src="https://img.shields.io/badge/PWA-Android%20%C2%B7%20iOS-5A0FC8?logo=pwa&logoColor=white" alt="PWA">
  <img src="https://img.shields.io/badge/Web%20Push-VAPID-0F766E" alt="Web Push">
</p>

# MDY Call Reminder Admin

Web movil responsiva e instalable (PWA) para que **Supervisor / Ejecutivo /
Master** vean los pendientes y administren el sistema desde el celular, sin
necesitar la PC con MDY Call Reminder.

Lee y escribe **la misma base de Supabase (Postgres)** que usa la app de
escritorio (`mdy-call-reminder`, rama `migracion-supabase`): mismos
usuarios/roles, misma agenda, mismo estado en vivo. No es una base de datos
aparte ni un fork de esa app; es un frontend distinto sobre los mismos
datos. (Hasta septiembre de 2026 este proyecto usaba Google Sheets — ver
`MIGRACION_SUPABASE.md` en el repo de escritorio para el detalle completo
de esa migracion; la hoja de Sheets ya no se usa.)

## ✨ Bondades

- **La operación en el bolsillo**: vencidos, agentes en mute y cumplimiento del día sin estar frente a la PC.
- **Mismos datos que escritorio**: misma base, mismos usuarios y mismo semáforo; nada que sincronizar.
- **Acciones directas**: reasignar un pendiente, dejar seguimiento, dar de alta agentes y campañas, y enviar configuración remota a un agente conectado.
- **Analíticas listas**: pendientes por estado, tendencia de SLA de 7 días, ranking de vencidos y cumplimiento por campaña.
- **Avisos push** cuando un pendiente pasa a "Vencido", solo a quien le corresponde y sin repetir.
- **Segura**: la clave de Supabase vive solo en el servidor, sesión JWT de 12 h y filtro por rol y campaña en cada endpoint.
- **Se instala como app** en Android e iOS, con las mismas animaciones de escritorio.

## 📸 Capturas

> Capturas tomadas con **datos de demostración inventados**; no hay información real de clientes ni de asesores.

<table>
<tr><td align="center" width="25%"><img src="docs/readme/inicio.png" alt="Inicio: vencidos, mute y cumplimiento"><br><sub>Inicio: vencidos, mute y cumplimiento</sub></td><td align="center" width="25%"><img src="docs/readme/pendientes.png" alt="Pendientes con semáforo y acciones"><br><sub>Pendientes con semáforo y acciones</sub></td><td align="center" width="25%"><img src="docs/readme/envivo.png" alt="En vivo: quién está en mute"><br><sub>En vivo: quién está en mute</sub></td><td align="center" width="25%"><img src="docs/readme/analiticas.png" alt="Analíticas de SLA y vencidos"><br><sub>Analíticas de SLA y vencidos</sub></td></tr>
</table>

## 🧭 Cómo funciona

<p align="center"><img src="docs/readme/arquitectura.svg" alt="Cómo funciona Call Reminder Admin" width="100%"></p>

---

## Que permite hoy

- Login con el mismo usuario/contrasena de la app de escritorio (solo
  Supervisor, Ejecutivo o Master pueden entrar; un Agente recibe error).
- **Inicio**: dashboard con vencidos ahora, agentes en mute y cumplimiento
  del dia, mas el semaforo agregado por campana y los pendientes
  prioritarios, todo filtrado segun el rol (Master: todo; Ejecutivo/
  Supervisor: su campana o las que tenga asignadas).
- **Pendientes**: la lista con semaforo verde/amarillo/rojo de escritorio,
  con chips de filtro (Vencidos / Por vencer / Priorizados), "Ver detalle"
  (todos los campos de esa fila de la agenda en una ventana emergente,
  incluida fecha de creacion, anticipacion, notas y si tiene un contacto
  cargado) y accion directa de reasignar.
- **Seguimiento**: al tocar "Seguimiento" en un pendiente se abre su hilo
  de comentarios (tabla `agenda_seguimiento`) para dejar o leer notas de
  avance sin salir del pendiente.
- **En vivo**: agentes conectados/en mute ahora, con los muteados
  agrupados arriba (lo unico realmente accionable).
- **Analiticas**: pendientes por estado ahora, tendencia de cumplimiento de
  SLA de los ultimos 7 dias (con el delta de hoy contra el promedio de la
  semana), ranking de agentes con mas vencidos y cumplimiento por campana.
- **Mas**: para Ejecutivo/Master, alta **y edicion** de agentes (nombre,
  rol, campana) y alta de campanas nuevas; para cualquier rol admin,
  **configuracion remota completa** (no solo el semaforo: alertas de
  espera y de mute, deteccion de audio, popup/sonido/vibracion,
  autoarranque, proceso monitoreado y URL permitida - los mismos campos
  de `DEFAULT_CONFIG` en escritorio, enviados solo los que se completen)
  a un agente conectado, igual que hace escritorio via la tabla
  `config_remota`.
- Instalable como app ("Agregar a pantalla de inicio") en Android e iOS,
  funciona a pantalla completa como una app nativa, con la pantalla de
  carga y las animaciones (latido de "en vivo", vencido, toasts) portadas
  1:1 desde `mdy_call_reminder.py`.

## Arquitectura

```
mobile_web/
  api/              Backend (Flask, funciones serverless de Vercel)
    _supabase.py    Acceso a Supabase/Postgres (mismas tablas/reglas que escritorio)
    _webpush.py     Envio de notificaciones push (RFC 8291 + VAPID)
    _auth.py        Sesion firmada con JWT (Authorization: Bearer <token>)
    index.py        Rutas: /api/login, /api/pendientes, /api/agentes,
                    /api/estado, /api/reasignar, /api/seguimiento,
                    /api/campanas, /api/gestion/*, /api/push/*
  public/           Frontend (HTML/CSS/JS estatico, sin build step)
    index.html, styles.css, app.js
    manifest.json, sw.js, icons/   PWA (instalable, funciona offline
                                    para la interfaz, no para los datos)
  scripts/
    generar_claves_vapid.py
  vercel.json       Ruteo: todo /api/* -> api/index.py (Flask hace el resto)
  requirements.txt
```

El backend nunca expone la clave de Supabase al navegador: vive solo en
una variable de entorno del servidor (Vercel), y el navegador solo habla
con `/api/*`.

## Variables de entorno (Vercel)

Configurar en el proyecto de Vercel (Settings -> Environment Variables):

- `SUPABASE_URL`: la URL del proyecto, ej. `https://<project-ref>.supabase.co`.
- `SUPABASE_KEY`: la clave **`service_role`** del proyecto (Supabase
  Dashboard -> el proyecto -> Settings -> API Keys -> pestana "Legacy
  API keys" -> `service_role`, formato JWT `eyJ...`). Desde octubre 2026
  la base tiene RLS activo y la clave `anon` ya no lee nada; la web entra
  con `service_role` porque es un backend que valida rol y campana en su
  propio codigo. Esta clave da acceso total: vive SOLO en esta variable
  de Vercel, nunca en el navegador ni en el repo. Tiene que ser la
  "legacy" (JWT): `supabase==2.9.1` rechaza las claves nuevas
  `sb_secret_...`. Para comprobarla: `GET /api/salud` devuelve
  `"base": "ok"`.
- `JWT_SECRET`: una cadena aleatoria larga (ej. `openssl rand -hex 32`)
  para firmar las sesiones. No debe coincidir con ningun otro secreto.
- `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY`: el par de claves que firma las
  notificaciones push (protocolo VAPID/RFC 8292). Generarlas una sola vez
  con:
  ```bash
  pip install cryptography
  python3 scripts/generar_claves_vapid.py
  ```
  y pegar los dos valores que imprime. Son propias de este proyecto, no
  hace falta rotarlas salvo que se filtren.
- `VAPID_SUBJECT` (opcional): un `mailto:tu-correo@dominio.com` o URL de
  contacto que exige el estandar VAPID para que los navegadores puedan
  identificar quien manda el push. Por defecto usa un valor generico.
- `CRON_SECRET`: una cadena aleatoria (`openssl rand -hex 32`) para que
  solo el Cron de Vercel (o quien la conozca) pueda disparar
  `/api/push/verificar`. Vercel manda automaticamente
  `Authorization: Bearer <CRON_SECRET>` en sus llamados de Cron si esta
  variable esta configurada - es su convencion, no algo que haya que
  armar a mano.

## Notificaciones push

Cualquier Supervisor/Ejecutivo/Master puede activarlas desde **Mas ->
Notificaciones push** (pide permiso del navegador y suscribe ese
dispositivo). Avisan de un solo evento, a proposito: un pendiente de la
agenda pasa a **"Vencido"**. No avisan de mute ni de tiempo de espera en
llamada - lo primero es un estado en vivo del agente, no un caso
pendiente, y lo segundo ni siquiera llega a la base (es un timer local a
la llamada, solo visible en el escritorio del agente mientras dura esa
llamada).

Cada aviso llega solo a los admins cuyo alcance de campana incluye ese
agente (la misma regla de `campana_activa_para` que ya usan Pendientes/En
vivo), y no se repite: una vez avisado, ese pendiente queda marcado
(tabla `push_notificados`) para no volver a mandarlo.

La deteccion la dispara `/api/push/verificar`, pensada para correr sola.
En `vercel.json` esta declarada como Cron **una vez por dia** (`0 13 * * *`,
13:00 UTC) a proposito: el plan gratuito (Hobby) de Vercel **rechaza el
deploy entero** si el Cron es mas frecuente que eso - no lo "downgradea"
solo, directamente no publica nada nuevo, así que un cron mas seguido
rompe silenciosamente TODA la app, no solo el push.

Para avisos cada pocos minutos sin pasar a Vercel Pro (que si permite
Cron mas frecuente), la alternativa es pegarle a esa misma URL desde un
servicio externo gratuito (ej. [cron-job.org](https://cron-job.org)) cada
5-10 minutos, mandando el header `Authorization: Bearer <el mismo
CRON_SECRET>`. Un Master tambien puede dispararla a mano en cualquier
momento desde **Mas -> "Verificar vencidos ahora"**.

## Capacidad y limites (plan gratuito de Supabase)

Este proyecto corre sobre el plan gratuito de Supabase. El limite que
manda no es el tamano de la base (500 MB antes de pasar a solo lectura;
una agenda de call center tarda anos en llegar ahi) sino el **ancho de
banda (egress): 10 GB/mes** entre las dos apps que hablan con la misma
base. Con el sondeo fijo de 20 s de la web (`POLL_MS`), la cuota gratuita
alcanza para unos 8-9 admins conectados a jornada completa en paralelo;
como margen de seguridad conviene no superar ~6 admins concurrentes
continuos sin revisar el consumo real en el dashboard de Supabase
(Organization -> Usage).

Supabase Realtime ya esta habilitado a nivel de base en `estado_en_vivo`,
`config_remota` y `agenda`, pero ni escritorio ni esta web lo usan todavia
- ambos siguen sondeando por HTTP a intervalo fijo. Reemplazar ese sondeo
por una suscripcion Realtime es la mejora de mayor impacto disponible si
el consumo se acerca al limite (baja latencia y egress a la vez), antes de
pensar en subir a Supabase Pro (USD 25/mes, 250 GB).

El plan gratuito tambien pausa proyectos con poca actividad en 7 dias; el
Cron diario de `/api/push/verificar` (ver mas abajo) ya genera actividad
suficiente para evitarlo.

## Deploy en Vercel

1. Importar este repositorio en Vercel (framework: "Other", no requiere
   build command; Vercel detecta `api/index.py` como funcion Python).
2. Cargar las variables de entorno de arriba.
3. Deploy. La URL que da Vercel ya sirve tanto el frontend (`public/`)
   como la API (`/api/*`).
4. Abrir esa URL desde el celular y usar "Agregar a pantalla de inicio"
   (Android: menu de Chrome; iOS: Compartir -> Agregar a inicio) para
   instalarla como app.

## Desarrollo local

```bash
cd mobile_web
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export SUPABASE_URL="https://<project-ref>.supabase.co"
export SUPABASE_KEY="<clave service_role>"
export JWT_SECRET="lo-que-sea-para-probar"
python3 -c "from api.index import app; app.run(port=5000, debug=True)"
```

Y abrir `public/index.html` con un servidor estatico simple (o `vercel dev`
si esta instalado el CLI de Vercel, que sirve `api/` y `public/` juntos tal
cual en produccion).

## Seguridad

- Las contrasenas nunca viajan ni se comparan en texto plano: se compara
  el hash SHA-256 igual que hace `mdy_call_reminder.py` (mismo algoritmo,
  un hash calculado de un lado sigue siendo valido del otro).
- La sesion es un JWT con 12 horas de vigencia; se guarda en
  `localStorage` del navegador (no hay servidor con estado que la
  recuerde).
- Cada endpoint valida el rol (`Supervisor`/`Ejecutivo`/`Master`) y filtra
  por campana igual que la vista de escritorio, para que nadie vea o
  reasigne pendientes de una campana que no le corresponde.
- **RLS (Row Level Security) activo en todas las tablas** (octubre 2026,
  ver `MIGRACION_SUPABASE.md` en el repo de escritorio): la app de
  escritorio inicia sesion con Supabase Auth y cada usuario solo alcanza
  lo de su rol y campana; la clave `anon` ya no lee ni escribe nada.
  Esta web no pasa por esas reglas porque entra con `service_role` desde
  el servidor y aplica las mismas reglas de rol/campana en cada endpoint;
  `push_subs` y `push_notificados` solo son accesibles para ella.
