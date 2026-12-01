const { z } = require('zod');

const createConteoSchema = z.object({
  body: z.object({
    barrido_id: z.coerce.number().int().positive().optional().nullable(),
    barrido: z.string().min(1).max(100).transform((v) => v.toUpperCase().trim()).optional().nullable(),
    codigo: z.string().min(1).max(50).transform((v) => v.toUpperCase().trim()).optional().nullable(),
    descripcion: z.string().max(255).optional().nullable(),
    ubicacion: z.string().min(1).max(100).transform((v) => v.toUpperCase().trim()),
    conteo: z.coerce.number().int().nonnegative(),
    cunidad: z.string().max(50).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
    almacen: z.string().max(100).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
    marca: z.string().max(100).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
    estado: z.string().max(50).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
    unidades_por_presentacion: z.coerce.number().int().positive().optional().nullable().transform((v) => (v ? v : null)),
    serie_lote: z.string().max(100).default('-').transform((v) => v.toUpperCase().trim()),
    vcto_capturado: z.string().optional().nullable(),
    observacion: z.string().max(255).optional().nullable(),
  }),
});

const bulkConteoSchema = z.object({
  body: z.object({
    capturas: z.array(z.object({
      barrido_id: z.coerce.number().int().positive().optional().nullable(),
      barrido: z.string().min(1).max(100).transform((v) => v.toUpperCase().trim()).optional().nullable(),
      codigo: z.string().min(1).max(50).transform((v) => v.toUpperCase().trim()).optional().nullable(),
      descripcion: z.string().max(255).optional().nullable(),
      ubicacion: z.string().min(1).max(100).transform((v) => v.toUpperCase().trim()),
      conteo: z.coerce.number().int().nonnegative(),
      cunidad: z.string().max(50).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
      almacen: z.string().max(100).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
      marca: z.string().max(100).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
      estado: z.string().max(50).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
      unidades_por_presentacion: z.coerce.number().int().positive().optional().nullable().transform((v) => (v ? v : null)),
      serie_lote: z.string().max(100).default('-').transform((v) => v.toUpperCase().trim()),
      vcto_capturado: z.string().optional().nullable(),
      observacion: z.string().max(255).optional().nullable(),
      client_capture_id: z.string().uuid().optional(),
    })).min(1).max(500),
  }),
});

const updateConteoSchema = z.object({
  params: z.object({
    id: z.string().regex(/^\d+$/, 'ID debe ser numerico'),
  }),
  body: z.object({
    ubicacion: z.string().min(1).max(100).transform((v) => v.toUpperCase().trim()).optional(),
    conteo: z.coerce.number().int().nonnegative().optional(),
    almacen: z.string().max(100).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
    marca: z.string().max(100).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
    estado: z.string().max(50).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
    unidades_por_presentacion: z.coerce.number().int().positive().optional().nullable().transform((v) => (v ? v : null)),
    serie_lote: z.string().max(100).transform((v) => v.toUpperCase().trim()).optional(),
    vcto_capturado: z.string().optional().nullable(),
    observacion: z.string().max(255).optional().nullable(),
  }),
});

const supervisorEditSchema = z.object({
  params: z.object({
    id: z.string().regex(/^\d+$/, 'ID debe ser numerico'),
  }),
  body: z.object({
    ubicacion: z.string().min(1).max(100).transform((v) => v.toUpperCase().trim()).optional(),
    conteo: z.coerce.number().int().nonnegative().optional(),
    almacen: z.string().max(100).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
    marca: z.string().max(100).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
    estado: z.string().max(50).optional().nullable().transform((v) => (v ? v.toUpperCase().trim() : null)),
    unidades_por_presentacion: z.coerce.number().int().positive().optional().nullable().transform((v) => (v ? v : null)),
    serie_lote: z.string().max(100).transform((v) => v.toUpperCase().trim()).optional(),
    vcto_capturado: z.string().optional().nullable(),
    observacion: z.string().max(255).optional().nullable(),
  }),
});

const conteoIdParam = z.object({
  params: z.object({
    id: z.string().regex(/^\d+$/, 'ID debe ser numerico'),
  }),
});

const listConteosSchema = z.object({
  query: z.object({
    page: z.coerce.number().int().positive().default(1),
    limit: z.coerce.number().int().positive().max(100).default(25),
    barrido: z.string().optional(),
    codigo: z.string().optional(),
    inventariador_id: z.string().uuid().optional(),
    search: z.string().optional(),
  }),
});

const exportConteosSchema = z.object({
  query: z.object({
    barrido_id: z.coerce.number().int().positive().optional(),
    barrido: z.string().min(1).max(100).optional(),
  }).refine(
    (data) => data.barrido_id || data.barrido,
    { message: 'Se requiere barrido_id o barrido', path: ['barrido_id'] }
  ),
});

const aprobarEliminacionSchema = z.object({
  params: z.object({
    id: z.string().regex(/^\d+$/, 'ID debe ser numerico'),
  }),
  body: z.object({
    accion: z.enum(['eliminar', 'desactivar', 'rechazar']),
  }),
});

module.exports = {
  createConteoSchema,
  bulkConteoSchema,
  updateConteoSchema,
  supervisorEditSchema,
  conteoIdParam,
  listConteosSchema,
  exportConteosSchema,
  aprobarEliminacionSchema,
};
