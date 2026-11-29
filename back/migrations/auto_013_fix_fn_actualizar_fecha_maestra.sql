-- ============================================================
-- AUTO-GENERATED (auto_013) - Ejecutado automáticamente por el asistente
-- Fecha: 2026-11-29
-- Objetivo: Corregir trigger trg_maestra_actualizar_fecha
--   La funcion fn_actualizar_fecha_modificacion referenciaba
--   NEW.updated_at, pero la tabla maestra_parametros tiene la
--   columna llamada fecha_modificacion, no updated_at. Esto
--   causaba error al intentar actualizar cualquier registro
--   de la tabla maestra (ej. cambiar el estado de un catalogo).
-- ============================================================

CREATE OR REPLACE FUNCTION public.fn_actualizar_fecha_modificacion()
RETURNS TRIGGER AS $$
BEGIN
    NEW.fecha_modificacion = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Verificacion
SELECT proname, prosrc
FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname = 'public'
  AND p.proname = 'fn_actualizar_fecha_modificacion';
