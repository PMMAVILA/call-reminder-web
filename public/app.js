(() => {
  "use strict";

  const LS_TOKEN = "mdy_token";
  const LS_SESION = "mdy_sesion";
  const POLL_MS = 20000;

  let token = localStorage.getItem(LS_TOKEN) || null;
  let sesion = null;
  try { sesion = JSON.parse(localStorage.getItem(LS_SESION) || "null"); } catch (_) {}

  let pollTimer = null;
  let agentesCache = [];

  const $ = (sel) => document.querySelector(sel);

  function mostrarToast(msg) {
    const el = $("#toast");
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(mostrarToast._t);
    mostrarToast._t = setTimeout(() => { el.hidden = true; }, 3200);
  }

  async function apiFetch(path, opciones = {}) {
    const headers = Object.assign({ "Content-Type": "application/json" }, opciones.headers || {});
    if (token) headers["Authorization"] = "Bearer " + token;
    const resp = await fetch("/api" + path, Object.assign({}, opciones, { headers }));
    let data;
    try { data = await resp.json(); } catch (_) { data = {}; }
    if (resp.status === 401) {
      cerrarSesion();
      throw new Error(data.error || "Sesion expirada.");
    }
    if (!resp.ok || data.ok === false) {
      throw new Error(data.error || "Error del servidor.");
    }
    return data;
  }

  // ---------- Login ----------
  function mostrarPanel() {
    $("#pantalla-login").hidden = true;
    $("#pantalla-panel").hidden = false;
    $("#topbar-nombre").textContent = sesion.nombre || sesion.usuario;
    $("#topbar-rol").textContent = sesion.rol;
    cargarPendientes();
    cargarAgentes();
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(() => {
      cargarPendientes(true);
      cargarAgentes(true);
    }, POLL_MS);
  }

  function cerrarSesion() {
    token = null;
    sesion = null;
    localStorage.removeItem(LS_TOKEN);
    localStorage.removeItem(LS_SESION);
    if (pollTimer) clearInterval(pollTimer);
    $("#pantalla-panel").hidden = true;
    $("#pantalla-login").hidden = false;
  }

  $("#form-login").addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const usuario = $("#in-usuario").value.trim();
    const password = $("#in-password").value;
    const err = $("#login-error");
    const btn = $("#btn-login");
    err.hidden = true;
    btn.disabled = true;
    btn.textContent = "Ingresando...";
    try {
      const data = await apiFetch("/login", {
        method: "POST",
        body: JSON.stringify({ usuario, password }),
      });
      token = data.token;
      sesion = data.sesion;
      localStorage.setItem(LS_TOKEN, token);
      localStorage.setItem(LS_SESION, JSON.stringify(sesion));
      mostrarPanel();
    } catch (e) {
      err.textContent = e.message;
      err.hidden = false;
    } finally {
      btn.disabled = false;
      btn.textContent = "Ingresar";
    }
  });

  $("#btn-salir").addEventListener("click", cerrarSesion);

  // ---------- Tabs ----------
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("activa"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("activa"));
      btn.classList.add("activa");
      $("#tab-" + btn.dataset.tab).classList.add("activa");
    });
  });

  // ---------- Pendientes ----------
  function escapeHtml(s) {
    return String(s || "").replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
    ));
  }

  function renderPendientes(items) {
    const cont = $("#lista-pendientes");
    if (!items.length) {
      cont.innerHTML = '<div class="vacio">Sin pendientes por ahora.</div>';
      return;
    }
    cont.innerHTML = items.map((p) => {
      const detalle = [p.asunto, p.motivo, p.detalle, p.customer_id ? "Customer ID: " + p.customer_id : "", p.sot ? "SOT: " + p.sot : ""]
        .filter(Boolean).map(escapeHtml).join("\n");
      const prioridad = String(p.prioridad || "").toLowerCase().startsWith("s")
        ? `<div class="card-prioridad">★ Priorizado${p.asignado_por ? " por " + escapeHtml(p.asignado_por) : ""}</div>` : "";
      return `
        <div class="card color-${p.semaforo_color}" data-fila="${p.fila}" data-usuario="${escapeHtml(p.usuario)}">
          <div class="card-fila-top">
            <div>
              <div class="card-titulo">${escapeHtml(p.titulo || p.tipo || "Pendiente")}</div>
              <div class="card-agente">${escapeHtml(p.nombre_agente)} · ${escapeHtml(p.fecha_evento)}</div>
            </div>
            <span class="card-badge color-${p.semaforo_color}">${escapeHtml(p.semaforo_etiqueta)}</span>
          </div>
          ${detalle ? `<div class="card-detalle">${detalle}</div>` : ""}
          ${prioridad}
          <div class="card-acciones">
            <button class="btn-reasignar" data-fila="${p.fila}">Reasignar</button>
          </div>
        </div>`;
    }).join("");
    cont.querySelectorAll(".btn-reasignar").forEach((btn) => {
      btn.addEventListener("click", () => abrirReasignar(btn.dataset.fila, items));
    });
  }

  async function cargarPendientes(silencioso) {
    try {
      const data = await apiFetch("/pendientes");
      renderPendientes(data.pendientes);
      const pend = data.pendientes.filter((p) => p.semaforo_color !== "gris").length;
      const rojos = data.pendientes.filter((p) => p.semaforo_color === "rojo").length;
      $("#pend-resumen").textContent = `${pend} pendientes · ${rojos} vencidos`;
    } catch (e) {
      if (!silencioso) mostrarToast(e.message);
    }
  }

  $("#btn-refrescar-pend").addEventListener("click", () => cargarPendientes());

  // ---------- Agentes en vivo ----------
  function renderEstado(items) {
    const cont = $("#lista-agentes");
    if (!items.length) {
      cont.innerHTML = '<div class="vacio">Sin agentes conectados ahora.</div>';
      return;
    }
    cont.innerHTML = items.map((a) => {
      const clase = a.en_mute ? "mute" : (a.conectado ? "on" : "");
      const texto = a.en_mute ? "En mute" : (a.conectado ? "Conectado" : "Desconectado");
      return `
        <div class="card">
          <div class="card-agente-vivo">
            <div>
              <span class="punto-estado ${clase}"></span>
              <strong>${escapeHtml(a.nombre_agente || a.usuario)}</strong>
              <div class="card-agente">${escapeHtml(a.campana)}</div>
            </div>
            <span class="card-badge color-${a.en_mute ? "rojo" : (a.conectado ? "verde" : "gris")}">${texto}</span>
          </div>
        </div>`;
    }).join("");
  }

  async function cargarAgentes(silencioso) {
    try {
      const [estado, ags] = await Promise.all([
        apiFetch("/estado"),
        apiFetch("/agentes"),
      ]);
      renderEstado(estado.estado);
      agentesCache = ags.agentes;
      const conectados = estado.estado.filter((a) => a.conectado).length;
      $("#agentes-resumen").textContent = `${conectados} conectados de ${estado.estado.length}`;
    } catch (e) {
      if (!silencioso) mostrarToast(e.message);
    }
  }

  $("#btn-refrescar-agentes").addEventListener("click", () => cargarAgentes());

  // ---------- Reasignar ----------
  let filaEnReasignacion = null;

  function abrirReasignar(fila, items) {
    filaEnReasignacion = fila;
    const item = items.find((p) => String(p.fila) === String(fila));
    $("#reasignar-detalle").textContent = item
      ? `${item.titulo || item.tipo} · actualmente: ${item.nombre_agente}` : "";
    const sel = $("#sel-nuevo-agente");
    sel.innerHTML = agentesCache.map((a) =>
      `<option value="${escapeHtml(a.usuario)}">${escapeHtml(a.nombre)} (${escapeHtml(a.campana)})</option>`
    ).join("");
    $("#reasignar-error").hidden = true;
    $("#modal-reasignar").hidden = false;
  }

  $("#btn-cancelar-reasignar").addEventListener("click", () => {
    $("#modal-reasignar").hidden = true;
  });

  $("#btn-confirmar-reasignar").addEventListener("click", async () => {
    const nuevoUsuario = $("#sel-nuevo-agente").value;
    if (!nuevoUsuario) return;
    const btn = $("#btn-confirmar-reasignar");
    btn.disabled = true;
    try {
      await apiFetch("/reasignar", {
        method: "POST",
        body: JSON.stringify({ fila: filaEnReasignacion, nuevo_usuario: nuevoUsuario }),
      });
      $("#modal-reasignar").hidden = true;
      mostrarToast("Pendiente reasignado.");
      cargarPendientes();
    } catch (e) {
      const err = $("#reasignar-error");
      err.textContent = e.message;
      err.hidden = false;
    } finally {
      btn.disabled = false;
    }
  });

  // ---------- Carga (splash) ----------
  // Mismas formulas que _fase_eq / _fase_dot en mdy_call_reminder.py: no
  // son valores inventados, son la curva coseno exacta del isotipo y del
  // fade de puntos del splash de escritorio.
  function faseEq(t, delay, periodo = 1.3) {
    const fase = (((t - delay) % periodo) + periodo) % periodo / periodo;
    return 0.45 + 0.55 * (0.5 - 0.5 * Math.cos(2 * Math.PI * fase));
  }
  function faseDot(t, delay, periodo = 1.2) {
    const fase = (((t - delay) % periodo) + periodo) % periodo / periodo;
    return 0.25 + 0.75 * (0.5 - 0.5 * Math.cos(2 * Math.PI * fase));
  }

  let cargaInterval = null;

  function iniciarAnimacionCarga() {
    const t0 = Date.now();
    const delaysBarras = [0.3, 0.1, 0, 0.2, 0.4];
    const delaysPuntos = [0, 0.2, 0.4];
    const barras = delaysBarras.map((_, i) => $(`#carga-barra-${i}`));
    const puntos = delaysPuntos.map((_, i) => $(`#carga-punto-${i}`));
    const slider = $("#carga-slider");
    cargaInterval = setInterval(() => {
      const t = (Date.now() - t0) / 1000;
      delaysBarras.forEach((d, i) => {
        if (barras[i]) barras[i].style.height = Math.round(faseEq(t, d) * 60) + "px";
      });
      delaysPuntos.forEach((d, i) => {
        if (puntos[i]) puntos[i].style.opacity = faseDot(t, d).toFixed(2);
      });
      if (slider) {
        const periodo = 1.4;
        const fase = ((t % periodo) + periodo) % periodo / periodo;
        slider.style.left = Math.round((-0.6 + fase * 2.2) * 100) + "%";
      }
    }, 40);
  }

  function ocultarCarga() {
    if (cargaInterval) clearInterval(cargaInterval);
    $("#pantalla-carga").hidden = true;
  }

  // ---------- Arranque ----------
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    });
  }

  iniciarAnimacionCarga();
  const inicioCarga = Date.now();
  const DURACION_MIN_CARGA_MS = 700; // que se alcance a ver la marca, no un parpadeo

  setTimeout(() => {
    if (token && sesion) {
      mostrarPanel();
    } else {
      $("#pantalla-login").hidden = false;
    }
    ocultarCarga();
  }, Math.max(0, DURACION_MIN_CARGA_MS - (Date.now() - inicioCarga)));
})();
