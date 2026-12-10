import { conteosService } from '../../services/conteos.service.js';
import { barridosService } from '../../services/barridos.service.js';
import { catalogosService } from '../../services/catalogos.service.js';
import { planillasService } from '../../services/planillas.service.js';

// ------------------------------------------------------------
// Revisar Capturas (admin): listado general con edicion de
// presentacion / codigo y pestaña de duplicados con acciones en masa.
// ------------------------------------------------------------

const LIMIT = 25;

let currentPage = 1;
let currentBarridoId = '';
let currentEstado = 'activo';
let currentSearch = '';
let currentTab = 'capturas';

let barridos = [];
let presentaciones = [];      // catalogo CUNIDAD
let duplicados = [];          // grupos cargados
let seleccion = new Set();    // ids marcados en la pestaña de duplicados
let filaEnEdicion = null;     // conteo abierto en el modal
let cargandoDuplicados = false;

export async function renderRevisarCapturas(container) {
  container.innerHTML = `
    <div class="page-container">
      <header class="page-header">
        <div style="display:flex;align-items:center;gap:0.75rem;">
          <a href="#/dashboard" class="btn btn-outline btn-sm">&larr; Dashboard</a>
          <h1>Revisar Capturas</h1>
        </div>
      </header>

      <p class="page-hint">
        Revisa y corrige las capturas: cambia la <strong>presentacion</strong> (agregando las
        unidades por presentacion) o el <strong>codigo del articulo</strong> (la descripcion se
        actualiza con la del codigo corregido si existe en la maestra).
        En la pestaña <strong>Duplicados</strong> puedes marcar capturas repetidas para
        eliminarlas o desactivarlas.
      </p>

      <div class="tabs">
        <button class="tab active" data-tab="capturas" id="tabCapturas">Capturas</button>
        <button class="tab" data-tab="duplicados" id="tabDuplicados">Duplicados <span id="dupCount" class="badge badge-tabla" style="display:none;">0</span></button>
      </div>

      <div id="contentCapturas" class="tab-content active">
        <div class="filters-bar">
          <select id="filterBarrido" class="filter-select">
            <option value="">Todos los barridos</option>
          </select>
          <select id="filterEstado" class="filter-select">
            <option value="activo">Solo activos</option>
            <option value="desactivado">Solo desactivados</option>
            <option value="">Todos</option>
          </select>
          <input type="text" id="searchInput" class="filter-input" placeholder="Buscar por codigo, ubicacion o serie...">
          <button class="btn btn-outline btn-sm" id="btnRecargar">Recargar</button>
        </div>

        <div id="tableContainer" class="table-container"></div>
        <div id="paginationContainer" class="pagination"></div>
      </div>

      <div id="contentDuplicados" class="tab-content">
        <div class="duplicados-toolbar">
          <span id="selInfo">Ninguna captura marcada</span>
          <button class="btn btn-outline btn-sm" id="btnSelTodos">Marcar todo</button>
          <button class="btn btn-sm btn-warn" id="btnDesactivar" disabled>&#128722; Desactivar marcadas</button>
          <button class="btn btn-sm btn-danger" id="btnEliminar" disabled>&#128465; Eliminar marcadas</button>
        </div>
        <div id="dupContainer" class="table-container"></div>
      </div>
    </div>

    <div id="modalOverlay" class="modal-overlay" style="display:none;">
      <div class="modal">
        <div class="modal-header">
          <h2 id="modalTitle">Editar captura</h2>
          <button class="modal-close" id="modalClose">&times;</button>
        </div>
        <form id="modalForm" novalidate>
          <div id="modalContext"></div>
          <div id="modalBody"></div>
          <div id="modalAviso" class="form-success" style="display:none;"></div>
          <div id="modalError" class="form-error" style="display:none;"></div>
          <div class="modal-actions">
            <button type="button" class="btn btn-outline btn-sm" id="modalCancel">Cancelar</button>
            <button type="submit" class="btn btn-primary btn-sm" id="modalSubmit">Guardar</button>
          </div>
        </form>
      </div>
    </div>
  `;

  await Promise.all([cargarBarridos(), cargarPresentaciones()]);
  bindEvents();
  await Promise.all([loadCapturas(), cargarDuplicados()]);
}

// ------------------------------------------------------------
// Cargas iniciales
// ------------------------------------------------------------
async function cargarBarridos() {
  try {
    const res = await barridosService.list({ limit: 100 });
    barridos = res.data || [];
    const sel = document.getElementById('filterBarrido');
    sel.innerHTML = '<option value="">Todos los barridos</option>' +
      barridos.map(b => `<option value="${b.id}">${esc(b.nombre)}</option>`).join('');
  } catch (err) {
    console.error('[RevisarCapturas] Barridos failed:', err.message);
  }
}

async function cargarPresentaciones() {
  try {
    const res = await catalogosService.getActivos('CUNIDAD');
    presentaciones = res.data || [];
  } catch (err) {
    console.error('[RevisarCapturas] CUNIDAD failed:', err.message);
    presentaciones = [];
  }
}

// ------------------------------------------------------------
// Eventos
// ------------------------------------------------------------
function bindEvents() {
  document.querySelectorAll('.tab[data-tab]').forEach(btn => {
    btn.addEventListener('click', () => activarTab(btn.dataset.tab));
  });
  document.getElementById('filterBarrido').addEventListener('change', (e) => {
    currentBarridoId = e.target.value;
    currentPage = 1;
    loadCapturas();
    cargarDuplicados();
  });
  document.getElementById('filterEstado').addEventListener('change', (e) => {
    currentEstado = e.target.value;
    currentPage = 1;
    loadCapturas();
  });
  document.getElementById('searchInput').addEventListener('input', debounce(() => {
    currentSearch = document.getElementById('searchInput').value.trim();
    currentPage = 1;
    loadCapturas();
  }, 400));
  document.getElementById('btnRecargar').addEventListener('click', () => {
    currentPage = 1;
    loadCapturas();
    cargarDuplicados();
  });

  document.getElementById('btnSelTodos').addEventListener('click', () => {
    const ids = duplicados.flatMap(g => g.filas.map(f => f.id));
    if (seleccion.size === ids.length) {
      seleccion.clear();
    } else {
      seleccion = new Set(ids);
    }
    pintarDuplicados();
  });
  document.getElementById('btnDesactivar').addEventListener('click', () => accionDuplicados('desactivar'));
  document.getElementById('btnEliminar').addEventListener('click', () => accionDuplicados('eliminar'));

  // Fallback por si la tabla de duplicados pinta antes que la de capturas.
  window._accionIndividual = (id, accion) => accionDuplicados(accion, [id]);

  document.getElementById('modalClose').addEventListener('click', closeModal);
  document.getElementById('modalCancel').addEventListener('click', closeModal);
  document.getElementById('modalOverlay').addEventListener('click', (e) => {
    if (e.target === e.currentTarget) closeModal();
  });
  document.getElementById('modalForm').addEventListener('submit', guardarEdicion);
}

function activarTab(tab) {
  currentTab = tab;
  document.querySelectorAll('.tab[data-tab]').forEach(b => {
    b.classList.toggle('active', b.dataset.tab === tab);
  });
  document.getElementById('contentCapturas').classList.toggle('active', tab === 'capturas');
  document.getElementById('contentDuplicados').classList.toggle('active', tab === 'duplicados');

  if (tab === 'duplicados' && !cargandoDuplicados && duplicados.length === 0) {
    cargarDuplicados();
  }
}

// ------------------------------------------------------------
// Pestaña 1: listado de capturas
// ------------------------------------------------------------
async function loadCapturas() {
  const tableEl = document.getElementById('tableContainer');
  tableEl.innerHTML = '<p class="loading">Cargando...</p>';

  try {
    const params = { page: currentPage, limit: LIMIT, estado_conteo: currentEstado || undefined };
    if (currentBarridoId) params.barrido_id = currentBarridoId;
    if (currentSearch) params.search = currentSearch;

    const result = await conteosService.list(params);
    const data = result.data || [];
    const meta = result.meta || {};

    if (!data.length) {
      tableEl.innerHTML = '<p class="empty-state">No se encontraron capturas.</p>';
      document.getElementById('paginationContainer').innerHTML = '';
      return;
    }

    tableEl.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>Codigo</th>
            <th>Descripcion</th>
            <th>Ubicacion</th>
            <th>Conteo</th>
            <th>Presentacion</th>
            <th>Conteo Base</th>
            <th>Serie/Lote</th>
            <th>Almacen</th>
            <th>Inventariador</th>
            <th>Fecha</th>
            <th>Estado</th>
            <th>Acciones</th>
          </tr>
        </thead>
        <tbody>
          ${data.map(c => `
            <tr>
              <td>${c.id}</td>
              <td><strong>${esc(c.codigo)}</strong></td>
              <td>${esc(c.descripcion || '')}</td>
              <td>${esc(c.ubicacion)}</td>
              <td>${c.conteo}</td>
              <td>${esc(c.cunidad || '-')}${c.unidades_por_presentacion ? ` <small>(x${c.unidades_por_presentacion})</small>` : ''}</td>
              <td>${c.conteo_base}</td>
              <td>${esc(c.serie_lote || '-')}</td>
              <td>${esc(c.almacen || '-')}</td>
              <td>${esc(nombrePerfil(c.perfiles))}</td>
              <td>${fechaCorta(c.created_at)}</td>
              <td>${estadoConteoBadge(c)}</td>
              <td class="actions-cell">
                <button class="btn-icon" title="Revisar / editar" onclick="window._editarConteo(${c.id})">&#9998;</button>
                ${c.estado_conteo === 'activo'
                  ? `<button class="btn-icon btn-warn" title="Desactivar" onclick="window._accionIndividual(${c.id}, 'desactivar')">&#128722;</button>`
                  : `<button class="btn-icon btn-success" title="Reactivar" onclick="window._accionIndividual(${c.id}, 'activar')">&#10003;</button>`}
              </td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    `;

    window._editarConteo = (id) => {
      const fila = data.find(c => c.id === id);
      if (fila) openEditModal(fila);
    };
    window._accionIndividual = (id, accion) => accionDuplicados(accion, [id]);

    renderPagination(meta);
  } catch (err) {
    console.error('[RevisarCapturas] Load failed:', err.message);
    tableEl.innerHTML = `<p class="form-error" style="display:block;">${esc(err.message)}</p>`;
  }
}

function renderPagination(meta) {
  const pag = document.getElementById('paginationContainer');
  if (!meta || !meta.totalPages || meta.totalPages <= 1) { pag.innerHTML = ''; return; }

  let html = '';
  if (currentPage > 1) html += `<button class="btn btn-outline btn-sm" data-page="${currentPage - 1}">Anterior</button>`;
  const inicio = Math.max(1, currentPage - 3);
  const fin = Math.min(meta.totalPages, currentPage + 3);
  for (let i = inicio; i <= fin; i++) {
    html += `<button class="btn btn-sm ${i === currentPage ? 'btn-primary' : 'btn-outline'}" data-page="${i}">${i}</button>`;
  }
  if (currentPage < meta.totalPages) html += `<button class="btn btn-outline btn-sm" data-page="${currentPage + 1}">Siguiente</button>`;
  html += `<span class="pagination-info">${meta.total} registros</span>`;
  pag.innerHTML = html;

  pag.querySelectorAll('button[data-page]').forEach(btn => {
    btn.addEventListener('click', () => {
      currentPage = parseInt(btn.dataset.page, 10);
      loadCapturas();
    });
  });
}

// ------------------------------------------------------------
// Pestaña 2: duplicados
// ------------------------------------------------------------
async function cargarDuplicados() {
  if (cargandoDuplicados) return;
  cargandoDuplicados = true;
  const el = document.getElementById('dupContainer');
  if (el) el.innerHTML = '<p class="loading">Buscando duplicados...</p>';

  try {
    const params = {};
    if (currentBarridoId) params.barrido_id = currentBarridoId;
    const res = await conteosService.duplicados(params);
    duplicados = res.data || [];
    seleccion = new Set();

    const badge = document.getElementById('dupCount');
    badge.textContent = duplicados.length;
    badge.style.display = duplicados.length ? 'inline-block' : 'none';

    pintarDuplicados();
  } catch (err) {
    console.error('[RevisarCapturas] Duplicados failed:', err.message);
    if (el) el.innerHTML = `<p class="form-error" style="display:block;">${esc(err.message)}</p>`;
  } finally {
    cargandoDuplicados = false;
  }
}

function pintarDuplicados() {
  const el = document.getElementById('dupContainer');
  if (!el) return;

  if (!duplicados.length) {
    el.innerHTML = '<p class="empty-state">No se encontraron capturas duplicadas.</p>';
    actualizarToolbar();
    return;
  }

  let filaIdx = 0;
  const filas = duplicados.map((g, i) => {
    const encabezado = `
      <tr class="grupo-duplicado">
        <td colspan="4">
          Grupo ${i + 1}: <strong>${esc(g.codigo)}</strong>
          &middot; serie <strong>${esc(g.serie_lote || '-')}</strong>
          &middot; almacén <strong>${esc(g.almacen || '-')}</strong>
          &middot; ubicación <strong>${esc(g.ubicacion || '-')}</strong>
        </td>
        <td colspan="5">
          <span class="badge ${g.identicos ? 'badge-estado-activo' : 'badge-estado-inactivo'}">
            ${g.identicos ? 'Conteos identicos' : 'Conteos distintos'}
          </span>
          &nbsp; ${g.total_filas} capturas
        </td>
      </tr>`;

    const filasGrupo = g.filas.map(f => {
      filaIdx++;
      return `
        <tr>
          <td><input type="checkbox" class="dup-check" data-id="${f.id}" ${seleccion.has(f.id) ? 'checked' : ''}></td>
          <td>${filaIdx}</td>
          <td>${esc(f.conteo)}${f.cunidad ? ` ${esc(f.cunidad)}` : ''}</td>
          <td>${f.conteo_base}</td>
          <td>${esc(f.inventariador)}</td>
          <td>${fechaCorta(f.created_at)}</td>
          <td>${f.solicita_eliminacion ? '<span class="badge badge-estado-inactivo">Solicitud pendiente</span>' : ''}</td>
          <td>
            <button class="btn-icon" title="Revisar / editar" onclick="window._editarDuplicado(${f.id})">&#9998;</button>
          </td>
          <td>
            <button class="btn-icon btn-warn" title="Desactivar" onclick="window._accionIndividual(${f.id}, 'desactivar')">&#128722;</button>
            <button class="btn-icon btn-danger" title="Eliminar" onclick="window._accionIndividual(${f.id}, 'eliminar')">&#128465;</button>
          </td>
        </tr>`;
    }).join('');

    return encabezado + filasGrupo;
  }).join('');

  el.innerHTML = `
    <table class="data-table">
      <thead>
        <tr>
          <th><input type="checkbox" id="chkTodo" ${seleccion.size && seleccion.size === duplicados.flatMap(g => g.filas).length ? 'checked' : ''}></th>
          <th>#</th>
          <th>Conteo</th>
          <th>Conteo Base</th>
          <th>Inventariador</th>
          <th>Fecha</th>
          <th>Nota</th>
          <th>Editar</th>
          <th>Acciones</th>
        </tr>
      </thead>
      <tbody>${filas}</tbody>
    </table>
  `;

  el.querySelectorAll('.dup-check').forEach(chk => {
    chk.addEventListener('change', (e) => {
      const id = parseInt(e.target.dataset.id, 10);
      if (e.target.checked) seleccion.add(id); else seleccion.delete(id);
      actualizarToolbar();
    });
  });
  const chkTodo = document.getElementById('chkTodo');
  if (chkTodo) {
    chkTodo.addEventListener('change', (e) => {
      const ids = duplicados.flatMap(g => g.filas.map(f => f.id));
      seleccion = e.target.checked ? new Set(ids) : new Set();
      el.querySelectorAll('.dup-check').forEach(c => { c.checked = e.target.checked; });
      actualizarToolbar();
    });
  }

  window._editarDuplicado = (id) => {
    for (const g of duplicados) {
      const fila = g.filas.find(f => f.id === id);
      if (fila) {
        openEditModal({
          id: fila.id,
          codigo: g.codigo,
          descripcion: g.descripcion,
          ubicacion: g.ubicacion,
          conteo: fila.conteo,
          cunidad: fila.cunidad,
          unidades_por_presentacion: fila.unidades_por_presentacion,
          conteo_base: fila.conteo_base,
          serie_lote: g.serie_lote,
          almacen: g.almacen,
          barrido: g.barrido,
          barrido_id: g.barrido_id,
          created_at: fila.created_at,
          inventariador: fila.inventariador,
          estado_conteo: fila.estado_conteo,
        });
        return;
      }
    }
  };

  actualizarToolbar();
}

function actualizarToolbar() {
  const info = document.getElementById('selInfo');
  const btnDes = document.getElementById('btnDesactivar');
  const btnEli = document.getElementById('btnEliminar');
  if (!info) return;
  info.textContent = seleccion.size
    ? `${seleccion.size} captura(s) marcada(s)`
    : 'Ninguna captura marcada';
  btnDes.disabled = seleccion.size === 0;
  btnEli.disabled = seleccion.size === 0;
}

async function accionDuplicados(accion, ids = null) {
  const targets = ids || [...seleccion];
  if (!targets.length) return;

  const textos = {
    eliminar: `ELIMINAR fisicamente ${targets.length} captura(s)? Esta accion no se puede deshacer.`,
    desactivar: `DESACTIVAR ${targets.length} captura(s)? Quedaran para auditoria y no apareceran en el export CSV.`,
    activar: `REACTIVAR ${targets.length} captura(s)?`,
  };
  if (!confirm(textos[accion])) return;

  try {
    // El backend acepta maximo 200 ids por llamada: se manda en tandas.
    const TANDA = 200;
    let procesados = 0;
    let mensaje = null;
    for (let i = 0; i < targets.length; i += TANDA) {
      const res = await conteosService.accionesMasivas(targets.slice(i, i + TANDA), accion);
      const body = res && res.data ? res.data : res;
      if (body && typeof body.procesados === 'number') procesados += body.procesados;
      if (body && body.message) mensaje = body.message;
    }
    alert(mensaje || `Accion aplicada a ${procesados} captura(s).`);
    if (!ids) seleccion = new Set();
    await Promise.all([loadCapturas(), cargarDuplicados()]);
  } catch (err) {
    console.error('[RevisarCapturas] Accion failed:', err.message);
    alert('Error: ' + err.message);
  }
}

// ------------------------------------------------------------
// Modal de edicion (presentacion + codigo)
// ------------------------------------------------------------
function openEditModal(fila) {
  filaEnEdicion = fila;

  document.getElementById('modalTitle').textContent = `Editar captura #${fila.id}`;
  document.getElementById('modalContext').innerHTML = `
    <div class="modal-context">
      <div><span>Barrido</span><strong>${esc(fila.barrido || '-')}</strong></div>
      <div><span>Ubicacion</span><strong>${esc(fila.ubicacion || '-')}</strong></div>
      <div><span>Serie/Lote</span><strong>${esc(fila.serie_lote || '-')}</strong></div>
      <div><span>Almacen</span><strong>${esc(fila.almacen || '-')}</strong></div>
      <div><span>Conteo capturado</span><strong>${fila.conteo}</strong></div>
      <div><span>Inventariador</span><strong>${esc(fila.inventariador || nombrePerfil(fila.perfiles))}</strong></div>
    </div>
  `;

  document.getElementById('modalBody').innerHTML = `
    <div class="form-group">
      <label for="m_codigo">Codigo del articulo</label>
      <input type="text" id="m_codigo" maxlength="50" value="${esc(fila.codigo || '')}" required>
      <small class="hint">Si el codigo corregido existe en la maestra, la descripcion se actualiza sola.</small>
    </div>
    <div class="form-group">
      <label for="m_descripcion">Descripcion</label>
      <input type="text" id="m_descripcion" maxlength="255" value="${esc(fila.descripcion || '')}" readonly>
      <small class="hint" id="descHint">Se actualiza sola con la descripcion del codigo corregido (si existe en la maestra).</small>
    </div>
    <div class="form-group">
      <label for="m_cunidad">Presentacion</label>
      <select id="m_cunidad">
        ${opcionesPresentacion(fila.cunidad)}
      </select>
    </div>
    <div class="form-group" id="uppGroup" style="display:${requiereUpp(fila.cunidad) ? 'block' : 'none'};">
      <label for="m_upp">Unidades por presentacion</label>
      <input type="number" id="m_upp" min="1" step="1" value="${fila.unidades_por_presentacion || ''}" placeholder="Ej: 72">
    </div>
    <div class="result-box" id="previewBase"></div>
  `;

  document.getElementById('m_cunidad').addEventListener('change', () => {
    const cunidad = document.getElementById('m_cunidad').value;
    document.getElementById('uppGroup').style.display = requiereUpp(cunidad) ? 'block' : 'none';
    actualizarPreview();
  });
  document.getElementById('m_upp').addEventListener('input', actualizarPreview);
  document.getElementById('m_codigo').addEventListener('change', sincronizarDescripcion);
  document.getElementById('m_codigo').addEventListener('blur', sincronizarDescripcion);

  document.getElementById('modalError').style.display = 'none';
  document.getElementById('modalAviso').style.display = 'none';
  document.getElementById('modalOverlay').style.display = 'flex';
  actualizarPreview();
  document.getElementById('m_codigo').focus();
}

function closeModal() {
  document.getElementById('modalOverlay').style.display = 'none';
  filaEnEdicion = null;
}

function requiereUpp(cunidad) {
  return !!cunidad && !esUnidad(cunidad);
}

/**
 * Opciones del select de presentacion.  Si la captura ya trae una
 * presentacion que no esta en el catalogo (o el catalogo no cargo), se
 * agrega igual para no perderla sin querer al guardar.
 */
function opcionesPresentacion(actual) {
  const actualUp = actual ? String(actual).toUpperCase().trim() : '';
  let html = `<option value="" ${!actualUp ? 'selected' : ''}>-- Sin presentacion --</option>`;
  html += `<option value="UNIDAD" ${actualUp === 'UNIDAD' ? 'selected' : ''}>UNIDAD</option>`;

  const enCatalogo = new Set(['UNIDAD']);
  for (const p of presentaciones) {
    const id = String(p.id_elemento || '').toUpperCase().trim();
    if (!id || enCatalogo.has(id)) continue;
    enCatalogo.add(id);
    html += `<option value="${esc(p.id_elemento)}" ${actualUp === id ? 'selected' : ''}>${esc(p.descripcion || p.id_elemento)}</option>`;
  }

  if (actualUp && actualUp !== 'UNIDAD' && !enCatalogo.has(actualUp)) {
    html += `<option value="${esc(actual)}" selected>${esc(actual)} (no esta en el catalogo)</option>`;
  }

  return html;
}

function esUnidad(cunidad) {
  return !cunidad || ['UNIDAD', 'UND', 'UNITS'].includes(String(cunidad).toUpperCase().trim());
}

function actualizarPreview() {
  const el = document.getElementById('previewBase');
  if (!el || !filaEnEdicion) return;
  const conteo = Number(filaEnEdicion.conteo) || 0;
  const cunidad = document.getElementById('m_cunidad').value;
  const upp = Number(document.getElementById('m_upp').value) || 0;
  const base = requiereUpp(cunidad) && upp ? conteo * upp : conteo;

  el.innerHTML = `
    <div class="result-success">
      <strong>Conteo Base resultante:</strong>
      ${conteo} ${esc(cunidad || 'unidades')}${requiereUpp(cunidad) && upp ? ` &times; ${upp}` : ''}
      = <strong>${base}</strong>
      ${requiereUpp(cunidad) && !upp
        ? '<br><small>Indica las unidades por presentacion para completar el calculo.</small>'
        : ''}
    </div>
  `;
}

/**
 * Si el codigo nuevo existe en la maestra del barrido, la descripcion pasa
 * a ser la de ese articulo; si no, se conserva la actual y se avisa.
 */
async function sincronizarDescripcion() {
  const inputCodigo = document.getElementById('m_codigo');
  const inputDesc = document.getElementById('m_descripcion');
  const hint = document.getElementById('descHint');
  if (!inputCodigo || !filaEnEdicion) return;

  const codigo = inputCodigo.value.trim().toUpperCase();
  if (!codigo || codigo === String(filaEnEdicion.codigo || '').toUpperCase()) {
    hint.textContent = '';
    hint.className = 'hint';
    return;
  }

  hint.textContent = 'Buscando el articulo en la maestra...';
  hint.className = 'hint';

  try {
    const params = { search: codigo, limit: 20 };
    // Se envian barrido_id y nombre juntos: el backend prefiere el ID y
    // si no trae filas reintenta por nombre (planillas sin barrido_id).
    if (filaEnEdicion.barrido_id) params.barrido_id = filaEnEdicion.barrido_id;
    if (filaEnEdicion.barrido) params.barrido = filaEnEdicion.barrido;

    const res = await planillasService.list(params);
    const filas = res.data || [];
    const exacta = filas.find(f => String(f.codigo || '').toUpperCase() === codigo);

    if (exacta && exacta.descripcion) {
      inputDesc.value = exacta.descripcion;
      hint.textContent = `Descripcion actualizada con la del codigo ${codigo}.`;
      hint.className = 'hint hint-ok';
    } else {
      hint.textContent = `El codigo ${codigo} no existe en la maestra de este barrido: la descripcion se conserva sin cambios.`;
      hint.className = 'hint hint-warn';
    }
  } catch (err) {
    console.error('[RevisarCapturas] Maestra lookup failed:', err.message);
    hint.textContent = 'No se pudo consultar la maestra: la descripcion se conserva sin cambios.';
    hint.className = 'hint hint-warn';
  }
}

async function guardarEdicion(e) {
  e.preventDefault();
  const errorDiv = document.getElementById('modalError');
  const avisoDiv = document.getElementById('modalAviso');
  errorDiv.style.display = 'none';
  avisoDiv.style.display = 'none';

  try {
    const codigo = document.getElementById('m_codigo').value.trim().toUpperCase();
    const cunidad = document.getElementById('m_cunidad').value || null;
    const uppInput = document.getElementById('m_upp');
    const upp = uppInput && uppInput.value !== '' ? parseInt(uppInput.value, 10) : null;

    if (!codigo) throw new Error('El codigo del articulo es requerido');
    if (requiereUpp(cunidad) && (!upp || upp <= 0)) {
      throw new Error('Indica las unidades por presentacion de la presentacion seleccionada');
    }

    const payload = { codigo, cunidad, unidades_por_presentacion: requiereUpp(cunidad) ? upp : null };
    const res = await conteosService.update(filaEnEdicion.id, payload);
    const actualizado = res && res.data ? res.data : res;

    if (actualizado && actualizado.aviso) {
      alert('Captura actualizada.\n\n' + actualizado.aviso);
    } else {
      alert('Captura actualizada correctamente.');
    }

    closeModal();
    await Promise.all([loadCapturas(), cargarDuplicados()]);
  } catch (err) {
    console.error('[RevisarCapturas] Save failed:', err.message);
    errorDiv.textContent = err.message;
    errorDiv.style.display = 'block';
  }
}

// ------------------------------------------------------------
// Helpers
// ------------------------------------------------------------
function nombrePerfil(perfiles) {
  if (!perfiles) return '-';
  return [perfiles.nombres, perfiles.apellidos].filter(Boolean).join(' ')
    || perfiles.username || '-';
}

function estadoConteoBadge(c) {
  if (c.estado_conteo === 'desactivado') {
    return '<span class="badge badge-estado-inactivo">Desactivado</span>';
  }
  if (c.solicita_eliminacion) {
    return '<span class="badge badge-estado-inactivo">Solicitud pendiente</span>';
  }
  return '<span class="badge badge-estado-activo">Activo</span>';
}

function fechaCorta(iso) {
  if (!iso) return '-';
  const d = new Date(iso);
  if (isNaN(d)) return '-';
  return d.toLocaleDateString();
}

function esc(valor) {
  if (valor === null || valor === undefined) return '';
  return String(valor)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function debounce(fn, ms) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), ms);
  };
}
