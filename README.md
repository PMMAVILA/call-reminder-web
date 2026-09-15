# MDY Call Reminder Admin

Web movil responsiva e instalable (PWA) para que **Supervisor / Ejecutivo /
Master** vean los pendientes y administren el sistema desde el celular, sin
necesitar la PC con MDY Call Reminder.

Lee y escribe **el mismo libro de Google Sheets** que ya usa la app de
escritorio (`mdy-call-reminder`): mismos usuarios/roles, misma agenda,
mismo estado en vivo. No es una base de datos aparte ni un fork de esa app;
es un frontend distinto sobre los mismos datos.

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
  de comentarios (misma hoja `AGENDA_SEGUIMIENTO` que usa escritorio) para
  dejar o leer notas de avance sin salir del pendiente.
- **En vivo**: agentes conectados/en mute ahora, con los muteados
  agrupados arriba (lo unico realmente accionable).
- **Analiticas**: pendientes por estado ahora, ranking de agentes con mas
  vencidos y cumplimiento por campana.
- **Mas**: para Ejecutivo/Master, alta **y edicion** de agentes (nombre,
  rol, campana) y alta de campanas nuevas; para cualquier rol admin,
  **configuracion remota completa** (no solo el semaforo: alertas de
  espera y de mute, deteccion de audio, popup/sonido/vibracion,
  autoarranque, proceso monitoreado y URL permitida - los mismos campos
  de `DEFAULT_CONFIG` en escritorio, enviados solo los que se completen)
  a un agente conectado, igual que hace escritorio via la hoja
  `CONFIG_REMOTA`.
- Instalable como app ("Agregar a pantalla de inicio") en Android e iOS,
  funciona a pantalla completa como una app nativa, con la pantalla de
  carga y las animaciones (latido de "en vivo", vencido, toasts) portadas
  1:1 desde `mdy_call_reminder.py`.

## Arquitectura

```
mobile_web/
  api/            Backend (Flask, funciones serverless de Vercel)
    _sheets.py    Acceso a Google Sheets (mismas hojas/reglas que escritorio)
    _auth.py      Sesion firmada con JWT (Authorization: Bearer <token>)
    index.py      Rutas: /api/login, /api/pendientes, /api/agentes,
                  /api/estado, /api/reasignar
  public/         Frontend (HTML/CSS/JS estatico, sin build step)
    index.html, styles.css, app.js
    manifest.json, sw.js, icons/   PWA (instalable, funciona offline
                                    para la interfaz, no para los datos)
  vercel.json     Ruteo: todo /api/* -> api/index.py (Flask hace el resto)
  requirements.txt
```

El backend nunca expone la credencial de Google al navegador: el
service account vive solo en una variable de entorno del servidor
(Vercel), y el navegador solo habla con `/api/*`.

## Variables de entorno (Vercel)

Configurar en el proyecto de Vercel (Settings -> Environment Variables):

- `GOOGLE_SERVICE_ACCOUNT_JSON`: el contenido completo del archivo
  `call_reminder_auth.json` (el mismo service account que ya usa la app de
  escritorio), pegado como un solo string JSON.
- `JWT_SECRET`: una cadena aleatoria larga (ej. `openssl rand -hex 32`)
  para firmar las sesiones. No debe coincidir con ningun otro secreto.
- `AGENTS_SPREADSHEET_ID` (opcional): solo si se quiere apuntar a otro
  libro distinto al de escritorio. Por defecto usa el mismo ID que
  `mdy_call_reminder.py`.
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

El service account ya tiene que tener acceso de Editor al libro de
Google Sheets de agentes (si la app de escritorio ya funciona, ya lo
tiene).

## Notificaciones push

Cualquier Supervisor/Ejecutivo/Master puede activarlas desde **Mas ->
Notificaciones push** (pide permiso del navegador y suscribe ese
dispositivo). Avisan de un solo evento, a proposito: un pendiente de la
agenda pasa a **"Vencido"**. No avisan de mute ni de tiempo de espera en
llamada - lo primero es un estado en vivo del agente, no un caso
pendiente, y lo segundo ni siquiera llega a Sheets (es un timer local a
la llamada, solo visible en el escritorio del agente mientras dura esa
llamada).

Cada aviso llega solo a los admins cuyo alcance de campana incluye ese
agente (la misma regla de `campana_activa_para` que ya usan Pendientes/En
vivo), y no se repite: una vez avisado, ese pendiente queda marcado
(hoja `PUSH_NOTIFICADOS`) para no volver a mandarlo.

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
export GOOGLE_SERVICE_ACCOUNT_JSON="$(cat /ruta/a/call_reminder_auth.json)"
export JWT_SECRET="lo-que-sea-para-probar"
python3 -c "from api.index import app; app.run(port=5000, debug=True)"
```

Y abrir `public/index.html` con un servidor estatico simple (o `vercel dev`
si esta instalado el CLI de Vercel, que sirve `api/` y `public/` juntos tal
cual en produccion).

## Seguridad

- Las contrasenas nunca viajan ni se comparan en texto plano: se compara
  el hash SHA-256 igual que hace `mdy_call_reminder.py`.
- La sesion es un JWT con 12 horas de vigencia; se guarda en
  `localStorage` del navegador (no hay servidor con estado que la
  recuerde).
- Cada endpoint valida el rol (`Supervisor`/`Ejecutivo`/`Master`) y filtra
  por campana igual que la vista de escritorio, para que nadie vea o
  reasigne pendientes de una campana que no le corresponde.

## Cuota de Google Sheets (429 Quota exceeded)

Google Sheets tiene un limite gratuito de lecturas por minuto (por
defecto, 60/min para todo el proyecto de Google Cloud, compartido entre
TODOS los usuarios de la web ya que la lee siempre la misma cuenta de
servicio). `api/_sheets.py` cachea en memoria, por el tiempo que dure
"caliente" la funcion serverless: el handle del libro/pestanas (para no
reabrir el spreadsheet en cada llamada) y los datos de agentes/agenda/
estado en vivo/campanas por 12 segundos (se invalida solo al escribir:
reasignar, crear/editar agente, crear campana). Esto absorbe las rafagas
tipicas (el frontend pide varios endpoints casi al mismo tiempo, y
pollea cada 20s), pero con muchos usuarios simultaneos el limite se
puede seguir alcanzando. Si vuelve a pasar: **Google Cloud Console ->
APIs & Services -> Google Sheets API -> Quotas** y pedir un aumento
(es gratis, normalmente se aprueba en minutos u horas).
