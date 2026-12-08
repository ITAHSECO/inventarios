-- ============================================================================
-- FUNCION: dbo.fn_stock_articulo  (STOCK A UNA FECHA, POR RECONSTRUCCION HACIA ATRAS)
-- ============================================================================
-- ESTADO: APLICADA el 2026-12-08 en RSFACCAR (con visto bueno del usuario).
--         Verificada: 8 pruebas OK + smoke test de 200 pares (0 errores).
--
-- Ajustes hechos al aplicar (y ya reflejados aqui):
--   * Se quito SET NOCOUNT ON del cuerpo: SQL Server no lo permite dentro
--     de una funcion.
--   * @fecha NULL: en vez de '19000101' (que restaba TODO el historial y
--     daba stock_fecha = 0) se usa '99991231', de modo que no resta
--     ningun movimiento y stock_fecha = stock_base (stock actual).
--
-- Base   : RSFACCAR (SQL Server 2014)   Servidor: 192.168.1.251,1433
-- Archivo tipo: SQL Server (por eso vive en utiles/ y no en back/migrations/).
--
-- SEMANTICA (definida con el usuario):
--   * La fecha de corte es el INICIO del dia indicado: los movimientos de ese
--     dia ya se descuentan.  Para stock al FINAL del dia F, pasar F+1.
--   * Reconstruccion HACIA ATRAS desde el stock actual registrado
--     (aproximacion al stock del sistema a la fecha del inventario):
--
--         stock(F) = stock_actual(STOC o SERI) - SUM(movimientos en [F, hoy])
--
--   * Parametros: codigo, almacen, serie/lote, fecha.
--   * Filas por serie/lote cuando el articulo maneja serie, una fila por
--     almacén.
--
-- FILTROS - VALIDADOS contra STOC actual (diagnostico de solo lectura
-- "valida_filtros.py", kardex completo desde cero vs SK_NSKDIS):
--   * GS-01 excluida, GS-03 INCLUIDA  -> 81.0% de pares cuadran
--     (excluir tambien GS-03 baja a 53.6%: por eso NO se replica el
--     '@GRE03GF' de ALCONS31).
--   * F6_CSTOCK: NOT IN ('N','') y 'S' dan resultados IDENTICOS (sin filas
--     intermedias); se usa NOT IN ('N','') por fidelidad a ALCONS31.
--   * Pedidos (PD0007PEND / FT0007PEDD): NO aportan filas validas -> se omiten.
--   * Sin solapamiento ACUD vs FACD (0 documentos en ambas tablas).
--   * Sin cargas iniciales huérfanas: 0 pares con stock<>0 sin movimientos.
--   * 'pequeno' : AR_CTIPO='S' excluido, C6_CSITUA='A' excluido,
--     C6_CTR='T' excluido, C5_CTD='GT' excluido.
--
-- LIMITES (conocidos):
--   * Lee el stock ACTUAL al momento de la llamada: si se registran movimientos
--     despues, el resultado cambia (inherente a la aproximacion).
--   * No repara el desfase historico de articulos con saldo 0 / estado 'V'
--     (kardex completo solo cuadra en ~81% de los pares); en ventanas cortas
--     es confiable.
--   * @serie solo aplica a articulos que manejan serie/lote.
-- ============================================================================

CREATE FUNCTION [dbo].[fn_stock_articulo]
(
    @codigo  VARCHAR(30),          -- codigo del articulo
    @almacen CHAR(4),              -- codigo de almacen (ej. '0001')
    @serie   VARCHAR(50) = NULL,   -- serie/lote exacto; NULL = todas
    @fecha   VARCHAR(8)            -- 'AAAAMMDD', corte AL INICIO del dia;
                                   -- NULL = sin corte (stock actual)
)
RETURNS @resultado TABLE
(
    codigo        VARCHAR(30),
    almacen       CHAR(4),
    serie_lote    VARCHAR(50),
    maneja_serie  CHAR(1),         -- 'S' = articulo con serie/lote
    stock_base    DECIMAL(18,3),   -- stock ACTUAL en STOC/SERI
    mov_posterior DECIMAL(18,3),   -- movimientos en [@fecha, hoy] (con signo)
    stock_fecha   DECIMAL(18,3)    -- stock_base - mov_posterior
)
AS
BEGIN
    -- (SET NOCOUNT ON no esta permitido dentro de una funcion)

    -- @fecha NULL = sin corte: se pone una fecha futura para que no
    -- resta NINGUN movimiento y stock_fecha = stock_base (stock actual).
    SET @fecha = ISNULL(@fecha, '99991231');

    DECLARE @maneja CHAR(1);
    SELECT @maneja = CASE WHEN AR_CFLOTE = 'S' OR AR_CFSERIE = 'S'
                          THEN 'S' ELSE 'N' END
    FROM AL0007ARTI
    WHERE AR_CCODIGO = @codigo;

    SET @maneja = ISNULL(@maneja, 'N');   -- no esta en la maestra -> sin serie

    -- ------------------------------------------------------------------
    -- 1) BASE: stock ACTUAL registrado.
    --    Sin serie -> STOC;  con serie -> SERI (fila por serie).
    --    Fallback a la otra tabla si la principal no tiene saldo
    --    (articulos con el saldo en la tabla "equivocada").
    -- ------------------------------------------------------------------
    DECLARE @base TABLE (serie VARCHAR(50) PRIMARY KEY, base DECIMAL(18,3));

    IF @maneja = 'S'
    BEGIN
        INSERT INTO @base
        SELECT LTRIM(RTRIM(SR_CSERIE)), SUM(ISNULL(SR_NSKDIS, 0))
        FROM AL0007SERI
        WHERE SR_CCODIGO = @codigo
          AND SR_CALMA   = @almacen
          AND (@serie IS NULL OR LTRIM(RTRIM(SR_CSERIE)) = @serie)
        GROUP BY LTRIM(RTRIM(SR_CSERIE));

        -- fallback: no tiene saldo en SERI -> usa STOC
        IF @serie IS NULL AND NOT EXISTS (SELECT 1 FROM @base WHERE base <> 0)
        BEGIN
            DELETE FROM @base;
            INSERT INTO @base
            SELECT '-', ISNULL(SUM(SK_NSKDIS), 0)
            FROM AL0007STOC
            WHERE SK_CCODIGO = @codigo AND SK_CALMA = @almacen;
        END
    END
    ELSE
    BEGIN
        INSERT INTO @base
        SELECT '-', ISNULL(SUM(SK_NSKDIS), 0)
        FROM AL0007STOC
        WHERE SK_CCODIGO = @codigo AND SK_CALMA = @almacen;

        -- fallback: sin saldo en STOC pero con saldo en SERI (28 articulos)
        IF (SELECT ISNULL(MAX(base), 0) FROM @base) = 0
           AND EXISTS (SELECT 1 FROM AL0007SERI
                       WHERE SR_CCODIGO = @codigo
                         AND ISNULL(SR_NSKDIS, 0) <> 0)
        BEGIN
            DELETE FROM @base;
            INSERT INTO @base
            SELECT LTRIM(RTRIM(SR_CSERIE)), SUM(ISNULL(SR_NSKDIS, 0))
            FROM AL0007SERI
            WHERE SR_CCODIGO = @codigo AND SR_CALMA = @almacen
            GROUP BY LTRIM(RTRIM(SR_CSERIE));
        END
    END

    -- ------------------------------------------------------------------
    -- 2) MOVIMIENTOS en [@fecha, hoy] (los del dia @fecha ya descuentan),
    --    con signo: PE/NC = +1, resto = -1.  Cantidad por serie si la hay.
    --    Validado: GS-01 excluida, GS-03 incluida, sin pedidos.
    -- ------------------------------------------------------------------
    DECLARE @mov TABLE (serie VARCHAR(50) PRIMARY KEY, delta DECIMAL(18,3));

    INSERT INTO @mov
    SELECT serie, SUM(delta)
    FROM
    (
        -- 2a. Movimientos de almacen (MOVD/MOVC/ASER)
        --     Sin serie, los movimientos se unifican en '-' para que
        --     emparejen con la base (si no, quedarian en '!!').
        SELECT CASE WHEN @maneja = 'N' THEN '-'
                    ELSE LTRIM(RTRIM(ISNULL(s.C6_CSERIE, '!!'))) END AS serie,
               CASE WHEN c.C5_CTD IN ('PE', 'NC') THEN 1 ELSE -1 END
               * ABS(CASE
                        WHEN LEN(RTRIM(ISNULL(s.C6_CSERIE, ''))) > 0
                             THEN ISNULL(s.C6_NCANTID, 0)
                        ELSE d.C6_NCANTID
                     END) AS delta
        FROM AL0007MOVD d
        JOIN AL0007MOVC c
             ON c.C5_CALMA  = d.C6_CALMA
            AND c.C5_CTD    = d.C6_CTD
            AND c.C5_CNUMDOC = d.C6_CNUMDOC
        LEFT JOIN AL0007ASER s
             ON s.C6_CLOCALI = d.C6_CLOCALI
            AND s.C6_CALMA   = d.C6_CALMA
            AND s.C6_CTD     = d.C6_CTD
            AND s.C6_CNUMDOC = d.C6_CNUMDOC
            AND s.C6_CITEM   = d.C6_CITEM
            AND s.C6_CCODIGO = d.C6_CCODIGO
        LEFT JOIN AL0007ARTI a ON a.AR_CCODIGO = d.C6_CCODIGO
        WHERE d.C6_CCODIGO = @codigo
          AND d.C6_CALMA   = @almacen
          AND d.C6_DFECDOC >= @fecha
          AND d.C6_DFECDOC <= CONVERT(VARCHAR(8), GETDATE(), 112)
          AND d.C6_CSITUA <> 'A'
          AND d.C6_CTR     <> 'T'
          AND NOT (a.AR_CTIPO = 'S')
          AND NOT (c.C5_CTD = 'GS' AND c.C5_CCODMOV = '01')   -- GS-03 SI entra
          AND c.C5_CTD <> 'GT'
          AND (@serie IS NULL
               OR CASE WHEN @maneja = 'N' THEN '-'
                       ELSE LTRIM(RTRIM(ISNULL(s.C6_CSERIE, '!!'))) END = @serie)

        UNION ALL

        -- 2b. Facturas acumuladas (ACUD/ACUC/ACUS)
        SELECT CASE WHEN @maneja = 'N' THEN '-'
                    ELSE LTRIM(RTRIM(ISNULL(s.F7_CSERIE, '!!'))) END,
               CASE WHEN f.F6_CTD IN ('PE', 'NC') THEN 1 ELSE -1 END
               * ABS(CASE
                        WHEN LEN(RTRIM(ISNULL(s.F7_CSERIE, ''))) > 0
                             THEN ISNULL(s.F7_NCANTID, 0)
                        ELSE f.F6_NCANTID
                     END)
        FROM FT0007ACUD f
        JOIN FT0007ACUC c
             ON c.F5_CCODAGE = f.F6_CCODAGE
            AND c.F5_CTD     = f.F6_CTD
            AND c.F5_CNUMSER = f.F6_CNUMSER
            AND c.F5_CNUMDOC = f.F6_CNUMDOC
        LEFT JOIN FT0007ACUS s
             ON s.F7_CCODAGE = f.F6_CCODAGE
            AND s.F7_CTD     = f.F6_CTD
            AND s.F7_CNUMSER = f.F6_CNUMSER
            AND s.F7_CNUMDOC = f.F6_CNUMDOC
            AND s.F7_CITEM   = f.F6_CITEM
            AND s.F7_CCODIGO = f.F6_CCODIGO
        JOIN AL0007ARTI a ON a.AR_CCODIGO = f.F6_CCODIGO
        WHERE f.F6_CCODIGO = @codigo
          AND f.F6_CALMA   = @almacen
          AND f.F6_DFECDOC >= @fecha
          AND f.F6_DFECDOC <= CONVERT(VARCHAR(8), GETDATE(), 112)
          AND f.F6_CESTADO <> 'A'
          AND NOT (f.F6_CSTOCK = 'N' OR f.F6_CSTOCK = '')
          AND ABS(f.F6_NCANTID) > 0
          AND f.F6_CTR <> 'T'
          AND NOT (a.AR_CTIPO = 'S')
          AND (@serie IS NULL
               OR CASE WHEN @maneja = 'N' THEN '-'
                       ELSE LTRIM(RTRIM(ISNULL(s.F7_CSERIE, '!!'))) END = @serie)

        UNION ALL

        -- 2c. Facturas del dia (FACC/FACD/FSER)
        SELECT CASE WHEN @maneja = 'N' THEN '-'
                    ELSE LTRIM(RTRIM(ISNULL(s.F7_CSERIE, '!!'))) END,
               CASE WHEN f.F6_CTD IN ('PE', 'NC') THEN 1 ELSE -1 END
               * ABS(CASE
                        WHEN LEN(RTRIM(ISNULL(s.F7_CSERIE, ''))) > 0
                             THEN ISNULL(s.F7_NCANTID, 0)
                        ELSE f.F6_NCANTID
                     END)
        FROM FT0007FACD f
        JOIN FT0007FACC c
             ON c.F5_CCODAGE = f.F6_CCODAGE
            AND c.F5_CTD     = f.F6_CTD
            AND c.F5_CNUMSER = f.F6_CNUMSER
            AND c.F5_CNUMDOC = f.F6_CNUMDOC
        LEFT JOIN FT0007FSER s
             ON s.F7_CCODAGE = f.F6_CCODAGE
            AND s.F7_CTD     = f.F6_CTD
            AND s.F7_CNUMSER = f.F6_CNUMSER
            AND s.F7_CNUMDOC = f.F6_CNUMDOC
            AND s.F7_CITEM   = f.F6_CITEM
            AND s.F7_CCODIGO = f.F6_CCODIGO
        JOIN AL0007ARTI a ON a.AR_CCODIGO = f.F6_CCODIGO
        WHERE f.F6_CCODIGO = @codigo
          AND f.F6_CALMA   = @almacen
          AND f.F6_DFECDOC >= @fecha
          AND f.F6_DFECDOC <= CONVERT(VARCHAR(8), GETDATE(), 112)
          AND f.F6_CESTADO <> 'A'
          AND NOT (f.F6_CSTOCK = 'N' OR f.F6_CSTOCK = '')
          AND ABS(f.F6_NCANTID) > 0
          AND f.F6_CTR <> 'T'
          AND NOT (a.AR_CTIPO = 'S')
          AND (@serie IS NULL
               OR CASE WHEN @maneja = 'N' THEN '-'
                       ELSE LTRIM(RTRIM(ISNULL(s.F7_CSERIE, '!!'))) END = @serie)
    ) t
    GROUP BY serie;

    -- ------------------------------------------------------------------
    -- 3) RESULTADO: base FULL JOIN movimientos (por serie)
    -- ------------------------------------------------------------------
    INSERT INTO @resultado
    SELECT @codigo,
           @almacen,
           COALESCE(b.serie, m.serie),
           @maneja,
           ISNULL(b.base, 0),
           ISNULL(m.delta, 0),
           ISNULL(b.base, 0) - ISNULL(m.delta, 0)
    FROM @base b
    FULL JOIN @mov m ON m.serie = b.serie;

    RETURN;
END
GO

-- ============================================================================
-- VERIFICACION (solo lectura) - despues de aplicar
-- ----------------------------------------------------------------------------
-- 1) Articulo SIN serie, almacen 0001, corte al inicio del 2-dic:
-- SELECT * FROM dbo.fn_stock_articulo('13860', '0001', NULL, '20261202');
--    Esperado: mov_posterior > 0 (transferencias 0001<->0002 y guias GS-03
--    del 2 al 7-dic) y stock_fecha = stock actual - ese movimiento.
--
-- 2) Articulo CON serie (fila por serie):
-- SELECT * FROM dbo.fn_stock_articulo('X981E-00', '1001', NULL, '20261202');
--
-- 3) Consistencia: sin movimientos posteriores, stock_fecha = stock actual.
-- SELECT * FROM dbo.fn_stock_articulo('05230', '0001', NULL, '20261208')
-- WHERE mov_posterior <> 0;   -- deberia devolver 0 filas (sin movs hoy)
--
-- 4) Rango masivo (inventario completo por fecha) - opcional, mas lento:
-- SELECT f.*
-- FROM AL0007STOC s
-- CROSS APPLY dbo.fn_stock_articulo(RTRIM(s.SK_CCODIGO), s.SK_CALMA, NULL, '20261202') f
-- WHERE s.SK_NSKDIS <> 0;
--
-- 5) Chequeo de que la fecha NULL devuelve el stock actual:
-- SELECT * FROM dbo.fn_stock_articulo('13860', '0001', NULL, NULL);
-- ============================================================================
-- FIN - funcion creada y verificada en RSFACCAR el 2026-12-08.
-- Para regenerarla desde cero: DROP FUNCTION [dbo].[fn_stock_articulo]; y
-- luego ejecutar el CREATE FUNCTION de este archivo.
-- ============================================================================
