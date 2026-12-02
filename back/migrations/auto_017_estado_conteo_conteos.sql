-- ============================================================
-- AUTO-GENERATED (auto_017) - Separar estado del artículo
--                               del ciclo de vida del conteo
-- Fecha: 2026-12-02
--
-- PROBLEMA:
--   auto_016 asumió que la columna `estado` guardaba el ciclo
--   de vida del conteo ('activo' / 'desactivado' / 'eliminado'),
--   pero esa columna YA EXISTÍA y guarda el ESTADO DEL ARTÍCULO
--   (códigos de la maestra ESTADO: '1', '3', ...).
--   El `ADD COLUMN IF NOT EXISTS` no agregó nada (solo cambió el
--   COMMENT), por lo que todos los filtros
--   `.eq('estado', 'activo')` devolvían 0 filas:
--     - CSV de exportación totalmente vacío
--     - Tablas y gráficos de reportes vacíos
--
-- SOLUCIÓN:
--   Nueva columna `estado_conteo` exclusiva para el ciclo de
--   vida. `estado` queda reservado para el artículo.
-- ============================================================

-- ------------------------------------------------------------
-- 1. Agregar columna de ciclo de vida del conteo
-- ------------------------------------------------------------
ALTER TABLE public.captura_inventario_conteos
  ADD COLUMN IF NOT EXISTS estado_conteo VARCHAR(20) NOT NULL DEFAULT 'activo';

COMMENT ON COLUMN public.captura_inventario_conteos.estado_conteo IS
  'Ciclo de vida del conteo: activo (disponible para export CSV y reportes), desactivado (aprobado para eliminar pero retenido para auditoría). No confundir con `estado`, que guarda el estado del artículo.';

-- ------------------------------------------------------------
-- 2. Backfill defensivo (el DEFAULT ya rellena al hacer ALTER,
--    se reafirma por si acaso)
-- ------------------------------------------------------------
UPDATE public.captura_inventario_conteos
SET estado_conteo = 'activo'
WHERE estado_conteo IS DISTINCT FROM 'activo';

-- ------------------------------------------------------------
-- 3. Enlazar planillas al barrido por ID (hoy solo por nombre)
--
-- PROBLEMA RELACIONADO:
--   `planillasinventario.barrido_id` está NULL en todas las filas,
--   así que las planillas se relacionan con el barrido SOLO por el
--   campo de texto `barrido`. Si un admin renombra el barrido, las
--   planillas quedan con el nombre viejo y la captura deja de
--   encontrarlas ("no encuentra la planilla de inventario").
--
--   Con `barrido_id` poblado el filtro puede pasar a ser por ID y
--   el renombre del barrido ya no rompe nada.
-- ------------------------------------------------------------
UPDATE public.planillasinventario p
SET barrido_id = b.id
FROM public.barridos b
WHERE upper(trim(p.barrido)) = upper(trim(b.nombre))
  AND p.barrido_id IS DISTINCT FROM b.id;

-- Mismo enlace para los conteos legacy que quedaron solo con el nombre
UPDATE public.captura_inventario_conteos c
SET barrido_id = b.id
FROM public.barridos b
WHERE c.barrido_id IS NULL
  AND upper(trim(c.barrido)) = upper(trim(b.nombre));

-- ------------------------------------------------------------
-- 4. Verificación
-- ------------------------------------------------------------
SELECT column_name, data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_name = 'captura_inventario_conteos'
  AND column_name IN ('estado', 'estado_conteo')
ORDER BY column_name;

-- Se espera: estado = códigos de artículo (1, 3, ...)
--           estado_conteo = 'activo' en todas las filas
SELECT estado, estado_conteo, count(*) AS total
FROM public.captura_inventario_conteos
GROUP BY estado, estado_conteo
ORDER BY estado, estado_conteo;

-- Planillas enlazadas por ID (se espera 0 sin enlazar)
SELECT count(*) FILTER (WHERE barrido_id IS NULL) AS sin_enlazar,
       count(*) FILTER (WHERE barrido_id IS NOT NULL) AS enlazadas
FROM public.planillasinventario;
