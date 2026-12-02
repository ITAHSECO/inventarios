import { barridosService } from '../../services/barridos.service.js';
import * as echarts from 'echarts';
import DataTable from 'datatables.net';
import API_BASE from '../../utils/constants.js';
import '../../assets/styles/datatables-local.css';

/* =========================================================
   Estado del módulo (se limpia al re-entrar a la página)
   ========================================================= */
const dtInstances = {};      // instancias DataTables activas
const chartInstances = {};   // instancias ECharts activas
const tableData = {          // datos completos (para CSV sin depender del DOM)
  barrido: [],
  invSol: [],
};
let resizeBound = false;

/* Idioma español inline para DataTables (sin CDN) */
const DT_LANG = {
  emptyTable: 'No hay datos disponibles en la tabla',
  info: 'Mostrando _START_ a _END_ de _TOTAL_ registros',
  infoEmpty: 'Mostrando 0 a 0 de 0 registros',
  infoFiltered: '(filtrado de _MAX_ registros totales)',
  lengthMenu: 'Mostrar _MENU_ registros',
  loadingRecords: 'Cargando...',
  processing: 'Procesando...',
  search: 'Buscar:',
  zeroRecords: 'No se encontraron registros coincidentes',
  paginate: {
    first: 'Primero',
    last: 'Último',
    next: 'Siguiente',
    previous: 'Anterior',
  },
};

/* Columnas compartidas entre la tabla HTML y la exportación CSV */
const COLS_BARRIDO = [
  { label: 'Código', get: (r) => r.codigo ?? '' },
  { label: 'Descripción', get: (r) => r.descripcion ?? '' },
  { label: 'Ubicación', get: (r) => r.ubicacion ?? '' },
  { label: 'Conteo', get: (r) => r.conteo ?? '' },
  { label: 'Presentación', get: (r) => r.cunidad || '-' },
  { label: 'Unid x Pres.', get: (r) => r.unidades_por_presentacion ?? '-' },
  { label: 'Conteo Base', get: (r) => r.conteo_base ?? r.conteo ?? '-' },
  { label: 'Almacén', get: (r) => r.almacen_descripcion || r.almacen || '-' },
  { label: 'Estado Artículo', get: (r) => r.estado_descripcion || r.estado || '-' },
  { label: 'Serie/Lote', get: (r) => r.serie_lote || '-' },
  { label: 'Fecha', get: (r) => fmtFecha(r.created_at) },
];

const COLS_INVSOL = [
  { label: 'Inventariador', get: (r) => r.inventariador ?? '' },
  { label: 'Total Capturas', get: (r) => r.total_capturas ?? 0 },
  { label: 'Solicitudes Eliminación', get: (r) => r.solicitudes_eliminacion ?? 0 },
];

/* =========================================================
   Helpers
   ========================================================= */
function authHeaders() {
  const token = localStorage.getItem('access_token');
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function extractData(json) {
  if (Array.isArray(json)) return json;
  if (json && Array.isArray(json.data)) return json.data;
  return [];
}

function escapeHtml(v) {
  return String(v ?? '').replace(/[&<>"']/g, (ch) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]
  ));
}

function fmtFecha(iso) {
  if (!iso) return '-';
  try { return new Date(iso).toLocaleDateString(); } catch { return iso; }
}

function setMsg(msg, type = 'info') {
  const el = document.getElementById('msgArea');
  if (!el) return;
  el.textContent = msg;
  el.style.color = type === 'error' ? '#dc2626' : type === 'warn' ? '#ca8a04' : '#64748b';
}

async function apiGet(path) {
  const resp = await fetch(`${API_BASE}${path}`, { headers: authHeaders() });
  const json = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(json?.error?.message || `Error ${resp.status} al cargar ${path}`);
  }
  return json;
}

function qsBarrido(barridoId) {
  return barridoId ? `?barrido_id=${encodeURIComponent(barridoId)}` : '';
}

/* =========================================================
   Render de la página
   ========================================================= */
export async function renderReporteDetallado(container) {
  // Limpiar instancias de una visita anterior (los nodos ya fueron descartados)
  Object.values(chartInstances).forEach((c) => { try { c.dispose(); } catch { /* ignore */ } });
  Object.keys(chartInstances).forEach((k) => delete chartInstances[k]);
  Object.values(dtInstances).forEach((t) => { try { t?.destroy(); } catch { /* ignore */ } });
  Object.keys(dtInstances).forEach((k) => delete dtInstances[k]);
  tableData.barrido = [];
  tableData.invSol = [];

  container.innerHTML = `
    <div class="page-container">
      <header class="page-header">
        <div style="display:flex;align-items:center;gap:0.75rem;">
          <a href="#/dashboard" class="btn btn-outline btn-sm">&larr; Dashboard</a>
          <h1>Reportes de Inventario</h1>
        </div>
        <div style="display:flex;align-items:center;gap:1rem;">
          <select id="filtroBarrido" class="filter-select">
            <option value="" disabled>-- Seleccione barrido --</option>
          </select>
          <button class="btn btn-primary btn-sm" id="btnDescargarTodo">⬇ Descargar reportes</button>
        </div>
      </header>

      <div class="page-hint" id="msgArea" style="color:#64748b;"></div>

      <details id="secBarrido" class="accordion-section" open>
        <summary>📦 Conteos por Barrido</summary>
        <div class="accordion-content">
          <div id="tablaBarridoContainer"></div>
          <button class="btn btn-outline btn-sm" id="btnCSVBarrido">⬇ CSV esta tabla</button>
        </div>
      </details>

      <details id="secInvSol" class="accordion-section" open>
        <summary>👥 Inventariador vs Solicitudes de Eliminación</summary>
        <div class="accordion-content">
          <div id="tablaInvSolicitudContainer"></div>
          <button class="btn btn-outline btn-sm" id="btnCSVInvSol">⬇ CSV esta tabla</button>
        </div>
      </details>

      <details id="secGraficos" class="accordion-section" open>
        <summary>📊 Gráficos Comparativos</summary>
        <div class="accordion-content">
          <div class="graficos-grid">
            <div class="grafico-card">
              <h3>Capturas por Inventariador</h3>
              <div id="graficoInventariador" style="height:300px;width:100%;"></div>
              <button class="btn btn-outline btn-sm" id="btnPNGInventariador">⬇ PNG</button>
            </div>
            <div class="grafico-card">
              <h3>Capturas por Almacén</h3>
              <div id="graficoAlmacen" style="height:300px;width:100%;"></div>
              <button class="btn btn-outline btn-sm" id="btnPNGAlmacen">⬇ PNG</button>
            </div>
            <div class="grafico-card">
              <h3>Top 5 Artículos</h3>
              <div id="graficoTopArticulos" style="height:300px;width:100%;"></div>
              <div id="leyendaTopArticulos" style="margin-top:0.5rem;font-size:0.875rem;color:#64748b;"></div>
              <button class="btn btn-outline btn-sm" id="btnPNGTop">⬇ PNG</button>
            </div>
          </div>
        </div>
      </details>
    </div>
  `;

  try {
    await init();
  } catch (err) {
    console.error('[Reportes] Error inicializando página:', err);
    setMsg('Error inicializando la página: ' + err.message, 'error');
  }
}

/* =========================================================
   Init / eventos
   ========================================================= */
async function init() {
  bindResize();
  bindEvents();

  const firstId = await cargarBarridos();

  if (!firstId) {
    setMsg('No hay barridos disponibles para analizar.', 'warn');
    mostrarVacio();
    return;
  }

  await recargarConBarrido(firstId);
}

function bindEvents() {
  document.getElementById('filtroBarrido').addEventListener('change', (e) => {
    const id = e.target.value || null;
    if (id) recargarConBarrido(id);
  });

  document.getElementById('btnCSVBarrido').addEventListener('click', () =>
    exportarCSV(tableData.barrido, COLS_BARRIDO, 'conteos_por_barrido'));
  document.getElementById('btnCSVInvSol').addEventListener('click', () =>
    exportarCSV(tableData.invSol, COLS_INVSOL, 'inventariador_solicitudes'));
  document.getElementById('btnDescargarTodo').addEventListener('click', descargarTodo);

  document.getElementById('btnPNGInventariador').addEventListener('click', () =>
    descargarPNG('graficoInventariador', 'capturas_por_inventariador'));
  document.getElementById('btnPNGAlmacen').addEventListener('click', () =>
    descargarPNG('graficoAlmacen', 'capturas_por_almacen'));
  document.getElementById('btnPNGTop').addEventListener('click', () =>
    descargarPNG('graficoTopArticulos', 'top_articulos'));

  // Ajustar ancho de columnas / redibujar gráficos al abrir un acordeón
  const ajustar = (secId, tableId) => {
    const sec = document.getElementById(secId);
    if (!sec) return;
    sec.addEventListener('toggle', () => {
      if (!sec.open) return;
      if (tableId) {
        const inst = dtInstances[tableId];
        if (inst) { try { inst.columns.adjust(); } catch { /* ignore */ } }
      } else {
        Object.values(chartInstances).forEach((c) => { try { c.resize(); } catch { /* ignore */ } });
      }
    });
  };
  ajustar('secBarrido', 'tablaBarrido');
  ajustar('secInvSol', 'tablaInvSolicitud');
  ajustar('secGraficos', null);
}

function bindResize() {
  if (resizeBound) return;
  resizeBound = true;
  window.addEventListener('resize', () => {
    Object.values(chartInstances).forEach((c) => { try { c.resize(); } catch { /* ignore */ } });
  });
}

async function cargarBarridos() {
  const select = document.getElementById('filtroBarrido');
  try {
    const result = await barridosService.list({ limit: 100 });
    const barridos = extractData(result);
    barridos.forEach((b) => {
      const opt = document.createElement('option');
      opt.value = b.id;
      opt.textContent = b.nombre;
      select.appendChild(opt);
    });
    if (barridos.length > 0) {
      const first = barridos[0].id;
      select.value = first; // auto-seleccionar el primer barrido
      return first;
    }
    return null;
  } catch (e) {
    console.error('[Reportes] Error cargando barridos:', e);
    setMsg('Error cargando barridos: ' + e.message, 'error');
    return null;
  }
}

async function recargarConBarrido(barridoId) {
  setMsg('Cargando datos del barrido...', 'info');
  await Promise.all([
    cargarTablaBarrido(barridoId),
    cargarTablaInvSol(barridoId),
    cargarGraficoInventariador(barridoId),
    cargarGraficoAlmacen(barridoId),
    cargarTopArticulos(barridoId),
  ]);
  setMsg('', 'info');
}

function mostrarVacio() {
  const b = document.getElementById('tablaBarridoContainer');
  const i = document.getElementById('tablaInvSolicitudContainer');
  if (b) b.innerHTML = '<p class="empty-state">Seleccione un barrido para ver sus conteos.</p>';
  if (i) i.innerHTML = '<p class="empty-state">Sin datos.</p>';
}

/* =========================================================
   DataTables (API vanilla, sin jQuery)
   ========================================================= */
function destroyTable(tableId) {
  if (dtInstances[tableId]) {
    try { dtInstances[tableId].destroy(); } catch { /* ignore */ }
    dtInstances[tableId] = null;
  }
}

function renderTable(containerId, tableId, html) {
  destroyTable(tableId);
  const container = document.getElementById(containerId);
  container.innerHTML = html;
  const el = document.getElementById(tableId);
  if (!el) return;
  try {
    dtInstances[tableId] = new DataTable(el, {
      pageLength: 25,
      order: [[0, 'asc']],
      language: DT_LANG,
    });
  } catch (err) {
    // Si DataTables falla, la tabla HTML simple ya queda visible.
    console.error('[Reportes] Error inicializando DataTable:', err);
    dtInstances[tableId] = null;
  }
}

function construirTabla(tableId, cols, rows) {
  return `
    <table id="${tableId}" class="data-table display" style="width:100%">
      <thead>
        <tr>${cols.map((c) => `<th>${c.label}</th>`).join('')}</tr>
      </thead>
      <tbody>
        ${rows.map((r) => `<tr>${cols.map((c) => `<td>${escapeHtml(c.get(r))}</td>`).join('')}</tr>`).join('')}
      </tbody>
    </table>
  `;
}

async function cargarTablaBarrido(barridoId) {
  const container = document.getElementById('tablaBarridoContainer');
  container.innerHTML = '<p class="loading">Cargando...</p>';
  try {
    const json = await apiGet(`/reportes-detallados/conteos-por-barrido${qsBarrido(barridoId)}`);
    const rows = extractData(json);
    tableData.barrido = rows;

    if (rows.length === 0) {
      destroyTable('tablaBarrido');
      container.innerHTML = '<p class="empty-state">No hay conteos activos para este barrido.</p>';
      return;
    }
    renderTable('tablaBarridoContainer', 'tablaBarrido', construirTabla('tablaBarrido', COLS_BARRIDO, rows));
  } catch (err) {
    console.error('[Reportes] Error tabla de conteos:', err);
    container.innerHTML = `<p class="form-error">${escapeHtml(err.message)}</p>`;
  }
}

async function cargarTablaInvSol(barridoId) {
  const container = document.getElementById('tablaInvSolicitudContainer');
  container.innerHTML = '<p class="loading">Cargando...</p>';
  try {
    const json = await apiGet(`/reportes-detallados/inventariador-solicitudes${qsBarrido(barridoId)}`);
    const rows = extractData(json);
    tableData.invSol = rows;

    if (rows.length === 0) {
      destroyTable('tablaInvSolicitud');
      container.innerHTML = '<p class="empty-state">Sin datos de inventariadores para este barrido.</p>';
      return;
    }
    renderTable('tablaInvSolicitudContainer', 'tablaInvSolicitud', construirTabla('tablaInvSolicitud', COLS_INVSOL, rows));
  } catch (err) {
    console.error('[Reportes] Error tabla inventariador/solicitudes:', err);
    container.innerHTML = `<p class="form-error">${escapeHtml(err.message)}</p>`;
  }
}

/* =========================================================
   Gráficos ECharts
   ========================================================= */
function getChart(domId) {
  const el = document.getElementById(domId);
  if (!el) return null;
  if (chartInstances[domId]) return chartInstances[domId];
  chartInstances[domId] = echarts.init(el);
  return chartInstances[domId];
}

function mostrarErrorGrafico(domId, err) {
  const el = document.getElementById(domId);
  if (el) el.innerHTML = `<p class="form-error">${escapeHtml(err.message || 'Error cargando gráfico')}</p>`;
  delete chartInstances[domId];
}

async function cargarGraficoInventariador(barridoId) {
  try {
    const json = await apiGet(`/reportes-detallados/capturas-por-inventariador${qsBarrido(barridoId)}`);
    const data = extractData(json);
    const chart = getChart('graficoInventariador');
    if (!chart) return;
    chart.setOption({
      title: { text: 'Capturas por Inventariador', left: 'center' },
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { left: '8%', right: '5%', bottom: '20%', containLabel: true },
      xAxis: { type: 'category', data: data.map((d) => d.inventariador), axisLabel: { rotate: 30, interval: 0 } },
      yAxis: { type: 'value' },
      series: [{ name: 'Capturas', type: 'bar', data: data.map((d) => d.total), itemStyle: { color: '#4f46e5' } }],
    }, true);
  } catch (err) {
    console.error('[Reportes] Error gráfico inventariador:', err);
    mostrarErrorGrafico('graficoInventariador', err);
  }
}

async function cargarGraficoAlmacen(barridoId) {
  try {
    const json = await apiGet(`/reportes-detallados/capturas-por-almacen${qsBarrido(barridoId)}`);
    const data = extractData(json);
    const chart = getChart('graficoAlmacen');
    if (!chart) return;
    chart.setOption({
      title: { text: 'Capturas por Almacén', left: 'center' },
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { left: '8%', right: '5%', bottom: '20%', containLabel: true },
      xAxis: { type: 'category', data: data.map((d) => d.almacen), axisLabel: { rotate: 30, interval: 0 } },
      yAxis: { type: 'value' },
      series: [{ name: 'Capturas', type: 'bar', data: data.map((d) => d.total), itemStyle: { color: '#059669' } }],
    }, true);
  } catch (err) {
    console.error('[Reportes] Error gráfico almacén:', err);
    mostrarErrorGrafico('graficoAlmacen', err);
  }
}

async function cargarTopArticulos(barridoId) {
  try {
    const json = await apiGet(`/reportes-detallados/top-articulos${qsBarrido(barridoId)}`);
    const data = extractData(json);
    const chart = getChart('graficoTopArticulos');
    if (!chart) return;
    chart.setOption({
      title: { text: 'Top 5 Artículos', left: 'center' },
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { left: '8%', right: '5%', bottom: '20%', containLabel: true },
      xAxis: { type: 'category', data: data.map((d) => d.codigo), axisLabel: { rotate: 30, interval: 0 } },
      yAxis: { type: 'value' },
      series: [{ name: 'Conteo Total', type: 'bar', data: data.map((d) => d.total_conteo), itemStyle: { color: '#d97706' } }],
    }, true);

    const leyenda = document.getElementById('leyendaTopArticulos');
    if (leyenda) {
      leyenda.innerHTML = data
        .map((d) => `<strong>${escapeHtml(d.codigo)}</strong> - ${escapeHtml(d.descripcion || '')}`)
        .join(' &nbsp;|&nbsp; ');
    }
  } catch (err) {
    console.error('[Reportes] Error gráfico top artículos:', err);
    mostrarErrorGrafico('graficoTopArticulos', err);
  }
}

/* =========================================================
   Exportaciones
   ========================================================= */
function exportarCSV(rows, cols, nombreArchivo) {
  if (!rows || rows.length === 0) {
    alert('No hay datos para exportar.');
    return;
  }
  const header = cols.map((c) => `"${c.label}"`).join(',');
  const body = rows.map((r) =>
    cols.map((c) => `"${String(c.get(r) ?? '').replace(/"/g, '""')}"`).join(',')
  );
  const csv = [header, ...body].join('\r\n');
  const blob = new Blob(['\uFEFF' + csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${nombreArchivo}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

function descargarPNG(domId, nombreArchivo) {
  const chart = chartInstances[domId];
  if (!chart) {
    alert('El gráfico aún no está listo.');
    return;
  }
  const url = chart.getDataURL({ type: 'png', pixelRatio: 2, backgroundColor: '#fff' });
  const a = document.createElement('a');
  a.href = url;
  a.download = `${nombreArchivo}.png`;
  a.click();
}

async function descargarTodo() {
  try {
    const json = await apiGet('/conteos/solicitudes-eliminacion');
    const pendientes = extractData(json);
    if (pendientes.length > 0) {
      alert('No se pueden descargar reportes: existen solicitudes de eliminación pendientes de revisión por administrador.');
      return;
    }
  } catch (e) {
    // Si no se puede verificar, no bloqueamos la descarga.
    console.warn('[Reportes] No se pudo verificar solicitudes pendientes:', e);
  }

  exportarCSV(tableData.barrido, COLS_BARRIDO, 'conteos_por_barrido');
  exportarCSV(tableData.invSol, COLS_INVSOL, 'inventariador_solicitudes');
  descargarPNG('graficoInventariador', 'capturas_por_inventariador');
  descargarPNG('graficoAlmacen', 'capturas_por_almacen');
  descargarPNG('graficoTopArticulos', 'top_articulos');
}
