"use strict";
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const estado = { nav: { abierto: false, sesion: false }, navPoll: null, salud: null, categorias: [], catPorId: {}, cursosTodos: null, resultados: [], macros: [], acciones: [], accion: null, preview: null, poll: null };

/* ---------- Catálogo visual de acciones ---------- */
const ICONOS = {
  calendario: '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
  candado: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 7.5-2"/>',
  candados: '<rect x="4" y="11" width="11" height="9" rx="2"/><path d="M6.5 11V8.5a3 3 0 0 1 5.6-1.5M18 8v12M21 11l-3-3-3 3"/>',
  mosaico: '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
  ojo: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="3"/>',
  reloj: '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4M12 13v3l2 1.5"/>',
  lupa: '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
  lapiz: '<path d="M4 20h4L19 9l-4-4L4 16v4Z"/><path d="m13.5 6.5 4 4"/>',
  ajustes: '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
  persona: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20a7 7 0 0 1 14 0"/>',
  grupo: '<circle cx="9" cy="8.5" r="3"/><circle cx="17" cy="9.5" r="2.5"/><path d="M3.5 19a5.5 5.5 0 0 1 11 0M15 14.2a4.5 4.5 0 0 1 5.5 4.8"/>',
  escudo: '<path d="M12 3.5 5 6v5.5c0 4.3 3 7.4 7 9 4-1.6 7-4.7 7-9V6Z"/><path d="M12 9v4l2 1.5"/>',
  copia: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
  subir: '<path d="M12 15V4"/><path d="m7.5 8.5 4.5-4.5 4.5 4.5"/><path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',
  encuesta: '<rect x="5" y="3.5" width="14" height="17" rx="2"/><path d="M9 8h6M9 12h6M9 16h3"/><path d="M14.5 16.5 16 18l3-3.5"/>',
  carpeta: '<path d="M3.5 7a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2Z"/><path d="M10 13.5h6M13.5 11l2.5 2.5-2.5 2.5"/>',
};
const META = {
  fechas: { grupo: "Fechas", titulo: "Cambiar fechas del curso", icono: "calendario",
    desc: "Fija nuevas fechas de inicio y fin, o corre todas las fechas una cantidad de días. Con el plugin también se mueven las fechas de tareas, cuestionarios y demás actividades." },
  fechas_evaluaciones: { grupo: "Fechas", titulo: "Mover fechas de evaluaciones", icono: "reloj",
    desc: "Corre N días las fechas de tareas, cuestionarios, foros y demás actividades, conservando la hora. Usa el calendario de Moodle, así que no necesita el plugin." },
  regularizacion: { grupo: "Regularización", titulo: "Regularización de actividades", icono: "escudo",
    desc: "Tareas: desactiva «Fecha límite» y «Recordarme calificar en» (quedan solo «Permitir entregas desde» y «Fecha de entrega»). Foros: desactiva «Fecha de entrega» y «Fecha límite». En tareas, cuestionarios y foros quita las restricciones de acceso por fecha; las de finalización de actividad y las demás quedan tal cual." },
  calendarizar_encuestas: { grupo: "Fechas", titulo: "Calendarizar encuestas", icono: "encuesta",
    desc: "Fija en «Disponibilidad» de las encuestas las fechas «Permitir respuestas a partir de» y «Permitir respuestas hasta». Puedes poner una fecha, desactivarla o no tocarla." },
  importar_actividad: { grupo: "Organización", titulo: "Importar evaluación desde el aula normal", icono: "copia",
    desc: "Para cada aula RAP (ej.: ESP175RAP) importa desde su aula normal (ESP175) la evaluación cuyo nombre contenga un texto, por ejemplo la recuperativa. Luego la renombra, le copia la descripción de la actividad plantilla del aula RAP, la deja en su mismo mosaico y elimina la plantilla." },
  subir_semanales: { grupo: "Organización", titulo: "Subir recursos semanales SharePoint (bimestrales)", icono: "subir",
    desc: "Para las aulas bimestrales (ej.: ESP07 en Maestros 2025) sube, semana a semana desde «05 Recursos aula final» de SharePoint: la lección semanal (PDF), la aplicación interactiva (SCORM, página con imagen o URL de Vimeo), el material complementario (URLs del Word) y las evaluaciones (Excel → banco de preguntas → cuestionario). Cada recurso con su código como marca. Lo que el aula ya tiene no se toca." },
  subir_materiales: { grupo: "Organización", titulo: "Subir material de estudio SharePoint (RAP)", icono: "subir",
    desc: "Para cada aula RAP (ej.: ESP01RAP) busca ESP01RAP.zip y ESP01RAP.pdf en las carpetas de SharePoint sincronizadas y los deja en el mosaico «Materiales de estudio»: el SCORM como «Material de estudio» y el PDF con el título de su primera página, oculto para estudiantes. Ambos con la marca del aula. Al final descarga el informe con lo que faltaba." },
  clonar_maestro: { grupo: "Organización", titulo: "Clonar un maestro en las aulas", icono: "copia",
    desc: "Importa el contenido de un curso maestro (plantilla) en las aulas seleccionadas, para dejarlas con su misma estructura de mosaicos y actividades." },
  excepcion_cuestionario: { grupo: "Fechas", titulo: "Más plazo en cuestionarios para un grupo", icono: "escudo",
    desc: "Crea una excepción por grupo en los cuestionarios: el grupo elegido tendrá N días más que el cierre general. Se busca el grupo por su nombre en cada curso." },
  prorroga_tareas: { grupo: "Fechas", titulo: "Prórroga de tareas para un grupo", icono: "reloj",
    desc: "Da a cada integrante del grupo N días más que la fecha de entrega de las tareas. Nunca acorta una prórroga que ya sea mayor." },
  informe_restricciones: { grupo: "Restricciones de acceso", titulo: "Informe de restricciones", icono: "lupa", lectura: true,
    desc: "Lista las actividades y secciones que tienen restricciones de acceso, curso por curso. No modifica nada y se puede descargar en CSV." },
  visibilidad_actividades: { grupo: "Actividades", titulo: "Ocultar o mostrar actividades", icono: "ojo",
    desc: "Oculta o muestra las actividades cuyo nombre contenga un texto o que sean de cierto tipo. Por ejemplo, ocultar todos los cuestionarios «OLD»." },
  renombrar: { grupo: "Organización", titulo: "Renombrar cursos", icono: "lapiz",
    desc: "Busca y reemplaza un texto en el nombre y el nombre corto de los cursos. Por ejemplo, cambiar «2025» por «2026»." },
  configuracion_cursos: { grupo: "Organización", titulo: "Configuración de cursos", icono: "ajustes",
    desc: "Cambia ajustes generales de los cursos. Solo se modifica lo que elijas; el resto queda como está." },
  matricula: { grupo: "Personas y grupos", titulo: "Matricular o desmatricular", icono: "persona",
    desc: "Matricula a una persona con el rol que elijas en todos los cursos seleccionados, o la desmatricula." },
  crear_grupos: { grupo: "Personas y grupos", titulo: "Crear grupos", icono: "grupo",
    desc: "Crea los mismos grupos en todos los cursos seleccionados. Los que ya existen con ese nombre se omiten." },
  restricciones_fecha: { grupo: "Restricciones de acceso", titulo: "Quitar restricciones por fecha", icono: "candado",
    desc: "Elimina las condiciones de fecha de todas las actividades, recursos y secciones. Las demás condiciones (grupo, calificación, finalización) se conservan." },
  restricciones_todas: { grupo: "Restricciones de acceso", titulo: "Quitar todas las restricciones", icono: "candados",
    desc: "Deja todas las actividades, recursos y secciones sin ninguna restricción de acceso, sea del tipo que sea." },
  formato_tema: { grupo: "Apariencia", titulo: "Mosaicos y Boost Union", icono: "mosaico",
    desc: "Pasa los cursos al formato Mosaicos y fuerza el tema Boost Union. Puedes cambiar ambos valores." },
  visibilidad: { grupo: "Organización", titulo: "Mostrar u ocultar cursos", icono: "ojo",
    desc: "Cambia la visibilidad de los cursos para los estudiantes. El contenido no se toca." },
  mover_categoria: { grupo: "Organización", titulo: "Mover a otra categoría", icono: "carpeta",
    desc: "Traslada los cursos a la categoría que elijas. Matrículas y contenido quedan igual." },
};
const icono = (n) => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONOS[n] || ""}</svg>`;
const MODULOS = { assign: "Tareas", quiz: "Cuestionarios", forum: "Foros", lesson: "Lecciones", workshop: "Talleres", choice: "Consultas", feedback: "Encuestas", data: "Bases de datos", scorm: "SCORM" };
const MODULOS_TODOS = { ...MODULOS, page: "Páginas", resource: "Archivos", url: "URLs", folder: "Carpetas", label: "Áreas de texto", book: "Libros", h5pactivity: "H5P", hvp: "H5P interactivo", zoom: "Zoom", attendance: "Asistencia", customcert: "Certificados" };
const ROLES = { 5: "Estudiante", 3: "Profesor", 4: "Profesor sin edición", 1: "Gestor" };
const MODO_GRUPO = { 0: "Sin grupos", 1: "Grupos separados", 2: "Grupos visibles" };
const siNo = (v) => (v ? "sí" : "no");
const selCambio = (id, opciones) => `<select id="${id}"><option value="">No cambiar</option>${opciones.map(([v, t]) => `<option value="${v}">${t}</option>`).join("")}</select>`;
const NOMBRE_FORMATO = { topics: "Temas", weeks: "Semanal", tiles: "Mosaicos", onetopic: "Pestañas", grid: "Rejilla", buttons: "Botones", remuiformat: "Edwiser", social: "Social", singleactivity: "Actividad única" };

/* ---------- Utilidades ---------- */
async function api(url, opts = {}) {
  const o = { headers: { "Content-Type": "application/json" }, ...opts };
  if (o.body && typeof o.body !== "string") o.body = JSON.stringify(o.body);
  const r = await fetch(url, o);
  if (!r.ok) {
    let det = r.statusText;
    try {
      const j = await r.json();
      det = typeof j.detail === "string" ? j.detail
        : Array.isArray(j.detail) ? j.detail.map((d) => d.msg || JSON.stringify(d)).join("\n") : JSON.stringify(j.detail);
    } catch (_) { /* respuesta sin JSON */ }
    throw new Error(det);
  }
  return r.status === 204 ? null : r.json();
}
function avisar(texto, tipo = "ok") {
  const el = document.createElement("div");
  el.className = "aviso " + tipo;
  el.textContent = texto;
  $("#avisos").append(el);
  setTimeout(() => el.remove(), tipo === "error" ? 9000 : 4500);
}
async function seguro(fn) { try { return await fn(); } catch (e) { avisar(e.message || String(e), "error"); } }
const fmtFecha = (t) => (t ? new Date(t * 1000).toLocaleDateString("es-CL") : "Sin fecha");
const pl = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
const etiqueta = (txt, color = "") => `<span class="etiqueta ${color}">${esc(txt)}</span>`;

function dialogo({ titulo, texto, valor = null, tipo = "text", ok = "Aceptar", peligro = false }) {
  return new Promise((resolve) => {
    const m = $("#modal"), inp = $("#modal-input");
    $("#modal-titulo").textContent = titulo;
    $("#modal-texto").textContent = texto || "";
    inp.hidden = valor === null; inp.type = tipo; inp.value = valor ?? "";
    $("#modal-ok").textContent = ok;
    $("#modal-ok").className = "btn" + (peligro ? " peligro" : "");
    const cerrar = (res) => { m.close(); resolve(res); };
    $("#modal-cancelar").onclick = () => cerrar(null);
    m.oncancel = (e) => { e.preventDefault(); cerrar(null); };
    $("#modal-form").onsubmit = (e) => { e.preventDefault(); cerrar(valor === null ? true : inp.value.trim()); };
    m.showModal();
    if (valor !== null) inp.focus();
  });
}

/* ---------- Navegación ---------- */
function irA(tab) {
  $$(".menu-item").forEach((x) => x.classList.toggle("activa", x.dataset.tab === tab));
  ["cursos", "acciones", "historial"].forEach((t) => ($("#tab-" + t).hidden = t !== tab));
  if (tab === "acciones") cargarAcciones();
  if (tab === "historial") cargarHistorial();
}
$$(".menu-item").forEach((b) => b.addEventListener("click", () => irA(b.dataset.tab)));

/* ---------- Conexión ---------- */
async function cargarSalud() {
  const el = $("#estado-conexion");
  try {
    const s = (estado.salud = await api("/api/salud"));
    el.className = "conexion ok";
    $("#nombre-sitio").textContent = s.sitio;
    el.querySelector("strong").textContent = "Conectado a " + s.sitio;
    el.querySelector("small").innerHTML = `${esc(s.usuario)}<br>Moodle ${esc(s.release.split(" ")[0])}<br>` +
      (s.plugin_disponible ? "Plugin masivo instalado" : '<span class="plugin-no">Plugin masivo no instalado</span>');
  } catch (e) {
    el.className = "conexion mal";
    el.querySelector("strong").textContent = "Sin conexión con Moodle";
    el.querySelector("small").textContent = e.message;
  }
}

/* ---------- Navegador (sesión de Moodle para lo que la API no permite) ---------- */
function pintarNavegador() {
  const n = estado.nav, card = $("#nav-card"), b = $("#btn-nav");
  card.className = "navegador-card" + (n.sesion ? " ok" : n.ventana ? " espera" : "");
  $("#nav-titulo").textContent = n.sesion ? "Sesión web conectada" : n.ventana ? "Esperando inicio de sesión" : "Sesión web sin conectar";
  $("#nav-texto").textContent = n.sesion ? "Las restricciones de acceso se guardan en segundo plano, sin ventana."
    : n.ventana ? "En la ventana de Chrome, entra a Moodle con tu usuario y el código del correo. Se cerrará sola."
    : n.error ? "No se pudo abrir Chrome: " + n.error
    : n.abierto ? "La sesión caducó. Vuelve a conectar."
    : "Necesaria para las acciones marcadas «Requiere conectar el navegador».";
  b.textContent = n.sesion ? "Desconectar" : n.ventana ? "Esperando…" : "Conectar";
  b.disabled = !!n.ventana && !n.sesion;
}
async function cargarNavegador() {
  try { estado.nav = await api("/api/navegador/estado"); } catch (_) { estado.nav = { abierto: false, sesion: false }; }
  pintarNavegador();
  if (!$("#tab-acciones").hidden) cargarAcciones();
  const esperar = estado.nav.ventana && !estado.nav.sesion;
  if (esperar && !estado.navPoll) estado.navPoll = setInterval(cargarNavegador, 3000);
  if (!esperar && estado.navPoll) { clearInterval(estado.navPoll); estado.navPoll = null; }
}
$("#btn-nav").addEventListener("click", () => seguro(async () => {
  if (estado.nav.sesion) {
    if (!(await dialogo({ titulo: "Desconectar sesión web", texto: "Se cerrará la sesión de Moodle que usa el dashboard. Tu sesión en otros navegadores no se ve afectada.", ok: "Desconectar" }))) return;
    await api("/api/navegador/cerrar", { method: "POST" });
    avisar("Sesión web cerrada.");
  } else {
    $("#btn-nav").disabled = true;
    await api("/api/navegador/abrir", { method: "POST" });
    avisar("Se abrió Chrome. Inicia sesión en Moodle con tu usuario y el código del correo; la ventana se cerrará sola.");
  }
  setTimeout(cargarNavegador, 1500);
}));

/* ---------- Categorías ---------- */
function rutaCategoria(id) {
  const partes = []; let c = estado.catPorId[id];
  while (c) { partes.unshift(c.name); c = estado.catPorId[c.parent]; }
  return partes.join(" / ") || `Categoría ${id}`;
}
function categoriasOrdenadas() {
  const por = {};
  estado.categorias.forEach((c) => (por[c.parent] ??= []).push(c));
  const out = [];
  (function rec(parent, nivel) {
    (por[parent] || []).sort((a, b) => a.name.localeCompare(b.name)).forEach((c) => { out.push({ c, nivel }); rec(c.id, nivel + 1); });
  })(0, 0);
  return out;
}
function pintarCategorias() {
  estado.catPorId = Object.fromEntries(estado.categorias.map((c) => [c.id, c]));
  const lista = categoriasOrdenadas();
  const sangria = (n) => "   ".repeat(n);
  $("#f-categorias").innerHTML = lista.map(({ c, nivel }) => `<option value="${c.id}" data-ruta="${esc(rutaCategoria(c.id).toLowerCase())}">${sangria(nivel)}${esc(c.name)}</option>`).join("");
  const opts = lista.map(({ c, nivel }) => `<option value="${c.id}">${sangria(nivel)}${esc(c.name)}</option>`).join("");
  $("#sel-categoria").innerHTML = opts;
}
$("#f-cat-buscar").addEventListener("input", (e) => {
  const q = e.target.value.trim().toLowerCase();
  $$("#f-categorias option").forEach((o) => (o.hidden = q && !o.dataset.ruta.includes(q)));
});

/* ---------- Filtro y resultados ---------- */
const seleccionados = (id) => [...$(id).selectedOptions].map((o) => o.value);
function leerFiltro() {
  return {
    categorias: seleccionados("#f-categorias").map(Number), incluir_subcategorias: $("#f-subcat").checked,
    nombre_contiene: $("#f-texto").value.trim() || null, nombre_regex: $("#f-regex").value.trim() || null,
    inicio_desde: $("#f-ini-d").value || null, inicio_hasta: $("#f-ini-h").value || null,
    fin_desde: $("#f-fin-d").value || null, fin_hasta: $("#f-fin-h").value || null,
    formatos: seleccionados("#f-formatos"), visible: $("#f-visible").value === "" ? null : $("#f-visible").value === "true",
    incluir_ids: $("#f-incluir").value.split(",").map((x) => parseInt(x)).filter((x) => !isNaN(x)),
  };
}
function cargarFiltro(f) {
  $$("#f-categorias option").forEach((o) => (o.selected = f.categorias.includes(+o.value)));
  $("#f-subcat").checked = f.incluir_subcategorias;
  $("#f-texto").value = f.nombre_contiene || ""; $("#f-regex").value = f.nombre_regex || "";
  $("#f-ini-d").value = f.inicio_desde || ""; $("#f-ini-h").value = f.inicio_hasta || "";
  $("#f-fin-d").value = f.fin_desde || ""; $("#f-fin-h").value = f.fin_hasta || "";
  $$("#f-formatos option").forEach((o) => (o.selected = f.formatos.includes(o.value)));
  $("#f-visible").value = f.visible === null ? "" : String(f.visible);
  $("#f-incluir").value = (f.incluir_ids || []).join(", ");
}
function pintarCursos(lista) {
  estado.resultados = lista;
  $("#contador").textContent = lista.length === 1 ? "1 curso" : `${lista.length} cursos`;
  $("#tabla-cursos tbody").innerHTML = lista.length ? lista.map((c) => `<tr>
    <td><input type="checkbox" class="chk-curso" data-id="${c.id}" checked aria-label="Marcar ${esc(c.fullname)}"></td>
    <td class="id">${c.id}</td>
    <td><span class="curso-nombre">${esc(c.fullname)}</span><span class="curso-corto">${esc(c.shortname)} en ${esc(rutaCategoria(c.categoryid))}</span></td>
    <td>${esc(NOMBRE_FORMATO[c.format] || c.format)}</td><td class="fecha">${fmtFecha(c.startdate)}</td><td class="fecha">${fmtFecha(c.enddate)}</td>
    <td>${c.visible ? etiqueta("Visible", "verde") : etiqueta("Oculto")}</td></tr>`).join("")
    : '<tr class="vacio"><td colspan="7">Ningún curso coincide con el filtro. Prueba con menos condiciones.</td></tr>';
  $("#chk-todos").checked = true;
}
const tildados = () => $$(".chk-curso:checked").map((x) => +x.dataset.id);
$("#chk-todos").addEventListener("change", (e) => $$(".chk-curso").forEach((x) => (x.checked = e.target.checked)));
$("#form-filtro").addEventListener("submit", (e) => { e.preventDefault(); seguro(async () => pintarCursos(await api("/api/cursos/filtrar", { method: "POST", body: leerFiltro() }))); });
$("#btn-limpiar").addEventListener("click", () => { $("#form-filtro").reset(); $("#f-cat-buscar").dispatchEvent(new Event("input")); });
$("#btn-refrescar").addEventListener("click", () => seguro(async () => {
  await api("/api/cursos?refrescar=true"); estado.cursosTodos = null;
  estado.categorias = await api("/api/categorias?refrescar=true"); pintarCategorias();
  avisar("Cursos y categorías recargados desde Moodle.");
}));

/* ---------- Macros ---------- */
$("#btn-guardar-macro").addEventListener("click", () => seguro(async () => {
  const nombre = await dialogo({ titulo: "Guardar como macro", texto: "Ponle un nombre que te ayude a reconocer este filtro.", valor: "", ok: "Guardar macro" });
  if (!nombre) return;
  await api("/api/macros", { method: "POST", body: { nombre, descripcion: "", filtro: leerFiltro() } });
  await cargarMacros(); avisar(`Macro «${nombre}» guardada.`);
}));
async function cargarMacros() {
  const ms = (estado.macros = await api("/api/macros"));
  $("#lista-macros").innerHTML = ms.length ? ms.map((m) => `<span class="macro">
      <button class="macro-nombre" data-id="${m.id}" title="Aplicar este filtro">${esc(m.nombre)}</button>
      <button data-a="editar" data-id="${m.id}" title="Reemplazar con el filtro actual">Actualizar</button>
      <button data-a="borrar" data-id="${m.id}" title="Borrar macro">Borrar</button></span>`).join("")
    : '<span class="vacio">Todavía no hay macros. Arma un filtro y guárdalo con «Guardar como macro».</span>';
  $("#sel-macro").innerHTML = ms.map((m) => `<option value="${m.id}">${esc(m.nombre)}</option>`).join("");
}
$("#lista-macros").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  const m = estado.macros.find((x) => x.id === +b.dataset.id);
  seguro(async () => {
    if (!b.dataset.a) { cargarFiltro(m.filtro); pintarCursos(await api(`/api/macros/${m.id}/aplicar`, { method: "POST" })); }
    else if (b.dataset.a === "editar") {
      const nombre = await dialogo({ titulo: "Actualizar macro", texto: "La macro se reemplaza con el filtro que tienes ahora en pantalla.", valor: m.nombre, ok: "Actualizar macro" });
      if (!nombre) return;
      await api(`/api/macros/${m.id}`, { method: "PUT", body: { nombre, descripcion: m.descripcion, filtro: leerFiltro() } });
      await cargarMacros(); avisar(`Macro «${nombre}» actualizada.`);
    } else if (await dialogo({ titulo: "Borrar macro", texto: `Se borrará la macro «${m.nombre}». Los cursos no se modifican.`, ok: "Borrar macro", peligro: true })) {
      await api(`/api/macros/${m.id}`, { method: "DELETE" }); await cargarMacros(); avisar("Macro borrada.");
    }
  });
});

/* ---------- Acciones ---------- */
const pluginOk = () => !!(estado.salud && estado.salud.plugin_disponible);
async function cargarAcciones() {
  await seguro(async () => {
    if (!estado.acciones.length) estado.acciones = await api("/api/acciones");
    const grupos = {};
    estado.acciones.forEach((a) => (grupos[(META[a.nombre] || {}).grupo || "Otras"] ??= []).push(a));
    $("#lista-acciones").innerHTML = Object.entries(grupos).map(([g, as]) => `<div class="grupo"><h3>${esc(g)}</h3><div class="grupo-items">${as.map((a) => {
      const m = META[a.nombre] || { titulo: a.descripcion, icono: "" };
      const bloq = a.requiere_plugin && !pluginOk();
      const nav = a.requiere_navegador && !estado.nav.sesion;
      return `<button class="accion-btn${estado.accion && estado.accion.nombre === a.nombre ? " activa" : ""}" data-n="${a.nombre}" ${bloq ? "disabled" : ""}>
        ${icono(m.icono)}<span><strong>${esc(m.titulo)}</strong>${bloq ? '<span class="req-plugin">Necesita el plugin masivo</span>' : ""}${nav ? '<span class="req-nav">Requiere conectar el navegador</span>' : ""}</span></button>`;
    }).join("")}</div></div>`).join("");
    actualizarNotasAlcance();
  });
}
$("#lista-acciones").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b || b.disabled) return;
  const a = (estado.accion = estado.acciones.find((x) => x.nombre === b.dataset.n));
  const m = META[a.nombre] || { titulo: a.descripcion, desc: "" };
  $$(".accion-btn").forEach((x) => x.classList.toggle("activa", x === b));
  $("#sin-accion").hidden = true; $("#pasos").hidden = false; $("#panel-preview").hidden = true;
  $("#titulo-accion").textContent = m.titulo; $("#desc-accion").textContent = m.desc;
  $("#params-accion").innerHTML = formParams(a.nombre);
  const modo = $("#p-modo"); if (modo) { modo.addEventListener("change", ajustarModo); ajustarModo(); }
  if (a.nombre === "mover_categoria") $("#p-categoria").innerHTML = $("#sel-categoria").innerHTML;
  $$("input[name=p-op]").forEach((r) => r.addEventListener("change", () => {
    $("#p-rol-l").hidden = $("input[name=p-op]:checked").value !== "matricular";   // el rol solo aplica al matricular
  }));
});

// Opciones de «Importar configuraciones» del asistente de Moodle (mismo orden y texto)
const OPC_IMPORTAR = [
  ["permisos", "Incluir anulaciones de permisos"], ["actividades", "Incluir actividades y recursos"],
  ["bloques", "Incluir bloques"], ["archivos", "Incluir archivos"], ["filtros", "Incluir filtros"],
  ["insignias", "Incluir insignias"], ["calendario", "Incluir eventos del calendario"],
  ["banco_preguntas", "Incluir banco de preguntas"], ["grupos", "Incluir grupos y agrupamientos"],
  ["competencias", "Incluir competencias"], ["campos_personalizados", "Incluir campos personalizados"],
  ["banco_contenido", "Incluir contenido del banco de contenido"], ["archivos_heredados", "Incluir archivos heredados de curso"],
];
function menuImportar(prefijo, marcadas) {
  return `<fieldset><legend>Importar configuraciones</legend><div class="opciones" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:.5rem 1.25rem">` +
    OPC_IMPORTAR.map(([k, t]) => `<label class="check"><input type="checkbox" class="${prefijo}-opc" value="${k}"${marcadas.includes(k) ? " checked" : ""}> ${t}</label>`).join("") +
    `</div></fieldset>`;
}
function leerImportar(prefijo) {
  return Object.fromEntries($$(`.${prefijo}-opc`).map((x) => [x.value, x.checked]));
}
const IMP_TODO = ["actividades", "bloques", "archivos", "filtros", "calendario", "banco_preguntas", "grupos",
  "competencias", "campos_personalizados", "banco_contenido", "archivos_heredados"];
const IMP_ACTIVIDAD = ["actividades", "archivos", "banco_preguntas", "competencias"];

function formParams(n) {
  const plugin = pluginOk();
  if (n === "fechas") return `
    <div class="opciones" role="radiogroup">
      <label class="check"><input type="radio" name="p-modo-r" value="absoluto" checked> Poner fechas nuevas</label>
      <label class="check"><input type="radio" name="p-modo-r" value="desplazar"> Correr las fechas N días</label>
      <select id="p-modo" hidden><option value="absoluto">absoluto</option><option value="desplazar">desplazar</option></select>
    </div>
    <div id="p-abs"><div class="params-grid"><label>Nuevo inicio <input type="date" id="p-inicio"></label><label>Nuevo fin <input type="date" id="p-fin"></label></div>
      <label class="check"><input type="checkbox" id="p-quitar-fin"> Dejar el curso sin fecha de fin</label></div>
    <div id="p-des"><div class="params-grid"><label>Días (negativo para adelantar) <input type="number" id="p-dias" placeholder="Ej.: 7"></label></div></div>
    <label class="check"><input type="checkbox" id="p-mover" ${plugin ? "" : "disabled"}> Mover también las fechas de evaluaciones y actividades</label>
    ${plugin ? '<p class="nota">Las actividades se corren lo mismo que cambie la fecha de inicio del curso.</p>'
      : '<p class="nota">Para mover también las evaluaciones usa la acción «Mover fechas de evaluaciones».</p>'}`;
  if (n === "fechas_evaluaciones") return `
    <div class="params-grid"><label>Días a correr <input type="number" id="p-dias-ev" placeholder="Ej.: 7 o -7"></label></div>
    <p class="nota">Usa un número negativo para adelantar. La hora de cada evaluación se mantiene.</p>
    <fieldset><legend>Qué actividades mover</legend><div class="opciones">${Object.entries(MODULOS).map(([k, v]) => `<label class="check"><input type="checkbox" class="p-mod-ev" value="${k}" checked> ${v}</label>`).join("")}</div></fieldset>
    <label class="check"><input type="checkbox" id="p-mover-curso"> Correr también el inicio y el fin del curso</label>`;
  if (n === "regularizacion") return `
    <fieldset><legend>Qué regularizar</legend><div class="opciones">
      <label class="check"><input type="checkbox" id="p-reg-tareas" checked> Tareas</label>
      <label class="check"><input type="checkbox" id="p-reg-cuest" checked> Cuestionarios</label>
      <label class="check"><input type="checkbox" id="p-reg-foros" checked> Foros</label>
    </div></fieldset>
    <div class="params-grid"><label>Solo si el nombre contiene (opcional) <input id="p-reg-nombre" placeholder="Ej.: Semana"></label></div>
    <p class="nota">Necesita la sesión web conectada: las fechas de tareas y foros se leen y guardan desde su formulario. Las fechas de apertura y cierre de los cuestionarios no se tocan.</p>`;
  if (n === "calendarizar_encuestas") {
    const bloque = (id, titulo) => `
      <fieldset><legend>${titulo}</legend>
        <div class="params-grid">
          <label>Qué hacer <select id="p-enc-${id}-modo">
            <option value="fecha">Poner esta fecha</option><option value="desactivar">Desactivar</option><option value="no_tocar">No tocar</option></select></label>
          <label>Fecha y hora <input type="datetime-local" id="p-enc-${id}"></label>
        </div></fieldset>`;
    return bloque("desde", "Permitir respuestas a partir de") + bloque("hasta", "Permitir respuestas hasta") + `
    <div class="params-grid"><label>Solo si el nombre contiene (opcional) <input id="p-enc-nombre" placeholder="Ej.: Encuesta inicial"></label></div>
    <p class="nota">La hora es la que verás en Moodle. Necesita la sesión web conectada: las fechas se leen y guardan desde el formulario de cada encuesta.</p>`;
  }
  if (n === "importar_actividad") return `
    <div class="params-grid">
      <label>Sufijo de las aulas destino <input id="p-imp-sufijo" value="RAP"></label>
      <label>En el aula normal, el nombre contiene <input id="p-imp-buscar" value="recuperativ"></label>
      <label>Nombre nuevo en el aula destino <input id="p-imp-nombre" value="Examen"></label>
      <label>Actividad plantilla del aula destino <input id="p-imp-plantilla" value="Examen - Asignatura RAP"></label>
    </div>
    <fieldset><legend>Tipos de evaluación</legend><div class="opciones">
      <label class="check"><input type="checkbox" class="p-imp-tipo" value="quiz" checked> Cuestionarios</label>
      <label class="check"><input type="checkbox" class="p-imp-tipo" value="assign" checked> Tareas</label>
    </div></fieldset>
    <div class="opciones">
      <label class="check"><input type="checkbox" id="p-imp-desc" checked> Copiar la descripción de la plantilla</label>
      <label class="check"><input type="checkbox" id="p-imp-mover" checked> Dejarla en el mismo mosaico que la plantilla</label>
      <label class="check"><input type="checkbox" id="p-imp-comp" checked> Vincular las mismas competencias que tiene en el aula normal</label>
      <label class="check"><input type="checkbox" id="p-imp-borrar" checked> Al final, eliminar la actividad plantilla</label>
    </div>
    ${menuImportar("p-imp", IMP_ACTIVIDAD)}
    <p class="nota">El aula normal se busca quitando el sufijo al nombre corto (ESP175RAP → ESP175). Si el aula destino ya tiene una actividad con el nombre nuevo, se omite. La importación usa el asistente «Importar» de Moodle con tu sesión web y no se puede revertir desde el historial.</p>`;
  if (n === "subir_semanales") return `
    <div class="params-grid">
      <label style="grid-column:1/-1">Carpetas de SharePoint sincronizadas en este PC (una por línea; si una asignatura está en varias, se usa la primera)
        <textarea id="p-sem-carpetas" rows="3">C:\Users\Emartinez\OneDrive - Escuela de Comercio\Dirección de Desarrollo Académico-Diseño Instruccional - Proyecto asignaturas 2026\Proyectos 2026\Asignaturas 2026
C:\Users\Emartinez\OneDrive - Escuela de Comercio\Dirección de Desarrollo Académico-Diseño Instruccional - Proyectos Asignaturas 2025</textarea></label>
      <label>Semanas (vacío = todas) <input id="p-sem-semanas" placeholder="Ej.: 1,2,3"></label>
      <label>Nombre del SCORM <input id="p-sem-scorm" value="Aplicación interactiva"></label>
      <label>Nombre de la página con imagen <input id="p-sem-pagina" value="Infografía"></label>
      <label>Nombre de la URL de video <input id="p-sem-video" value="Video"></label>
    </div>
    <div class="opciones">
      <label class="check"><input type="checkbox" id="p-sem-leccion" checked> Lección semanal (PDF)</label>
      <label class="check"><input type="checkbox" id="p-sem-app" checked> Aplicación interactiva (zip → SCORM, imagen → página, Vimeo → URL; pptx no)</label>
      <label class="check"><input type="checkbox" id="p-sem-material" checked> Material complementario (URLs del Word)</label>
      <label class="check"><input type="checkbox" id="p-sem-eval" checked> Evaluaciones (Excel → banco de preguntas → cuestionario)</label>
    </div>
    <p class="nota">Se busca la carpeta con el nombre corto del aula (ej.: ESP07) y dentro «05 Recursos aula final / NN Semana N». Todo se crea en el mosaico «Semana N» en el orden lección, aplicación, material y evaluaciones. Los bancos se llaman ESP07.EXPL01, ESP07.Format01, ESP07.Parcial01, ESP07.Integradora01, ESP07.Recuperativa (si ya existe con otra escritura, se usa ese). Usa tu sesión web y no se puede revertir desde el historial. Revisa la vista previa: dice qué se crea y qué falta en SharePoint.</p>`;
  if (n === "subir_materiales") return `
    <div class="params-grid">
      <label style="grid-column:1/-1">Carpetas de SharePoint sincronizadas en este PC (una por línea)
        <textarea id="p-mat-carpetas" rows="3">C:\\Users\\Emartinez\\OneDrive - Escuela de Comercio\\Dirección de Desarrollo Académico-Diseño Instruccional - Proyecto asignaturas 2026\\Proyectos 2026\\Asignaturas 2026
C:\\Users\\Emartinez\\OneDrive - Escuela de Comercio\\Dirección de Desarrollo Académico-Diseño Instruccional - Proyectos Asignaturas 2025</textarea></label>
      <label>Mosaico <input id="p-mat-mosaico" value="Materiales de estudio"></label>
      <label>Nombre del SCORM <input id="p-mat-scorm" value="Material de estudio"></label>
    </div>
    <div class="opciones">
      <label class="check"><input type="checkbox" id="p-mat-subir-scorm" checked> Subir el SCORM (o reemplazar el paquete si el aula tiene el de otra asignatura)</label>
      <label class="check"><input type="checkbox" id="p-mat-subir-pdf" checked> Subir el PDF</label>
      <label class="check"><input type="checkbox" id="p-mat-oculto" checked> PDF oculto para los estudiantes</label>
      <label class="check"><input type="checkbox" id="p-mat-actualizar"> Actualizar el PDF si cambió en SharePoint (y su nombre al título nuevo)</label>
    </div>
    <p class="nota">Se buscan los archivos <b>NOMBRECORTO.zip</b> y <b>NOMBRECORTO.pdf</b> (ej.: ESP01RAP.pdf) en cualquier subcarpeta. Lo que el aula ya tiene no se toca y el SCORM nunca se actualiza. Usa tu sesión web y no se puede revertir desde el historial. Al terminar, en Historial usa «Informe» para ver qué faltaba en cada aula.</p>`;
  if (n === "clonar_maestro") return `
    <div class="params-grid"><label>ID del curso maestro <input type="number" id="p-clon-origen" min="2" placeholder="Ej.: 32767"></label></div>
    <fieldset><legend>Aulas que ya tienen contenido</legend><div class="opciones" role="radiogroup">
      <label class="check"><input type="radio" name="p-clon-modo" value="solo_vacias" checked> Omitirlas (clonar solo en aulas vacías)</label>
      <label class="check"><input type="radio" name="p-clon-modo" value="reemplazar"> Borrar su contenido y dejar el del maestro</label>
      <label class="check"><input type="radio" name="p-clon-modo" value="agregar"> Agregar el maestro a lo que ya tienen</label>
    </div></fieldset>
    ${menuImportar("p-clon", IMP_TODO)}
    <p class="nota">Es lo mismo que «Importar» en Moodle, con las opciones marcadas arriba; usa tu sesión web. Las matrículas de cada aula se conservan. Esta acción no se puede revertir desde el historial.</p>`;
  if (n === "excepcion_cuestionario" || n === "prorroga_tareas") return `
    <div class="params-grid">
      <label>Nombre del grupo <input id="p-grupo" placeholder="Ej.: Sección A"></label>
      <label>Días extra <input type="number" id="p-dias-extra" min="1" placeholder="Ej.: 3"></label>
      <label>Solo si el nombre contiene (opcional) <input id="p-nombre" placeholder="Ej.: Prueba"></label>
    </div>
    <p class="nota">Los días se suman a la fecha ${n === "prorroga_tareas" ? "de entrega" : "de cierre"} general de cada ${n === "prorroga_tareas" ? "tarea" : "cuestionario"}, conservando la hora. Los cursos sin un grupo con ese nombre aparecerán con error en la vista previa.</p>`;
  if (n === "informe_restricciones") return `
    <label class="check"><input type="checkbox" id="p-solo-fecha" checked> Solo restricciones por fecha</label>
    <div class="params-grid"><label>Solo si el nombre contiene (opcional) <input id="p-nombre-inf" placeholder="Ej.: Examen"></label></div>`;
  if (n === "visibilidad_actividades") return `
    <div class="opciones">
      <label class="check"><input type="radio" name="p-vis-act" value="false" checked> Ocultar</label>
      <label class="check"><input type="radio" name="p-vis-act" value="true"> Mostrar</label>
    </div>
    <div class="params-grid">
      <label>El nombre contiene <input id="p-nombre-act" placeholder="Ej.: OLD"></label>
      <label>Restricciones de acceso <select id="p-con-restr">
        <option value="">Da igual</option><option value="fecha">Solo con restricción por fecha</option>
        <option value="cualquiera">Solo con alguna restricción</option><option value="ninguna">Solo sin restricciones</option>
      </select></label>
    </div>
    <fieldset><legend>Tipo de actividad (opcional; sin marcar = todos)</legend><div class="opciones">${Object.entries(MODULOS_TODOS).map(([k, v]) => `<label class="check"><input type="checkbox" class="p-tipo-act" value="${k}"> ${v}</label>`).join("")}</div></fieldset>`;
  if (n === "renombrar") return `
    <div class="params-grid">
      <label>Buscar <input id="p-buscar" placeholder="Ej.: 2025"></label>
      <label>Reemplazar por <input id="p-reemplazar" placeholder="Ej.: 2026"></label>
    </div>
    <div class="opciones">
      <label class="check"><input type="checkbox" id="p-en-nombre" checked> En el nombre</label>
      <label class="check"><input type="checkbox" id="p-en-corto" checked> En el nombre corto</label>
      <label class="check"><input type="checkbox" id="p-regex"> Usar expresión regular</label>
    </div>`;
  if (n === "configuracion_cursos") return `
    <div class="params-grid">
      <label>Seguimiento de finalización ${selCambio("p-cfg-enablecompletion", [["1", "Activar"], ["0", "Desactivar"]])}</label>
      <label>Modo de grupo ${selCambio("p-cfg-groupmode", Object.entries(MODO_GRUPO))}</label>
      <label>Forzar modo de grupo ${selCambio("p-cfg-groupmodeforce", [["1", "Sí"], ["0", "No"]])}</label>
      <label>Idioma ${selCambio("p-cfg-lang", [["es", "Español"], ["en", "Inglés"], ["__no", "Sin forzar"]])}</label>
      <label>Calificaciones visibles para estudiantes ${selCambio("p-cfg-showgrades", [["1", "Sí"], ["0", "No"]])}</label>
      <label>Informe de actividad para estudiantes ${selCambio("p-cfg-showreports", [["1", "Sí"], ["0", "No"]])}</label>
    </div>`;
  if (n === "matricula") return `
    <div class="opciones">
      <label class="check"><input type="radio" name="p-op" value="matricular" checked> Matricular</label>
      <label class="check"><input type="radio" name="p-op" value="desmatricular"> Desmatricular</label>
    </div>
    <div class="params-grid">
      <label>Persona <input id="p-usuario" placeholder="Nombre de usuario, email o ID"></label>
      <label id="p-rol-l">Rol <select id="p-rol">${Object.entries(ROLES).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></label>
    </div>
    <p class="nota">Desmatricular solo quita la matrícula manual. Si la persona entró por cohorte u otro método, quedará anotado en el registro.</p>`;
  if (n === "crear_grupos") return `
    <label>Nombres de los grupos, uno por línea <textarea id="p-grupos" rows="4" placeholder="Sección A&#10;Sección B"></textarea></label>`;
  if (n === "restricciones_fecha" || n === "restricciones_todas") return `
    <div class="opciones">
      <label class="check"><input type="checkbox" id="p-mod" checked> Actividades y recursos</label>
      <label class="check"><input type="checkbox" id="p-sec" checked> Secciones</label>
    </div>
    <div class="params-grid"><label>Solo si el nombre contiene (opcional) <input id="p-nombre-restr" placeholder="Ej.: Examen"></label></div>
    ${n === "restricciones_todas" ? '<p class="aviso-param">También se quitan las restricciones por grupo, calificación y finalización. Revisa la vista previa antes de ejecutar.</p>' : ""}`;
  if (n === "formato_tema") return `
    <label class="check"><input type="checkbox" id="p-cfmt" checked> Cambiar el formato del curso</label>
    <div class="params-grid">
      <label>Formato <select id="p-fmt">${Object.entries(NOMBRE_FORMATO).map(([k, v]) => `<option value="${k}" ${k === "tiles" ? "selected" : ""}>${v}</option>`).join("")}</select></label>
      <label>Tema del curso <select id="p-tema">
        <option value="boost_union" selected>Boost Union</option><option value="__no">No cambiar el tema</option>
        <option value="__quitar">Quitar el tema forzado</option><option value="remui">Edwiser RemUI</option><option value="moove">Moove</option><option value="adaptable">Adaptable</option><option value="boost">Boost</option>
      </select></label>
    </div>`;
  if (n === "visibilidad") return `
    <div class="opciones">
      <label class="check"><input type="radio" name="p-vis" value="true" checked> Mostrar cursos</label>
      <label class="check"><input type="radio" name="p-vis" value="false"> Ocultar cursos</label>
    </div>`;
  if (n === "mover_categoria") return `<div class="alcance-det"><label>Categoría de destino <select id="p-categoria"></select></label></div>`;
  return "";
}
function ajustarModo() {
  $$("input[name=p-modo-r]").forEach((r) => (r.onchange = () => { $("#p-modo").value = r.value; ajustarModo(); }));
  const d = $("#p-modo").value === "desplazar"; $("#p-abs").hidden = d; $("#p-des").hidden = !d;
}
function leerParams(n) {
  if (n === "fechas") {
    const modo = $("#p-modo").value, mover = $("#p-mover").checked;
    return modo === "absoluto"
      ? { modo, inicio: $("#p-inicio").value || null, fin: $("#p-fin").value || null, quitar_fin: $("#p-quitar-fin").checked, mover_actividades: mover }
      : { modo, dias: parseInt($("#p-dias").value) || 0, mover_actividades: mover };
  }
  if (n === "fechas_evaluaciones") {
    const todos = $$(".p-mod-ev"), marcados = todos.filter((x) => x.checked).map((x) => x.value);
    if (!marcados.length) throw new Error("Marca al menos un tipo de actividad.");
    return { dias: parseInt($("#p-dias-ev").value) || 0, modulos: marcados.length === todos.length ? [] : marcados, mover_curso: $("#p-mover-curso").checked };
  }
  if (n === "regularizacion") return { tareas: $("#p-reg-tareas").checked, cuestionarios: $("#p-reg-cuest").checked, foros: $("#p-reg-foros").checked, nombre_contiene: $("#p-reg-nombre").value.trim() || null };
  if (n === "calendarizar_encuestas") {
    const lado = (id) => {
      const modo = $(`#p-enc-${id}-modo`).value, v = $(`#p-enc-${id}`).value;
      if (modo === "fecha" && !v) throw new Error("Falta la fecha «" + (id === "desde" ? "Permitir respuestas a partir de" : "Permitir respuestas hasta") + "».");
      return [modo, modo === "fecha" ? v : null];
    };
    const [dm, d] = lado("desde"), [hm, h] = lado("hasta");
    return { desde_modo: dm, desde: d, hasta_modo: hm, hasta: h, nombre_contiene: $("#p-enc-nombre").value.trim() || null };
  }
  if (n === "importar_actividad") {
    const tipos = $$(".p-imp-tipo:checked").map((x) => x.value);
    if (!tipos.length) throw new Error("Marca cuestionarios, tareas o ambos.");
    const v = (id) => $(id).value.trim();
    if (!v("#p-imp-buscar")) throw new Error("Escribe el texto que debe contener el nombre de la evaluación.");
    if (!v("#p-imp-nombre")) throw new Error("Escribe el nombre nuevo.");
    return { sufijo: v("#p-imp-sufijo") || "RAP", buscar: v("#p-imp-buscar"), tipos, nombre_nuevo: v("#p-imp-nombre"),
      plantilla: v("#p-imp-plantilla") || null, copiar_descripcion: $("#p-imp-desc").checked, mover_a_plantilla: $("#p-imp-mover").checked, eliminar_plantilla: $("#p-imp-borrar").checked, competencias: $("#p-imp-comp").checked, importar: leerImportar("p-imp") };
  }
  if (n === "subir_semanales") {
    const carpetas = $("#p-sem-carpetas").value.split("\n").map((x) => x.trim()).filter(Boolean);
    if (!carpetas.length) throw new Error("Indica al menos una carpeta de SharePoint sincronizada.");
    const semanas = $("#p-sem-semanas").value.split(/[,;\s]+/).filter(Boolean).map(Number);
    if (semanas.some((x) => !Number.isInteger(x) || x < 1)) throw new Error("Semanas: escribe números separados por coma (ej.: 1,2,3).");
    const ck = (id) => $(id).checked;
    if (!ck("#p-sem-leccion") && !ck("#p-sem-app") && !ck("#p-sem-material") && !ck("#p-sem-eval")) throw new Error("Marca al menos un tipo de recurso.");
    const v = (id) => $(id).value.trim();
    return { carpetas, semanas, leccion: ck("#p-sem-leccion"), aplicacion: ck("#p-sem-app"), material: ck("#p-sem-material"),
      evaluaciones: ck("#p-sem-eval"), nombre_scorm: v("#p-sem-scorm") || "Aplicación interactiva",
      nombre_pagina: v("#p-sem-pagina") || "Infografía", nombre_video: v("#p-sem-video") || "Video" };
  }
  if (n === "subir_materiales") {
    const v = (id) => $(id).value.trim();
    const carpetas = $("#p-mat-carpetas").value.split("\n").map((x) => x.trim()).filter(Boolean);
    if (!carpetas.length) throw new Error("Indica al menos una carpeta de SharePoint sincronizada.");
    if (!$("#p-mat-subir-scorm").checked && !$("#p-mat-subir-pdf").checked) throw new Error("Marca subir el SCORM, el PDF o ambos.");
    return { carpetas, mosaico: v("#p-mat-mosaico") || "Materiales de estudio", nombre_scorm: v("#p-mat-scorm") || "Material de estudio",
      subir_scorm: $("#p-mat-subir-scorm").checked, subir_pdf: $("#p-mat-subir-pdf").checked,
      pdf_oculto: $("#p-mat-oculto").checked, actualizar_pdf: $("#p-mat-actualizar").checked };
  }
  if (n === "clonar_maestro") {
    const origen = parseInt($("#p-clon-origen").value) || 0;
    if (origen < 2) throw new Error("Escribe el ID del curso maestro.");
    return { origen_id: origen, modo: $("input[name=p-clon-modo]:checked").value, importar: leerImportar("p-clon") };
  }
  if (n === "excepcion_cuestionario" || n === "prorroga_tareas") {
    const grupo = $("#p-grupo").value.trim(), dias = parseInt($("#p-dias-extra").value) || 0;
    if (!grupo) throw new Error("Escribe el nombre del grupo.");
    if (dias < 1) throw new Error("Los días extra deben ser 1 o más.");
    return { grupo, dias_extra: dias, nombre_contiene: $("#p-nombre").value.trim() || null };
  }
  if (n === "informe_restricciones") return { solo_fecha: $("#p-solo-fecha").checked, nombre_contiene: $("#p-nombre-inf").value.trim() || null };
  if (n === "visibilidad_actividades") return { visible: $("input[name=p-vis-act]:checked").value === "true", nombre_contiene: $("#p-nombre-act").value.trim() || null, modulos: $$(".p-tipo-act:checked").map((x) => x.value), con_restriccion: $("#p-con-restr").value };
  if (n === "renombrar") return { buscar: $("#p-buscar").value, reemplazar: $("#p-reemplazar").value, en_nombre: $("#p-en-nombre").checked, en_corto: $("#p-en-corto").checked, regex: $("#p-regex").checked };
  if (n === "configuracion_cursos") {
    const v = (k) => $("#p-cfg-" + k).value, out = {};
    ["enablecompletion", "groupmodeforce", "showgrades", "showreports"].forEach((k) => { if (v(k) !== "") out[k] = v(k) === "1"; });
    if (v("groupmode") !== "") out.groupmode = +v("groupmode");
    if (v("lang") !== "") out.lang = v("lang") === "__no" ? "" : v("lang");
    return out;
  }
  if (n === "matricula") return { operacion: $("input[name=p-op]:checked").value, usuario: $("#p-usuario").value.trim(), roleid: +$("#p-rol").value };
  if (n === "crear_grupos") return { nombres: $("#p-grupos").value.split("\n").map((x) => x.trim()).filter(Boolean) };
  if (n === "restricciones_fecha" || n === "restricciones_todas") return { incluir_modulos: $("#p-mod").checked, incluir_secciones: $("#p-sec").checked, nombre_contiene: $("#p-nombre-restr").value.trim() || null };
  if (n === "formato_tema") {
    const t = $("#p-tema").value;
    return { cambiar_formato: $("#p-cfmt").checked, formato: $("#p-fmt").value, tema: t === "__no" ? null : t === "__quitar" ? "" : t };
  }
  if (n === "visibilidad") return { visible: $("input[name=p-vis]:checked").value === "true" };
  if (n === "mover_categoria") return { categoria_id: +$("#p-categoria").value };
  return {};
}

/* ---------- Alcance ---------- */
function mostrarAlcance() {
  const v = $("input[name=sel]:checked").value;
  $$(".alcance-det[data-sel]").forEach((d) => (d.hidden = d.dataset.sel !== v));
  if (v === "curso") cargarListaCursos();
}
$$("input[name=sel]").forEach((r) => r.addEventListener("change", mostrarAlcance));
function actualizarNotasAlcance() {
  const n = estado.resultados.length, t = tildados().length;
  $("#nota-filtro").innerHTML = n ? `Se usará el filtro de la sección Cursos (<strong>${pl(n, "curso", "cursos")}</strong> en la última búsqueda, sin los que desmarcaste).` : "Primero busca cursos en la sección Cursos y macros.";
  $("#nota-tildados").innerHTML = t ? `<strong>${pl(t, "curso marcado", "cursos marcados")}</strong> en la sección Cursos y macros.` : "No hay cursos marcados. Búscalos y márcalos en la sección Cursos y macros.";
  mostrarAlcance();
}
async function cargarListaCursos() {
  if (estado.cursosTodos) return;
  await seguro(async () => {
    estado.cursosTodos = await api("/api/cursos");
    $("#lista-cursos").innerHTML = estado.cursosTodos.map((c) => `<option value="${esc(c.fullname)} (#${c.id})">${esc(c.shortname)}</option>`).join("");
  });
}
function leerSeleccion() {
  const tipo = $("input[name=sel]:checked").value;
  if (tipo === "curso") {
    const v = $("#sel-curso").value.trim(), m = v.match(/#(\d+)\)\s*$/) || v.match(/^(\d+)$/);
    if (!m) throw new Error("Elige un curso de la lista o escribe su ID.");
    return { course_ids: [+m[1]] };
  }
  if (tipo === "categoria") {
    const id = +$("#sel-categoria").value; if (!id) throw new Error("Elige una categoría.");
    return { filtro: { categorias: [id], incluir_subcategorias: $("#sel-subcat").checked } };
  }
  if (tipo === "lista") {
    const nombres = [...new Set($("#sel-lista").value.split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean))];
    if (!nombres.length) throw new Error("Pega al menos un nombre corto.");
    return { nombres_cortos: nombres };
  }
  if (tipo === "macro") { if (!$("#sel-macro").value) throw new Error("No hay macros guardadas."); return { macro_id: +$("#sel-macro").value }; }
  if (tipo === "tildados") { const ids = tildados(); if (!ids.length) throw new Error("No hay cursos marcados."); return { course_ids: ids }; }
  const marcados = new Set(tildados());
  return { filtro: leerFiltro(), excluir_ids: estado.resultados.map((c) => c.id).filter((id) => !marcados.has(id)) };
}

/* ---------- Vista previa ---------- */
const RESULTADO = { cambia: ["Cambia", "verde"], sin_cambios: ["Sin cambios", ""], error: ["Error", "roja"], advertencia: ["Revisar", "ambar"] };
function describir(e) {
  if (!e || !Object.keys(e).length) return "";
  const l = [];
  if (e.acts) {
    const vs = Object.values(e.acts);
    const conRestr = vs.filter((a) => a.restr).length;
    const conFechas = vs.filter((a) => Object.values(a.fechas || {}).some((f) => f.enabled)).length;
    l.push(`${pl(vs.length, "actividad revisada", "actividades revisadas")}`, `${conRestr} con restricciones de acceso`, `${conFechas} con fecha límite u opcional activa`);
  }
  if ("actividades" in e && "secciones" in e) {
    if (e.secciones != null) l.push(`${pl(Math.max(0, e.secciones - 1), "mosaico", "mosaicos")} (más la sección general)`);
    l.push(pl(e.actividades, "actividad", "actividades"));
  }
  if ("examen" in e) l.push(e.examen ? `Tiene «${e.examen.nombre}»` : "Todavía sin la evaluación importada");
  if (e.cms) {
    const vals = Object.values(e.cms), ocultas = vals.filter((v) => !v).length;
    l.push(`${pl(vals.length, "actividad", "actividades")}, ${ocultas} oculta${ocultas === 1 ? "" : "s"}`);
  }
  if ("fullname" in e) l.push(`${e.fullname}\n${e.shortname}`);
  if ("enablecompletion" in e) {
    l.push(`Finalización: ${siNo(e.enablecompletion)}`, `Modo de grupo: ${MODO_GRUPO[e.groupmode]}${e.groupmodeforce ? " (forzado)" : ""}`,
      `Idioma: ${e.lang || "sin forzar"}`, `Calificaciones visibles: ${siNo(e.showgrades)}`, `Informe de actividad: ${siNo(e.showreports)}`);
  }
  if ("matriculado" in e) l.push(e.matriculado ? `${e._persona || "Persona"}: matriculada como ${e.roles.map((r) => ROLES[r] || `rol ${r}`).join(", ") || "sin rol"}` : `${e._persona || "Persona"}: no matriculada`);
  if (e.grupos) l.push(e.grupos.length ? `Grupos: ${e.grupos.join(", ")}` : "Sin grupos");
  if (e.excepciones) {
    const vs = Object.values(e.excepciones);
    l.push(e.grupo == null ? "El grupo no existe en este curso" : `${pl(vs.length, "cuestionario", "cuestionarios")}, ${vs.filter(Boolean).length} con excepción para el grupo`);
  }
  if (e.prorrogas) {
    const vs = Object.values(e.prorrogas);
    l.push(e.grupo == null ? "El grupo no existe en este curso" : `${pl(vs.filter(Boolean).length, "prórroga", "prórrogas")} para ${pl(e._miembros || 0, "integrante", "integrantes")} del grupo`);
  }
  if ("restricciones" in e) l.push(e.restricciones ? pl(e.restricciones, "restricción", "restricciones") : "Sin restricciones");
  if (e.eventos) {
    const ts = Object.values(e.eventos).filter(Boolean);
    l.push(ts.length ? `${pl(ts.length, "fecha", "fechas")} de actividades, del ${fmtFecha(Math.min(...ts))} al ${fmtFecha(Math.max(...ts))}` : "Sin fechas de actividades");
  }
  if ("startdate" in e) { l.push(`Inicio: ${e._inicio || fmtFecha(e.startdate)}`); l.push(`Fin: ${e._fin || fmtFecha(e.enddate)}`); }
  if (e.modules || e.sections) {
    const nm = Object.keys(e.modules || {}).length, ns = Object.keys(e.sections || {}).length;
    l.push(nm + ns ? `Con restricciones: ${pl(nm, "actividad", "actividades")} y ${pl(ns, "sección", "secciones")}` : "Sin restricciones");
  }
  if ("format" in e) l.push(`Formato: ${NOMBRE_FORMATO[e.format] || e.format}`);
  if ("theme" in e) l.push(`Tema: ${e.theme || "el del sitio"}`);
  if ("visible" in e) l.push(e.visible ? "Visible" : "Oculto");
  if ("categoryid" in e) l.push(rutaCategoria(e.categoryid));
  return l.join("\n");
}
function detalle(i) {
  const l = [];
  (i.advertencias || []).forEach((a) => l.push("Atención: " + a));
  ((i.despues._detalle || i.antes._detalle) || []).forEach((d) => l.push(d.texto !== undefined ? d.texto : d.antes !== undefined
    ? `«${d.nombre}»: pasa del ${d.antes} al ${d.despues}`
    : `${d.tipo === "module" ? "Actividad" : "Sección"} «${d.nombre}»: ${d.quitadas} condición(es) quitadas`));
  return l.join("\n");
}
$("#btn-preview").addEventListener("click", () => seguro(async () => {
  const a = estado.accion; if (!a) return;
  const b = $("#btn-preview"); b.disabled = true; b.textContent = "Preparando…";
  try {
    // La vista previa se calcula en segundo plano: se consulta el avance hasta que termine.
    let pv = await api(`/api/acciones/${a.nombre}/preview`, { method: "POST", body: { seleccion: leerSeleccion(), params: leerParams(a.nombre) } });
    while (pv.estado === "procesando") {
      b.textContent = `Leyendo cursos en Moodle: ${pv.hechos} de ${pv.total}`;
      await new Promise((r) => setTimeout(r, 800));
      pv = await api(`/api/acciones/preview/${pv.preview_id}`);
    }
    if (pv.estado === "error") throw new Error("No se pudo generar la vista previa: " + (pv.error || "error desconocido"));
    estado.preview = pv; pintarPreview(pv);
  } finally { b.disabled = false; b.textContent = "Generar vista previa"; }
}));
const esInforme = () => !!(estado.accion && META[estado.accion.nombre] && META[estado.accion.nombre].lectura);
function pintarInforme(pv) {
  const p = $("#panel-preview"); p.hidden = false;
  const con = pv.items.filter((i) => i.antes.restricciones), total = con.reduce((n, i) => n + i.antes.restricciones, 0);
  $("#resumen-preview").innerHTML = [etiqueta(pl(pv.items.length, "curso", "cursos")), etiqueta(`${con.length} con restricciones`, con.length ? "ambar" : "verde"),
    etiqueta(pl(total, "restricción", "restricciones")), pv.resumen.error && etiqueta(`${pv.resumen.error} con error`, "roja")].filter(Boolean).join("");
  $("#tabla-preview thead").innerHTML = "<tr><th>Curso</th><th>Restricciones</th><th>Dónde</th></tr>";
  $("#tabla-preview tbody").innerHTML = pv.items.map((i) => `<tr class="r-${i.antes.restricciones ? "cambia" : "sin_cambios"}">
    <td><span class="curso-nombre">${esc(i.curso)}</span> <small>#${i.courseid}</small></td>
    <td>${i.estado === "error" ? etiqueta("Error", "roja") : etiqueta(String(i.antes.restricciones || 0), i.antes.restricciones ? "ambar" : "")}</td>
    <td><pre>${esc(i.estado === "error" ? (i.advertencias || []).join("\n") : (i.antes._detalle || []).map((d) => d.texto).join("\n"))}</pre></td></tr>`).join("");
  $("#btn-ejecutar").hidden = true; $("#btn-csv").hidden = false;
  $("#nota-ejecutar").textContent = "Es solo un informe: no se modificó nada.";
  estado.informe = pv;
}
function descargarCSV() {
  const filas = [["curso_id", "curso", "restriccion"]];
  estado.informe.items.forEach((i) => (i.antes._detalle || []).forEach((d) => filas.push([i.courseid, i.curso, d.texto])));
  const csv = filas.map((f) => f.map((x) => `"${String(x).replace(/"/g, '""')}"`).join(";")).join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8" }));
  a.download = "informe_restricciones.csv"; a.click(); URL.revokeObjectURL(a.href);
}
$("#btn-csv").addEventListener("click", descargarCSV);
function pintarPreview(pv) {
  if (esInforme()) return pintarInforme(pv);
  $("#tabla-preview thead").innerHTML = "<tr><th>Curso</th><th>Resultado</th><th>Ahora</th><th>Después</th><th></th></tr>";
  $("#btn-ejecutar").hidden = false; $("#btn-csv").hidden = true;
  const p = $("#panel-preview"); p.hidden = false;
  const r = pv.resumen, n = r.cambia + r.advertencia;
  $("#resumen-preview").innerHTML = [
    etiqueta(pl(r.total, "curso", "cursos")), r.cambia && etiqueta(`${r.cambia} ${r.cambia === 1 ? "cambia" : "cambian"}`, "verde"), r.advertencia && etiqueta(`${r.advertencia} para revisar`, "ambar"),
    r.sin_cambios && etiqueta(`${r.sin_cambios} sin cambios`), r.error && etiqueta(`${r.error} con error`, "roja")].filter(Boolean).join("");
  $("#tabla-preview tbody").innerHTML = pv.items.map((i, k) => {
    const [txt, color] = RESULTADO[i.estado], det = detalle(i);
    return `<tr class="r-${i.estado}"><td><span class="curso-nombre">${esc(i.curso)}</span> <small>#${i.courseid}</small></td><td>${etiqueta(txt, color)}</td>
      <td><pre>${esc(describir(i.antes))}</pre></td><td><pre>${esc(i.estado === "sin_cambios" ? "Igual" : describir(i.despues))}</pre></td>
      <td>${det ? `<button class="btn sec mini" data-k="${k}">Detalle</button>` : ""}</td></tr>
      <tr class="det" id="det-${k}" hidden><td colspan="5"><pre>${esc(det)}</pre></td></tr>`;
  }).join("");
  $("#btn-ejecutar").disabled = n === 0;
  $("#nota-ejecutar").innerHTML = n ? `Se modificará${n === 1 ? "" : "n"} <strong>${pl(n, "curso", "cursos")}</strong> en Moodle. Esta vista previa vence en 30 minutos.` : "No hay nada que cambiar en estos cursos.";
  p.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
}
$("#tabla-preview").addEventListener("click", (e) => { const b = e.target.closest("button[data-k]"); if (b) { const r = $("#det-" + b.dataset.k); r.hidden = !r.hidden; } });
$("#btn-ejecutar").addEventListener("click", () => seguro(async () => {
  const r = estado.preview.resumen, n = r.cambia + r.advertencia;
  const v = await dialogo({ titulo: "Ejecutar cambios", texto: `Se modificará${n === 1 ? "" : "n"} ${pl(n, "curso", "cursos")} en el Moodle real. Para confirmar, escribe ${n}.`, valor: "", tipo: "number", ok: "Ejecutar cambios", peligro: true });
  if (v === null) return;
  if (+v !== n) { avisar("El número no coincide. No se ejecutó nada.", "error"); return; }
  const res = await api("/api/acciones/ejecutar", { method: "POST", body: { preview_id: estado.preview.preview_id, confirmacion: n } });
  $("#panel-preview").hidden = true;
  avisar(`Ejecución #${res.job_id} en curso. Puedes seguirla aquí.`);
  irA("historial");
}));

/* ---------- Historial ---------- */
const ESTADO_JOB = { pendiente: ["En espera", "ambar"], ejecutando: ["Ejecutando", "ambar"], terminado: ["Terminado", "verde"], cancelado: ["Cancelado", ""], error: ["Falló", "roja"] };
const tituloAccion = (n) => (META[n] ? META[n].titulo : n === "revertir" ? "Revertir" : n);
async function cargarHistorial() {
  await seguro(async () => {
    const jobs = await api("/api/jobs");
    $("#tabla-jobs tbody").innerHTML = jobs.length ? jobs.map((j) => {
      const hecho = j.ok + j.errores + j.omitidos, act = j.estado === "ejecutando" || j.estado === "pendiente";
      const [txt, color] = ESTADO_JOB[j.estado] || [j.estado, ""];
      const pct = Math.round((hecho / (j.total || 1)) * 100);
      return `<tr><td class="id">${j.id}</td>
        <td>${esc(tituloAccion(j.accion))}${j.revierte_job_id ? `<small> de la ejecución #${j.revierte_job_id}</small>` : ""}</td>
        <td>${etiqueta(txt, color)}</td>
        <td><span class="barra"><i style="width:${pct}%"></i></span>${hecho} de ${j.total}</td>
        <td>${j.ok}</td><td>${j.errores}</td><td>${j.omitidos}</td>
        <td>${esc((j.creado || "").slice(0, 16).replace("T", " "))}</td>
        <td><div class="acciones-fila">
          ${act ? `<button data-a="cancelar" data-id="${j.id}" class="btn peligro mini">Cancelar</button>` : ""}
          <button class="btn sec mini" data-a="log" data-id="${j.id}">Ver registro</button>
          <a href="/api/jobs/${j.id}/log.csv">CSV</a>
          <a href="/api/jobs/${j.id}/informe.csv">Informe</a>
          ${!act && j.accion !== "revertir" && j.ok && (estado.acciones.find((a) => a.nombre === j.accion) || {}).reversible !== false ? `<button class="btn sec mini" data-a="revertir" data-id="${j.id}">Revertir</button>` : ""}
        </div></td></tr>`;
    }).join("") : '<tr class="vacio"><td colspan="9">Todavía no se ha ejecutado ninguna acción.</td></tr>';
    if (jobs.some((j) => j.estado === "ejecutando" || j.estado === "pendiente")) iniciarPolling();
  });
}
function iniciarPolling() {
  if (estado.poll) return;
  estado.poll = setInterval(async () => {
    if ($("#tab-historial").hidden) { clearInterval(estado.poll); estado.poll = null; return; }
    const jobs = await api("/api/jobs").catch(() => []);
    await cargarHistorial();
    if (!jobs.some((j) => j.estado === "ejecutando" || j.estado === "pendiente")) { clearInterval(estado.poll); estado.poll = null; }
  }, 2000);
}
const RESULTADO_LOG = { ok: ["Correcto", "verde"], error: ["Error", "roja"], omitido: ["Omitido", "ambar"], sin_cambios: ["Sin cambios", ""] };
$("#tabla-jobs").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-a]"); if (!b) return;
  const id = +b.dataset.id;
  seguro(async () => {
    if (b.dataset.a === "cancelar") { await api(`/api/jobs/${id}/cancelar`, { method: "POST" }); avisar(`Ejecución #${id} cancelada.`); await cargarHistorial(); }
    else if (b.dataset.a === "log") {
      const log = await api(`/api/jobs/${id}/log`);
      $("#panel-log").hidden = false; $("#titulo-log").textContent = `Registro de la ejecución #${id}`;
      $("#tabla-log tbody").innerHTML = log.length ? log.map((l) => {
        const [txt, color] = RESULTADO_LOG[l.estado] || [l.estado, ""];
        return `<tr><td><span class="curso-nombre">${esc(l.curso_nombre)}</span> <small>#${l.courseid}</small></td><td>${etiqueta(txt, color)}</td><td>${esc(l.mensaje)}</td></tr>`;
      }).join("") : '<tr class="vacio"><td colspan="3">Sin registros todavía.</td></tr>';
      $("#panel-log").scrollIntoView({ block: "start" });
    } else if (b.dataset.a === "revertir") {
      const pv = await api(`/api/jobs/${id}/revertir/preview`, { method: "POST" });
      estado.preview = pv; estado.accion = null;
      irA("acciones");
      $("#sin-accion").hidden = true; $("#pasos").hidden = true; pintarPreview(pv);
      avisar(`Revisa la vista previa para revertir la ejecución #${id}.`);
    }
  });
});

/* ---------- Inicio ---------- */
(async function init() {
  await cargarSalud();
  cargarNavegador();
  await seguro(async () => { estado.categorias = await api("/api/categorias"); pintarCategorias(); await cargarMacros(); });
})();
