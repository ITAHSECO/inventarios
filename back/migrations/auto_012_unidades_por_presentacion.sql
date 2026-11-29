-- ============================================================
-- AUTO-GENERATED (auto_012) - Ejecutado automáticamente por el asistente
-- Fecha: 2026-11-29
-- Objetivo: Campo "Unidades por presentación" y conteo_base
--   1) Agrega columnas `unidades_por_presentacion` y `conteo_base`
--      a captura_inventario_conteos.
--   2) Sembrar fila en config_campos_captura para que el admin
--      decida si requiere confirmación de unidades por presentación.
-- ============================================================

-- ------------------------------------------------------------
-- 1. Agregar columnas a captura_inventario_conteos
-- ------------------------------------------------------------
ALTER TABLE public.captura_inventario_conteos
  ADD COLUMN IF NOT EXISTS unidades_por_presentacion NUMERIC(10,4);

ALTER TABLE public.captura_inventario_conteos
  ADD COLUMN IF NOT EXISTS conteo_base NUMERIC(12,4) NOT NULL DEFAULT 0;

COMMENT ON COLUMN public.captura_inventario_conteos.unidades_por_presentacion IS
  'Cantidad de unidades que contiene una presentación (ej. 24 si la presentación es Caja). Se confirma en cada captura; no se asume valor predeterminado.';

COMMENT ON COLUMN public.captura_inventario_conteos.conteo_base IS
  'Conteo normalizado a unidad base (piezas). Se calcula como conteo x unidades_por_presentacion cuando aplica, o conteo cuando la presentacion es UNIDAD.';

-- ------------------------------------------------------------
-- 2. Sembrar configuracion en config_campos_captura
-- ------------------------------------------------------------
INSERT INTO public.config_campos_captura (campo, activo, obligatorio) VALUES
  ('unidades_por_presentacion', TRUE, TRUE)
ON CONFLICT (campo) DO NOTHING;

-- ------------------------------------------------------------
-- Verificacion
-- ------------------------------------------------------------
SELECT column_name, data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_name = 'captura_inventario_conteos'
  AND column_name IN ('unidades_por_presentacion', 'conteo_base')
ORDER BY column_name;

SELECT campo, activo, obligatorio
FROM public.config_campos_captura
WHERE campo = 'unidades_por_presentacion';
