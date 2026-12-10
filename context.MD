# INSTRUCCIONES DE CONTEXTO Y ARQUITECTURA: MODELO DE BASE DE DATOS E INFRAESTRUCTURA DE SEGURIDAD

Actúa como un Arquitecto de Software Senior y Desarrollador Full-Stack. Estoy construyendo una aplicación de capturas de inventario en campo basada en Supabase (PostgreSQL).

A continuación, te proporciono la especificación completa del modelo de base de datos, funciones, triggers, vistas y políticas de seguridad Row Level Security (RLS) para que tengas contexto absoluto del backend.

---

## 1. ROLES Y JERARQUÍA DE USUARIOS
El sistema utiliza un ENUM `public.app_role` con los siguientes niveles:
- `superadmin`: Control total sobre usuarios, catálogos, planillas, conteos y configuraciones.
- `admin`: Gestión de inventariadores, edición de parámetros, carga de planillas y supervisor en campo (autorización por PIN).
- `inventariador`: Captura de datos en campo. Solo lee catálogos/planillas y gestiona sus propios conteos no cerrados.
- `reportes`: Acceso de solo lectura a vistas consolidadas y métricas.

---

## 2. ESQUEMA DE BASE DE DATOS (TABLAS)

### A. `public.perfiles` (Extensión de `auth.users`)
- `id` (UUID, PK, FK `auth.users.id` ON DELETE CASCADE)
- `username` (VARCHAR(50), UNIQUE, NOT NULL) -> Permite letras, números, guiones bajos y puntos (`^[a-zA-Z0-9_.]+$`)
- `nombres` (VARCHAR(100), NOT NULL)
- `apellidos` (VARCHAR(100), NOT NULL)
- `rol` (app_role, DEFAULT 'inventariador', NOT NULL)
- `pin_autorizacion` (VARCHAR(255), NULL) -> Hash BCrypt para supervisión en campo.
- `activo` (BOOLEAN, DEFAULT TRUE, NOT NULL)
- `creado_por` (UUID, FK `public.perfiles.id`, NULL)
- `created_at`, `updated_at` (TIMESTAMPTZ)

### B. `public.maestra_parametros` (Catálogos Centralizados)
- `id` (BIGINT, GENERATED ALWAYS AS IDENTITY, PK)
- `id_tabla` (VARCHAR(50), NOT NULL) -> Ej. 'ALMACEN', 'MARCA', 'CATEGORIA', 'CUNIDAD'
- `id_elemento` (VARCHAR(50), NOT NULL)
- `descripcion` (VARCHAR(255), NOT NULL)
- `activo` (BOOLEAN, DEFAULT TRUE, NOT NULL)
- `creado_por` (UUID, FK `public.perfiles.id`, NULL)
- `fecha_creacion`, `fecha_modificacion` (TIMESTAMPTZ)
*Constraint UNIQUE:* `(id_tabla, id_elemento)`

### C. `public.planillasinventario` (Catálogo Base / Snapshot de Barrido)
- `id` (BIGINT, GENERATED ALWAYS AS IDENTITY, PK)
- `barrido` (VARCHAR(100), NOT NULL)
- `id_alm` (VARCHAR(50), NOT NULL)
- `id_marca`, `id_categoria` (VARCHAR(50), NULL)
- `codigo` (VARCHAR(50), NOT NULL)
- `cod_fab` (VARCHAR(50), NULL)
- `existencia` (NUMERIC(12, 4), DEFAULT 0) -> Stock teórico
- `descripcion` (VARCHAR(255), NOT NULL)
- `cunidad` (VARCHAR(50), NULL) -> Unidad de medida
- `serie_lote` (VARCHAR(100), DEFAULT '-')
- `vcto` (DATE, NULL)
- `maneja_serie_lote` (BOOLEAN, DEFAULT FALSE)
- `created_at` (TIMESTAMPTZ)

### D. `public.captura_inventario_conteos` (Lecturas de Campo)
- `id` (BIGINT, GENERATED ALWAYS AS IDENTITY, PK)
- `barrido_id` (BIGINT, FK `public.barridos.id`, NULL) -> Referencia al barrido activo
- `barrido` (VARCHAR(100), NOT NULL) -> Nombre del barrido activo (para referencia directa)
- `codigo` (VARCHAR(50), NOT NULL) -> Codigo del articulo
- `descripcion` (VARCHAR(255), NULL) -> Descripcion del articulo al momento del conteo
- `ubicacion` (VARCHAR(100), NOT NULL) -> Ubicacion fisica del articulo
- `conteo` (NUMERIC(12, 4), CHECK >= 0, NOT NULL) -> Cantidad contada
- `cunidad` (VARCHAR(50), NULL) -> Unidad de medida
- `serie_lote` (VARCHAR(100), DEFAULT '-', NOT NULL)
- `vcto_capturado` (DATE, NULL)
- `modificado_por_supervisor` (BOOLEAN, DEFAULT FALSE, NOT NULL)
- `supervisor_id` (UUID, FK `public.perfiles.id`, NULL)
- `observacion` (VARCHAR(255), NULL)
- `inventariador_id` (UUID, FK `public.perfiles.id`, NOT NULL)
- `almacen` (VARCHAR(100), NULL) -> Almacen fisico capturado en campo (agregado por script `auto_005`)
- `marca` (VARCHAR(100), NULL) -> Marca capturada en campo (agregado por script `auto_005`)
- `created_at`, `updated_at` (TIMESTAMPTZ)

### E. `public.barridos` (Cabeceras de Campaña de Inventario)
- `id` (BIGINT, GENERATED ALWAYS AS IDENTITY, PK)
- `nombre` (VARCHAR(150), UNIQUE, NOT NULL) -> Nombre descriptivo del barrido
- `estado` (VARCHAR(20), DEFAULT 'activo', NOT NULL) -> Valores: 'activo', 'inactivo', 'cerrado'
- `fecha_inicio` (DATE, NOT NULL)
- `fecha_fin` (DATE, NULL)
- `creado_por` (UUID, FK `public.perfiles.id`, NULL)
- `created_at`, `updated_at` (TIMESTAMPTZ)

### F. `public.barrido_usuarios` (Asignación de Inventariadores a Barridos)
- `barrido_id` (BIGINT, FK `public.barridos.id` ON DELETE CASCADE, PK)
- `usuario_id` (UUID, FK `public.perfiles.id` ON DELETE CASCADE, PK)
- `asignado_por` (UUID, FK `public.perfiles.id`, NULL)
- `created_at` (TIMESTAMPTZ)

### G. `public.config_campos_captura` (Config del formulario de captura)
- `campo` (VARCHAR(50), PK) -> `codigo`, `unidad`, `descripcion`, `ubicacion`, `conteo`, `almacen`, `marca`, `serie_lote`, `vcto`, `observacion`
- `activo` (BOOLEAN, DEFAULT TRUE) -> El campo se muestra en el form
- `obligatorio` (BOOLEAN, DEFAULT FALSE) -> El campo es requerido
- `updated_at` (TIMESTAMPTZ)
- `updated_by` (UUID, FK `public.perfiles.id`, NULL)
*RLS:* SELECT para autenticados; UPDATE para superadmin/admin; INSERT para superadmin.

---

## 3. LÓGICA DE NEGOCIO Y REGLAS AUTOMÁTICAS (TRIGGERS Y FUNCIONES)

1. **Auto-Creación de Perfiles:**
   - Trigger `trg_on_auth_user_created` en `auth.users`: Al registrar un usuario, extrae `username`, `nombres`, `apellidos` y `rol` de `raw_user_meta_data` e inserta automáticamente en `public.perfiles`.
2. **Validación de Serie/Lote:**
   - Trigger `trg_conteos_validar_serie_lote` en `captura_inventario_conteos`: Consulta `planillasinventario.maneja_serie_lote`. Si es `TRUE`, rechaza la inserción/edición si el `serie_lote` capturado es vacío, nulo o '-'.
3. **Normalización:**
   - Formateo a mayúsculas y eliminación de espacios en blanco (`UPPER(TRIM())`) para claves en maestra, ubicaciones, series/lotes, **almacen y marca** (vía `fn_validar_serie_lote_obligatorio`).
4. **Verificación de PIN Supervisor:**
   - `public.fn_establecer_pin_supervisor(p_usuario_id, p_nuevo_pin)`: Encripta PIN con `crypt(p_nuevo_pin, gen_salt('bf', 8))`.
   - `public.fn_validar_pin_supervisor(p_username, p_pin_ingresado)`: Comprueba credenciales y devuelve estado de validación para autorizar ediciones críticas en el cliente.

---

## 4. POLÍTICAS DE SEGURIDAD (RLS - ROW LEVEL SECURITY)

Se utiliza una función optimizada `SECURITY DEFINER` llamada `public.fn_obtener_rol_usuario()` para validar permisos sin generar recursión:
- **`perfiles`:** Lectura para autenticados. Edición según rol/jerarquía.
- **`maestra_parametros` y `planillasinventario`:** Lectura pública para autenticados. Inserción/Edición exclusiva para `superadmin` y `admin`.
- **`captura_inventario_conteos`:**
  - `SELECT`: `superadmin`, `admin` y `reportes` ven todo. `inventariador` solo ve sus propios registros (`inventariador_id = auth.uid()`).
  - `INSERT`: Requiere que `inventariador_id = auth.uid()`.
  - `UPDATE`: `superadmin` y `admin` pueden editar siempre. El `inventariador` solo si es su propio registro Y `modificado_por_supervisor = FALSE`.
  - `DELETE`: Exclusivo de `superadmin` y `admin`.
- **`barridos`:** Lectura para autenticados. Inserción/Edición/Eliminación para `superadmin` y `admin`.
- **`barrido_usuarios`:** Lectura para autenticados. Gestión exclusiva para `superadmin` y `admin`. `inventariador` puede ver sus propias asignaciones.

---

## 5. VISTAS DISPONIBLES
- `public.vw_catalogos_activos`: Filtro directo de la tabla maestra.
- `public.vw_resumen_diferencias_inventario`: Consolidado agregando conteos vs. stock teórico (`existencia`), clasificando automáticamente el estado (`EXACTO`, `SOBRANTE`, `FALTANTE`).
  - **NOTA:** Esta vista puede estar rota si fue creada antes de la migración 003 (eliminación de `planilla_id`). Verificar que no haga referencia a columnas inexistentes.

---

## 6. CREDENCIALES
- Project ID: mgapfghsthvkxgpslgic
- Project url: https://mgapfghsthvkxgpslgic.supabase.co
- Publishable API KEY: sb_publishable_PLynSBFi2-mmZ46z9soBbA_nK6uUN0M
- Secret Key: sb_secret_7gP3ZDj1cNZtLIk_kztowA_hh8Z9Uyn
- DB password: m4ximOabr1l524+
- Anon public key: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Im1nYXBmZ2hzdGh2a3hncHNsZ2ljIiwicm9sZSI6ImFub24iLCJpYXQiOjE3Njc4OTY2NzAsImV4cCI6MjA4MzQ3MjY3MH0.qdb8dbvjGmXDK1FPsk5pz4rdugpOla2cqyefAxSxQBY
- Service role: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Im1nYXBmZ2hzdGh2a3hncHNsZ2ljIiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImlhdCI6MTc2Nzg5NjY3MCwiZXhwIjoyMDgzNDcyNjcwfQ.kx7mH3YcaMl4vJr3pNmpwQ94f4LtLdHWslXIfcSmfW4

---

## 7. ARQUITECTURA DEL BACKEND (Node.js + Express)

### Stack Técnico
- **Runtime**: Node.js >= 22.0.0 (requerido por @supabase/supabase-js para WebSocket nativo)
- **Framework**: Express.js 4.x
- **DB Client**: @supabase/supabase-js 2.49+ (dual client: service role + user context)
- **Validación**: Zod (schemas por módulo)
- **Seguridad**: Helmet, CORS, Rate Limiting (express-rate-limit)
- **Logging**: Pino + pino-pretty (desarrollo)
- **Documentación**: Swagger UI (swagger-jsdoc + swagger-ui-express)

### Estructura de Carpetas
```
back/
├── .env                          # Variables de entorno (NO se commitea)
├── .env.example                  # Plantilla de variables
├── package.json                  # Dependencias y scripts
├── render.yaml                   # Config IaC para Render
├── migrations/                   # Scripts SQL de migración
│   ├── 001_full_schema.sql       # Schema completo inicial
│   ├── 002_rename_articulo_to_descripcion.sql
│   ├── 003_add_barrido_id_to_conteos.sql  # barrido_id FK, drop planilla_id, widen cunidad
│   ├── 004_recreate_vw_resumen_diferencias.sql  # Recrea vista rota (join por barrido+codigo)
│   ├── auto_005_add_almacen_marca_to_conteos.sql  # AUTO: agrega almacen y marca a conteos
│   ├── auto_006_fix_trigger_y_vista_conteos.sql  # AUTO: drop planilla_id, trigger por barrido+codigo, recrea vista
│   ├── auto_007_config_campos_captura.sql  # AUTO: tabla de config de campos del form de captura
│   ├── auto_009_cascade_delete_barridos.sql  # AUTO: FK conteos->barridos ON DELETE CASCADE
│   └── auto_010_estado_en_capturas.sql  # AUTO: catalogo ESTADO en maestra + columna estado en conteos
└── src/
    ├── index.js                  # Entry point (server startup)
    ├── app.js                    # Express app (middleware + rutas)
    ├── config/
    │   ├── index.js              # Config centralizada (lee .env)
    │   ├── supabase.js           # Dual client (admin + anon + user context)
    │   └── swagger.js            # Config OpenAPI 3.0
    ├── middleware/
    │   ├── auth.js               # JWT auth via Supabase
    │   ├── rbac.js               # Role-based access control
    │   ├── pin.js                # Validación PIN supervisor
    │   ├── validate.js           # Zod validation
    │   ├── errorHandler.js       # Error handler centralizado
    │   └── rateLimiter.js        # Rate limiting
    ├── routes/                   # 7 grupos de rutas con JSDoc
    │   ├── auth.routes.js
    │   ├── perfiles.routes.js
    │   ├── catalogos.routes.js
    │   ├── planillas.routes.js
    │   ├── barridos.routes.js
    │   ├── conteos.routes.js
    │   ├── configcaptura.routes.js
    │   └── reportes.routes.js
    ├── controllers/              # Lógica request/response
    ├── services/                 # Lógica de negocio + Supabase
    ├── validators/               # Schemas Zod por módulo
    └── utils/                    # ApiError, apiResponse, logger, normalize
```

### Dual Supabase Client
El backend usa **dos clientes** Supabase por request:
1. **Service Role Client** (`supabaseAdmin`): Bypasea RLS. Solo para operaciones admin.
2. **User Context Client** (`createUserClient(token)`): Respeta RLS. Para operaciones de campo.

**NUNCA** exponer `SUPABASE_SERVICE_ROLE_KEY` al frontend.

---

## 8. ENDPOINTS API (`/api`)

### Auth (`/api/auth`)
| Método | Ruta | Descripción | Roles |
|--------|------|-------------|-------|
| POST | `/signup` | Registrar usuario | Público |
| POST | `/login` | Iniciar sesión | Público |
| POST | `/logout` | Cerrar sesión | Autenticado |
| GET | `/me` | Obtener perfil actual | Autenticado |
| POST | `/refresh` | Refrescar token | Público |
| PUT | `/password` | Cambiar contraseña | Autenticado |
| POST | `/bulk-signup` | Carga masiva de usuarios | superadmin, admin |

### Perfiles (`/api/perfiles`)
| Método | Ruta | Descripción | Roles |
|--------|------|-------------|-------|
| GET | `/` | Listar perfiles (paginado) | superadmin, admin |
| GET | `/:id` | Obtener perfil | Autenticado |
| POST | `/` | Crear perfil | superadmin |
| PUT | `/:id` | Actualizar perfil | superadmin, admin |
| DELETE | `/:id` | Eliminar usuario (auth + perfil) | superadmin |

**NOTA delete usuario:** Limpia referencias FK en conteos, barridos, planillas y maestra antes de eliminar. Los conteos del usuario quedan con `inventariador_id = NULL`.
| PUT | `/:id/pin` | Establecer PIN | superadmin, admin |
| POST | `/validate-pin` | Validar PIN | superadmin, admin |

### Catálogos (`/api/catalogos`)
| Método | Ruta | Descripción | Roles |
|--------|------|-------------|-------|
| GET | `/activos` | Catálogos activos (filtro `?id_tabla=ROL`) | **Público** |
| GET | `/tablas` | Tipos de tabla únicos | **Público** |
| GET | `/` | Listar catálogos (paginado) | Autenticado |
| GET | `/:id` | Obtener catálogo | Autenticado |
| POST | `/` | Crear catálogo | superadmin, admin |
| POST | `/bulk` | Carga masiva de catálogos | superadmin, admin |
| PUT | `/:id` | Actualizar catálogo | superadmin, admin |

**NOTA bulk catálogos:** El CSV solo incluye `id_elemento, descripcion, activo`. El `id_tabla` se envía como campo top-level en el body (`{ "id_tabla": "CUNIDAD", "catalogos": [...] }`).

### Planillas (`/api/planillas`)
| Método | Ruta | Descripción | Roles |
|--------|------|-------------|-------|
| GET | `/` | Listar planillas (paginado) | Autenticado |
| GET | `/barridos` | Códigos de barrido únicos | Autenticado |
| GET | `/almacenes` | Almacenes únicos | Autenticado |
| GET | `/:id` | Obtener planilla | Autenticado |
| GET | `/:id/conteos` | Conteos de un barrido (query por `barrido_id`) | Autenticado |
| POST | `/` | Crear planilla | superadmin, admin |
| POST | `/bulk` | Carga masiva de planillas (barrido top-level) | superadmin, admin |
| PUT | `/:id` | Actualizar planilla | superadmin, admin |
| DELETE | `/:id` | Eliminar planilla | superadmin |

**NOTA bulk planillas:** El body es `{ "barrido": "BARRIDO-001", "planillas": [{ "id_alm": "...", "codigo": "...", ... }] }`. El `barrido` se envía UNA sola vez en el nivel superior, no por cada item.

**NOTA búsqueda planillas:** La búsqueda usa `ilike` para `codigo`, `descripcion` y `cod_fab`. Los resultados se deduplican por `codigo` para evitar mostrar el mismo artículo múltiples veces (por distintos almacenes o series/lotes).

**NOTA búsqueda planillas:** La búsqueda usa `eq` (exacto) para `codigo` y `cod_fab`, e `ilike` para `descripcion`. Evita duplicados al buscar por código.

### Barridos (`/api/barridos`)
| Método | Ruta | Descripción | Roles |
|--------|------|-------------|-------|
| GET | `/` | Listar barridos (paginado, filtro `?estado=&search=`) | superadmin, admin |
| GET | `/:id` | Obtener barrido | Autenticado |
| POST | `/` | Crear barrido | superadmin, admin |
| PUT | `/:id` | Actualizar barrido | superadmin, admin |
| DELETE | `/:id` | Eliminar barrido y sus conteos asociados | superadmin |
| GET | `/:id/usuarios` | Listar asignados al barrido | superadmin, admin |
| POST | `/:id/usuarios` | Asignar inventariadores (`{ usuario_ids: [...] }`) | superadmin, admin |
| DELETE | `/:id/usuarios/:uid` | Desasignar inventariador | superadmin, admin |
| GET | `/mis-barridos` | Barridos asignados al inventariador actual | inventariador |
| GET | `/inventariadores` | Listar inventariadores activos (para asignar) | superadmin, admin |

**Nota borrado de barridos:** `DELETE /barridos/:id` (solo superadmin) elimina el barrido. Sus conteos de captura se borran en cascada vía FK `ON DELETE CASCADE` (script `auto_009`); sus asignaciones de usuarios (`barrido_usuarios`) ya eran `ON DELETE CASCADE`. Los conteos "legacy" sin `barrido_id` (solo guardan el nombre del barrido) se eliminan explícitamente por coincidencia de nombre en el servicio.

**Nota renombrar barrido:** `PUT /barridos/:id` **propaga** el nuevo nombre a `planillasinventario` y `captura_inventario_conteos`; la búsqueda de planillas usa `barrido_id` (con fallback al nombre) y `POST /conteos/bulk` guarda `barrido_id`, así que un cambio de nombre ya no rompe el cruce planilla↔conteo.
| Método | Ruta | Descripción | Roles |
|--------|------|-------------|-------|
| GET | `/mis-conteos` | Conteos del inventariador | inventariador |
| GET | `/` | Listar conteos (paginado). Filtros: `?barrido=`, `?barrido_id=`, `?codigo=`, `?inventariador_id=`, `?estado_conteo=activo|desactivado`, `?search=` (codigo/ubicacion/serie). Trae `perfiles` (nombre del inventariador). Base de `#/admin/revisar-capturas`. | Autenticado |
| GET | `/:id` | Obtener conteo | Autenticado |
| POST | `/` | Crear conteo (captura campo) — envía `barrido`, `barrido_id`, `codigo` | inventariador, admin, superadmin |
| POST | `/bulk` | Carga masiva (sync offline) | inventariador, admin, superadmin |
| PUT | `/:id` | Actualizar conteo. Acepta `codigo`, `cunidad`, `unidades_por_presentacion`, `ubicacion`, `conteo`, `almacen`, `marca`, `estado`, `serie_lote`, `observacion`. **Las claves ausentes no se tocan** (ver nota Zod abajo). Recalcula `conteo_base` y, si cambia el `codigo`, sincroniza `descripcion` con la maestra. | inventariador, admin, superadmin |
| PUT | `/:id/supervisor-edit` | Edición supervisor (requiere PIN) | admin, superadmin |
| DELETE | `/:id` | Eliminar conteo | admin, superadmin |
| POST | `/:id/solicitar-eliminacion` | Solicitar eliminación de un conteo (queda pendiente de revisión por admin) | inventariador, admin, superadmin |
| GET | `/solicitudes-eliminacion` | Cola de solicitudes pendientes (para `#/admin/solicitudes-eliminacion`) | superadmin, admin |
| POST | `/:id/aprobar-eliminacion` | Resolver solicitud: `{ accion: 'eliminar' \| 'desactivar' \| 'rechazar' }` | superadmin, admin |
| GET | `/duplicados` | Grupos de capturas duplicadas (`barrido + codigo + serie_lote + almacen + ubicacion`, solo `estado_conteo='activo'` por defecto). Parámetros: `?barrido_id=`, `?barrido=`, `?estado_conteo=`. Devuelve grupos con `filas[]`, `identicos` y `total_filas`. | superadmin, admin |
| POST | `/acciones` | Acción directa en masa sobre capturas marcadas: `{ ids: [...hasta 200], accion: 'eliminar' \| 'desactivar' \| 'activar' }`. No pasa por la cola de solicitudes. | superadmin, admin |
| GET | `/export` | Exportar capturas de un barrido a CSV (`?barrido_id=` o `?barrido=`). Almacén y Estado traen la descripción de la maestra. Inventariador trae el nombre, no el ID. | Autenticado |

**NOTA reglas del export CSV (`GET /conteos/export`):**
- Solo exporta conteos con **`estado_conteo = 'activo'`** (los `desactivado` o eliminados no aparecen).
- Si existe **cualquier solicitud de eliminación pendiente** (`solicita_eliminacion = true`) el endpoint responde **409 Conflict** y no exporta nada: primero hay que revisarlas (eliminar / desactivar / rechazar).
- Se pagina por lotes para superar el `max-rows` (1000) de Supabase REST; columnas en español, incluidas **Unidades x Presentacion** y **Conteo Base** (`conteo` y `unidades_por_presentacion` son enteros).
- Las filas salen con `Almacen`/`Estado` de la maestra (descripción), `Inventariador` como nombre completo.

**NOTA edición de capturas (`PUT /conteos/:id`) y trampa de Zod:**
- El body usa `opcionalNullable()` = `esquema.nullable().optional()` (**opción afuera**). En Zod v3, `.optional().nullable()` (opción adentro) hace que una **clave ausente salga como `null`** en el body validado: el servicio no podría distinguir "no me enviaron este campo" de "límpialo" y un PUT que solo cambiaba el `codigo` **borraba `almacen`, `marca`, `estado` y la presentación**. Con el orden correcto, las claves ausentes no aparecen y un `null` explícito sí limpia el campo.
- Si cambia el `codigo`, el servicio lo busca en `planillasinventario` con este orden: `barrido_id` → nombre del `barrido` → cualquier barrido. Si lo encuentra, actualiza `descripcion`; si no, **conserva la actual** y devuelve `aviso` en la respuesta.
- Recalcula `conteo_base = conteo × unidades_por_presentacion` (factor 1 si la presentación es `UNIDAD` o no hay factor). Si la presentación es `UNIDAD`/vacía, `unidades_por_presentacion` se pone en `null`.
- La edición de presentación/código está pensada para `#/admin/revisar-capturas`; la descripción se muestra **de solo lectura** (la escribe el backend).

**NOTA alta de artículos:** `POST /api/planillas` (individual, admin/superadmin, campos: `barrido`, `id_alm`, `codigo`, `descripcion` obligatorios; `cunidad`, `id_marca`, `id_categoria`, `cod_fab`, `existencia`, `serie_lote`, `vcto`, `maneja_serie_lote` opcionales) quedó conectado al botón **"+ Nuevo Articulo"** de `#/admin/maestra`. Ojo: `planillasService.create()` **no resuelve `barrido_id`** (a diferencia de `bulkCreate`), así que la fila queda enlazada solo por el nombre del barrido.

**NOTA crear conteo:** El campo `planilla_id` fue eliminado (script `auto_006`, ya aplicado en prod). Se envía `barrido` (nombre del barrido), `barrido_id` (FK al barrido), y `codigo` (código del artículo). El backend valida que la combinación barrido+codigo exista en planillasinventario. Se aceptan además `almacen`, `marca` y `estado` (opcionales).

**NOTA almacen/marca/estado en captura:**
- **Almacén**: `<select>` nativo cargado de `maestra_parametros` `id_tabla='ALMACEN'` (13 elem.) vía `GET /api/catalogos/activos?id_tabla=ALMACEN`. Guarda el **`id_elemento`** (código, ej. `0001`), igual que `planillasinventario.id_alm`.
- **Marca**: `<input type="text">` con `<datalist>` (`#marca-options`) cargado de `id_tabla='MARCA'` (334 elem.). Al escribir sugiere por `descripcion` (el `value` de cada opción es la descripción). Guarda **la descripción escrita/seleccionada** y admite valores libres (marcas fuera del catálogo). Para cruzar con `planillasinventario.id_marca` (que guarda el código) hay que mapear vía `maestra_parametros` (`descripcion → id_elemento`).
- **Estado**: `<select>` nativo cargado de `maestra_parametros` `id_tabla='ESTADO'` (3 elem.) vía `GET /api/catalogos/activos?id_tabla=ESTADO`. Opciones: `1 - VIGENTE`, `2 - DETERIORADO`, `3 - VENCIDO`. Guarda el **`id_elemento`** (`1`, `2` o `3`). Se gestiona desde `#/admin/maestra` (filtro por tabla ESTADO) y se puede subir masivamente desde `#/admin/cargas` (tab "Tablas Maestras", CSV con columnas `id_elemento, descripcion, activo`).
- **Export CSV (`GET /conteos/export`)**: Almacén y Estado se descargan con su **descripción** de la maestra (ej. "ALMACEN PRINCIPAL", "VIGENTE"), no con el código numérico.
- **Unidades por presentación (`unidades_por_presentacion`)**: Campo numérico opcional en el formulario de captura. Solo se muestra cuando la **Presentación** no es `UNIDAD` **y** el admin lo tiene activo en `#/admin/config-captura`. El campo se muestra **en blanco** (sin valor sugerido); el inventariador debe confirmar cuántas unidades tiene esa presentación (ej. 24 si es Caja). Si el admin lo marca obligatorio, no se puede guardar sin ese valor. Se guarda en la columna `unidades_por_presentacion` de `captura_inventario_conteos`.
- **Conteo base (`conteo_base`)**: Columna `NUMERIC NOT NULL` en `captura_inventario_conteos`. Se calcula automáticamente al guardar:
  - Si Presentación = `UNIDAD`: `conteo_base = conteo`.
  - Si Presentación ≠ `UNIDAD` y hay `unidades_por_presentacion`: `conteo_base = conteo × unidades_por_presentacion`.
  - Si Presentación ≠ `UNIDAD` y no hay `unidades_por_presentacion`: `conteo_base = conteo` (factor 1 implícito).
  Es el valor que se usa para la conciliación y para el export CSV, permitiendo comparar cajas, sueltas y kits en una misma unidad base.
- **Export CSV**: Incluye columnas **Unidades x Presentacion** y **Conteo Base** con encabezados en español.

### Reportes (`/api/reportes`)
| Método | Ruta | Descripción | Roles |
|--------|------|-------------|-------|
| GET | `/dashboard` | Métricas agregadas | Autenticado |
| GET | `/resumen-diferencias` | Resumen paginado de diferencias | Autenticado |
| GET | `/resumen-diferencias-completo` | Resumen completo (EXACTO/SOBRANTE/FALTANTE) | Autenticado |

### Config Captura (`/api/config-captura`)
| Método | Ruta | Descripción | Roles |
|--------|------|-------------|-------|
| GET | `/` | Config de campos del form (activo/obligatorio) | Autenticado |
| PUT | `/` | Actualizar config (`{ campos: [{campo, activo, obligatorio}] }`) | superadmin, admin |

**NOTA config-captura:** Tabla `config_campos_captura` (PK `campo`). Campos: `codigo`, `unidad`, `descripcion`, `ubicacion`, `conteo`, `almacen`, `marca`, `estado`, `serie_lote`, `vcto`, `observacion`. La página admin `#/admin/config-captura` permite activar/desactivar cada campo y marcarlo obligatorio; el formulario de captura (`#/captura`) los aplica al cargar. `codigo`, `ubicacion` y `conteo` son NOT NULL en la BD: siempre se exigen aunque la config los desactive (en admin se muestra su estado, pero la validación final los valida siempre). `serie_lote` y `vcto` solo se muestran si el artículo tiene `maneja_serie_lote=true` (además de la config).

---

## 9. DESPLIEGUE EN RENDER

### Configuración del Servicio
| Campo | Valor |
|-------|-------|
| Name | `inventarios-api` |
| Runtime | Node |
| Root Directory | `back` |
| Build Command | `npm install` |
| Start Command | `node src/index.js` |
| Health Check | `/health` |

### Variables de Entorno (Render)
```
NODE_ENV=production
NODE_VERSION=22
PORT=10000
SUPABASE_URL=https://mgapfghsthvkxgpslgic.supabase.co
SUPABASE_ANON_KEY=<anon key>
SUPABASE_SERVICE_ROLE_KEY=<service role key>
SLACK_WEBHOOK_URL=<slack webhook url>
CORS_ORIGINS=https://inventarios-d4uj.onrender.com,https://itahseco.github.io
RATE_LIMIT_WINDOW_MS=900000
RATE_LIMIT_MAX_REQUESTS=100
RATE_LIMIT_AUTH_MAX=20
```

**SLACK_WEBHOOK_URL:** Webhook de Slack para notificaciones (ej. solicitudes de eliminación de conteos pendientes de revisión por admin). **No commitear este valor.** Se configura en Render y en `.env` local.

**NOTA rate limiting (2026-12-02):** el límite global se cuenta **por usuario JWT** (payload `sub`, sin verificar firma) y, si no hay token, por IP: en Render todas las requests comparten la IP del proxy (`app.set('trust proxy', 1)`) y antes **toda la app** compartía un único cupo de 100/15 min → "Demasiadas solicitudes" colectivas. El límite de login/auth se mantiene **por IP** (fuerza bruta). Valores: `RATE_LIMIT_MAX_REQUESTS` (default **1000** si no está definida) y `RATE_LIMIT_AUTH_MAX` (20), ventana `RATE_LIMIT_WINDOW_MS`.

### URLs de Despliegue
- **API**: `https://inventarios-d4uj.onrender.com`
- **Swagger UI**: `https://inventarios-d4uj.onrender.com/docs`
- **OpenAPI Spec**: `https://inventarios-d4uj.onrender.com/api/docs.json`
- **Health Check**: `https://inventarios-d4uj.onrender.com/health`

### CORS
El backend acepta requests desde:
- `https://inventarios-d4uj.onrender.com` (producción)
- `https://itahseco.github.io` (frontend en GitHub Pages)
- `http://localhost:5173` (desarrollo local Vite)
- `http://localhost:3000` (desarrollo local)

Headers permitidos: `Content-Type`, `Authorization`, `X-Supervisor-Pin`, `X-Supervisor-Username`

---

## 10. ESTRUCTURA DEL PROYECTO

```
inventarios/
├── context.MD                    # Este archivo (contexto del proyecto)
├── back/                         # Backend Node.js (API REST)
│   ├── .env                      # Variables de entorno (NO commitear)
│   ├── .env.example              # Plantilla
│   ├── package.json              # Dependencias
│   ├── render.yaml               # Config Render IaC
│   ├── migrations/               # Scripts SQL de migración
│   │   ├── 001_full_schema.sql
│   │   ├── 002_rename_articulo_to_descripcion.sql
│   │   ├── 003_add_barrido_id_to_conteos.sql
│   │   └── 004_recreate_vw_resumen_diferencias.sql
│   └── src/                      # Código fuente
├── front/                        # Frontend (Vite + vanilla JS, deploy GitHub Pages)
│   ├── src/
│   │   ├── main.js               # Router hash + entry point
│   │   ├── pages/                # Paginas por modulo
│   │   │   ├── login.js          # Login (default)
│   │   │   ├── registro.js       # Registro de usuarios
│   │   │   ├── dashboard.js      # Dashboard con menu por rol
│   │   │   ├── admin/            # usuarios, maestra, cargas, barridos, configcaptura
│   │   │   ├── inventariador/    # captura
│   │   │   └── reportes/         # reportes
│   │   ├── services/             # api.js, auth.service.js, catalogos.service.js, barridos.service.js, planillas.service.js, conteos.service.js, configcaptura.service.js
│   │   ├── styles/               # auth.css, dashboard.css
│   │   └── utils/                # constants.js (API_BASE), csv.js (parseCSV)
│   ├── public/assets/            # Logo personalizable (logo.png)
│   └── dist/                     # Build output (deploy a GitHub Pages)
├── docs/                         # Documentación de usuario
│   ├── guia-capturista.md        # Guía práctica para registrar conteos en campo
│   └── guia-reporte-diferencias.md  # Guía de lectura del reporte Excel (tablas, cálculo, criterios)
├── postman/                      # Colecciones Postman para testing
│   └── Inventarios_API.postman_collection.json
└── utiles/                       # Utilidades de soporte (post-proceso SQL Server)
    ├── diferencias.py            # Reporte Excel: conteos CSV vs sistema (ver sección 15)
    ├── app_inventario.py         # App unificada con pestañas (diferencias + exportar planilla)
    ├── InventarioApp.spec        # Spec de PyInstaller → dist/InventarioApp.exe
    ├── dist/                     # Ejecutable generado (gitignore, NUNCA se commitea)
    ├── exportar_planilla.py      # Exporta inventario SQL Server 2014 → CSV para carga masiva
    ├── fn_stock_articulo.sql     # Función dbo.fn_stock_articulo (creada en RSFACCAR)
    ├── mejoras_qinventario_minimo.sql  # Mejoras al SP QINVENTARIO_MINIMO (APLICADAS 2026-12-10; alta del almacén 1001 pendiente)
    ├── LEEME_diferencias.md      # Documentación del reporte de diferencias
    ├── conteos.csv               # CSV exportado de la app (entrada del reporte)
    ├── reporte_diferencias.xlsx  # Reporte generado
    ├── .env                      # Credenciales SQL Server LAN (gitignore)
    ├── keep_alive.py             # Script para mantener Render activo
    └── requirements.txt
```

### Frontend - Rutas Hash
| Ruta | Pagina | Acceso |
|------|--------|--------|
| `#/login` | Login | Guest |
| `#/registro` | Registro | Guest |
| `#/dashboard` | Dashboard | Autenticado |
| `#/admin/usuarios` | Gestion Usuarios | superadmin, admin |
| `#/admin/maestra` | Tabla Maestra (+ alta de articulos) | superadmin, admin |
| `#/admin/cargas` | Cargas Masivas | superadmin, admin |
| `#/admin/barridos` | Barridos | superadmin, admin |
| `#/admin/config-captura` | Campos Formulario Captura | superadmin, admin |
| `#/admin/solicitudes-eliminacion` | Cola de solicitudes de borrado | superadmin, admin |
| `#/admin/revisar-capturas` | Revisar Capturas (editar + duplicados) | superadmin, admin |
| `#/captura` | Captura Inventario | inventariador |
| `#/reportes` | Reportes | Todos |
| `#/reportes-detallado` | Reporte detallado (DataTables) | Todos |

### GitHub Pages
- **URL**: `https://itahseco.github.io/inventarios/`
- **Deploy**: GitHub Actions (`.github/workflows/deploy-front.yml`)
- **Build**: `vite build` → `front/dist/`
- **Base path**: `/inventarios/`

---

## 11. CONSIDERACIONES PARA EL FRONTEND

### Autenticación
- El frontend debe almacenar `access_token` y `refresh_token` de Supabase
- Enviar `Authorization: Bearer <access_token>` en cada request
- Refrescar el token antes de que expire (usa el endpoint `/api/auth/refresh`)

### Captura - Campos Serie/Lote y Vencimiento
- La fila `#loteVctoRow` (contiene **Lote/Serie** `#f_serie_lote` y **Vencimiento** `#f_vcto`) permanece oculta por defecto.
- Se muestra **solo** cuando el artículo encontrado en la planilla tiene `maneja_serie_lote = true`; en ese caso `f_serie_lote` se marca `required = true`.
- En cualquier otro caso (múltiples coincidencias, código no encontrado, error, reset o cambio de barrido) se oculta vía `clearSerieLote()`.
- El backend rechaza el conteo si `maneja_serie_lote = TRUE` y el `serie_lote` viene vacío o `'-'` (trigger `trg_conteos_validar_serie_lote`).

### Logging
- Frontend: `console.log/warn/error` con prefijo `[API]`, `[Login]`, `[Registro]`, `[Dashboard]`, `[Router]`
- Backend: Pino logger con prefijo `[AuthService]`, `[CatalogosService]`, `[Auth]`
- Errores de API se loguean con status code y endpoint

### RLS y Permisos
- El frontend debe respetar los roles: solo mostrar botones/acciones según el rol del usuario
- Los inventariadores solo ven sus propios conteos
- La edición de supervisor requiere PIN (header `X-Supervisor-Pin`)

### Revisar Capturas (`#/admin/revisar-capturas`, `pages/admin/revisar-capturas.js`)
- **Pestaña "Capturas"**: listado paginado de `GET /conteos` con filtros de barrido, estado (`activo` / `desactivado` / todos) y búsqueda. Columnas incluyen Presentación (con `xN`), Conteo Base, Estado (`Activo` / `Desactivado` / `Solicitud pendiente`) e Inventariador.
- **Modal de edición** (botón ✎): solo tres campos editables → **Código**, **Presentación** y **Unidades por presentación**; la descripción es de solo lectura y se rellena sola al salir del campo de código si el artículo existe en la maestra del barrido. Muestra una previsualización del `conteo_base` resultante (`conteo × upp`). El backend es quien recalcula `conteo_base` y sincroniza `descripcion`.
- Si la presentación de la captura no está en el catálogo `CUNIDAD`, se agrega igual al select (aviso "(no esta en el catalogo)") para no perderla sin querer al guardar.
- **Pestaña "Duplicados"**: `GET /conteos/duplicados` agrupa por `barrido + codigo + serie_lote + almacen + ubicacion` y pinta cabeceras de grupo ("Conteos identicos" / "Conteos distintos"). Cada fila tiene checkbox; la barra superior permite **Marcar todo**, **Desactivar marcadas** y **Eliminar marcadas** (`POST /conteos/acciones`, sin pasar por la cola de solicitudes, con `confirm()` previo). También hay acciones por fila (✎, 🗑, ✓).
- El badge de la pestaña muestra el número de grupos duplicados; se recalcula al cargar la página, al cambiar de barrido y tras cada acción.
- Los ids se mandan en tandas de 200 (límite del endpoint). No hay sistema de toasts: se usan `alert()` / `confirm()` y los handlers viven en `window._editarConteo`, `_editarDuplicado`, `_accionIndividual`.

### Reportes (front `#/reportes`, `pages/reportes/reporte-detallado.js`)
- Secciones en **acordeón** (`<details class="accordion-section">`): barrido, inventariadores/solicitudes y gráficos; al abrir una, se redibujan las tablas y gráficos.
- Tablas con **DataTables v3 vanilla** (`import DataTable from 'datables.net'`), **sin jQuery**; si DataTables falla, queda la tabla HTML simple visible.
- Gráficos con **ECharts** importado **vía npm**; cada uno tiene botón para descargarlo en **PNG**.
- Botón **"Descargar reportes"**: baja todo junto (CSV de cada tabla + PNG de cada gráfico). Si existen solicitudes de eliminación pendientes, se bloquea con el mismo aviso que el export CSV.
- **Sin CDN**: todas las librerías se instalan con npm.

### Offline Sync (Capturas de Campo)
- Las capturas pueden crearse en modo offline usando `POST /api/conteos/bulk`
- Incluir `client_capture_id` (UUID) para idempotencia
- Sincronizar cuando haya conectividad

### Paginación Estándar
```json
{
  "success": true,
  "data": [...],
  "meta": {
    "total": 150,
    "page": 1,
    "limit": 25,
    "totalPages": 6
  }
}
```

### Normalización
El backend automáticamente aplica `UPPER(TRIM())` a:
- Claves de catálogos (id_tabla, id_elemento)
- Ubicaciones
- Series/Lotes
- Códigos de barrido y almacén

### CSV - Formatos de Carga
**Catálogos** (POST `/api/catalogos/bulk`):
```json
{
  "id_tabla": "CUNIDAD",
  "catalogos": [
    { "id_elemento": "PZA", "descripcion": "Pieza", "activo": true },
    { "id_elemento": "KG", "descripcion": "Kilogramo", "activo": true }
  ]
}
```

**Planillas** (POST `/api/planillas/bulk`):
```json
{
  "barrido": "BARRIDO-001",
  "planillas": [
    { "id_alm": "ALM001", "codigo": "ART001", "descripcion": "Articulo", "existencia": 100 }
  ]
}
```

**Conteos** (POST `/api/conteos/bulk`):
```json
{
  "capturas": [
    { "barrido": "BARRIDO-001", "barrido_id": 1, "codigo": "ART001", "ubicacion": "ESTANTE-01", "conteo": 50, "cunidad": "PZA" }
  ]
}
```

### Campos Booleanos
En JSON, los campos booleanos usan `true`/`false` minúsculas sin comillas: `"maneja_serie_lote": true`, `"activo": false`.

---

## 12. COLECCIONES POSTMAN

El archivo `postman/Inventarios_API.postman_collection.json` contiene requests para todos los endpoints organizados por módulo:
- Health Check
- Auth (signup, login, logout, me, refresh, password)
- Perfiles (CRUD + PIN)
- Catálogos (CRUD + activos + tablas)
- Planillas (CRUD + bulk + barridos/almacenes)
- Conteos (CRUD + bulk + supervisor-edit + mis-conteos)
- Reportes (dashboard + resumen-diferencias)

Variables de colección:
- `baseUrl`: `http://localhost:3000/api` (cambiar según entorno)
- `token`: Se auto-asigna tras login exitoso
- `userId`: Se auto-asigna tras login exitoso

---

## 13. SCRIPTS SQL DE RECONSTRUCCION

Para reconstruir la base de datos completa, ejecutar en orden:

1. **`back/migrations/001_full_schema.sql`** — Script completo que crea:
   - Extension `pgcrypto`
   - Tipo ENUM `app_role`
   - Todas las 6 tablas con constraints y foreign keys
   - Funciones: `fn_obtener_rol_usuario`, `fn_establecer_pin_supervisor`, `fn_validar_pin_supervisor`
   - Triggers: `trg_on_auth_user_created`, `trg_conteos_validar_serie_lote`
   - RLS habilitado en todas las tablas con políticas completas
   - Vistas: `vw_catalogos_activos`, `vw_resumen_diferencias_inventario`

2. **`back/migrations/002_rename_articulo_to_descripcion.sql`** — Migración incremental (ya aplicada)

3. **`back/migrations/003_add_barrido_id_to_conteos.sql`** — Migración incremental que:
   - Elimina columna `planilla_id` de `captura_inventario_conteos`
   - Elimina columna `id_barrido` (duplicada, ya se usa `barrido_id`)
   - Agrega columna `barrido_id` (BIGINT, FK → `barridos.id`, ON DELETE SET NULL)
   - Amplía `cunidad` de VARCHAR(20) a VARCHAR(50) en `captura_inventario_conteos` y `planillasinventario`

4. **`back/migrations/004_recreate_vw_resumen_diferencias.sql`** — Recrea la vista `vw_resumen_diferencias_inventario` que quedó rota tras la migración 003. El nuevo join es por `barrido+codigo` en lugar de `planilla_id`.

**IMPORTANTE:** El script `001_full_schema.sql` elimina y recrea todas las tablas. Solo usar en entorno de desarrollo o para reconstrucción completa. Las migraciones 002, 003 y 004 son incrementales y seguras para producción.

---

## 14. SCRIPTS AUTOMÁTICOS (prefijo `auto_`)

Los scripts con prefijo **`auto_`** en su nombre fueron creados y ejecutados **automáticamente por el asistente** (no requieren ejecución manual). Los scripts sin ese prefijo (`001`…`004`) son los que el desarrollador debe ejecutar a mano.

| Script | Estado | Descripción |
|--------|--------|-------------|
| `auto_005_add_almacen_marca_to_conteos.sql` | ✅ Aplicado | Agrega columnas `almacen VARCHAR(100)` y `marca VARCHAR(100)` a `captura_inventario_conteos` |
| `auto_006_fix_trigger_y_vista_conteos.sql` | ✅ Aplicado | Elimina `planilla_id`, redefine trigger de serie/lote por `barrido+codigo` (antes por `planilla_id`, anulado), recrea `vw_resumen_diferencias_inventario` con `barrido+codigo` y agrega `almacen`/`marca` a la vista |
| `auto_007_config_campos_captura.sql` | ✅ Aplicado | Crea `config_campos_captura` (10 campos sembrados) + RLS (SELECT autenticados, UPDATE superadmin/admin) |
| `auto_009_cascade_delete_barridos.sql` | ✅ Aplicado | Cambia FK `captura_inventario_conteos.barrido_id` de `NO ACTION` a `ON DELETE CASCADE` para permitir eliminar barridos con sus conteos asociados |
| `auto_010_estado_en_capturas.sql` | ✅ Aplicado | Siembra catálogo ESTADO en `maestra_parametros` (1=VIGENTE, 2=DETERIORADO, 3=VENCIDO) y agrega columna `estado VARCHAR(50)` a `captura_inventario_conteos` |
| `auto_011_estado_configurable.sql` | ✅ Aplicado | Agrega `estado` a `config_campos_captura` para que sea configurable (activo/obligatorio) desde #/admin/config-captura |
| `auto_012_unidades_por_presentacion.sql` | ✅ Aplicado | Agrega columnas `unidades_por_presentacion` y `conteo_base` a `captura_inventario_conteos`. Sembrar fila en `config_campos_captura` para que el admin decida si requiere confirmacion de unidades por presentacion |
| `auto_013_fix_fn_actualizar_fecha_maestra.sql` | ✅ Aplicado | Corrige funcion `fn_actualizar_fecha_modificacion` que referenciaba `NEW.updated_at` pero la tabla `maestra_parametros` tiene la columna `fecha_modificacion`. Causaba error al actualizar registros de la tabla maestra (ej. cambiar el estado de un catalogo). |
| `auto_014_solicitud_eliminacion_conteo.sql` | ✅ Aplicado | Agrega columna `solicita_eliminacion` (BOOLEAN, default false) a `captura_inventario_conteos`. Permite al inventariador solicitar eliminación de un conteo; queda pendiente de revisión por admin. |
| `auto_015_fix_conteos_updated_at_trigger.sql` | ✅ Aplicado | Corrige trigger `trg_conteos_actualizar_fecha` en `captura_inventario_conteos`. Crea función `fn_actualizar_updated_at()` que usa `NEW.updated_at` (columna existente) en lugar de `NEW.fecha_modificacion` (no existe en esta tabla). |
| `auto_016_estado_eliminacion_conteos.sql` | ⚠️ Aplicado (con conflicto) | Intentó agregar columna `estado` (VARCHAR(20), DEFAULT 'activo') a `captura_inventario_conteos`, pero **esa columna ya existía desde `auto_010`** y guarda el **estado del artículo** (códigos 1/2/3 de la maestra ESTADO). El `ADD COLUMN IF NOT EXISTS` no agregó nada (solo cambió el COMMENT), por lo que los filtros `.eq('estado','activo')` devolvían 0 filas → **export CSV y reportes vacíos**. Corregido por `auto_017`. |
| `auto_017_estado_conteo_conteos.sql` | ✅ Aplicado (verificado 2026-12-08) | 1) Crea la columna **`estado_conteo`** (VARCHAR(20), DEFAULT 'activo') para el ciclo de vida del conteo, separándola de `estado` (artículo) y la deja en `'activo'`. 2) Enlaza `planillasinventario.barrido_id` (hoy NULL en las 11 709 filas) con `barridos.id` por nombre, y hace lo mismo con los conteos legacy sin `barrido_id`. **Verificado por REST:** la columna `estado_conteo` existe y hay **0** planillas y **0** conteos con `barrido_id` NULL → export CSV y reportes con datos, y la captura queda a prueba de renombres de barrido. |

**Convención:** toda acción sobre la base de datos (aunque se ejecute directamente por consola) debe dejar su script `auto_*` correspondiente en `back/migrations/`.

**NOTA solicitud de eliminación:** El inventariador puede solicitar la eliminación de sus propios conteos desde `#/captura` (pestaña "Mis Conteos Recientes", columna Acciones, botón 🗑). La solicitud marca `solicita_eliminacion=true` en el registro y queda en la cola `#/admin/solicitudes-eliminacion` (`GET /conteos/solicitudes-eliminacion`), donde un superadmin/admin la resuelve con `POST /conteos/:id/aprobar-eliminacion` (`eliminar` / `desactivar` / `rechazar`); se notifica por Slack (`services/slack.service`). Mientras haya pendientes, `GET /conteos/export` responde 409. Para acciones **directas** (sin pasar por la cola) está `#/admin/revisar-capturas` → `POST /conteos/acciones`.

### Acceso directo a la BD (psql)
- Cliente instalado: `C:\Program Files\PostgreSQL\17\bin\psql.exe` (PostgreSQL 17.12)
- Conexión: `psql -h db.mgapfghsthvkxgpslgic.supabase.co -p 5432 -U postgres -d postgres` (password en sección 6)

### ✅ RESUELTO (2026-11-22): integridad reparada con `auto_006`
Verificado y corregido directamente contra la BD:
- ✅ `planilla_id` **eliminada** de `captura_inventario_conteos`
- ✅ Trigger `trg_conteos_validar_serie_lote` redefinido: valida `maneja_serie_lote` por **`barrido + codigo`** (antes usaba `NEW.planilla_id`, que el backend ya no enviaba → validación anulada). También normaliza `almacen` y `marca`.
- ✅ Vista `vw_resumen_diferencias_inventario` recreada con `JOIN ... ON p.barrido = c.barrido AND p.codigo = c.codigo` (versión 004) + columnas `almacen`/`marca`

---

## 15. POST-PROCESO DE INVENTARIO: SQL SERVER + REPORTE EXCEL (`utiles/`)

### 15.1 Fuentes de verdad y reglas de acceso a SQL Server

- **`EXEC QINVENTARIO_MINIMO`** en la base **RSFACCAR** (SQL Server 2014, `192.168.1.251,1433`; credenciales en `utiles/.env`, gitignore) es la **única fuente de verdad** de existencias. La tabla `planillasinventario` de Supabase está **triplicada/desactualizada** y NO se usa para conciliar.
- El SP devuelve `CODIGO, SERIE_LOTE, ALMACEN, EXISTENCIA`; `EXISTENCIA` es `DECIMAL(18,3)` → `'19.000'` significa **19** (punto = separador decimal siempre que no haya coma).
- **Diagnósticos SQL Server: SOLO LECTURA** (`SELECT` / `EXEC` de SPs de consulta). Cualquier `CREATE`/`ALTER`/escritura exige **visto bueno explícito del usuario**; si se aplica, se deja el script correspondiente.

### 15.2 `dbo.fn_stock_articulo` (stock a una fecha)

- **Creada y verificada en RSFACCAR** (script `utiles/fn_stock_articulo.sql`, commit `2a9821d`): SQL_TABLE_VALUED_FUNCTION que devuelve `stock_base`, `mov_posterior` y `stock_fecha`.
- **Semántica:** fecha de corte al **INICIO del día**, reconstrucción **hacia atrás** desde el stock actual; por almacén y **fila por serie**. Base en `SERI` si `AR_CFLOTE/AR_CFSERIE='S'`, si no `STOC`, con fallback; movimientos sin serie unificados en `'-'`.
- Parámetros posicionales: `codigo, almacen, serie/lote, fecha`. `@fecha NULL` ⇒ usa `'99991231'`.
- Restricciones SQL Server 2014: **sin `SET NOCOUNT ON`** dentro de funciones, sin `STRING_AGG`, y `CREATE FUNCTION` debe ser la primera sentencia del batch.
- Consulta masiva desde Python: tabla temporal `#stockq` + `CROSS APPLY dbo.fn_stock_articulo(...)` + `SUM` por `id`.

### 15.3 Reporte de diferencias: `utiles/diferencias.py`

- **Entrada:** el CSV exportado de la app (`utiles/conteos.csv`).
- **Pipeline:** `QINVENTARIO_MINIMO` → agrupa conteos → cruce por **`Codigo + Serie/Lote + Almacen`** → `dbo.fn_stock_articulo` por cada clave con fecha → hojas Excel.
- **Descripción de `SIN_CONTEO`:** el SP devuelve `DESCRIPCION` (mejora aplicada 2026-12-10) y el reporte la usa directo en el cruce; si el volcado del exec es viejo y no la trae, se completa con la maestra `AL0007ARTI` y en último término con el CSV de conteos. `Marca` no la trae el sistema: se toma de la marca capturada para ese código en otra serie/almacén. 10 códigos no existen en ninguna maestra (ni en la de la app): quedan vacíos.
- **La diferencia es SIEMPRE `Conteo Base − Stock a fecha`** (stock al inicio del día de la captura). La `EXISTENCIA` actual **no entra en ningún cálculo** y solo se muestra en la hoja `SIN_CONTEO` (artículos con stock pendiente de regularizar).
- **Estados:** `IGUAL`, `DIFERENCIA`, `REVISAR_DUPLICADO`, `SIN_SISTEMA`, `SIN_CONTEO`, `SIN_ALMACEN`.
- **Hojas:** `RESUMEN`, `TOTALES`, `POR_CODIGO`, `DIFERENCIAS`, `SIN_SISTEMA`, `SIN_CONTEO`, `TODO`, `SIN_SISTEMA_SIN_ALMACEN`, y el volcado del CSV: `CSV`, `CSV_CON_STOCK`, `CSV_POR_ALMACEN`, `CSV_POR_CODIGO`.
  - `TOTALES`: tabla **por serie/lote** primero — columnas A/B = `Codigo`, `Descripcion` — y **sin filas de serie `-`**; la tabla **por almacén** se escribe desde la columna C (alineada). En **ambas tablas** la columna `Stock a fecha` va **justo después de `Conteo Base`** (para ver de dónde sale el cálculo): base y stock suman **solo las filas comparables** (las que tienen `Diferencia`); los `SIN_SISTEMA`/`SIN_ALMACEN` quedan fuera (su stock es el total del artículo en el almacén y se repetiría) y se cuentan en `Sin sistema`, así que **`Conteo Base − Stock a fecha` cierra con `Diferencia`** (`Filas con ambos` dice sobre cuántas filas). Grupos sin filas comparables: base/stock/diferencia **vacíos**.
  - `POR_CODIGO`: **solo artículos con `Conteo Base`** (el filtro es sobre toda la base capturada) y base/stock de las filas comparables (mismo criterio); `Diferencia` = suma de la diferencia de cada fila **al día de su propia captura**.
  - Hojas `CSV*`: volcado del CSV tal cual (`CSV`), con `Stock a fecha` **solo en la primera fila de cada `Codigo + Serie/Lote`** (`CSV_CON_STOCK`), agrupado **por almacén** y **por código** con fecha más antigua y ubicaciones/series concatenadas (`CSV_POR_*`). En los agrupados el stock va **deduplicado** (cada par/serie una sola vez) y **solo de claves en el sistema** (las `SIN_SISTEMA` fuera). Estáticas, sin fórmulas.
  - `TODO`: **solo filas con `Conteo Base`** (los `SIN_CONTEO` se quedan en su hoja).
  - `SIN_SISTEMA_SIN_ALMACEN`: re-chequeo por `Codigo + Serie` **ignorando el almacén**, con `Stock a fecha`, `Mov. posterior` y `Diferencia` en los almacenes donde el sistema sí lo tiene.
  - Sin columna `Existencia` en el resto de hojas.
- **El libro se guarda con fórmulas de Excel 2019** (alcance mínimo): `Diferencia` y `Estado` en las hojas de detalle (`SI(ES.NUMERO(...))`; `Estado` solo alterna `IGUAL` ⇄ `DIFERENCIA`), y `RESUMEN` (`COUNTIFS`/`SUMIFS` por estado) + `TOTALES`/`POR_CODIGO` (`SUMPRODUCT` con igualdad de texto, con criterio `ISNUMBER(Diferencia)` para sumar solo filas comparables). Las hojas `CSV*` son **estáticas**. `wb.calculation.fullCalcOnLoad = True` ⇒ Excel recalcula al abrir (~10 s; ~4-5 s por edición). `SUMIFS`/`COUNTIFS` **no** sirven como criterio de agrupación: Excel convierte criterios numéricos ambiguos (`100148` cuenta `100148.`, `0981E-00` se lee como `981`); `SUMPRODUCT` con **dos argumentos** toma el texto como `0` en vez de `#¡VALOR!` (multiplicar arrays con `""` de `Diferencia` sí da error). Verificado celda a celda contra Python con Excel COM (`CalculateFullRebuild` → volcado CSV → comparación, desviación 0). Las hojas de detalle usan rangos fijos (fila 2 a la última): **no agregar/borrar filas**.
- Notas automáticas en `Observacion`: movimiento posterior (explica/ cierra la diferencia), "Stock a fecha = total del artículo en el almacén" (clave inexistente), "Clave del sistema compartida con otro conteo".
- **Límite de la función:** `dbo.fn_stock_articulo` recibe `VARCHAR(30)`; un `Codigo` de más de 30 caracteres (p. ej. una descripción en el campo de código) provocaba el error `22001 / 8152 String or binary data would be truncated`. Esas filas **se omiten** del stock a fecha (con aviso en el log): el máximo real de códigos en el sistema es 19.
- **Uso:** `python utiles/diferencias.py utiles/conteos.csv -o utiles/reporte_diferencias.xlsx` (flag `--sin-stock-fecha` para saltear el recálculo; sin conexión el reporte se genera igual, con la diferencia contra la existencia actual).
- Documentación de instalación/comandos: **`utiles/LEEME_diferencias.md`**. Guía de **lectura** del reporte (qué significa cada tabla, cómo sale cada número y el criterio de campos/filas en cada hoja): **`docs/guia-reporte-diferencias.md`**.

### 15.4 App de escritorio unificada

- `utiles/app_inventario.py`: ventana `tkinter` con `ttk.Notebook` (pestañas **Diferencias** y **Exportar planilla**). Sin `contenedor` crea su propia ventana; con `contenedor` se monta en una pestaña (la usa `diferencias.modo_gui`).
- **Ejecutable:** `pyinstaller --noconfirm InventarioApp.spec` desde `utiles/` → `utiles/dist/InventarioApp.exe` (~30,5 MB, sin consola). Está en `.gitignore`: **nunca se commitea**.
- Tras cambiar `diferencias.py` hay que **recompilar**; si PyInstaller responde con la caché y no reescribe el archivo, **borrar `dist/InventarioApp.exe`** para forzar la reconstrucción.

### 15.5 Mejoras propuestas — NO aplicadas

- `utiles/mejoras_qinventario_minimo.sql`: mejoras al SP `QINVENTARIO_MINIMO`. **El ALTER quedó APLICADO el 2026-12-10** por el usuario (agrega `DESCRIPCION` y `MANEJA_SERIE_LOTE`, los fallbacks 1b/1c que hacían visibles artículos con saldo en la tabla "equivocada" — el SP pasó de 3.999 a 4.022 filas — y el filtro `@IncluirSinSaldo`). **Sigue sin aplicarse** la sección 3: el `INSERT` del almacén `1001` en `AL0007ALMA` (requiere confirmar el nombre real).

### 15.6 Archivos de usuario (no editar a mano)

- `utiles/conteos.csv` (entrada) y `utiles/reporte_diferencias.xlsx` (salida) son del usuario: solo se regeneran cuando él lo pide.

### 15.7 Repositorio

- Remoto privado: `https://github.com/ITAHSECO/inventarios.git`, rama `main`.
- Push con `GIT_TERMINAL_PROMPT=0` y `GCM_INTERACTIVE=never` (sin prompt de credenciales).
