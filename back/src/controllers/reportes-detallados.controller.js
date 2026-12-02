const reportesDetalladosService = require('../services/reportes-detallados.service');
const { success } = require('../utils/apiResponse');

class ReportesDetalladosController {
  async conteosPorBarrido(req, res, next) {
    try {
      const data = await reportesDetalladosService.conteosPorBarrido(req.query);
      return success(res, data);
    } catch (error) { next(error); }
  }

  async inventariadorSolicitudes(req, res, next) {
    try {
      const data = await reportesDetalladosService.inventariadorSolicitudes(req.query);
      return success(res, data);
    } catch (error) { next(error); }
  }

  async capturasPorInventariador(req, res, next) {
    try {
      const data = await reportesDetalladosService.capturasPorInventariador(req.query);
      return success(res, data);
    } catch (error) { next(error); }
  }

  async capturasPorAlmacen(req, res, next) {
    try {
      const data = await reportesDetalladosService.capturasPorAlmacen(req.query);
      return success(res, data);
    } catch (error) { next(error); }
  }

  async topArticulos(req, res, next) {
    try {
      const data = await reportesDetalladosService.topArticulos(req.query);
      return success(res, data);
    } catch (error) { next(error); }
  }
}

module.exports = new ReportesDetalladosController();
