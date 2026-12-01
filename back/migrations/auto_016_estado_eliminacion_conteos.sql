-- ============================================================
-- AUTO-GENERATED (auto_016) - Ejecutado automáticamente por el asistente
-- Fecha: 2026-12-01
-- Objetivo: Soporte para aprobar/rechazar solicitudes de eliminación
--   1) Agrega columna `estado` a captura_inventario_conteos:
--      - 'activo': conteo disponible para export y uso normal
--      - 'desactivado': conteo desactivado por auditoría (no aparece en export CSV)
--      - 'eliminado': conteo eliminado físicamente (ya no existe en BD)
--   2) La columna `solicita_eliminacion` (auto_014) indica que un inventariador
--      solicitó la eliminación y está pendiente de revisión por admin.
-- ============================================================

-- ------------------------------------------------------------
-- 1. Agregar columna estado a captura_inventario_conteos
-- ------------------------------------------------------------
ALTER TABLE public.captura_inventario_conteos
  ADD COLUMN IF NOT EXISTS estado VARCHAR(20) NOT NULL DEFAULT 'activo';

COMMENT ON COLUMN public.captura_inventario_conteos.estado IS
  'Estado del conteo: activo (disponible para export), desactivado (rechazado para eliminación pero inactivo para export/auditoría), eliminado (borrado físicamente)';

-- ------------------------------------------------------------
-- 2. Verificación
-- ------------------------------------------------------------
SELECT column_name, data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_name = 'captura_inventario_conteos'
  AND column_name = 'estado';

SELECT estado, count(*) AS total
FROM public.captura_inventario_conteos
GROUP BY estado
ORDER BY estado;
