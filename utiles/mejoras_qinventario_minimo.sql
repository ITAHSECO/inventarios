-- ============================================================================
-- MEJORAS A QINVENTARIO_MINIMO  (y alta del almacén 1001)
-- ============================================================================
-- ESTADO: LA SECCIÓN 1 (ALTER del SP) FUE APLICADA por el usuario el
--         2026-12-10.  El SP hoy devuelve DESCRIPCION y MANEJA_SERIE_LOTE y
--         pasó de 3.999 a 4.022 filas (los fallbacks 1b/1c).
--         LA SECCIÓN 3 (INSERT del almacén 1001) NO se aplicó: sigue
--         requiriendo confirmar el nombre real del almacén.
--         Las secciones 0 y 2 son diagnósticos/verificaciones de solo lectura.
--
-- Base   : RSFACCAR (SQL Server 2014)  Servidor: 192.168.1.251,1433
-- Archivo tipo: script de SQL Server (NO es migración Supabase, por eso vive
--               en utiles/ y no en back/migrations/).
--
-- Problemas que resuelve (verificados con diagnosticos de solo lectura):
--   1) @IncluirSinSaldo: el SP filtra existencia > 0, por lo que 125 de los
--      785 SIN_SISTEMA del reporte (16%) en realidad ESTAN en el sistema
--      con saldo 0 y hoy salen como "no existe".
--   2) Sin descripcion: hoy los ~3,119 SIN_CONTEO salen sin ARTICULO, lo que
--      obliga a cruzar contra la maestra a mano.
--   3) Stock en la tabla "equivocada": 28 articulos con saldo en SERI pero
--      que no manejan serie (el SP solo mira STOC) y 2 articulos invisibles
--      (4662030, 600393) con saldo en STOC pero que manejan serie.
--   4) Almacen 1001: existe en SERI (articulo X981E-00, 32 und) pero no esta
--      en la maestra AL0007ALMA, por lo que el SP lo reporta "SIN ALMACEN".
--
-- El SP se lee por NOMBRE de columna (diferencias.py: ejecutar_sp arma dicts),
-- asi que agregar DESCRIPCION no rompe el post-proceso.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 0. DIAGNOSTICO PREVIO (solo lectura, opcional - confirma los 4 puntos)
-- ----------------------------------------------------------------------------
-- 0a. Articulos con saldo en STOC pero que manejan serie (invisibles hoy):
-- SELECT A.AR_CCODIGO, A.AR_CDESCRI, C.SK_CALMA, C.SK_NSKDIS
-- FROM AL0007ARTI A
-- JOIN AL0007STOC C ON C.SK_CCODIGO = A.AR_CCODIGO
-- WHERE (A.AR_CFLOTE = 'S' OR A.AR_CFSERIE = 'S')
--   AND ISNULL(C.SK_NSKDIS, 0) <> 0
--   AND NOT EXISTS (SELECT 1 FROM AL0007SERI B
--                   WHERE B.SR_CCODIGO = A.AR_CCODIGO
--                     AND ISNULL(B.SR_NSKDIS, 0) <> 0);
--
-- 0b. Articulos con saldo en SERI pero que NO manejan serie (invisibles hoy):
-- SELECT A.AR_CCODIGO, A.AR_CDESCRI, B.SR_CALMA, B.SR_CSERIE, B.SR_NSKDIS
-- FROM AL0007ARTI A
-- JOIN AL0007SERI B ON B.SR_CCODIGO = A.AR_CCODIGO
-- WHERE A.AR_CFLOTE = 'N' AND A.AR_CFSERIE = 'N'
--   AND ISNULL(B.SR_NSKDIS, 0) <> 0
--   AND NOT EXISTS (SELECT 1 FROM AL0007STOC C
--                   WHERE C.SK_CCODIGO = A.AR_CCODIGO
--                     AND ISNULL(C.SK_NSKDIS, 0) <> 0);
--
-- 0c. Filas de SERI que apuntan al almacén 1001 inexistente en la maestra:
-- SELECT SR_CCODIGO, SR_CSERIE, SR_NSKDIS FROM AL0007SERI WHERE SR_CALMA = '1001';
-- SELECT * FROM AL0007ALMA WHERE A1_CALMA = '1001';   -- devuelve 0 filas

-- ----------------------------------------------------------------------------
-- 1. SP MEJORADO (3 mejoras en un solo ALTER)
-- ----------------------------------------------------------------------------
ALTER PROCEDURE [dbo].[QINVENTARIO_MINIMO]
    @IncluirSinSaldo BIT = 0   -- 1 = incluye articulos con existencia 0
AS
BEGIN
    SET NOCOUNT ON;

    -- ---------------------------------------------------------------
    -- 1a. PARTE PRINCIPAL: misma logica de siempre (SERI si maneja
    --     serie/lote, STOC si no), + DESCRIPCION + filtro de saldo
    --     configurable.
    -- ---------------------------------------------------------------
    SELECT
        RTRIM(A.AR_CCODIGO) AS CODIGO,
        A.AR_CDESCRI        AS DESCRIPCION,          -- NUEVO
        CASE
            WHEN (A.AR_CFLOTE = 'S' OR A.AR_CFSERIE = 'S') THEN
                LTRIM(RTRIM(ISNULL(B.SR_CSERIE, '-')))
            ELSE '-'
        END AS SERIE_LOTE,

        ISNULL(
            CASE
                WHEN (A.AR_CFLOTE = 'S' OR A.AR_CFSERIE = 'S') THEN ALM_B.A1_CDESCRI
                ELSE ALM_C.A1_CDESCRI
            END,
            'SIN ALMACEN'
        ) AS ALMACEN,

        ISNULL(
            CASE
                WHEN (A.AR_CFLOTE = 'S' OR A.AR_CFSERIE = 'S') THEN B.SR_NSKDIS
                ELSE C.SK_NSKDIS
            END,
            0
        ) AS EXISTENCIA,

        CASE
            WHEN (A.AR_CFLOTE = 'S' OR A.AR_CFSERIE = 'S') THEN 1
            ELSE 0
        END AS MANEJA_SERIE_LOTE

    FROM AL0007ARTI A

    LEFT JOIN AL0007SERI B
        ON A.AR_CCODIGO = B.SR_CCODIGO
       AND (A.AR_CFLOTE = 'S' OR A.AR_CFSERIE = 'S')

    LEFT JOIN AL0007STOC C
        ON A.AR_CCODIGO = C.SK_CCODIGO
       AND (A.AR_CFLOTE = 'N' AND A.AR_CFSERIE = 'N')

    LEFT JOIN AL0007ALMA ALM_B ON B.SR_CALMA = ALM_B.A1_CALMA
    LEFT JOIN AL0007ALMA ALM_C ON C.SK_CALMA = ALM_C.A1_CALMA

    WHERE (@IncluirSinSaldo = 1 OR ISNULL(
            CASE
                WHEN (A.AR_CFLOTE = 'S' OR A.AR_CFSERIE = 'S') THEN B.SR_NSKDIS
                ELSE C.SK_NSKDIS
            END, 0) > 0)

    UNION ALL

    -- ---------------------------------------------------------------
    -- 1b. FALLBACK: maneja serie/lote pero NO tiene saldo en SERI
    --     (o no tiene filas) y si lo tiene en STOC.  Antes salia
    --     invisible.  NOT EXISTS evita duplicar con 1a.
    -- ---------------------------------------------------------------
    SELECT
        RTRIM(A.AR_CCODIGO),
        A.AR_CDESCRI,
        '-',                                   -- no aporta serie
        ISNULL(ALM_C.A1_CDESCRI, 'SIN ALMACEN'),
        ISNULL(C.SK_NSKDIS, 0),
        1                                      -- sigue siendo articulo con serie
    FROM AL0007ARTI A
    JOIN AL0007STOC C
        ON C.SK_CCODIGO = A.AR_CCODIGO
    LEFT JOIN AL0007ALMA ALM_C ON C.SK_CALMA = ALM_C.A1_CALMA
    WHERE (A.AR_CFLOTE = 'S' OR A.AR_CFSERIE = 'S')
      AND (@IncluirSinSaldo = 1 OR ISNULL(C.SK_NSKDIS, 0) > 0)
      AND NOT EXISTS (
            SELECT 1 FROM AL0007SERI B
            WHERE B.SR_CCODIGO = A.AR_CCODIGO
              AND ISNULL(B.SR_NSKDIS, 0) <> 0)

    UNION ALL

    -- ---------------------------------------------------------------
    -- 1c. FALLBACK: NO maneja serie/lote pero tiene saldo en SERI
    --     (28 articulos / 339 und verificados).  NOT EXISTS evita
    --     duplicar con 1a.
    -- ---------------------------------------------------------------
    SELECT
        RTRIM(A.AR_CCODIGO),
        A.AR_CDESCRI,
        LTRIM(RTRIM(ISNULL(B.SR_CSERIE, '-'))),
        ISNULL(ALM_B.A1_CDESCRI, 'SIN ALMACEN'),
        ISNULL(B.SR_NSKDIS, 0),
        0
    FROM AL0007ARTI A
    JOIN AL0007SERI B
        ON B.SR_CCODIGO = A.AR_CCODIGO
    LEFT JOIN AL0007ALMA ALM_B ON B.SR_CALMA = ALM_B.A1_CALMA
    WHERE A.AR_CFLOTE = 'N' AND A.AR_CFSERIE = 'N'
      AND (@IncluirSinSaldo = 1 OR ISNULL(B.SR_NSKDIS, 0) > 0)
      AND NOT EXISTS (
            SELECT 1 FROM AL0007STOC C
            WHERE C.SK_CCODIGO = A.AR_CCODIGO
              AND ISNULL(C.SK_NSKDIS, 0) <> 0)

END
GO

-- ----------------------------------------------------------------------------
-- 2. VERIFICACION POSTERIOR (solo lectura)
-- ----------------------------------------------------------------------------
-- 2a. El total por almacen debe ser >= al del SP actual (nunca menor):
-- SELECT ALMACEN, COUNT(*) filas, SUM(EXISTENCIA) total
-- FROM QINVENTARIO_MINIMO()
-- GROUP BY ALMACEN ORDER BY ALMACEN;
-- Nota: con @IncluirSinSaldo = 1 tambien se listan los de saldo 0.
--
-- 2b. Los 2 articulos invisibles deben aparecer ahora:
-- SELECT * FROM QINVENTARIO_MINIMO()
-- WHERE CODIGO IN ('4662030', '600393');
--
-- 2c. El almacén 1001 ya no debe salir como "SIN ALMACEN":
-- SELECT * FROM QINVENTARIO_MINIMO() WHERE ALMACEN = '1001';
--
-- 2d. Chequeo de no-duplicados (cada clave debe aparecer 1 sola vez):
-- SELECT CODIGO, SERIE_LOTE, ALMACEN, COUNT(*) n
-- FROM QINVENTARIO_MINIMO()
-- GROUP BY CODIGO, SERIE_LOTE, ALMACEN HAVING COUNT(*) > 1;

-- ----------------------------------------------------------------------------
-- 3. ALTA DEL ALMACEN 1001 EN LA MAESTRA  (REQUIERE VISTO BUENO)
--    Cambio de DATOS, no de SP.  Correr solo si 0c confirma que 1001 no
--    existe y que las 32 und de X981E-00 corresponden a un almacen real.
--    A1_CDESCRI es un PLACEHOLDER: confirmar el nombre real antes.
-- ----------------------------------------------------------------------------
-- SELECT * FROM AL0007ALMA WHERE A1_CALMA = '1001';   -- debe devolver 0 filas
-- INSERT INTO AL0007ALMA (A1_CALMA, A1_CDESCRI)
-- VALUES ('1001', 'ALMACEN 1001 (CONFIRMAR NOMBRE)');
-- SELECT * FROM AL0007ALMA WHERE A1_CALMA = '1001';   -- debe devolver 1 fila

-- ============================================================================
-- FIN.  Sección 1 aplicada (2026-12-10); secciones 2 (verificación) y 3
-- (alta del almacén 1001) pendientes.
-- ============================================================================
