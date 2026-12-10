const { Router } = require('express');
const conteosController = require('../controllers/conteos.controller');
const authenticateToken = require('../middleware/auth');
const requireRole = require('../middleware/rbac');
const requirePinValidation = require('../middleware/pin');
const validate = require('../middleware/validate');
const {
  createConteoSchema,
  bulkConteoSchema,
  updateConteoSchema,
  supervisorEditSchema,
  conteoIdParam,
  listConteosSchema,
  exportConteosSchema,
  aprobarEliminacionSchema,
  duplicadosConteosSchema,
  accionesMasivasSchema,
} = require('../validators/conteos.schema');

const router = Router();

router.use(authenticateToken);

/**
 * @swagger
 * /conteos/mis-conteos:
 *   get:
 *     tags: [Conteos]
 *     summary: Obtener mis conteos
 *     description: Retorna los conteos del inventariador autenticado. Solo inventariadores ven sus propios registros.
 *     security:
 *       - bearerAuth: []
 *     parameters:
 *       - in: query
 *         name: page
 *         schema:
 *           type: integer
 *           default: 1
 *       - in: query
 *         name: limit
 *         schema:
 *           type: integer
 *           default: 25
 *     responses:
 *       200:
 *         description: Lista de mis conteos
 */
router.get('/mis-conteos', conteosController.getMisConteos);

/**
 * @swagger
 * /conteos:
 *   get:
 *     tags: [Conteos]
 *     summary: Listar conteos
 *     description: |
 *       Retorna una lista paginada de conteos.
 *       - superadmin, admin, reportes: ven todos los registros
 *       - inventariador: solo ve sus propios registros
 *     security:
 *       - bearerAuth: []
 *     parameters:
 *       - in: query
 *         name: page
 *         schema:
 *           type: integer
 *           default: 1
 *       - in: query
 *         name: limit
 *         schema:
 *           type: integer
 *           default: 25
 *       - in: query
 *         name: barrido
 *         schema:
 *           type: string
 *       - in: query
 *         name: codigo
 *         schema:
 *           type: string
 *       - in: query
 *         name: inventariador_id
 *         schema:
 *           type: string
 *           format: uuid
 *       - in: query
 *         name: barrido_id
 *         schema:
 *           type: integer
 *       - in: query
 *         name: search
 *         schema:
 *           type: string
 *     responses:
 *       200:
 *         description: Lista de conteos
 *         content:
 *           application/json:
 *             schema:
 *               $ref: '#/components/schemas/PaginatedResponse'
 */
router.get('/', validate(listConteosSchema), conteosController.list);

/**
 * @swagger
 * /conteos/export:
 *   get:
 *     tags: [Conteos]
 *     summary: Exportar capturas de un barrido a CSV
 *     description: |
 *       Devuelve todas las capturas de un barrido en formato CSV para descarga.
 *       Filtrar por barrido_id (FK) o barrido (nombre).
 *     security:
 *       - bearerAuth: []
 *     parameters:
 *       - in: query
 *         name: barrido_id
 *         schema: { type: integer }
 *         description: ID del barrido
 *       - in: query
 *         name: barrido
 *         schema: { type: string }
 *         description: Nombre del barrido
 *     responses:
 *       200:
 *         description: Archivo CSV de capturas
 *         content:
 *           text/csv: {}
 */
router.get('/export', authenticateToken, validate(exportConteosSchema), conteosController.export);

/**
 * @swagger
 * /conteos/solicitudes-eliminacion:
 *   get:
 *     tags: [Conteos]
 *     summary: Listar solicitudes de eliminación pendientes
 *     description: |
 *       Retorna todos los conteos que tienen una solicitud de eliminación pendiente
 *       de revisión por un administrador. Solo superadmin y admin.
 *     security:
 *       - bearerAuth: []
 *     responses:
 *       200:
 *         description: Lista de solicitudes pendientes
 */
router.get('/solicitudes-eliminacion', requireRole('superadmin', 'admin'), conteosController.listarSolicitudesEliminacion);

/**
 * @swagger
 * /conteos/duplicados:
 *   get:
 *     tags: [Conteos]
 *     summary: Listar capturas duplicadas (revisión de capturas)
 *     description: |
 *       Agrupa los conteos que comparten barrido + codigo + serie/lote +
 *       almacen + ubicacion y devuelve solo los grupos con mas de una fila,
 *       para que el administrador decida cuál conservar.
 *     security:
 *       - bearerAuth: []
 *     parameters:
 *       - in: query
 *         name: barrido_id
 *         schema: { type: integer }
 *       - in: query
 *         name: barrido
 *         schema: { type: string }
 *       - in: query
 *         name: estado_conteo
 *         schema: { type: string, enum: [activo, desactivado], default: activo }
 *     responses:
 *       200:
 *         description: Grupos de capturas duplicadas
 *       403:
 *         description: Solo superadmin/admin
 */
router.get('/duplicados', requireRole('superadmin', 'admin'), validate(duplicadosConteosSchema), conteosController.listarDuplicados);

/**
 * @swagger
 * /conteos/acciones:
 *   post:
 *     tags: [Conteos]
 *     summary: Acciones en masa sobre capturas marcadas
 *     description: |
 *       Aplica una acción a varios conteos a la vez (revisión de duplicados):
 *       - eliminar: borrado físico
 *       - desactivar: queda para auditoría y no aparece en el export CSV
 *       - activar: deshace un desactivado
 *     security:
 *       - bearerAuth: []
 *     requestBody:
 *       required: true
 *       content:
 *         application/json:
 *           schema:
 *             type: object
 *             required: [ids, accion]
 *             properties:
 *               ids:
 *                 type: array
 *                 items: { type: integer }
 *                 maxItems: 200
 *               accion:
 *                 type: string
 *                 enum: [eliminar, desactivar, activar]
 *     responses:
 *       200:
 *         description: Resultado de la acción
 *       403:
 *         description: Solo superadmin/admin
 */
router.post('/acciones', requireRole('superadmin', 'admin'), validate(accionesMasivasSchema), conteosController.accionesMasivas);

/**
 * @swagger
 * /conteos/{id}:
 *   get:
 *     tags: [Conteos]
 *     summary: Obtener conteo por ID
 *     security:
 *       - bearerAuth: []
 *     parameters:
 *       - in: path
 *         name: id
 *         required: true
 *         schema:
 *           type: integer
 *     responses:
 *       200:
 *         description: Conteo encontrado
 *       404:
 *         description: Conteo no encontrado
 */
router.get('/:id', validate(conteoIdParam), conteosController.getById);

/**
 * @swagger
 * /conteos:
 *   post:
 *     tags: [Conteos]
 *     summary: Crear conteo (captura de campo)
 *     description: |
 *       Crea un nuevo conteo de inventario. El inventariador_id se asigna automáticamente del token JWT.
 *       Se envía barrido (nombre), barrido_id (FK) y codigo (código del artículo).
 *       El backend valida que la combinación barrido+codigo exista en planillasinventario.
 *       Si el artículo maneja serie/lote, el campo serie_lote es obligatorio.
 *     security:
 *       - bearerAuth: []
 *     requestBody:
 *       required: true
 *       content:
 *         application/json:
 *           schema:
 *             type: object
 *             required: [ubicacion, conteo]
 *             properties:
 *               barrido_id:
 *                 type: integer
 *                 description: ID del barrido activo
 *               barrido:
 *                 type: string
 *                 description: Nombre del barrido
 *               codigo:
 *                 type: string
 *                 description: Código del artículo
 *               ubicacion:
 *                 type: string
 *                 example: ESTANTE-01
 *               conteo:
 *                 type: number
 *                 minimum: 0
 *                 example: 50
 *               cunidad:
 *                 type: string
 *               serie_lote:
 *                 type: string
 *                 default: "-"
 *               vcto_capturado:
 *                 type: string
 *                 format: date
 *                 nullable: true
 *               observacion:
 *                 type: string
 *                 nullable: true
 *     responses:
 *       201:
 *         description: Conteo creado
 *       400:
 *         description: Serie/lote requerido cuando maneja_serie_lote=true
 */
router.post('/', requireRole('inventariador', 'admin', 'superadmin'), validate(createConteoSchema), conteosController.create);

/**
 * @swagger
 * /conteos/bulk:
 *   post:
 *     tags: [Conteos]
 *     summary: Carga masiva de conteos (sync offline)
 *     description: |
 *       Inserta múltiples conteos para sincronización desde modo offline.
 *       El client_capture_id permite idempotencia para evitar duplicados.
 *     security:
 *       - bearerAuth: []
 *     requestBody:
 *       required: true
 *       content:
 *         application/json:
 *           schema:
 *             type: object
 *             properties:
 *               capturas:
 *                 type: array
 *                 maxItems: 500
 *                 items:
 *                   type: object
 *                   properties:
 *                     barrido:
 *                       type: string
 *                     barrido_id:
 *                       type: integer
 *                     codigo:
 *                       type: string
 *                     ubicacion:
 *                       type: string
 *                     conteo:
 *                       type: number
 *                     cunidad:
 *                       type: string
 *                     serie_lote:
 *                       type: string
 *                     client_capture_id:
 *                       type: string
 *                       format: uuid
 *     responses:
 *       201:
 *         description: Resultado de la carga masiva
 *         content:
 *           application/json:
 *             schema:
 *               type: object
 *               properties:
 *                 inserted:
 *                   type: integer
 *                 skipped:
 *                   type: integer
 *                 errors:
 *                   type: array
 */
router.post('/bulk', requireRole('inventariador', 'admin', 'superadmin'), validate(bulkConteoSchema), conteosController.bulkCreate);

/**
 * @swagger
 * /conteos/{id}:
 *   put:
 *     tags: [Conteos]
 *     summary: Actualizar conteo
 *     description: |
 *       El inventariador solo puede editar si no ha sido modificado por supervisor.
 *       superadmin y admin pueden editar siempre.
 *     security:
 *       - bearerAuth: []
 *     parameters:
 *       - in: path
 *         name: id
 *         required: true
 *         schema:
 *           type: integer
 *     requestBody:
 *       required: true
 *       content:
 *         application/json:
 *           schema:
 *             type: object
 *             properties:
 *               ubicacion:
 *                 type: string
 *               conteo:
 *                 type: number
 *               serie_lote:
 *                 type: string
 *               vcto_capturado:
 *                 type: string
 *                 format: date
 *               observacion:
 *                 type: string
 *     responses:
 *       200:
 *         description: Conteo actualizado
 *       403:
 *         description: Registro modificado por supervisor, no editable
 */
router.put('/:id', requireRole('inventariador', 'admin', 'superadmin'), validate(updateConteoSchema), conteosController.update);

/**
 * @swagger
 * /conteos/{id}/supervisor-edit:
 *   put:
 *     tags: [Conteos]
 *     summary: Edición de supervisor
 *     description: |
 *       Permite al supervisor corregir un conteo. Requiere validación de PIN.
 *       Marca el registro como modificado_por_supervisor=true, bloqueando ediciones futuras del inventariador.
 *     security:
 *       - bearerAuth: []
 *       - supervisorPin: []
 *     parameters:
 *       - in: path
 *         name: id
 *         required: true
 *         schema:
 *           type: integer
 *     requestBody:
 *       required: true
 *       content:
 *         application/json:
 *           schema:
 *             type: object
 *             properties:
 *               ubicacion:
 *                 type: string
 *               conteo:
 *                 type: number
 *               serie_lote:
 *                 type: string
 *               observacion:
 *                 type: string
 *     responses:
 *       200:
 *         description: Conteo corregido por supervisor
 *       403:
 *         description: PIN inválido o no tiene permisos
 */
router.put('/:id/supervisor-edit', requireRole('admin', 'superadmin'), requirePinValidation, validate(supervisorEditSchema), conteosController.supervisorEdit);

/**
 * @swagger
 * /conteos/{id}:
 *   delete:
 *     tags: [Conteos]
 *     summary: Eliminar conteo
 *     description: Solo superadmin y admin pueden eliminar conteos.
 *     security:
 *       - bearerAuth: []
 *     parameters:
 *       - in: path
 *         name: id
 *         required: true
 *         schema:
 *           type: integer
 *     responses:
 *       204:
 *         description: Conteo eliminado
 *       403:
 *         description: Solo superadmin/admin
 */
router.delete('/:id', requireRole('admin', 'superadmin'), validate(conteoIdParam), conteosController.delete);

/**
 * @swagger
 * /conteos/{id}/solicitar-eliminacion:
 *   post:
 *     tags: [Conteos]
 *     summary: Solicitar eliminación de un conteo
 *     description: |
 *       El inventariador solicita la eliminación de uno de sus propios conteos.
 *       La solicitud queda pendiente de revisión por un administrador.
 *       superadmin y admin pueden solicitar la eliminación de cualquier conteo.
 *     security:
 *       - bearerAuth: []
 *     parameters:
 *       - in: path
 *         name: id
 *         required: true
 *         schema:
 *           type: integer
 *     responses:
 *       200:
 *         description: Solicitud de eliminación enviada
 *       403:
 *         description: No tienes permisos para solicitar la eliminación de este conteo
 *       404:
 *         description: Conteo no encontrado
 */
router.post('/:id/solicitar-eliminacion', requireRole('inventariador', 'admin', 'superadmin'), validate(conteoIdParam), conteosController.solicitarEliminacion);

/**
 * @swagger
 * /conteos/{id}/aprobar-eliminacion:
 *   post:
 *     tags: [Conteos]
 *     summary: Aprobar o rechazar solicitud de eliminación
 *     description: |
 *       Un administrador puede aprobar (eliminar o desactivar) o rechazar
 *       una solicitud de eliminación de un conteo.
 *       - eliminar: borrado físico del registro
 *       - desactivar: desactivado lógico (queda para auditoría, no aparece en export CSV)
 *       - rechazar: se quita la solicitud y el conteo queda activo
 *     security:
 *       - bearerAuth: []
 *     parameters:
 *       - in: path
 *         name: id
 *         required: true
 *         schema:
 *           type: integer
 *     requestBody:
 *       required: true
 *       content:
 *         application/json:
 *           schema:
 *             type: object
 *             required: [accion]
 *             properties:
 *               accion:
 *                 type: string
 *                 enum: [eliminar, desactivar, rechazar]
 *     responses:
 *       200:
 *         description: Solicitud procesada
 *       403:
 *         description: Solo superadmin/admin
 *       404:
 *         description: Conteo no encontrado o sin solicitud pendiente
 */
router.post('/:id/aprobar-eliminacion', requireRole('superadmin', 'admin'), validate(aprobarEliminacionSchema), conteosController.aprobarEliminacion);

module.exports = router;
