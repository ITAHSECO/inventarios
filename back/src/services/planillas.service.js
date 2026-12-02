const { supabaseAdmin } = require('../config/supabase');
const ApiError = require('../utils/ApiError');
const logger = require('../utils/logger');

function normalizeDate(val) {
  if (!val || typeof val !== 'string') return null;
  const s = val.trim();
  if (!s) return null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s;
  const m = s.match(/^(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{4})$/);
  if (m) return `${m[3]}-${m[2].padStart(2, '0')}-${m[1].padStart(2, '0')}`;
  return null;
}

class PlanillasService {
  async list({ page, limit, barrido_id, barrido, id_alm, search }) {
    const from = (page - 1) * limit;
    const to = from + limit - 1;

    const run = async (filtrarPorId) => {
      let query = supabaseAdmin.from('planillasinventario').select('*', { count: 'exact' });

      // Preferir el enlace por ID: es inmune a los renombres de barrido.
      // `barrido` (nombre de texto) queda como respaldo para las filas
      // antiguas que todavía no tienen barrido_id.
      if (filtrarPorId && barrido_id) {
        query = query.eq('barrido_id', barrido_id);
      } else if (barrido) {
        query = query.eq('barrido', barrido.toUpperCase().trim());
      }
      if (id_alm) query = query.eq('id_alm', id_alm.toUpperCase().trim());
      if (search) {
        query = query.or(`codigo.ilike.%${search}%,descripcion.ilike.%${search}%,cod_fab.ilike.%${search}%`);
      }

      const { data, error, count } = await query
        .order('barrido')
        .order('codigo')
        .range(from, to);

      if (error) throw ApiError.internal(error.message);
      return { data: data || [], total: count };
    };

    // Si el filtro por ID no trae nada (planillas todavía sin barrido_id,
    // ver migración auto_017), se reintenta por nombre para no dejar la
    // captura sin resultados.
    let res = await run(true);
    if (barrido_id && res.data.length === 0 && barrido) {
      const porNombre = await run(false);
      if (porNombre.data.length > 0) res = porNombre;
    }

    // Deduplicar por codigo cuando hay busqueda (mismo articulo, distinto almacén/serie)
    let deduped = res.data;
    if (search && deduped.length > 0) {
      const seen = new Map();
      for (const row of deduped) {
        if (!seen.has(row.codigo)) {
          seen.set(row.codigo, row);
        }
      }
      deduped = [...seen.values()];
    }

    return { data: deduped, total: res.total };
  }

  async getById(id) {
    const { data, error } = await supabaseAdmin
      .from('planillasinventario')
      .select('*')
      .eq('id', id)
      .single();

    if (error || !data) throw ApiError.notFound('Planilla no encontrada');
    return data;
  }

  async create(planilla) {
    const row = { ...planilla, vcto: normalizeDate(planilla.vcto) };
    const { data, error } = await supabaseAdmin
      .from('planillasinventario')
      .insert(row)
      .select()
      .single();

    if (error) throw ApiError.internal(error.message);
    return data;
  }

  async bulkCreate(barrido, planillas) {
    logger.info({ barrido, count: planillas.length }, '[PlanillasService] Bulk create');
    const nombreBarrido = barrido.toUpperCase().trim();

    // Enlazar las planillas por barrido_id (no solo por el texto del
    // nombre) para que un renombre posterior no rompa la captura.
    let barridoId = null;
    const { data: barridoRow } = await supabaseAdmin
      .from('barridos')
      .select('id')
      .eq('nombre', nombreBarrido)
      .limit(1);
    if (barridoRow && barridoRow.length > 0) barridoId = barridoRow[0].id;

    const rows = planillas.map(p => ({
      barrido_id: barridoId,
      barrido: nombreBarrido,
      id_alm: p.id_alm ? p.id_alm.toUpperCase().trim() : null,
      id_marca: p.id_marca ? p.id_marca.toUpperCase().trim() : null,
      id_categoria: p.id_categoria ? p.id_categoria.toUpperCase().trim() : null,
      codigo: p.codigo ? p.codigo.toUpperCase().trim() : null,
      cod_fab: p.cod_fab || null,
      existencia: p.existencia || 0,
      descripcion: p.descripcion || null,
      cunidad: p.cunidad || null,
      serie_lote: p.serie_lote || '-',
      vcto: normalizeDate(p.vcto),
      maneja_serie_lote: p.maneja_serie_lote || false,
    }));

    const { data, error } = await supabaseAdmin
      .from('planillasinventario')
      .insert(rows)
      .select();

    if (error) throw ApiError.internal(error.message);
    logger.info({ inserted: data.length }, '[PlanillasService] Bulk create completed');
    return { inserted: data.length, data };
  }

  async update(id, updates) {
    if (updates.vcto !== undefined) updates.vcto = normalizeDate(updates.vcto);
    const { data, error } = await supabaseAdmin
      .from('planillasinventario')
      .update(updates)
      .eq('id', id)
      .select()
      .single();

    if (error) throw ApiError.internal(error.message);
    if (!data) throw ApiError.notFound('Planilla no encontrada');
    return data;
  }

  async delete(id) {
    const { error } = await supabaseAdmin
      .from('planillasinventario')
      .delete()
      .eq('id', id);

    if (error) throw ApiError.internal(error.message);
  }

  async getBarridos() {
    const { data, error } = await supabaseAdmin
      .from('planillasinventario')
      .select('barrido')
      .not('barrido', 'is', null);

    if (error) throw ApiError.internal(error.message);
    const barridos = [...new Set(data.map((r) => r.barrido))].sort();
    return barridos;
  }

  async getAlmacenes() {
    const { data, error } = await supabaseAdmin
      .from('planillasinventario')
      .select('id_alm')
      .not('id_alm', 'is', null);

    if (error) throw ApiError.internal(error.message);
    const almacenes = [...new Set(data.map((r) => r.id_alm))].sort();
    return almacenes;
  }

  async getConteosByBarrido(barridoId) {
    const { data, error } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .select('*')
      .eq('barrido_id', barridoId)
      .order('created_at', { ascending: false });

    if (error) throw ApiError.internal(error.message);
    return data;
  }
}

module.exports = new PlanillasService();
