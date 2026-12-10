const conteosService = require('../services/conteos.service');
const slackService = require('../services/slack.service');
const logger = require('../utils/logger');
const { success, created, paginated, noContent } = require('../utils/apiResponse');

class ConteosController {
  async list(req, res, next) {
    try {
      const result = await conteosService.list(req.validated.query);
      return paginated(res, { ...result, page: req.validated.query.page, limit: req.validated.query.limit });
    } catch (error) {
      next(error);
    }
  }

  async getById(req, res, next) {
    try {
      const conteo = await conteosService.getById(req.validated.params.id);
      return success(res, conteo);
    } catch (error) {
      next(error);
    }
  }

  async create(req, res, next) {
    try {
      const conteo = await conteosService.create(req.validated.body, req.user.id);
      return created(res, conteo);
    } catch (error) {
      next(error);
    }
  }

  async bulkCreate(req, res, next) {
    try {
      const result = await conteosService.bulkCreate(req.validated.body.capturas, req.user.id);
      return created(res, result);
    } catch (error) {
      next(error);
    }
  }

  async update(req, res, next) {
    try {
      const conteo = await conteosService.update(req.validated.params.id, req.validated.body);
      return success(res, conteo);
    } catch (error) {
      next(error);
    }
  }

  async supervisorEdit(req, res, next) {
    try {
      const conteo = await conteosService.supervisorEdit(
        req.validated.params.id,
        req.validated.body,
        req.user.id
      );
      return success(res, conteo);
    } catch (error) {
      next(error);
    }
  }

  async delete(req, res, next) {
    try {
      await conteosService.delete(req.validated.params.id);
      return noContent(res);
    } catch (error) {
      next(error);
    }
  }

  async solicitarEliminacion(req, res, next) {
    try {
      const result = await conteosService.solicitarEliminacion(
        req.validated.params.id,
        req.user.id,
        req.user.rol
      );

      // Notificar a Slack (no bloqueante, errores se loguean pero no fallan la respuesta)
      await slackService.notificarSolicitudEliminacion(
        { id: result.id, codigo: result.codigo, barrido: result.barrido },
        {
          nombres: result.solicitante.nombres,
          apellidos: result.solicitante.apellidos,
          username: result.solicitante.username,
          rol: result.solicitante.rol,
        }
      ).catch((err) => {
        logger.warn({ error: err.message }, '[ConteosController] Slack notification failed');
      });

      return success(res, {
        message: 'Solicitud de eliminación enviada al administrador',
        ...result,
      });
    } catch (error) {
      next(error);
    }
  }

  async getMisConteos(req, res, next) {
    try {
      const { page = 1, limit = 25 } = req.query;
      const result = await conteosService.getMisConteos(req.user.id, {
        page: parseInt(page, 10),
        limit: parseInt(limit, 10),
      });
      return paginated(res, { ...result, page: parseInt(page, 10), limit: parseInt(limit, 10) });
    } catch (error) {
      next(error);
    }
  }

  async export(req, res, next) {
    try {
      const data = await conteosService.exportCsv(req.validated.query);
      const csv = toCsv(data);
      const label = req.validated.query.barrido_id || req.validated.query.barrido || 'export';
      res.setHeader('Content-Type', 'text/csv; charset=utf-8');
      res.setHeader('Content-Disposition', `attachment; filename="capturas_${label}.csv"`);
      res.send(csv);
    } catch (error) {
      next(error);
    }
  }

  async listarSolicitudesEliminacion(req, res, next) {
    try {
      const data = await conteosService.listarSolicitudesEliminacion();
      return success(res, data);
    } catch (error) {
      next(error);
    }
  }

  async aprobarEliminacion(req, res, next) {
    try {
      const result = await conteosService.aprobarEliminacion(
        req.validated.params.id,
        req.validated.body.accion,
        req.user.id
      );
      return success(res, {
        message: `Solicitud ${result.accion} correctamente`,
        ...result,
      });
    } catch (error) {
      next(error);
    }
  }

  async listarDuplicados(req, res, next) {
    try {
      const result = await conteosService.listarDuplicados(req.validated.query);
      return success(res, { data: result.data, meta: { total: result.total } });
    } catch (error) {
      next(error);
    }
  }

  async accionesMasivas(req, res, next) {
    try {
      const { ids, accion } = req.validated.body;
      const result = await conteosService.accionesMasivas(ids, accion);
      const mensajes = {
        eliminar: `${result.procesados} conteo(s) eliminado(s)`,
        desactivar: `${result.procesados} conteo(s) desactivado(s)`,
        activar: `${result.procesados} conteo(s) activado(s)`,
      };
      return success(res, { message: mensajes[accion], ...result });
    } catch (error) {
      next(error);
    }
  }
}

// ------------------------------------------------------------
// Helper: array de objetos a CSV (UTF-8 con BOM para Excel)
// ------------------------------------------------------------
function toCsv(rows) {
  if (!rows || rows.length === 0) return '\uFEFF';
  const cols = [
    'barrido', 'codigo', 'descripcion', 'ubicacion', 'conteo', 'cunidad',
    'almacen_descripcion', 'marca', 'estado_descripcion', 'unidades_por_presentacion',
    'conteo_base', 'serie_lote', 'vcto_capturado', 'observacion',
    'inventariador_nombre', 'created_at',
  ];
  const headers = {
    barrido: 'Barrido',
    codigo: 'Codigo',
    descripcion: 'Descripcion',
    ubicacion: 'Ubicacion',
    conteo: 'Conteo',
    cunidad: 'Presentacion',
    almacen_descripcion: 'Almacen',
    marca: 'Marca',
    estado_descripcion: 'Estado',
    unidades_por_presentacion: 'Unidades x Presentacion',
    conteo_base: 'Conteo Base',
    serie_lote: 'Serie/Lote',
    vcto_capturado: 'Vencimiento',
    observacion: 'Observacion',
    inventariador_nombre: 'Inventariador',
    created_at: 'Fecha',
  };
  const esc = (v) => {
    if (v === null || v === undefined) return '';
    const s = String(v);
    if (s.includes(',') || s.includes('"') || s.includes('\n')) {
      return '"' + s.replace(/"/g, '""') + '"';
    }
    return s;
  };
  const BOM = '\uFEFF';
  const header = cols.map((c) => headers[c] || c).join(',');
  const body = rows.map((r) => cols.map((c) => esc(r[c])).join(',')).join('\n');
  return BOM + header + '\n' + body + '\n';
}

module.exports = new ConteosController();
