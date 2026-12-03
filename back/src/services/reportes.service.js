const { supabaseAdmin } = require('../config/supabase');
const ApiError = require('../utils/ApiError');
const fetchAll = require('../utils/fetchAll');

class ReportesService {
  async resumenDiferencias({ barrido, id_alm, page, limit }) {
    let query = supabaseAdmin
      .from('vw_resumen_diferencias_inventario')
      .select('*', { count: 'exact' });

    if (barrido) query = query.eq('barrido', barrido.toUpperCase().trim());
    if (id_alm) query = query.eq('id_alm', id_alm.toUpperCase().trim());

    const from = (page - 1) * limit;
    const to = from + limit - 1;

    const { data, error, count } = await query
      .order('barrido')
      .order('codigo')
      .range(from, to);

    if (error) throw ApiError.internal(error.message);
    return { data, total: count };
  }

  async dashboard() {
    // Ambas consultas van en lotes: Supabase REST corta en `max-rows`
    // (1000) y sin paginar los totales del dashboard saldrían mal
    // (p. ej. 1000 planillas en vez de 11709).
    const conteos = await fetchAll(({ from, to, count }) =>
      supabaseAdmin
        .from('captura_inventario_conteos')
        .select('id, conteo, modificado_por_supervisor', count ? { count: 'exact' } : undefined)
        .order('id', { ascending: true })
        .range(from, to)
    );

    const planillas = await fetchAll(({ from, to, count }) =>
      supabaseAdmin
        .from('planillasinventario')
        .select('id, existencia, barrido, id_alm', count ? { count: 'exact' } : undefined)
        .order('id', { ascending: true })
        .range(from, to)
    );

    const totalPlanillas = planillas.length;
    const totalConteos = conteos.length;
    const conteosModificados = conteos.filter((c) => c.modificado_por_supervisor).length;

    const barridos = [...new Set(planillas.map((p) => p.barrido))];
    const almacenes = [...new Set(planillas.map((p) => p.id_alm))];

    const conteosPorBarrido = {};
    barridos.forEach((b) => {
      const planillasBarrido = planillas.filter((p) => p.barrido === b);
      conteosPorBarrido[b] = {
        totalPlanillas: planillasBarrido.length,
        existenciaTotal: planillasBarrido.reduce((sum, p) => sum + parseFloat(p.existencia || 0), 0),
      };
    });

    return {
      totalPlanillas,
      totalConteos,
      conteosModificados,
      totalBarridos: barridos.length,
      totalAlmacenes: almacenes.length,
      barridos,
      almacenes,
      conteosPorBarrido,
      progresoCaptura: totalPlanillas > 0
        ? Math.round((totalConteos / totalPlanillas) * 100)
        : 0,
    };
  }

  async getResumenDiferenciasCompleto(filters) {
    // Vista con unión (un conteo puede repetirse por planilla), así que
    // el orden lleva varias columnas para que las páginas no se solapen.
    const data = await fetchAll(({ from, to, count }) =>
      supabaseAdmin
        .from('vw_resumen_diferencias_inventario')
        .select('*', count ? { count: 'exact' } : undefined)
        .order('codigo', { ascending: true })
        .order('existencia', { ascending: true })
        .order('id', { ascending: true })
        .range(from, to)
    );

    let filtered = data;
    if (filters.barrido) {
      filtered = filtered.filter((r) => r.barrido === filters.barrido.toUpperCase().trim());
    }
    if (filters.id_alm) {
      filtered = filtered.filter((r) => r.id_alm === filters.id_alm.toUpperCase().trim());
    }

    const exacto = filtered.filter((r) => r.estado === 'EXACTO').length;
    const sobrante = filtered.filter((r) => r.estado === 'SOBRANTE').length;
    const faltante = filtered.filter((r) => r.estado === 'FALTANTE').length;

    return {
      resumen: { exacto, sobrante, faltante, total: filtered.length },
      detalles: filtered,
    };
  }
}

module.exports = new ReportesService();
