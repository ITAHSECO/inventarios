-- ============================================================
-- AUTO-GENERATED (auto_015) - Ejecutado automáticamente por el asistente
-- Fecha: 2026-11-30
-- Objetivo: Corregir trigger trg_conteos_actualizar_fecha
--   La función fn_actualizar_fecha_modificacion setea NEW.fecha_modificacion,
--   pero captura_inventario_conteos tiene la columna updated_at, no fecha_modificacion.
--   Se crea una función separada fn_actualizar_updated_at para esta tabla y se
--   reasigna el trigger.
-- ============================================================

-- ------------------------------------------------------------
-- 1. Crear función para tabla captura_inventario_conteos (usa updated_at)
-- ------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.fn_actualizar_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ------------------------------------------------------------
-- 2. Reasignar el trigger a la función correcta
-- ------------------------------------------------------------
DROP TRIGGER IF EXISTS trg_conteos_actualizar_fecha ON public.captura_inventario_conteos;

CREATE TRIGGER trg_conteos_actualizar_fecha
    BEFORE UPDATE ON public.captura_inventario_conteos
    FOR EACH ROW
    EXECUTE FUNCTION public.fn_actualizar_updated_at();

-- ------------------------------------------------------------
-- Verificación
-- ------------------------------------------------------------
SELECT tgname, pg_get_triggerdef(oid) AS definicion
FROM pg_trigger
WHERE NOT tgisinternal
  AND tgrelid = 'captura_inventario_conteos'::regclass
  AND tgname = 'trg_conteos_actualizar_fecha';

SELECT proname, prosrc
FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname = 'public'
  AND p.proname = 'fn_actualizar_updated_at';
