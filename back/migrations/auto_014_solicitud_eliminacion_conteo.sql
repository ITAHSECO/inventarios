-- ============================================================
-- AUTO-GENERATED (auto_014) - Ejecutado automáticamente por el asistente
-- Fecha: 2026-11-29
-- Objetivo: Soporte para solicitud de eliminación de conteos
--   1) Agrega columna `solicita_eliminacion` a
--      captura_inventario_conteos para marcar conteos cuya
--      eliminación ha sido solicitada por el inventariador y
--      está pendiente de revisión por un admin.
-- ============================================================

ALTER TABLE public.captura_inventario_conteos
  ADD COLUMN IF NOT EXISTS solicita_eliminacion BOOLEAN NOT NULL DEFAULT FALSE;

COMMENT ON COLUMN public.captura_inventario_conteos.solicita_eliminacion IS
  'Marca si el inventariador ha solicitado la eliminación de este conteo. Pendiente de revisión por admin.';

-- ------------------------------------------------------------
-- Verificación
-- ------------------------------------------------------------
SELECT column_name, data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_name = 'captura_inventario_conteos'
  AND column_name = 'solicita_eliminacion';
