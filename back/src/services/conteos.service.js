const { supabaseAdmin } = require('../config/supabase');
const ApiError = require('../utils/ApiError');
const logger = require('../utils/logger');
const fetchAll = require('../utils/fetchAll');

class ConteosService {
  async list({ page, limit, barrido, codigo, inventariador_id, search }) {
    let query = supabaseAdmin.from('captura_inventario_conteos').select('*', { count: 'exact' });

    if (barrido) query = query.eq('barrido', barrido.toUpperCase().trim());
    if (codigo) query = query.eq('codigo', codigo.toUpperCase().trim());
    if (inventariador_id) query = query.eq('inventariador_id', inventariador_id);
    if (search) {
      query = query.or(`codigo.ilike.%${search}%,ubicacion.ilike.%${search}%,serie_lote.ilike.%${search}%`);
    }

    const from = (page - 1) * limit;
    const to = from + limit - 1;

    const { data, error, count } = await query
      .order('created_at', { ascending: false })
      .range(from, to);

    if (error) throw ApiError.internal(error.message);
    return { data, total: count };
  }

  async getById(id) {
    const { data, error } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .select('*')
      .eq('id', id)
      .single();

    if (error || !data) throw ApiError.notFound('Conteo no encontrado');
    return data;
  }

  async create(conteo, userId) {
    if (!conteo.barrido || !conteo.codigo) {
      throw ApiError.badRequest('Se requiere barrido + codigo');
    }

    const presentacion = conteo.cunidad || null;
    const unidadesPorPresentacion = conteo.unidades_por_presentacion || null;

    let conteoBase = conteo.conteo;
    if (presentacion && presentacion !== 'UNIDAD' && unidadesPorPresentacion) {
      conteoBase = conteo.conteo * unidadesPorPresentacion;
    }

    const { data, error } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .insert({
        barrido_id: conteo.barrido_id || null,
        barrido: conteo.barrido,
        codigo: conteo.codigo,
        descripcion: conteo.descripcion || null,
        ubicacion: conteo.ubicacion,
        conteo: conteo.conteo,
        cunidad: conteo.cunidad || null,
        almacen: conteo.almacen || null,
        marca: conteo.marca || null,
        estado: conteo.estado || null,
        unidades_por_presentacion: unidadesPorPresentacion,
        conteo_base: conteoBase,
        serie_lote: conteo.serie_lote || '-',
        vcto_capturado: conteo.vcto_capturado || null,
        observacion: conteo.observacion || null,
        inventariador_id: userId,
      })
      .select()
      .single();

    if (error) throw ApiError.internal(error.message);
    return data;
  }

  async bulkCreate(capturas, userId) {
    const results = { inserted: 0, skipped: 0, errors: [] };

    for (const captura of capturas) {
      try {
        if (!captura.barrido || !captura.codigo) {
          results.errors.push({ error: 'Se requiere barrido + codigo' });
          results.skipped++;
          continue;
        }

        const presentacion = captura.cunidad || null;
        const unidadesPorPresentacion = captura.unidades_por_presentacion || null;

        let conteoBase = captura.conteo;
        if (presentacion && presentacion !== 'UNIDAD' && unidadesPorPresentacion) {
          conteoBase = captura.conteo * unidadesPorPresentacion;
        }

        const { error } = await supabaseAdmin
          .from('captura_inventario_conteos')
          .insert({
            barrido_id: captura.barrido_id || null,
            barrido: captura.barrido,
            codigo: captura.codigo,
            descripcion: captura.descripcion || null,
            ubicacion: captura.ubicacion,
            conteo: captura.conteo,
            cunidad: captura.cunidad || null,
            almacen: captura.almacen || null,
            marca: captura.marca || null,
            estado: captura.estado || null,
            unidades_por_presentacion: unidadesPorPresentacion,
            conteo_base: conteoBase,
            serie_lote: captura.serie_lote || '-',
            vcto_capturado: captura.vcto_capturado || null,
            observacion: captura.observacion || null,
            inventariador_id: userId,
          });

        if (error) {
          results.errors.push({ error: error.message });
          results.skipped++;
        } else {
          results.inserted++;
        }
      } catch (err) {
        results.errors.push({ error: err.message });
        results.skipped++;
      }
    }

    return results;
  }

  async update(id, updates) {
    const existing = await this.getById(id);

    if (existing.modificado_por_supervisor) {
      throw ApiError.forbidden(
        'Este registro fue modificado por un supervisor y no puede ser editado'
      );
    }

    const { data, error } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .update({ ...updates, updated_at: new Date().toISOString() })
      .eq('id', id)
      .select()
      .single();

    if (error) throw ApiError.internal(error.message);
    return data;
  }

  async supervisorEdit(id, updates, supervisorId) {
    const { data, error } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .update({
        ...updates,
        modificado_por_supervisor: true,
        supervisor_id: supervisorId,
        updated_at: new Date().toISOString(),
      })
      .eq('id', id)
      .select()
      .single();

    if (error) throw ApiError.internal(error.message);
    if (!data) throw ApiError.notFound('Conteo no encontrado');
    return data;
  }

  async delete(id) {
    const { error } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .delete()
      .eq('id', id);

    if (error) throw ApiError.internal(error.message);
  }

  async solicitarEliminacion(id, userId, rol) {
    logger.info({ id, userId, rol }, '[ConteosService] SolicitarEliminacion');

    // Verificar que el conteo exista
    const { data: conteo, error: findError } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .select('id, codigo, barrido, inventariador_id')
      .eq('id', id)
      .single();

    if (findError || !conteo) throw ApiError.notFound('Conteo no encontrado');

    // Si es inventariador, solo puede solicitar sus propios conteos
    if (rol === 'inventariador' && conteo.inventariador_id !== userId) {
      throw ApiError.forbidden('Solo puedes solicitar la eliminación de tus propios conteos');
    }

    // Obtener datos del perfil del solicitante para la notificación
    const { data: perfil, error: perfilError } = await supabaseAdmin
      .from('perfiles')
      .select('username, nombres, apellidos, rol')
      .eq('id', userId)
      .single();

    if (perfilError || !perfil) throw ApiError.notFound('Perfil de usuario no encontrado');

    const { error } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .update({ solicita_eliminacion: true })
      .eq('id', id);

    if (error) throw ApiError.internal(error.message);

    return {
      id,
      codigo: conteo.codigo,
      barrido: conteo.barrido,
      solicita_eliminacion: true,
      solicitante: {
        username: perfil.username,
        nombres: perfil.nombres,
        apellidos: perfil.apellidos,
        rol: perfil.rol,
      },
    };
  }

  async getMisConteos(userId, { page, limit }) {
    let query = supabaseAdmin
      .from('captura_inventario_conteos')
      .select('*', { count: 'exact' })
      .eq('inventariador_id', userId);

    const from = (page - 1) * limit;
    const to = from + limit - 1;

    const { data, error, count } = await query
      .order('created_at', { ascending: false })
      .range(from, to);

    if (error) throw ApiError.internal(error.message);
    return { data, total: count };
  }

  async exportCsv({ barrido_id, barrido }) {
    logger.info({ barrido_id, barrido }, '[ConteosService] ExportCsv');

    // REGLAS DE NEGOCIO: no exportar si hay solicitudes pendientes
    const { data: pendientes, error: solError } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .select('id', { head: true })
      .eq('solicita_eliminacion', true)
      .limit(1);

    if (solError) throw ApiError.internal(solError.message);
    if (pendientes && pendientes.length > 0) {
      throw ApiError.conflict('No se puede exportar: existen solicitudes de eliminación pendientes de revisión por administrador');
    }

    // Traer TODAS las filas en lotes: Supabase REST corta en
    // `max-rows` (1000) y sin paginar el CSV saldría incompleto.
    const data = await fetchAll(({ from, to, count }) => {
      let query = supabaseAdmin
        .from('captura_inventario_conteos')
        .select(
          `*, perfiles:inventariador_id (nombres, apellidos, username)`,
          count ? { count: 'exact' } : undefined
        );

      if (barrido_id) query = query.eq('barrido_id', barrido_id);
      if (barrido) query = query.eq('barrido', barrido.toUpperCase().trim());

      // Solo exportar conteos activos (desactivados y eliminados no aparecen en CSV)
      query = query.eq('estado_conteo', 'activo');

      return query
        .order('created_at', { ascending: true })
        .order('id', { ascending: true })
        .range(from, to);
    });

    if (data.length === 0) return [];

    // ------------------------------------------------------------
    // Mapear códigos de almacen y estado a sus descripciones
    // según la tabla maestra (id_tabla='ALMACEN' / id_tabla='ESTADO')
    // ------------------------------------------------------------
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

    return data.map((c) => {
      const perfil = c.perfiles || {};
      const nombreInventariador = [
        perfil.nombres,
        perfil.apellidos,
      ].filter(Boolean).join(' ') || perfil.username || '';

      return {
        ...c,
        almacen_descripcion: c.almacen ? (mapaAlmacen.get(c.almacen) || c.almacen) : '',
        estado_descripcion: c.estado ? (mapaEstado.get(c.estado) || c.estado) : '',
        inventariador_nombre: nombreInventariador,
      };
    });
  }

  async listarSolicitudesEliminacion() {
    logger.info('[ConteosService] ListarSolicitudesEliminacion');
    const data = await fetchAll(({ from, to, count }) =>
      supabaseAdmin
        .from('captura_inventario_conteos')
        .select(
          `id,
           barrido,
           codigo,
           descripcion,
           ubicacion,
           conteo,
           cunidad,
           estado,
           solicita_eliminacion,
           created_at,
           perfiles:inventariador_id (username, nombres, apellidos)`,
          count ? { count: 'exact' } : undefined
        )
        .eq('solicita_eliminacion', true)
        .order('created_at', { ascending: true })
        .order('id', { ascending: true })
        .range(from, to)
    );

    return data;
  }

  async aprobarEliminacion(id, accion, adminId) {
    logger.info({ id, accion, adminId }, '[ConteosService] AprobarEliminacion');

    // Verificar que el conteo exista y tenga solicitud pendiente
    const { data: conteo, error: findError } = await supabaseAdmin
      .from('captura_inventario_conteos')
      .select('id, solicita_eliminacion')
      .eq('id', id)
      .single();

    if (findError || !conteo) throw ApiError.notFound('Conteo no encontrado');
    if (!conteo.solicita_eliminacion) {
      throw ApiError.badRequest('Este conteo no tiene una solicitud de eliminación pendiente');
    }

    if (accion === 'eliminar') {
      // Borrado físico
      const { error } = await supabaseAdmin
        .from('captura_inventario_conteos')
        .delete()
        .eq('id', id);

      if (error) throw ApiError.internal(error.message);
      return { id, accion: 'eliminado' };
    }

    if (accion === 'desactivar') {
      // Desactivado lógico (queda para auditoría, no aparece en export CSV)
      const { error } = await supabaseAdmin
        .from('captura_inventario_conteos')
        .update({ estado_conteo: 'desactivado', solicita_eliminacion: false })
        .eq('id', id);

      if (error) throw ApiError.internal(error.message);
      return { id, accion: 'desactivado' };
    }

    if (accion === 'rechazar') {
      // Rechazar: quitar la solicitud, queda como activo
      const { error } = await supabaseAdmin
        .from('captura_inventario_conteos')
        .update({ solicita_eliminacion: false, estado_conteo: 'activo' })
        .eq('id', id);

      if (error) throw ApiError.internal(error.message);
      return { id, accion: 'rechazado' };
    }

    throw ApiError.badRequest('Acción no válida');
  }
}

module.exports = new ConteosService();
