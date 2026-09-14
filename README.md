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
- Ver los pendientes de todos los agentes visibles segun el rol (Master:
  todos: Ejecutivo/Supervisor: solo su campana o las que tenga asignadas),
  con el mismo semaforo verde/amarillo/rojo que la vista de escritorio.
- Reasignar un pendiente a otro agente.
- Ver el estado en vivo (conectado / en mute) de los agentes.
- Instalable como app ("Agregar a pantalla de inicio") en Android e iOS,
  funciona a pantalla completa como una app nativa.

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

El service account ya tiene que tener acceso de Editor al libro de
Google Sheets de agentes (si la app de escritorio ya funciona, ya lo
tiene).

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
