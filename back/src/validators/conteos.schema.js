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

// En Zod v3 `.optional().nullable()` deja la clave SIEMPRE presente en el
// body (las claves ausentes salen como null), y el servicio no podría
// distinguir "no lo envió" de "límpialo".  Con `.nullable().optional()`
// (opción más afuera) una clave ausente NO aparece en el body y un null
// explícito sigue limpiando el campo.  El transform va antes de nullable
// para que no convierta el undefined ausente en null.
const opcionalNullable = (esquema) => esquema.nullable().optional();

const updateConteoSchema = z.object({
  params: z.object({
    id: z.string().regex(/^\d+$/, 'ID debe ser numerico'),
  }),
  body: z.object({
    codigo: z.string().min(1).max(50).transform((v) => v.toUpperCase().trim()).optional(),
    cunidad: opcionalNullable(z.string().max(50).transform((v) => (v ? v.toUpperCase().trim() : null))),
    ubicacion: z.string().min(1).max(100).transform((v) => v.toUpperCase().trim()).optional(),
    conteo: z.coerce.number().int().nonnegative().optional(),
    almacen: opcionalNullable(z.string().max(100).transform((v) => (v ? v.toUpperCase().trim() : null))),
    marca: opcionalNullable(z.string().max(100).transform((v) => (v ? v.toUpperCase().trim() : null))),
    estado: opcionalNullable(z.string().max(50).transform((v) => (v ? v.toUpperCase().trim() : null))),
    unidades_por_presentacion: opcionalNullable(
      z.coerce.number().int().positive().transform((v) => (v ? v : null))
    ),
    serie_lote: z.string().max(100).transform((v) => v.toUpperCase().trim()).optional(),
    vcto_capturado: z.string().nullable().optional(),
    observacion: z.string().max(255).nullable().optional(),
  }),
});

const supervisorEditSchema = z.object({
  params: z.object({
    id: z.string().regex(/^\d+$/, 'ID debe ser numerico'),
  }),
  body: z.object({
    ubicacion: z.string().min(1).max(100).transform((v) => v.toUpperCase().trim()).optional(),
    conteo: z.coerce.number().int().nonnegative().optional(),
    almacen: opcionalNullable(z.string().max(100).transform((v) => (v ? v.toUpperCase().trim() : null))),
    marca: opcionalNullable(z.string().max(100).transform((v) => (v ? v.toUpperCase().trim() : null))),
    estado: opcionalNullable(z.string().max(50).transform((v) => (v ? v.toUpperCase().trim() : null))),
    unidades_por_presentacion: opcionalNullable(
      z.coerce.number().int().positive().transform((v) => (v ? v : null))
    ),
    serie_lote: z.string().max(100).transform((v) => v.toUpperCase().trim()).optional(),
    vcto_capturado: z.string().nullable().optional(),
    observacion: z.string().max(255).nullable().optional(),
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
    barrido_id: z.coerce.number().int().positive().optional(),
    codigo: z.string().optional(),
    inventariador_id: z.string().uuid().optional(),
    estado_conteo: z.enum(['activo', 'desactivado']).optional(),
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

// Revisión de capturas (admin): listado de conteos duplicados y acciones
// en masa sobre los marcados.
const duplicadosConteosSchema = z.object({
  query: z.object({
    barrido_id: z.coerce.number().int().positive().optional(),
    barrido: z.string().optional(),
    // Solo conteos activos por defecto: los desactivados ya no son duplicados.
    estado_conteo: z.enum(['activo', 'desactivado']).default('activo'),
  }),
});

const accionesMasivasSchema = z.object({
  body: z.object({
    ids: z.array(z.coerce.number().int().positive()).min(1, 'Selecciona al menos un conteo').max(200),
    accion: z.enum(['eliminar', 'desactivar', 'activar']),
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
  duplicadosConteosSchema,
  accionesMasivasSchema,
};
