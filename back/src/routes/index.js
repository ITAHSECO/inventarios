const { Router } = require('express');
const authRoutes = require('./auth.routes');
const perfilesRoutes = require('./perfiles.routes');
const catalogosRoutes = require('./catalogos.routes');
const planillasRoutes = require('./planillas.routes');
const conteosRoutes = require('./conteos.routes');
const reportesRoutes = require('./reportes.routes');
const reportesDetalladosRoutes = require('./reportes-detallados.routes');
const barridosRoutes = require('./barridos.routes');
const configCapturaRoutes = require('./configcaptura.routes');

const router = Router();

router.use('/auth', authRoutes);
router.use('/perfiles', perfilesRoutes);
router.use('/catalogos', catalogosRoutes);
router.use('/planillas', planillasRoutes);
router.use('/conteos', conteosRoutes);
router.use('/reportes', reportesRoutes);
router.use('/barridos', barridosRoutes);
router.use('/config-captura', configCapturaRoutes);
router.use('/reportes-detallados', reportesDetalladosRoutes);

module.exports = router;
