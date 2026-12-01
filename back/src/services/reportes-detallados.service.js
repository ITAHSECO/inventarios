const { supabaseAdmin } = require('../config/supabase');
const ApiError = require('../utils/ApiError');
const logger = require('../utils/logger');

class ReportesDetalladosService {
  async conteosPorBarrido({ barrido_id }) {
    let query = supabaseAdmin
      .from('captura_inventario_conteos')
      .select('*')
      .eq('estado', 'activo')
      .order('codigo', { ascending: true });

    if (barrido_id) query = query.eq('barrido_id', barrido_id);

    const { data, error } = await query;
    if (error) throw ApiError.internal(error.message);
    return data || [];
  }

  async inventariadorSolicitudes() {
    const { data, error } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .select(`
        inventariador_id,
        solicita_eliminacion,
        perfiles:inventariador_id (username, nombres, apellidos)
      `);

    if (error) throw ApiError.internal(error.message);

    const mapa = {};
    (data || []).forEach(c => {
      const pid = c.inventariador_id;
      const perfil = c.perfiles || {};
      const nombre = [perfil.nombres, perfil.apellidos].filter(Boolean).join(' ') || perfil.username || 'Sin nombre';
      if (!mapa[pid]) {
        mapa[pid] = { inventariador: nombre, total_capturas: 0, solicitudes_eliminacion: 0 };
      }
      mapa[pid].total_capturas++;
      if (c.solicita_eliminacion) mapa[pid].solicitudes_eliminacion++;
    });

    return Object.values(mapa);
  }

  async capturasPorInventariador() {
    const { data, error } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .select('inventariador_id, perfiles:inventariador_id (username, nombres, apellidos)')
      .eq('estado', 'activo');

    if (error) throw ApiError.internal(error.message);

    const mapa = {};
    (data || []).forEach(c => {
      const pid = c.inventariador_id;
      const perfil = c.perfiles || {};
      const nombre = [perfil.nombres, perfil.apellidos].filter(Boolean).join(' ') || perfil.username || 'Sin nombre';
      if (!mapa[pid]) mapa[pid] = { inventariador: nombre, total: 0 };
      mapa[pid].total++;
    });
    return Object.values(mapa).sort((a, b) => b.total - a.total);
  }

  async capturasPorAlmacen() {
    const { data, error } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .select('almacen')
      .eq('estado', 'activo')
      .not('almacen', 'is', null);

    if (error) throw ApiError.internal(error.message);

    const mapa = {};
    (data || []).forEach(c => {
      const key = c.almacen || 'Sin almacén';
      if (!mapa[key]) mapa[key] = 0;
      mapa[key]++;
    });
    return Object.entries(mapa).map(([almacen, total]) => ({ almacen, total }))
      .sort((a, b) => b.total - a.total);
  }

  async topArticulos() {
    const { data, error } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .select('codigo, descripcion, conteo')
      .eq('estado', 'activo');

    if (error) throw ApiError.internal(error.message);

    const mapa = {};
    (data || []).forEach(c => {
      if (!mapa[c.codigo]) {
        mapa[c.codigo] = { codigo: c.codigo, descripcion: c.descripcion || '', total_conteo: 0 };
      }
      mapa[c.codigo].total_conteo += Number(c.conteo || 0);
    });
    return Object.values(mapa)
      .sort((a, b) => b.total_conteo - a.total_conteo)
      .slice(0, 5);
  }
}

module.exports = new ReportesDetalladosService();
