import { api } from './api.js';
import API_BASE from '../utils/constants.js';

export const conteosService = {
  list: (params = {}) => {
    const query = new URLSearchParams();
    if (params.page) query.set('page', params.page);
    if (params.limit) query.set('limit', params.limit);
    if (params.barrido) query.set('barrido', params.barrido);
    if (params.barrido_id) query.set('barrido_id', params.barrido_id);
    if (params.codigo) query.set('codigo', params.codigo);
    if (params.estado_conteo) query.set('estado_conteo', params.estado_conteo);
    if (params.search) query.set('search', params.search);
    const qs = query.toString();
    return api.get(`/conteos${qs ? '?' + qs : ''}`);
  },
  getMisConteos: (params = {}) => {
    const query = new URLSearchParams();
    if (params.page) query.set('page', params.page);
    if (params.limit) query.set('limit', params.limit);
    const qs = query.toString();
    return api.get(`/conteos/mis-conteos${qs ? '?' + qs : ''}`);
  },
  create: (data) => api.post('/conteos', data),
  update: (id, data) => api.put(`/conteos/${id}`, data),
  delete: (id) => api.delete(`/conteos/${id}`),
  exportCsv: (barridoId) => {
    const token = localStorage.getItem('access_token');
    return fetch(`${API_BASE}/conteos/export?barrido_id=${barridoId}`, {
      headers: { ...(token && { Authorization: `Bearer ${token}` }) },
    });
  },
  solicitarEliminacion: (id) => {
    const token = localStorage.getItem('access_token');
    return fetch(`${API_BASE}/conteos/${id}/solicitar-eliminacion`, {
      method: 'POST',
      headers: { ...(token && { Authorization: `Bearer ${token}` }) },
    });
  },
  listarSolicitudesEliminacion: () => api.get('/conteos/solicitudes-eliminacion'),
  aprobarEliminacion: (id, accion) => {
    const token = localStorage.getItem('access_token');
    return api.post(`/conteos/${id}/aprobar-eliminacion`, { accion }, {
      headers: { ...(token && { Authorization: `Bearer ${token}` }) },
    });
  },
  // Revisión de capturas (admin)
  duplicados: (params = {}) => {
    const query = new URLSearchParams();
    if (params.barrido_id) query.set('barrido_id', params.barrido_id);
    if (params.barrido) query.set('barrido', params.barrido);
    if (params.estado_conteo) query.set('estado_conteo', params.estado_conteo);
    const qs = query.toString();
    return api.get(`/conteos/duplicados${qs ? '?' + qs : ''}`);
  },
  accionesMasivas: (ids, accion) => api.post('/conteos/acciones', { ids, accion }),
};