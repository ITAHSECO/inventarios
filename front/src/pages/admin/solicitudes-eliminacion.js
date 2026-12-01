import { conteosService } from '../../services/conteos.service.js';

const ESTADO_LABELS = {
  activo: 'Activo',
  inactivo: 'Inactivo',
  cerrado: 'Cerrado',
};

let currentPage = 1;
let currentSearch = '';

export async function renderSolicitudesEliminacion(container) {
  container.innerHTML = `
    <div class="page-container">
      <header class="page-header">
        <div style="display:flex;align-items:center;gap:0.75rem;">
          <a href="#/dashboard" class="btn btn-outline btn-sm">&larr; Dashboard</a>
          <h1>Solicitudes de Eliminación</h1>
        </div>
      </header>

      <p class="page-hint">
        Aquí aparecen los conteos cuyos inventariadores han solicitado su eliminación.
        Puede aprobar la eliminación física, desactivar el conteo (queda para auditoría)
        o rechazar la solicitud (el conteo queda activo).
      </p>

      <div id="tableContainer" class="table-container"></div>
      <div id="paginationContainer" class="pagination"></div>
    </div>
  `;

  await loadSolicitudes();
}

async function loadSolicitudes() {
  const tableEl = document.getElementById('tableContainer');
  tableEl.innerHTML = '<p class="loading">Cargando...</p>';

  try {
    const result = await conteosService.listarSolicitudesEliminacion();
    const data = result.data || [];

    if (!data || data.length === 0) {
      tableEl.innerHTML = '<p class="empty-state">No hay solicitudes de eliminación pendientes.</p>';
      document.getElementById('paginationContainer').innerHTML = '';
      return;
    }

    tableEl.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>Barrido</th>
            <th>Código</th>
            <th>Descripción</th>
            <th>Ubicación</th>
            <th>Conteo</th>
            <th>Solicitado por</th>
            <th>Fecha</th>
            <th>Acciones</th>
          </tr>
        </thead>
        <tbody>
          ${data.map(c => {
            const perfil = c.perfiles || {};
            const nombre = [
              perfil.nombres,
              perfil.apellidos,
            ].filter(Boolean).join(' ') || perfil.username || '-';
            return `
              <tr>
                <td>${c.id}</td>
                <td>${c.barrido || '-'}</td>
                <td>${c.codigo}</td>
                <td>${c.descripcion || ''}</td>
                <td>${c.ubicacion}</td>
                <td>${c.conteo}</td>
                <td>${nombre}</td>
                <td>${new Date(c.created_at).toLocaleDateString()}</td>
                <td class="actions-cell">
                  <button class="btn-icon btn-danger" title="Eliminar (borrado físico)" onclick="window._aprobarEliminar(${c.id}, 'eliminar')">&#128465;</button>
                  <button class="btn-icon btn-warn" title="Desactivar (quedar para auditoría)" onclick="window._aprobarEliminar(${c.id}, 'desactivar')">&#128722;</button>
                  <button class="btn-icon btn-outline" title="Rechazar solicitud" onclick="window._aprobarEliminar(${c.id}, 'rechazar')">&#10007;</button>
                </td>
              </tr>
            `;
          }).join('')}
        </tbody>
      </table>
    `;
  } catch (err) {
    console.error('[SolicitudesEliminacion] Load failed:', err.message);
    tableEl.innerHTML = `<p class="form-error" style="display:block;">${err.message}</p>`;
  }
}

window._aprobarEliminar = async (id, accion) => {
  const accionLabels = {
    eliminar: 'ELIMINAR (borrado físico)',
    desactivar: 'DESACTIVAR (quedar para auditoría)',
    rechazar: 'RECHAZAR (quedar activo)',
  };
  const accionColors = {
    eliminar: '¿Está seguro de que desea ELIMINAR físicamente este conteo? Esta acción no se puede deshacer.',
    desactivar: '¿Está seguro de que desea DESACTIVAR este conteo? Quedará registrado para auditoría pero no aparecerá en exportaciones.',
    rechazar: '¿Está seguro de que desea RECHAZAR esta solicitud? El conteo quedará activo.',
  };

  if (!confirm(accionColors[accion])) return;

  try {
    await conteosService.aprobarEliminacion(id, accion);
    alert(`Solicitud ${accion} correctamente.`);
    loadSolicitudes();
  } catch (err) {
    console.error('[SolicitudesEliminacion] Aprobar falló:', err.message);
    alert('Error al procesar la solicitud: ' + err.message);
  }
};
