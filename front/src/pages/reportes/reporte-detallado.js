import { conteosService } from '../../services/conteos.service.js';
import * as echarts from 'echarts';
import $ from 'jquery';
window.jQuery = $;
window.$ = $;
import 'datatables.net';
import '../../assets/styles/datatables-local.css';

const API_BASE = 'https://inventarios-d4uj.onrender.com/api';

function waitForJQueryDataTable() {
  return new Promise((resolve) => {
    const check = () => {
      if (window.jQuery && window.jQuery.fn && window.jQuery.fn.DataTable) {
        resolve();
      } else {
        setTimeout(check, 50);
      }
    };
    check();
  });
}

async function ensureJQueryDataTable() {
  await waitForJQueryDataTable();
}

export async function renderReporteDetallado(container) {
  container.innerHTML = `
    <div class="page-container">
      <header class="page-header">
        <div style="display:flex;align-items:center;gap:0.75rem;">
          <a href="#/dashboard" class="btn btn-outline btn-sm">&larr; Dashboard</a>
          <h1>Reportes de Inventario</h1>
        </div>
        <div style="display:flex;align-items:center;gap:1rem;">
          <select id="filtroBarrido" class="filter-select">
            <option value="">-- Todos los barridos --</option>
          </select>
          <button class="btn btn-primary btn-sm" id="btnDescargarTodo">⬇ Descargar reportes</button>
        </div>
      </header>

      <div class="page-hint" id="msgArea" style="color:#64748b;"></div>

      <!-- Sección 1: Tabla de conteos -->
      <details class="accordion-section" open>
        <summary>📦 Conteos por Barrido</summary>
        <div class="accordion-content">
          <div id="tablaBarridoContainer"></div>
          <button class="btn btn-outline btn-sm" id="btnCSVBarrido">⬇ CSV esta tabla</button>
        </div>
      </details>

      <!-- Sección 2: Inventariador vs Solicitudes -->
      <details class="accordion-section">
        <summary>👥 Inventariador vs Solicitudes de Eliminación</summary>
        <div class="accordion-content">
          <div id="tablaInvSolicitudContainer"></div>
          <button class="btn btn-outline btn-sm" id="btnCSVInvSol">⬇ CSV esta tabla</button>
        </div>
      </details>

      <!-- Sección 3-5: Gráficos -->
      <details class="accordion-section">
        <summary>📊 Gráficos Comparativos</summary>
        <div class="accordion-content">
          <div class="graficos-grid">
            <div class="grafico-card">
              <h3>Capturas por Inventariador</h3>
              <div id="graficoInventariador" style="height: 300px; width: 100%;"></div>
              <button class="btn btn-outline btn-sm" id="btnPNGInventariador">⬇ PNG</button>
            </div>
            <div class="grafico-card">
              <h3>Capturas por Almacén</h3>
              <div id="graficoAlmacen" style="height: 300px; width: 100%;"></div>
              <button class="btn btn-outline btn-sm" id="btnPNGAlmacen">⬇ PNG</button>
            </div>
            <div class="grafico-card">
              <h3>Top 5 Artículos</h3>
              <div id="graficoTopArticulos" style="height: 300px; width: 100%;"></div>
              <div id="leyendaTopArticulos" style="margin-top: 0.5rem; font-size: 0.875rem; color: #64748b;"></div>
              <button class="btn btn-outline btn-sm" id="btnPNGTop">⬇ PNG</button>
            </div>
          </div>
        </div>
      </details>
    </div>
  `;

  await init();
}

function authHeaders() {
  const token = localStorage.getItem('access_token');
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function setMsg(msg, type = 'info') {
  const el = document.getElementById('msgArea');
  if (el) {
    el.textContent = msg;
    el.style.color = type === 'error' ? '#dc2626' : type === 'warn' ? '#ca8a04' : '#64748b';
  }
}

function extractData(json) {
  if (Array.isArray(json)) return json;
  if (json && json.data && Array.isArray(json.data)) return json.data;
  return [];
}

async function init() {
  await waitForJQueryDataTable();
  await cargarBarridos();
  await cargarTodosLosDatos();

  document.getElementById('filtroBarrido').addEventListener('change', (e) => {
    const barridoId = e.target.value || null;
    cargarTablaBarrido(barridoId);
  });

  document.getElementById('btnCSVBarrido').addEventListener('click', () => exportarTabla('tablaBarrido', 'conteos_por_barrido'));
  document.getElementById('btnCSVInvSol').addEventListener('click', () => exportarTabla('tablaInvSolicitud', 'inventariador_solicitudes'));
  document.getElementById('btnDescargarTodo').addEventListener('click', descargarTodo);
  document.getElementById('btnPNGInventariador').addEventListener('click', () => descargarPNG('graficoInventariador', 'capturas_por_inventariador'));
  document.getElementById('btnPNGAlmacen').addEventListener('click', () => descargarPNG('graficoAlmacen', 'capturas_por_almacen'));
  document.getElementById('btnPNGTop').addEventListener('click', () => descargarPNG('graficoTopArticulos', 'top_articulos'));
}

async function cargarBarridos() {
  const select = document.getElementById('filtroBarrido');
  try {
    const result = await conteosService.list({ page: 1, limit: 200 });
    const barridos = extractData(result);
    const barridosUnicos = [];
    const seen = new Set();
    for (const c of barridos) {
      if (c.barrido && !seen.has(c.barrido)) {
        seen.add(c.barrido);
        const opt = document.createElement('option');
        opt.value = c.barrido_id || c.barrido;
        opt.textContent = c.barrido;
        select.appendChild(opt);
      }
    }
    if (barridosUnicos.length === 0 && barridos.length > 0) {
      setMsg('No se encontraron barridos únicos en los conteos.', 'warn');
    }
  } catch (e) {
    console.error('[Reportes] Error cargando barridos', e);
    setMsg('Error cargando barridos: ' + e.message, 'error');
  }
}

async function cargarTodosLosDatos() {
  await cargarTablaBarrido(null);
  await cargarTablaInvSolicitud();
  await cargarGraficoInventariador();
  await cargarGraficoAlmacen();
  await cargarTopArticulos();
}

async function cargarTablaBarrido(barridoId) {
  const container = document.getElementById('tablaBarridoContainer');
  container.innerHTML = '<p class="loading">Cargando...</p>';

  try {
    const qs = new URLSearchParams();
    if (barridoId) qs.set('barrido', barridoId);
    qs.set('page', '1');
    qs.set('limit', '1000');
    const resp = await fetch(`${API_BASE}/conteos?${qs}`, {
      headers: authHeaders(),
    });
    if (!resp.ok) {
      const errData = await resp.json().catch(() => ({}));
      throw new Error(errData.error?.message || `Error ${resp.status}`);
    }
    const json = await resp.json();
    const rows = extractData(json);

    if (rows.length === 0) {
      container.innerHTML = '<p class="empty-state">No hay conteos para mostrar.</p>';
      return;
    }

    container.innerHTML = `
      <table id="tablaBarrido" class="data-table display" style="width:100%">
        <thead>
          <tr>
            <th>Código</th><th>Descripción</th><th>Ubicación</th><th>Conteo</th><th>Presentación</th><th>Unid x Pres.</th><th>Conteo Base</th><th>Almacén</th><th>Estado Artículo</th><th>Serie/Lote</th><th>Fecha</th>
          </tr>
        </thead>
        <tbody>
          ${rows.map(c => `
            <tr>
              <td>${c.codigo}</td><td>${c.descripcion || ''}</td><td>${c.ubicacion}</td>
              <td>${c.conteo}</td><td>${c.cunidad || '-'}</td><td>${c.unidades_por_presentacion || '-'}</td>
              <td>${c.conteo_base || c.conteo}</td><td>${c.almacen_descripcion || c.almacen || '-'}</td>
              <td>${c.estado_descripcion || c.estado || '-'}</td><td>${c.serie_lote || '-'}</td>
              <td>${new Date(c.created_at).toLocaleDateString()}</td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    `;

    await new Promise(resolve => setTimeout(resolve, 100));
    if ($.fn.DataTable.isDataTable('#tablaBarrido')) {
      $('#tablaBarrido').DataTable().destroy();
    }
    $('#tablaBarrido').DataTable({
      pageLength: 25,
      order: [[0, 'asc']],
      language: { url: '//cdn.datatables.net/plug-ins/1.13.6/i18n/es-ES.json' }
    });
  } catch (err) {
    container.innerHTML = `<p class="form-error">${err.message}</p>`;
    console.error('[Reportes] Error cargando tabla barrido:', err);
  }
}

async function cargarTablaInvSolicitud() {
  const container = document.getElementById('tablaInvSolicitudContainer');
  container.innerHTML = '<p class="loading">Cargando...</p>';

  try {
    const resp = await fetch(`${API_BASE}/conteos/solicitudes-eliminacion`, {
      headers: authHeaders(),
    });
    if (!resp.ok) {
      // Si el endpoint no existe, mostrar vacío sin error
      if (resp.status === 404) {
        container.innerHTML = '<p class="empty-state">No hay solicitudes de eliminación.</p>';
        return;
      }
      const errData = await resp.json().catch(() => ({}));
      throw new Error(errData.error?.message || `Error ${resp.status}`);
    }
    const json = await resp.json();
    const data = extractData(json);

    container.innerHTML = `
      <table id="tablaInvSolicitud" class="data-table display" style="width:100%">
        <thead>
          <tr><th>Inventariador</th><th>Total Capturas</th><th>Solicitudes Eliminación</th></tr>
        </thead>
        <tbody>
          ${data.map(d => `
            <tr>
              <td>${d.inventariador}</td><td>${d.total_capturas}</td><td>${d.solicitudes_eliminacion}</td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    `;

    await new Promise(resolve => setTimeout(resolve, 100));
    if ($.fn.DataTable.isDataTable('#tablaInvSolicitud')) $('#tablaInvSolicitud').DataTable().destroy();
    $('#tablaInvSolicitud').DataTable({
      pageLength: 25,
      language: { url: '//cdn.datatables.net/plug-ins/1.13.6/i18n/es-ES.json' }
    });
  } catch (err) {
    container.innerHTML = `<p class="form-error">${err.message}</p>`;
    console.error('[Reportes] Error cargando tabla inventariador:', err);
  }
}

async function cargarGraficoInventariador() {
  try {
    const resp = await fetch(`${API_BASE}/conteos?page=1&limit=1000`, {
      headers: authHeaders(),
    });
    if (!resp.ok) throw new Error('Error cargando datos');
    const json = await resp.json();
    const data = extractData(json);

    const mapa = {};
    data.forEach(c => {
      const inv = c.inventariador_id || 'Desconocido';
      if (!mapa[inv]) mapa[inv] = 0;
      mapa[inv] += Number(c.conteo || 0);
    });

    const chartDom = document.getElementById('graficoInventariador');
    const myChart = echarts.init(chartDom);
    const option = {
      title: { text: 'Capturas por Inventariador', left: 'center' },
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      xAxis: { type: 'category', data: Object.keys(mapa), axisLabel: { rotate: 30 } },
      yAxis: { type: 'value' },
      series: [{ name: 'Capturas', type: 'bar', data: Object.values(mapa), itemStyle: { color: '#4f46e5' } }]
    };
    myChart.setOption(option);
    window.addEventListener('resize', () => myChart.resize());
  } catch (err) {
    console.error('[Reportes] Error gráfico inventariador:', err);
    const el = document.getElementById('graficoInventariador');
    if (el) el.innerHTML = '<p class="form-error">Error cargando gráfico</p>';
  }
}

async function cargarGraficoAlmacen() {
  try {
    const resp = await fetch(`${API_BASE}/conteos?page=1&limit=1000`, {
      headers: authHeaders(),
    });
    if (!resp.ok) throw new Error('Error cargando datos');
    const json = await resp.json();
    const data = extractData(json);

    const mapa = {};
    data.forEach(c => {
      const alm = c.almacen_descripcion || c.almacen || 'Sin almacén';
      if (!mapa[alm]) mapa[alm] = 0;
      mapa[alm] += Number(c.conteo || 0);
    });

    const chartDom = document.getElementById('graficoAlmacen');
    const myChart = echarts.init(chartDom);
    const option = {
      title: { text: 'Capturas por Almacén', left: 'center' },
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      xAxis: { type: 'category', data: Object.keys(mapa), axisLabel: { rotate: 30 } },
      yAxis: { type: 'value' },
      series: [{ name: 'Capturas', type: 'bar', data: Object.values(mapa), itemStyle: { color: '#059669' } }]
    };
    myChart.setOption(option);
    window.addEventListener('resize', () => myChart.resize());
  } catch (err) {
    console.error('[Reportes] Error gráfico almacén:', err);
    const el = document.getElementById('graficoAlmacen');
    if (el) el.innerHTML = '<p class="form-error">Error cargando gráfico</p>';
  }
}

async function cargarTopArticulos() {
  try {
    const resp = await fetch(`${API_BASE}/conteos?page=1&limit=1000`, {
      headers: authHeaders(),
    });
    if (!resp.ok) throw new Error('Error cargando datos');
    const json = await resp.json();
    const data = extractData(json);

    const mapa = {};
    data.forEach(c => {
      if (!mapa[c.codigo]) {
        mapa[c.codigo] = { codigo: c.codigo, descripcion: c.descripcion || '', total: 0 };
      }
      mapa[c.codigo].total += Number(c.conteo || 0);
    });

    const top = Object.values(mapa)
      .sort((a, b) => b.total - a.total)
      .slice(0, 5);

    const chartDom = document.getElementById('graficoTopArticulos');
    const myChart = echarts.init(chartDom);
    const option = {
      title: { text: 'Top 5 Artículos', left: 'center' },
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      xAxis: { type: 'category', data: top.map(d => d.codigo), axisLabel: { rotate: 30 } },
      yAxis: { type: 'value' },
      series: [{ name: 'Conteo Total', type: 'bar', data: top.map(d => d.total), itemStyle: { color: '#d97706' } }]
    };
    myChart.setOption(option);
    window.addEventListener('resize', () => myChart.resize());

    const leyenda = document.getElementById('leyendaTopArticulos');
    if (leyenda) {
      const items = top.map(d => `<strong>${d.codigo}</strong> - ${d.descripcion || ''}`);
      leyenda.innerHTML = items.join(' &nbsp;|&nbsp; ');
    }
  } catch (err) {
    console.error('[Reportes] Error gráfico top artículos:', err);
    const el = document.getElementById('graficoTopArticulos');
    if (el) el.innerHTML = '<p class="form-error">Error cargando gráfico</p>';
  }
}

function exportarTabla(tableId, nombreArchivo) {
  const table = document.getElementById(tableId);
  if (!table) return;
  const headers = [];
  table.querySelectorAll('thead th').forEach(th => headers.push(th.textContent));
  const rows = [headers.join(',')];

  table.querySelectorAll('tbody tr').forEach(tr => {
    const cols = [];
    tr.querySelectorAll('td').forEach(td => cols.push('"' + td.textContent.replace(/"/g, '""') + '"'));
    rows.push(cols.join(','));
  });

  const csv = rows.join('\n');
  const blob = new Blob(['\uFEFF' + csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${nombreArchivo}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

function descargarPNG(canvasId, nombreArchivo) {
  const chartDom = document.getElementById(canvasId);
  if (!chartDom) {
    alert('El gráfico aún no está listo');
    return;
  }
  const canvas = chartDom.querySelector('canvas');
  if (!canvas) {
    alert('No se encontró el canvas del gráfico');
    return;
  }
  const url = canvas.toDataURL('image/png');
  const a = document.createElement('a');
  a.href = url;
  a.download = `${nombreArchivo}.png`;
  a.click();
}

async function descargarTodo() {
  try {
    const resp = await fetch(`${API_BASE}/conteos/solicitudes-eliminacion`, {
      headers: authHeaders(),
    });
    if (resp.ok) {
      const data = await resp.json();
      if (data && data.length > 0) {
        alert('No se pueden descargar reportes: existen solicitudes de eliminación pendientes de revisión por administrador.');
        return;
      }
    }
  } catch (e) {
    // Si el endpoint no existe, continuar con la descarga
  }

  exportarTabla('tablaBarrido', 'conteos_por_barrido');
  exportarTabla('tablaInvSolicitud', 'inventariador_solicitudes');
  descargarPNG('graficoInventariador', 'capturas_por_inventariador');
  descargarPNG('graficoAlmacen', 'capturas_por_almacen');
  descargarPNG('graficoTopArticulos', 'top_articulos');
}
