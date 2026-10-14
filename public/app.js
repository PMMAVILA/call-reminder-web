(() => {
  "use strict";

  const LS_TOKEN = "mdy_token";
  const LS_SESION = "mdy_sesion";
  const POLL_MS = 20000;

  let token = localStorage.getItem(LS_TOKEN) || null;
  let sesion = null;
  try { sesion = JSON.parse(localStorage.getItem(LS_SESION) || "null"); } catch (_) {}

  let pollTimer = null;
  let agentesCache = [];       // agentes (rol Agente) para reasignar
  let pendientesCache = [];    // ultima lista de /api/pendientes
  let estadoCache = [];        // ultima lista de /api/estado
  let campanasCache = [];      // nombres de campana
  let filtroPendientes = "todos";

  const $ = (sel) => document.querySelector(sel);
  const esGestion = () => sesion && (sesion.rol === "Ejecutivo" || sesion.rol === "Master");

  function escapeHtml(s) {
    return String(s || "").replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
    ));
  }

  function mostrarToast(msg) {
    const el = $("#toast");
    el.textContent = msg;
    el.hidden = true;
    // Forzar reflow para que la animacion CSS (toast-in) se reinicie
    // incluso si el toast ya estaba visible por un mensaje anterior.
    void el.offsetWidth;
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

  // ---------- Vista del agente ----------
  const NOMBRES_MEDALLA = {
    tnps_chispa: "Chispa", tnps_llama: "Llama", tnps_corazon_fuego: "Corazón de fuego",
    tmg_agil: "Ágil", tmg_relampago: "Relámpago", tmg_maestro_tiempo: "Maestro del tiempo",
    doble_corona: "Doble corona", numero_uno: "Número 1", remontada: "Remontada", leyenda_mdy: "Leyenda MDY",
  };
  function fmtTmg(seg) {
    if (seg === null || seg === undefined) return "–";
    const s = Math.round(seg);
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  }
  function fmtTnps(v) { return v === null || v === undefined ? "–" : Number(v).toFixed(1); }

  async function cargarAgente() {
    try {
      const d = await apiFetch("/yo");
      const r = d.ranking, c = d.campana;
      $("#agente-corte").textContent = c && c.corte ? `datos al ${c.corte.split("-").reverse().slice(0, 2).join("/")}` : "";
      $("#agente-puesto").textContent = r ? `${r.puesto}°` : "–";
      $("#agente-tnps").textContent = r ? fmtTnps(r.tnps) : "–";
      $("#agente-tmg").textContent = r ? fmtTmg(r.tmg_seg) : "–";
      $("#agente-tnps-camp").textContent = c ? `campaña ${fmtTnps(c.tnps)}` : "";
      $("#agente-tmg-camp").textContent = c ? `campaña ${fmtTmg(c.tmg_seg)}` : "";
      const meds = (d.medallas || []).map((m) => `${NOMBRES_MEDALLA[m.medalla] || m.medalla} (${m.fecha.split("-").reverse().slice(0, 2).join("/")})`);
      $("#agente-rachas").innerHTML = r
        ? `<div class="kpi-line"><span>Racha TNPS</span><strong>${r.racha_tnps ?? 0} días</strong></div>
           <div class="kpi-line"><span>Racha TMG</span><strong>${r.racha_tmg ?? 0} días</strong></div>
           <div class="kpi-line"><span>Encuestas / llamadas</span><strong>${r.encuestas ?? 0} / ${r.llamadas ?? 0}</strong></div>
           <p class="resumen" style="margin:8px 0 0">${meds.length ? "Medallas recientes: " + escapeHtml(meds.join(" · ")) : "Todavía no tienes medallas este mes. ¡A por la primera!"}</p>`
        : `<p class="resumen" style="margin:0">Todavía no apareces en el ranking del mes: tus números se ven cuando tengas atenciones en el reporte.</p>`;
    } catch (e) {
      $("#agente-rachas").innerHTML = `<p class="resumen" style="margin:0">${escapeHtml(e.message)}</p>`;
    }
  }

  function mostrarAgente() {
    $("#pantalla-login").hidden = true;
    $("#pantalla-seguimiento").hidden = true;
    $("#pantalla-panel").hidden = true;
    $("#pantalla-agente").hidden = false;
    $("#agente-nombre").textContent = sesion.nombre || sesion.usuario;
    cargarAgente();
    actualizarEstadoPush();
  }

  // ---------- Login / sesion ----------
  function mostrarPanel() {
    if (sesion && sesion.rol === "Agente") return mostrarAgente();
    $("#pantalla-login").hidden = true;
    $("#pantalla-seguimiento").hidden = true;
    $("#pantalla-panel").hidden = false;
    $("#topbar-nombre").textContent = sesion.nombre || sesion.usuario;
    $("#topbar-rol").textContent = sesion.rol;
    $("#mas-admin").hidden = !esGestion();
    $("#btn-verificar-push").hidden = sesion.rol !== "Master";
    cargarTodo();
    actualizarEstadoPush();
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(() => cargarTodo(true), POLL_MS);
  }

  function cerrarSesion() {
    token = null;
    sesion = null;
    localStorage.removeItem(LS_TOKEN);
    localStorage.removeItem(LS_SESION);
    if (pollTimer) clearInterval(pollTimer);
    $("#pantalla-panel").hidden = true;
    $("#pantalla-agente").hidden = true;
    $("#pantalla-seguimiento").hidden = true;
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
  $("#btn-salir-agente").addEventListener("click", cerrarSesion);

  // ---------- Tabs (barra inferior) ----------
  document.querySelectorAll(".tab-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-item").forEach((b) => b.classList.remove("activa"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("activa"));
      btn.classList.add("activa");
      $("#tab-" + btn.dataset.tab).classList.add("activa");
    });
  });

  function cargarTodo(silencioso) {
    cargarPendientes(silencioso);
    cargarAgentes(silencioso);
  }

  // ================================================================
  // INICIO (dashboard)
  // ================================================================
  function renderInicio() {
    const vencidos = pendientesCache.filter((p) => p.semaforo_color === "rojo").length;
    const activos = pendientesCache.filter((p) => p.semaforo_color !== "gris");
    const enMute = estadoCache.filter((a) => a.en_mute).length;
    const cumplimiento = activos.length
      ? Math.round(100 * (activos.length - vencidos) / activos.length) + "%"
      : "–";

    $("#kpi-vencidos").textContent = vencidos;
    $("#kpi-mute").textContent = enMute;
    $("#kpi-cumplimiento").textContent = cumplimiento;

    // Semaforo agregado por campana: se arma a partir de los agentes
    // (para saber la campana de cada uno) cruzados con sus pendientes.
    const campanaDeUsuario = {};
    agentesCache.forEach((a) => { campanaDeUsuario[a.usuario] = a.campana; });
    const porCampana = {};
    pendientesCache.forEach((p) => {
      if (p.semaforo_color === "gris") return;
      const camp = campanaDeUsuario[p.usuario] || "Sin campana";
      porCampana[camp] = porCampana[camp] || { verde: 0, amarillo: 0, rojo: 0 };
      if (porCampana[camp][p.semaforo_color] !== undefined) porCampana[camp][p.semaforo_color]++;
    });
    const campanas = Object.keys(porCampana).sort();
    const cont = $("#inicio-semaforo-camp");
    if (!campanas.length) {
      cont.innerHTML = '<div class="vacio">Sin pendientes activos.</div>';
    } else {
      cont.innerHTML = campanas.map((camp) => {
        const c = porCampana[camp];
        const total = c.verde + c.amarillo + c.rojo || 1;
        return `
          <div class="fila-camp">
            <div class="fila-camp-top"><strong>${escapeHtml(camp)}</strong><span>${c.verde + c.amarillo + c.rojo} activos</span></div>
            <div class="stack-bar">
              <div style="background:var(--verde);width:${100 * c.verde / total}%"></div>
              <div style="background:var(--amarillo);width:${100 * c.amarillo / total}%"></div>
              <div style="background:var(--rojo);width:${100 * c.rojo / total}%"></div>
            </div>
          </div>`;
      }).join("");
    }

    // Prioridad ahora: priorizados + vencidos, tope 4.
    const prioridad = pendientesCache
      .filter((p) => p.semaforo_color !== "gris" &&
        (String(p.prioridad || "").toLowerCase().startsWith("s") || p.semaforo_color === "rojo"))
      .slice(0, 4);
    $("#inicio-prioridad").innerHTML = prioridad.length
      ? prioridad.map((p) => renderCardPendiente(p)).join("")
      : '<div class="vacio">Sin pendientes prioritarios.</div>';
    conectarAccionesCards($("#inicio-prioridad"));
  }

  // ================================================================
  // PENDIENTES
  // ================================================================
  function renderCardPendiente(p) {
    const detalle = [p.asunto, p.motivo, p.detalle, p.customer_id ? "Customer ID: " + p.customer_id : "", p.sot ? "SOT: " + p.sot : ""]
      .filter(Boolean).map(escapeHtml).join("\n");
    const prioridad = String(p.prioridad || "").toLowerCase().startsWith("s")
      ? `<div class="card-prioridad">★ Priorizado${p.asignado_por ? " por " + escapeHtml(p.asignado_por) : ""}</div>` : "";
    return `
      <div class="card color-${p.semaforo_color}" data-fila="${p.fila}">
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
          <button class="btn-reasignar" data-accion="detalle" data-fila="${p.fila}">${icono("ojo", 13)} Ver detalle</button>
          <button class="btn-reasignar" data-accion="reasignar" data-fila="${p.fila}">Reasignar</button>
          <button class="btn-reasignar" data-accion="seguimiento" data-fila="${p.fila}">Seguimiento</button>
        </div>
      </div>`;
  }

  function icono(nombre, size) {
    const paths = {
      ojo: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="2.8"/>',
    };
    return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" style="vertical-align:-2px">${paths[nombre]}</svg>`;
  }

  function campoDetalle(etiqueta, valor) {
    if (valor === undefined || valor === null || String(valor).trim() === "") return "";
    return `<div class="detalle-campo"><span class="detalle-etiqueta">${escapeHtml(etiqueta)}</span><span class="detalle-valor">${escapeHtml(valor)}</span></div>`;
  }

  function abrirDetallePendiente(fila) {
    const p = pendientesCache.find((x) => String(x.fila) === String(fila));
    if (!p) return;
    const cont = $("#detalle-pendiente-cuerpo");
    cont.innerHTML = `
      <div class="card color-${p.semaforo_color}" style="margin-bottom:14px">
        <div class="card-fila-top">
          <div class="card-titulo">${escapeHtml(p.titulo || p.tipo || "Pendiente")}</div>
          <span class="card-badge color-${p.semaforo_color}">${escapeHtml(p.semaforo_etiqueta)}</span>
        </div>
      </div>
      ${campoDetalle("Agente", p.nombre_agente)}
      ${campoDetalle("Usuario", p.usuario)}
      ${campoDetalle("Tipo de seguimiento", p.tipo)}
      ${campoDetalle("Fecha del evento", p.fecha_evento)}
      ${campoDetalle("Fecha de creacion", p.fecha_creacion)}
      ${campoDetalle("Anticipacion (min)", p.anticipacion_min)}
      ${campoDetalle("Status", p.status)}
      ${campoDetalle("Notificado", p.notificado)}
      ${campoDetalle("Customer ID", p.customer_id)}
      ${campoDetalle("Nro de SOT", p.sot)}
      ${campoDetalle("Asunto", p.asunto)}
      ${campoDetalle("Motivo", p.motivo)}
      ${campoDetalle("Detalle", p.detalle)}
      ${campoDetalle("Notas del evento", p.notas)}
      ${campoDetalle("Enlace evidencia", p.enlace_evidencia)}
      ${campoDetalle("Prioridad", p.prioridad)}
      ${campoDetalle("Asignado por", p.asignado_por)}
      ${p.tiene_contacto ? campoDetalle("Contacto", "Hay un telefono cargado (cifrado - solo visible desde la app de escritorio)") : ""}
      <div class="card-acciones" style="margin-top:14px">
        <button class="btn-reasignar" data-accion="reasignar" data-fila="${p.fila}">Reasignar</button>
        <button class="btn-reasignar" data-accion="seguimiento" data-fila="${p.fila}">Seguimiento</button>
      </div>
    `;
    conectarAccionesCards(cont);
    $("#modal-detalle-pendiente").hidden = false;
  }

  function conectarAccionesCards(cont) {
    cont.querySelectorAll('[data-accion="detalle"]').forEach((btn) => {
      btn.addEventListener("click", () => abrirDetallePendiente(btn.dataset.fila));
    });
    cont.querySelectorAll('[data-accion="reasignar"]').forEach((btn) => {
      btn.addEventListener("click", () => {
        $("#modal-detalle-pendiente").hidden = true;
        abrirReasignar(btn.dataset.fila);
      });
    });
    cont.querySelectorAll('[data-accion="seguimiento"]').forEach((btn) => {
      btn.addEventListener("click", () => {
        $("#modal-detalle-pendiente").hidden = true;
        abrirSeguimiento(btn.dataset.fila);
      });
    });
  }

  function pendientesFiltrados() {
    if (filtroPendientes === "todos") return pendientesCache.filter((p) => p.semaforo_color !== "gris");
    if (filtroPendientes === "prioridad") return pendientesCache.filter((p) => String(p.prioridad || "").toLowerCase().startsWith("s"));
    return pendientesCache.filter((p) => p.semaforo_color === filtroPendientes);
  }

  function renderPendientes() {
    const items = pendientesFiltrados();
    const cont = $("#lista-pendientes");
    cont.innerHTML = items.length
      ? items.map(renderCardPendiente).join("")
      : '<div class="vacio">Sin pendientes para este filtro.</div>';
    conectarAccionesCards(cont);
  }

  document.querySelectorAll(".filtro-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll(".filtro-chip").forEach((c) => c.classList.remove("on"));
      chip.classList.add("on");
      filtroPendientes = chip.dataset.filtro;
      renderPendientes();
    });
  });

  async function cargarPendientes(silencioso) {
    try {
      const data = await apiFetch("/pendientes");
      pendientesCache = data.pendientes;
      renderPendientes();
      renderInicio();
      renderAnaliticas();
      const activos = pendientesCache.filter((p) => p.semaforo_color !== "gris").length;
      const rojos = pendientesCache.filter((p) => p.semaforo_color === "rojo").length;
      $("#pend-resumen").textContent = `${activos} pendientes · ${rojos} vencidos`;
      $("#badge-pendientes").hidden = rojos === 0;
    } catch (e) {
      if (!silencioso) mostrarToast(e.message);
    }
  }

  $("#btn-refrescar-pend").addEventListener("click", () => cargarPendientes());

  // ================================================================
  // EN VIVO
  // ================================================================
  function renderFilaAgenteVivo(a) {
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
  }

  function renderEstado(items) {
    const muteados = items.filter((a) => a.en_mute);
    const resto = items.filter((a) => !a.en_mute);
    $("#envivo-titulo-mute").hidden = muteados.length === 0;
    $("#lista-mute").innerHTML = muteados.map(renderFilaAgenteVivo).join("");
    $("#lista-agentes").innerHTML = resto.length
      ? resto.map(renderFilaAgenteVivo).join("")
      : '<div class="vacio">Sin agentes para mostrar.</div>';
  }

  async function cargarAgentes(silencioso) {
    try {
      const [estado, ags, camps] = await Promise.all([
        apiFetch("/estado"),
        apiFetch("/agentes"),
        apiFetch("/campanas").catch(() => ({ campanas: [] })),
      ]);
      estadoCache = estado.estado;
      renderEstado(estadoCache);
      agentesCache = ags.agentes;
      campanasCache = camps.campanas || [];
      renderInicio();
      renderAnaliticas();
      const conectados = estadoCache.filter((a) => a.conectado).length;
      $("#agentes-resumen").textContent = `${conectados} conectados de ${estadoCache.length}`;
    } catch (e) {
      if (!silencioso) mostrarToast(e.message);
    }
  }

  $("#btn-refrescar-agentes").addEventListener("click", () => cargarAgentes());

  // ================================================================
  // ANALITICAS
  // ================================================================
  const DIAS_CORTOS = ["Dom", "Lun", "Mar", "Mie", "Jue", "Vie", "Sab"];

  function fechaLocalYMD(d) {
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  // Cumplimiento de SLA de los ultimos 7 dias, calculado con datos reales
  // (no inventados): /api/pendientes ya trae toda la agenda, sin filtro de
  // fecha, asi que se puede agrupar por dia de "Fecha y hora del evento".
  // Un pendiente de un dia anterior que nunca se atendio queda "Vencido"
  // para siempre (ver clasificar_semaforo en el backend), asi que para
  // dias pasados "cumplido" = Status Atendido; para hoy, en cambio, la
  // mayoria todavia no vencio, asi que "cumplido" = no vencido todavia
  // (mismo criterio que el KPI de Inicio).
  function renderSlaSemanal() {
    const hoy = new Date();
    const dias = [];
    for (let i = 6; i >= 0; i--) {
      const d = new Date(hoy);
      d.setDate(hoy.getDate() - i);
      dias.push({ ymd: fechaLocalYMD(d), esHoy: i === 0, etiqueta: i === 0 ? "Hoy" : DIAS_CORTOS[d.getDay()] });
    }
    const porDia = dias.map((dia) => {
      const items = pendientesCache.filter((p) => (p.fecha_evento || "").slice(0, 10) === dia.ymd);
      if (!items.length) return { ...dia, pct: null };
      const cumplidos = dia.esHoy
        ? items.filter((p) => p.semaforo_color !== "rojo").length
        : items.filter((p) => p.semaforo_color === "gris").length;
      return { ...dia, pct: Math.round(100 * cumplidos / items.length) };
    });

    $("#an-sla-chart").innerHTML = `<span class="tgt-lbl">80%</span>` + porDia.map((d) => `
      <div class="col">
        <span class="val">${d.pct === null ? "–" : d.pct + "%"}</span>
        <div class="barra-sla ${d.esHoy ? "hoy" : ""}" style="height:${d.pct === null ? 4 : Math.max(4, d.pct)}%"></div>
        <span class="lbl">${d.etiqueta}</span>
      </div>`).join("");

    const conDatos = porDia.filter((d) => d.pct !== null);
    const hoyDato = porDia[porDia.length - 1];
    if (!conDatos.length || hoyDato.pct === null) {
      $("#an-sla-kpi").innerHTML = `<span class="big">–</span>`;
      return;
    }
    const otros = conDatos.filter((d) => !d.esHoy);
    const promedioOtros = otros.length ? otros.reduce((s, d) => s + d.pct, 0) / otros.length : null;
    let deltaHtml = "";
    if (promedioOtros !== null) {
      const delta = Math.round(hoyDato.pct - promedioOtros);
      const clase = delta >= 0 ? "up" : "down";
      const signo = delta >= 0 ? "+" : "";
      deltaHtml = `<span class="delta ${clase}">${signo}${delta} pts vs. promedio de la semana</span>`;
    }
    $("#an-sla-kpi").innerHTML = `<span class="big">${hoyDato.pct}%</span>${deltaHtml}`;
  }

  function renderAnaliticas() {
    renderSlaSemanal();
    const activos = pendientesCache.filter((p) => p.semaforo_color !== "gris");
    const total = pendientesCache.length || 1;
    const porEstado = { verde: 0, amarillo: 0, rojo: 0, gris: 0 };
    pendientesCache.forEach((p) => { porEstado[p.semaforo_color] = (porEstado[p.semaforo_color] || 0) + 1; });

    $("#an-stack").innerHTML = `
      <div style="background:var(--verde);width:${100 * porEstado.verde / total}%"></div>
      <div style="background:var(--amarillo);width:${100 * porEstado.amarillo / total}%"></div>
      <div style="background:var(--rojo);width:${100 * porEstado.rojo / total}%"></div>
      <div style="background:var(--gris);width:${100 * porEstado.gris / total}%"></div>`;
    $("#an-legend").innerHTML = [
      ["verde", "A tiempo", porEstado.verde], ["amarillo", "Por vencer", porEstado.amarillo],
      ["rojo", "Vencido", porEstado.rojo], ["gris", "Atendido", porEstado.gris],
    ].map(([color, txt, n]) => `
      <span class="legend-item"><span class="legend-dot" style="background:var(--${color})"></span>${txt} · ${n}</span>
    `).join("");

    // Ranking de agentes con mas vencidos ahora.
    const vencidosPorAgente = {};
    pendientesCache.filter((p) => p.semaforo_color === "rojo").forEach((p) => {
      const nombre = p.nombre_agente || p.usuario;
      vencidosPorAgente[nombre] = (vencidosPorAgente[nombre] || 0) + 1;
    });
    const ranking = Object.entries(vencidosPorAgente).sort((a, b) => b[1] - a[1]).slice(0, 5);
    const maxRank = ranking.length ? ranking[0][1] : 1;
    $("#an-ranking").innerHTML = ranking.length
      ? ranking.map(([nombre, n]) => `
          <div class="hbar-row">
            <span class="hbar-name">${escapeHtml(nombre)}</span>
            <div class="hbar-track"><div class="hbar-fill" style="width:${100 * n / maxRank}%;background:var(--rojo)"></div></div>
            <span class="hbar-val" style="color:var(--rojo)">${n}</span>
          </div>`).join("")
      : '<div class="vacio">Sin vencidos ahora.</div>';

    // Cumplimiento por campana (colores categoricos, distintos del
    // semaforo, para no confundir "identidad de campana" con "estado").
    const catColores = ["#2A78D6", "#4A3AA7", "#E87BA4", "#12704A", "#8AA898"];
    const campanaDeUsuario = {};
    agentesCache.forEach((a) => { campanaDeUsuario[a.usuario] = a.campana; });
    const porCampana = {};
    activos.forEach((p) => {
      const camp = campanaDeUsuario[p.usuario] || "Sin campana";
      porCampana[camp] = porCampana[camp] || { total: 0, vencidos: 0 };
      porCampana[camp].total++;
      if (p.semaforo_color === "rojo") porCampana[camp].vencidos++;
    });
    const camps = Object.keys(porCampana).sort();
    $("#an-campanas").innerHTML = camps.length
      ? camps.map((camp, i) => {
          const c = porCampana[camp];
          const pct = Math.round(100 * (c.total - c.vencidos) / c.total);
          return `
            <div class="hbar-row">
              <span class="hbar-name">${escapeHtml(camp)}</span>
              <div class="hbar-track"><div class="hbar-fill" style="width:${pct}%;background:${catColores[i % catColores.length]}"></div></div>
              <span class="hbar-val">${pct}%</span>
            </div>`;
        }).join("")
      : '<div class="vacio">Sin datos todavia.</div>';
  }

  // ================================================================
  // REASIGNAR
  // ================================================================
  let filaEnReasignacion = null;

  function abrirReasignar(fila) {
    filaEnReasignacion = fila;
    const item = pendientesCache.find((p) => String(p.fila) === String(fila));
    $("#reasignar-detalle").textContent = item
      ? `${item.titulo || item.tipo} · actualmente: ${item.nombre_agente}` : "";
    const sel = $("#sel-nuevo-agente");
    sel.innerHTML = agentesCache.map((a) =>
      `<option value="${escapeHtml(a.usuario)}">${escapeHtml(a.nombre)} (${escapeHtml(a.campana)})</option>`
    ).join("");
    $("#reasignar-error").hidden = true;
    $("#modal-reasignar").hidden = false;
  }

  $("#btn-cancelar-reasignar").addEventListener("click", () => { $("#modal-reasignar").hidden = true; });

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

  // ================================================================
  // SEGUIMIENTO (drill-in con hilo de comentarios)
  // ================================================================
  let filaEnSeguimiento = null;

  async function abrirSeguimiento(fila) {
    filaEnSeguimiento = fila;
    const item = pendientesCache.find((p) => String(p.fila) === String(fila));
    $("#seg-subtitulo").textContent = item ? `#${fila} · ${item.nombre_agente}` : `#${fila}`;
    $("#seg-card-pendiente").innerHTML = item ? renderCardPendiente(item) : "";
    conectarAccionesCards($("#seg-card-pendiente"));
    $("#seg-hilo").innerHTML = '<div class="vacio">Cargando...</div>';
    $("#pantalla-panel").hidden = true;
    $("#pantalla-seguimiento").hidden = false;
    await cargarSeguimiento();
  }

  $("#btn-volver-seguimiento").addEventListener("click", () => {
    $("#pantalla-seguimiento").hidden = true;
    $("#pantalla-panel").hidden = false;
  });

  async function cargarSeguimiento() {
    try {
      const data = await apiFetch("/seguimiento?fila=" + encodeURIComponent(filaEnSeguimiento));
      const items = data.seguimiento;
      $("#seg-hilo").innerHTML = items.length ? items.map((m) => {
        const mio = sesion && m.usuario === sesion.usuario;
        return `
          <div class="mensaje-seg ${mio ? "mio" : ""}">
            <div class="burbuja">
              <div class="quien">${mio ? "Vos" : escapeHtml(m.nombre_agente || m.usuario)}</div>
              ${escapeHtml(m.comentario)}
              <div class="cuando">${escapeHtml(m.fecha_hora)}</div>
            </div>
          </div>`;
      }).join("") : '<div class="vacio">Sin comentarios todavia.</div>';
    } catch (e) {
      mostrarToast(e.message);
    }
  }

  $("#seg-enviar").addEventListener("click", async () => {
    const input = $("#seg-input");
    const texto = input.value.trim();
    if (!texto) return;
    input.disabled = true;
    try {
      await apiFetch("/seguimiento", {
        method: "POST",
        body: JSON.stringify({ fila: filaEnSeguimiento, comentario: texto }),
      });
      input.value = "";
      await cargarSeguimiento();
    } catch (e) {
      mostrarToast(e.message);
    } finally {
      input.disabled = false;
      input.focus();
    }
  });
  $("#seg-input").addEventListener("keydown", (evt) => {
    if (evt.key === "Enter") $("#seg-enviar").click();
  });

  // ================================================================
  // MAS: gestion de agentes / campanas / config remota
  // ================================================================
  function cerrarModal(id) { $("#" + id).hidden = true; }
  document.querySelectorAll("[data-cerrar-modal]").forEach((btn) => {
    btn.addEventListener("click", () => cerrarModal(btn.dataset.cerrarModal));
  });

  // ---- Agentes ----
  $("#btn-gestionar-agentes").addEventListener("click", async () => {
    $("#form-nuevo-agente").hidden = true;
    $("#modal-agentes").hidden = false;
    await cargarGestionAgentes();
  });

  let gestionAgentesCache = [];

  async function cargarGestionAgentes() {
    const cont = $("#lista-gestion-agentes");
    cont.innerHTML = '<div class="vacio">Cargando...</div>';
    try {
      const data = await apiFetch("/gestion/agentes");
      gestionAgentesCache = data.agentes;
      cont.innerHTML = data.agentes.length ? data.agentes.map((a) => `
        <div class="item-gestion">
          <div>
            <div class="nombre">${escapeHtml(a.nombre)}</div>
            <div class="meta">${escapeHtml(a.usuario)} · ${escapeHtml(a.campana)}</div>
          </div>
          <div style="display:flex;align-items:center;gap:8px">
            <span class="card-badge color-verde">${escapeHtml(a.rol)}</span>
            <button class="btn-reasignar" data-editar-agente="${escapeHtml(a.usuario)}">Editar</button>
          </div>
        </div>`).join("") : '<div class="vacio">Sin agentes todavia.</div>';
      cont.querySelectorAll("[data-editar-agente]").forEach((btn) => {
        btn.addEventListener("click", () => abrirEditarAgente(btn.dataset.editarAgente));
      });
    } catch (e) {
      cont.innerHTML = "";
      mostrarToast(e.message);
    }
  }

  function abrirEditarAgente(usuario) {
    const a = gestionAgentesCache.find((x) => x.usuario === usuario);
    if (!a) return;
    $("#ea-usuario").textContent = `Usuario: ${a.usuario} (no se puede cambiar)`;
    $("#ea-nombre").value = a.nombre;
    $("#ea-rol").value = a.rol;
    const sel = $("#ea-campana");
    sel.innerHTML = campanasCache.map((c) =>
      `<option value="${escapeHtml(c)}" ${c === a.campana ? "selected" : ""}>${escapeHtml(c)}</option>`
    ).join("") || `<option value="${escapeHtml(a.campana)}">${escapeHtml(a.campana)}</option>`;
    $("#ea-error").hidden = true;
    $("#modal-editar-agente").dataset.usuario = usuario;
    $("#modal-editar-agente").hidden = false;
  }

  $("#btn-cancelar-editar-agente").addEventListener("click", () => { $("#modal-editar-agente").hidden = true; });

  $("#btn-guardar-editar-agente").addEventListener("click", async () => {
    const usuario = $("#modal-editar-agente").dataset.usuario;
    const err = $("#ea-error");
    err.hidden = true;
    try {
      await apiFetch("/gestion/agentes/" + encodeURIComponent(usuario), {
        method: "PATCH",
        body: JSON.stringify({
          nombre: $("#ea-nombre").value.trim(),
          campana: $("#ea-campana").value,
          rol: $("#ea-rol").value,
        }),
      });
      $("#modal-editar-agente").hidden = true;
      mostrarToast("Agente actualizado.");
      await cargarGestionAgentes();
      cargarAgentes(true);
    } catch (e) {
      err.textContent = e.message;
      err.hidden = false;
    }
  });

  $("#btn-mostrar-form-agente").addEventListener("click", async () => {
    const form = $("#form-nuevo-agente");
    form.hidden = !form.hidden;
    if (!form.hidden) {
      const sel = $("#ag-campana");
      sel.innerHTML = campanasCache.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("")
        || '<option value="">(sin campanas cargadas)</option>';
    }
  });
  $("#btn-cancelar-agente").addEventListener("click", () => { $("#form-nuevo-agente").hidden = true; });

  $("#form-nuevo-agente").addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const err = $("#ag-error");
    err.hidden = true;
    try {
      await apiFetch("/gestion/agentes", {
        method: "POST",
        body: JSON.stringify({
          usuario: $("#ag-usuario").value.trim(),
          nombre: $("#ag-nombre").value.trim(),
          campana: $("#ag-campana").value,
          rol: $("#ag-rol").value,
          password: $("#ag-password").value,
        }),
      });
      $("#form-nuevo-agente").reset();
      $("#form-nuevo-agente").hidden = true;
      mostrarToast("Agente creado.");
      await cargarGestionAgentes();
      cargarAgentes(true);
    } catch (e) {
      err.textContent = e.message;
      err.hidden = false;
    }
  });

  // ---- Campanas ----
  $("#btn-gestionar-campanas").addEventListener("click", async () => {
    $("#modal-campanas").hidden = false;
    await cargarGestionCampanas();
  });

  async function cargarGestionCampanas() {
    const cont = $("#lista-campanas");
    cont.innerHTML = '<div class="vacio">Cargando...</div>';
    try {
      const data = await apiFetch("/campanas");
      campanasCache = data.campanas;
      cont.innerHTML = data.campanas.length
        ? data.campanas.map((c) => `<div class="item-gestion"><div class="nombre">${escapeHtml(c)}</div></div>`).join("")
        : '<div class="vacio">Sin campanas todavia.</div>';
    } catch (e) {
      cont.innerHTML = "";
      mostrarToast(e.message);
    }
  }

  $("#form-nueva-campana").addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const err = $("#camp-error");
    err.hidden = true;
    try {
      await apiFetch("/campanas", {
        method: "POST",
        body: JSON.stringify({ nombre: $("#camp-nombre").value.trim() }),
      });
      $("#camp-nombre").value = "";
      mostrarToast("Campana agregada.");
      await cargarGestionCampanas();
    } catch (e) {
      err.textContent = e.message;
      err.hidden = false;
    }
  });

  // ---- Config remota ----
  // Campos numericos y de texto de config remota: se envian solo los que
  // el admin complete (vacio = "no cambiar"), igual que hace escritorio
  // con un diccionario parcial (ver enviar_config_remota).
  const CR_CAMPOS_NUMERICOS = [
    "semaforo_verde_min", "semaforo_amarillo_min",
    "primera_alerta_seg", "tiempo_critico_seg", "loop_alerta_critica_seg", "tiempo_espera_inicio_conteo",
    "mute_primera_alerta_seg", "mute_tiempo_critico_seg", "mute_loop_alerta_critica_seg",
    "umbral_silencio", "umbral_silencio_cliente",
  ];
  const CR_CAMPOS_BOOLEANOS = [
    "usar_deteccion_audifono", "popup_activado", "sonido_activado", "vibracion_activada", "autoarranque",
  ];
  const CR_CAMPOS_TEXTO = ["proceso_monitoreado", "url_permitida"];

  function limpiarFormularioConfigRemota() {
    [...CR_CAMPOS_NUMERICOS, ...CR_CAMPOS_TEXTO].forEach((campo) => { $("#cr-" + campo).value = ""; });
    CR_CAMPOS_BOOLEANOS.forEach((campo) => { $("#cr-" + campo).value = ""; });
  }

  $("#btn-config-remota").addEventListener("click", () => {
    const sel = $("#cr-agente");
    sel.innerHTML = agentesCache.map((a) =>
      `<option value="${escapeHtml(a.usuario)}">${escapeHtml(a.nombre)} (${escapeHtml(a.campana)})</option>`
    ).join("") || '<option value="">(sin agentes)</option>';
    limpiarFormularioConfigRemota();
    $("#cr-error").hidden = true;
    $("#modal-config-remota").hidden = false;
  });
  $("#btn-cancelar-cr").addEventListener("click", () => { $("#modal-config-remota").hidden = true; });

  $("#btn-enviar-cr").addEventListener("click", async () => {
    const usuario = $("#cr-agente").value;
    const err = $("#cr-error");
    err.hidden = true;
    if (!usuario) return;
    const config = {};
    CR_CAMPOS_NUMERICOS.forEach((campo) => {
      const val = $("#cr-" + campo).value;
      if (val !== "") config[campo] = Number(val);
    });
    CR_CAMPOS_BOOLEANOS.forEach((campo) => {
      const val = $("#cr-" + campo).value;
      if (val !== "") config[campo] = val === "true";
    });
    CR_CAMPOS_TEXTO.forEach((campo) => {
      const val = $("#cr-" + campo).value.trim();
      if (val !== "") config[campo] = val;
    });
    if (!Object.keys(config).length) {
      err.textContent = "Completa al menos un campo para enviar.";
      err.hidden = false;
      return;
    }
    try {
      await apiFetch("/gestion/config-remota", {
        method: "POST",
        body: JSON.stringify({ usuario, config }),
      });
      $("#modal-config-remota").hidden = true;
      mostrarToast("Configuracion enviada.");
    } catch (e) {
      err.textContent = e.message;
      err.hidden = false;
    }
  });

  // ================================================================
  // NOTIFICACIONES PUSH
  // ================================================================
  function urlBase64ToUint8Array(base64url) {
    const pad = "=".repeat((4 - (base64url.length % 4)) % 4);
    const base64 = (base64url + pad).replace(/-/g, "+").replace(/_/g, "/");
    const raw = atob(base64);
    return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
  }

  function pushSoportado() {
    return "serviceWorker" in navigator && "PushManager" in window && window.isSecureContext;
  }

  async function suscripcionActual() {
    if (!pushSoportado()) return null;
    const reg = await navigator.serviceWorker.ready;
    return reg.pushManager.getSubscription();
  }

  async function actualizarEstadoPush() {
    let texto;
    if (!pushSoportado()) {
      texto = "No disponible en este navegador";
    } else if (Notification.permission === "denied") {
      texto = "Bloqueadas (revisa los permisos del sitio)";
    } else {
      const sub = await suscripcionActual().catch(() => null);
      texto = sub ? "Activadas en este dispositivo (toca para desactivar)" : "Desactivadas (toca para activar)";
    }
    ["#push-estado", "#push-estado-agente"].forEach((id) => { const el = $(id); if (el) el.textContent = texto; });
  }

  async function alternarPush() {
    if (!pushSoportado()) {
      mostrarToast("Este navegador no soporta notificaciones push.");
      return;
    }
    try {
      const sub = await suscripcionActual();
      if (sub) {
        await apiFetch("/push/desuscribir", { method: "POST", body: JSON.stringify({ endpoint: sub.endpoint }) });
        await sub.unsubscribe();
        mostrarToast("Notificaciones desactivadas.");
      } else {
        const permiso = await Notification.requestPermission();
        if (permiso !== "granted") {
          mostrarToast("No se dieron permisos de notificacion.");
          return;
        }
        const { publicKey } = await apiFetch("/push/public-key");
        const reg = await navigator.serviceWorker.ready;
        const nuevaSub = await reg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: urlBase64ToUint8Array(publicKey),
        });
        await apiFetch("/push/suscribir", { method: "POST", body: JSON.stringify({ suscripcion: nuevaSub.toJSON() }) });
        mostrarToast("Notificaciones activadas en este dispositivo.");
      }
    } catch (e) {
      mostrarToast(e.message || "No se pudo cambiar el estado de las notificaciones.");
    }
    actualizarEstadoPush();
  }
  $("#btn-push-toggle").addEventListener("click", alternarPush);
  $("#btn-push-agente").addEventListener("click", alternarPush);

  $("#btn-verificar-push").addEventListener("click", async () => {
    try {
      const data = await apiFetch("/push/verificar", { method: "POST" });
      mostrarToast(`Listo: ${data.avisos_enviados} aviso(s) enviados.`);
    } catch (e) {
      mostrarToast(e.message);
    }
  });

  // ---------- Guia de instalacion ----------
  $("#btn-como-instalar").addEventListener("click", () => { $("#modal-instalar").hidden = false; });
  $("#btn-como-instalar-agente").addEventListener("click", () => { $("#modal-instalar").hidden = false; });
  document.querySelectorAll('[data-plataforma]').forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll('[data-plataforma]').forEach((c) => c.classList.remove("on"));
      chip.classList.add("on");
      $("#guia-android").hidden = chip.dataset.plataforma !== "android";
      $("#guia-ios").hidden = chip.dataset.plataforma !== "ios";
    });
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
