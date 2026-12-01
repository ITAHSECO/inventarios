const { Router } = require('express');
const reportesDetalladosController = require('../controllers/reportes-detallados.controller');
const authenticateToken = require('../middleware/auth');
const requireRole = require('../middleware/rbac');

const router = Router();
router.use(authenticateToken);

router.get('/conteos-por-barrido', requireRole('superadmin', 'admin'), reportesDetalladosController.conteosPorBarrido);
router.get('/inventariador-solicitudes', requireRole('superadmin', 'admin'), reportesDetalladosController.inventariadorSolicitudes);
router.get('/capturas-por-inventariador', requireRole('superadmin', 'admin'), reportesDetalladosController.capturasPorInventariador);
router.get('/capturas-por-almacen', requireRole('superadmin', 'admin'), reportesDetalladosController.capturasPorAlmacen);
router.get('/top-articulos', requireRole('superadmin', 'admin'), reportesDetalladosController.topArticulos);

module.exports = router;
