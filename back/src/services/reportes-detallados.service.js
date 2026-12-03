const { supabaseAdmin } = require('../config/supabase');
const ApiError = require('../utils/ApiError');
const logger = require('../utils/logger');
const fetchAll = require('../utils/fetchAll');

class ReportesDetalladosService {
  /**
   * Mapea los códigos de almacén y estado (que guardan `id_elemento`)
   * a sus descripciones según la tabla maestra (id_tabla='ALMACEN' / 'ESTADO').
   * Igual criterio que el exportCsv de conteos.
   */
  async _conDescripciones(rows) {
    const [almacenesRes, estadosRes] = await Promise.all([
      supabaseAdmin
        .from('maestra_parametros')
        .select('id_elemento, descripcion')
        .eq('id_tabla', 'ALMACEN')
        .eq('activo', true),
      supabaseAdmin
        .from('maestra_parametros')
        .select('id_elemento, descripcion')
        .eq('id_tabla', 'ESTADO')
        .eq('activo', true),
    ]);

    const mapaAlmacen = new Map();
    (almacenesRes.data || []).forEach((a) => mapaAlmacen.set(a.id_elemento, a.descripcion));

    const mapaEstado = new Map();
    (estadosRes.data || []).forEach((e) => mapaEstado.set(e.id_elemento, e.descripcion));

    return (rows || []).map((c) => ({
      ...c,
      almacen_descripcion: c.almacen ? (mapaAlmacen.get(c.almacen) || c.almacen) : '',
      estado_descripcion: c.estado ? (mapaEstado.get(c.estado) || c.estado) : '',
    }));
  }

  async conteosPorBarrido({ barrido_id } = {}) {
    logger.info({ barrido_id }, '[ReportesDetallados] conteosPorBarrido');
    const data = await fetchAll(({ from, to, count }) => {
      let query = supabaseAdmin
        .from('captura_inventario_conteos')
        .select('*', count ? { count: 'exact' } : undefined)
        .eq('estado_conteo', 'activo');

      if (barrido_id) query = query.eq('barrido_id', barrido_id);

      return query
        .order('codigo', { ascending: true })
        .order('id', { ascending: true })
        .range(from, to);
    });

    return this._conDescripciones(data);
  }

  async inventariadorSolicitudes({ barrido_id } = {}) {
    const data = await fetchAll(({ from, to, count }) => {
      let query = supabaseAdmin
        .from('captura_inventario_conteos')
        .select(
          `inventariador_id,
           solicita_eliminacion,
           perfiles:inventariador_id (username, nombres, apellidos)`,
          count ? { count: 'exact' } : undefined
        );

      if (barrido_id) query = query.eq('barrido_id', barrido_id);

      return query.order('id', { ascending: true }).range(from, to);
    });

    const mapa = {};
    (data || []).forEach((c) => {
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

  async capturasPorInventariador({ barrido_id } = {}) {
    const data = await fetchAll(({ from, to, count }) => {
      let query = supabaseAdmin
        .from('captura_inventario_conteos')
        .select(
          'inventariador_id, perfiles:inventariador_id (username, nombres, apellidos)',
          count ? { count: 'exact' } : undefined
        )
        .eq('estado_conteo', 'activo');

      if (barrido_id) query = query.eq('barrido_id', barrido_id);

      return query.order('id', { ascending: true }).range(from, to);
    });

    const mapa = {};
    (data || []).forEach((c) => {
      const pid = c.inventariador_id;
      const perfil = c.perfiles || {};
      const nombre = [perfil.nombres, perfil.apellidos].filter(Boolean).join(' ') || perfil.username || 'Sin nombre';
      if (!mapa[pid]) mapa[pid] = { inventariador: nombre, total: 0 };
      mapa[pid].total++;
    });
    return Object.values(mapa).sort((a, b) => b.total - a.total);
  }

  async capturasPorAlmacen({ barrido_id } = {}) {
    const data = await fetchAll(({ from, to, count }) => {
      let query = supabaseAdmin
        .from('captura_inventario_conteos')
        .select('almacen', count ? { count: 'exact' } : undefined)
        .eq('estado_conteo', 'activo')
        .not('almacen', 'is', null);

      if (barrido_id) query = query.eq('barrido_id', barrido_id);

      return query.order('id', { ascending: true }).range(from, to);
    });

    const rows = await this._conDescripciones(data);
    const mapa = {};
    rows.forEach((r) => {
      const key = r.almacen_descripcion || r.almacen || 'Sin almacén';
      if (!mapa[key]) mapa[key] = 0;
      mapa[key]++;
    });
    return Object.entries(mapa)
      .map(([almacen, total]) => ({ almacen, total }))
      .sort((a, b) => b.total - a.total);
  }

  async topArticulos({ barrido_id } = {}) {
    const data = await fetchAll(({ from, to, count }) => {
      let query = supabaseAdmin
        .from('captura_inventario_conteos')
        .select('codigo, descripcion, conteo', count ? { count: 'exact' } : undefined)
        .eq('estado_conteo', 'activo');

      if (barrido_id) query = query.eq('barrido_id', barrido_id);

      return query.order('id', { ascending: true }).range(from, to);
    });

    const mapa = {};
    (data || []).forEach((c) => {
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
