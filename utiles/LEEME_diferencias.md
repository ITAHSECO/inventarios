# Post-proceso de diferencias (conteos vs sistema de almacén)

Cruza lo que se **contó en campo** contra lo que **dice el sistema de almacén** y
genera un reporte con las diferencias.

```
CSV de conteos (app)  +  EXEC QINVENTARIO_MINIMO (SQL Server LAN)  →  reporte_diferencias.xlsx
```

> **Guía de lectura del reporte** — qué significa cada tabla, cómo sale cada número
> y qué criterio se aplicó en cada caso:
> [`docs/guia-reporte-diferencias.md`](../docs/guia-reporte-diferencias.md)

---

## 1. Requisitos (una sola vez)

```powershell
pip install -r utiles/requirements.txt
```

* `pyodbc` + **ODBC Driver 17 for SQL Server** (para leer el sistema en la LAN)
* `openpyxl` (para escribir el Excel; si falta, el script genera CSV en su lugar)

## 2. Credenciales (una sola vez)

```powershell
copy utiles\.env.example utiles\.env
```

Abrir `utiles\.env` y completar `SQL_SERVER` y `SQL_DATABASE`.
Si el servidor usa autenticación de SQL Server, poner `SQL_AUTH=sql` y el usuario/password.

> `utiles\.env` está en `.gitignore`: **no se sube al repositorio**.

## 3. Cómo se usa (cada vez)

**Paso 1** — En la app, ir a *Barridos* → botón ⬇ **Descargar capturas (CSV)**.
Guardar el archivo (ej. `conteos.csv`).

**Paso 2** — Ejecutar **una** de estas formas:

### Opción A — Ejecutable (sin instalar nada)

`utiles\dist\InventarioApp.exe` abre una ventana con dos pestañas:

* **Diferencias** — el reporte de este documento (CSV de conteos → Excel).
* **Exportar planilla** — ejecuta `QINVENTARIO` y genera el CSV de carga masiva.

> El `.exe` no necesita Python instalado y **no abre consola**. Busca `.env`
> junto al ejecutable, en su carpeta padre o en el directorio de trabajo.

Para **regenerarlo** (tras cambiar los scripts):

```powershell
pip install pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name InventarioApp `
    --distpath utiles\dist --workpath utiles\build --specpath utiles `
    utiles\app_inventario.py
```

### Opción B — Con Python instalado

```powershell
python utiles\app_inventario.py     # ventana con las dos pestañas
```

También quedan los dos scripts por separado, con línea de comandos:

```powershell
python utiles\diferencias.py conteos.csv              # reporte de diferencias
python utiles\exportar_planilla.py --barrido "NOMBRE" # CSV de carga masiva
```

**Pestaña Diferencias** (también disponible sola, sin pestañas):

```powershell
python utiles\diferencias.py
```

**Sin argumentos abre una ventana gráfica** (tkinter, viene con Python):

* *CSV de conteos* — el descargado de la app (obligatorio).
* *CSV del sistema* — opcional; vacío = consultar SQL Server por `.env`.
* *Barrido* — opcional, para filtrar por nombre.
* *Reporte de salida* — opcional; vacío = junto al CSV de conteos.
* Botón **Generar reporte** → corre en un hilo y muestra el log en la ventana.
* Botón **Abrir reporte** → abre el Excel generado.

### Modo línea de comandos

```powershell
python utiles\diferencias.py C:\ruta\conteos.csv
```

El script conecta al SQL Server de la LAN, corre `EXEC QINVENTARIO_MINIMO`,
cruza y escribe `reporte_diferencias.xlsx` **junto al CSV de conteos**.

### Otras formas de ejecutarlo

```powershell
# Con el volcado del exec en un archivo (sin tocar SQL Server)
python utiles\diferencias.py conteos.csv --sistema QINVENTARIO_MINIMO.csv

# Con otro SP / servidor
python utiles\diferencias.py conteos.csv --sp QINVENTARIO_MINIMO --server "MI_SERVIDOR\SQLEXPRESS" --database MiBase

# Filtrar un barrido concreto
python utiles\diferencias.py conteos.csv --barrido "INVENTARIO DICIEMBRE 2026"

# Cambiar la ruta de salida
python utiles\diferencias.py conteos.csv -o C:\reportes\diferencias.xlsx
```

---

## 4. Qué cruza

**Clave:** `Codigo + Serie/Lote + Almacén`.

* El CSV de conteos ya trae las tres columnas (`Serie/Lote` con `-` cuando no hay,
  `Almacen` como descripción).
* El exec trae `CODIGO, DESCRIPCION, SERIE_LOTE, ALMACEN, EXISTENCIA`
  (la descripción se agregó al SP el 2026-12-10; con volcados viejos del exec
  el reporte la recupera de la maestra `AL0007ARTI`).
* Se normaliza: mayúsculas, espacios colapsados (el maestro trae dobles espacios),
  ceros a la izquierda de la serie, y `0001 ↔ ALMACEN PRINCIPAL`.

**Qué se compara:** `Conteo Base` (unidades) contra el **Stock a fecha** (stock del
sistema al inicio del día de la captura). La `EXISTENCIA` actual **ya no se muestra
ni se usa en ningún cálculo**; la única hoja que la conserva es `SIN_CONTEO`
(artículos con stock pendiente de regularizar).

> ⚠️ **No** se compara `Conteo` contra stock ni contra `EXISTENCIA`.
> `EXISTENCIA` está en unidades; `Conteo` está en la presentación (cajas/unidades).
> Verificado en datos reales: de las claves capturadas en `CAJA`, 84 coinciden con
> `Conteo Base` y solo 7 con `Conteo`. Comparar `Conteo` habría dado ~643 diferencias falsas.

### Stock a la fecha del conteo (`dbo.fn_stock_articulo`)

El reporte recalcula el stock **al inicio del día en que se contó**, porque el
inventario se hizo sin inmovilizar artículos: lo que el sistema tiene hoy puede no
ser lo que había el día del conteo. **La diferencia y el estado (`IGUAL` /
`DIFERENCIA`) salen de ahí**, no de la existencia actual.

| Columna | Significado |
|---|---|
| `Fecha conteo` | Fecha (AAAA-MM-DD) de la captura; es el corte usado |
| `Stock a fecha` | Stock del sistema al **inicio** de ese día, fila por serie (reconstrucción hacia atrás desde el stock actual) |
| `Diferencia` | `Conteo Base` − `Stock a fecha`: la diferencia **al momento del conteo** |
| `Mov. posterior` | Unidades que el sistema movió **después** del conteo (positivo = entraron, negativo = salieron) |

Se usa `dbo.fn_stock_articulo` de SQL Server (ver `utiles/fn_stock_articulo.sql`).

* **`SIN_SISTEMA`**: la clave no está en el sistema, así que no se compara;
  `Stock a fecha` es el **total del artículo en ese almacén** (se anota en
  `Observacion`). La comparación real —cuando el artículo sí está en otro
  almacén— está en la hoja `SIN_SISTEMA_SIN_ALMACEN`.
* **`SIN_CONTEO`**: no tiene fecha de captura, así que `Stock a fecha` y
  `Diferencia` quedan vacías; es la única hoja que muestra `Existencia`
  (stock actual pendiente de regularizar).
* Filas sin almacén: quedan con estas columnas vacías.
* Filas con `Codigo` de **más de 30 caracteres** (p. ej. una descripción escrita
  en el campo de código): no se pueden consultar, porque la función recibe
  `VARCHAR(30)` y SQL Server devolvía el error `8152 String or binary data
  would be truncated`. Se omiten y se avisa en el log; el máximo real de
  códigos en el sistema es 19.

Notas automáticas en `Observacion`:

* *Sin diferencia al momento del conteo: el movimiento posterior (N unidades)
  explica la diferencia de hoy* — hoy hay diferencia, el día del conteo no.
* *A la fecha del conteo la diferencia era N; hoy cuadra* — el día del conteo
  había diferencia y un movimiento posterior la cerró.
* *El sistema cambio N unidades despues del conteo* — hubo movimiento posterior.
* *Stock a fecha = total del articulo en el almacen* — fila `SIN_SISTEMA`.

Si no hay conexión a SQL Server, si la función no existe, o con
`--sin-stock-fecha`, la diferencia queda contra la existencia actual y el
`RESUMEN` lo indica (el reporte se genera igual).

## 5. Categorías del reporte

| Estado | Significado |
|---|---|
| `IGUAL` | `Conteo Base` = `Stock a fecha` (al día de la captura) |
| `DIFERENCIA` | Los dos números existen y no coinciden (la columna `Diferencia` = Conteo Base − Stock a fecha) |
| `REVISAR_DUPLICADO` | Hay filas idénticas en la misma ubicación: posible doble captura. Se muestra el total sumado, pero hay que revisarlo a mano |
| `SIN_SISTEMA` | Se contó algo que el sistema no lista con ese almacén/serie |
| `SIN_CONTEO` | Está en el sistema y todavía no tiene conteo capturado |
| `SIN_ALMACEN` | El conteo no tiene almacén y no se pudo resolver solo |

**Hojas del Excel**

* `RESUMEN` — fecha, archivos, base de la diferencia, y el conteo por categoría
  con la suma de diferencias.
* `TOTALES` — dos tablas apiladas, con `Filas`, `Conteo Base`, `Stock a fecha`,
  `Diferencia`, `Filas con ambos`, `Sin sistema`, `Sin conteo` y una fila
  `TOTAL` (ordenadas por magnitud de la diferencia). `Conteo Base` y
  `Stock a fecha` suman **solo las filas comparables** (las que tienen
  `Diferencia`): los `SIN_SISTEMA` y `SIN_ALMACEN` quedan fuera —su stock es el
  total del artículo en el almacén y se repetiría— y se cuentan en la columna
  `Sin sistema`, así que **`Conteo Base` − `Stock a fecha` cierra con
  `Diferencia`** (`Filas con ambos` dice sobre cuántas filas). No hay columna de
  existencia. La tabla **por serie/lote** va primero: empieza con `Codigo` y
  `Descripcion` (columnas A y B) y no considera las filas sin serie (`-`); la
  tabla **por almacén** se escribe a partir de la columna C para quedar
  alineada. Los grupos sin ninguna fila comparable se listan con base, stock y
  diferencia **vacíos**.
* `POR_CODIGO` — **gran total por código de producto**, **solo de los artículos
  que tienen `Conteo Base`** (los que no se contaron no aportan): `Conteo Base` y
  `Stock a fecha` suman las filas comparables (mismo criterio que `TOTALES`) y
  `Diferencia` = suma de la diferencia de cada fila (`Filas con ambos` indica
  sobre cuántas filas se calculó). Sin columna de existencia. Ordenada por
  magnitud de la diferencia; `Diferencia` en verde cuando es 0 y roja cuando no.
* `DIFERENCIAS` — `DIFERENCIA` + `REVISAR_DUPLICADO` + `SIN_ALMACEN`, de mayor a menor diferencia.
* `SIN_SISTEMA` — contado, no está en el sistema.
* `SIN_CONTEO` — en el sistema, sin conteo aún. **Única hoja con `Existencia`**
  (el stock actual que queda por regularizar). `Descripcion` viene del sistema
  (columna `DESCRIPCION` del SP; con volcados viejos, de `AL0007ARTI`) y
  `Marca` de la marca capturada para ese código en otra serie/almacén.
* `TODO` — el cruce completo, **solo con las filas que tienen `Conteo Base`**
  (los `SIN_CONTEO` se quedan en su hoja).
* `SIN_SISTEMA_SIN_ALMACEN` — re-chequeo de todos los `SIN_SISTEMA` cruzados
  **por `Codigo + Serie` ignorando el almacén**: si el artículo sí existe en el
  sistema pero en otro almacén, se muestra con `Existe en sistema = Si`, los
  almacenes del sistema, el `Stock a fecha` en esos almacenes, `Mov. posterior`
  y la diferencia contra el `Conteo Base`; si tampoco existe, `No`.
  Sirve para separar "de verdad no existe" de "está en el almacén equivocado".
* `CSV` / `CSV_CON_STOCK` / `CSV_POR_ALMACEN` / `CSV_POR_CODIGO` — volcado del
  CSV de conteos: tal cual (`CSV`), con `Stock a fecha` **solo en la primera
  fila de cada `Codigo + Serie/Lote`** (`CSV_CON_STOCK`), agrupado **por
  almacén** y por **código** (`CSV_POR_*`, con fecha más antigua y
  ubicaciones/series concatenadas). En los dos agrupados el stock se suma
  **deduplicado** (cada par o serie una sola vez) y **solo de las claves que el
  sistema conoce** (las `SIN_SISTEMA` quedan fuera, igual que en `TOTALES`).
  Son volcados **estáticos**, sin fórmulas.

### Fórmulas de Excel (recálculo en vivo)

El reporte se guarda con **fórmulas**, no con valores fijos: si corregís a mano
la columna `Stock a fecha` (o `Conteo Base`), se recalculan solas `Diferencia`,
`Estado` (solo `IGUAL` ⇄ `DIFERENCIA`), `RESUMEN`, `TOTALES` y `POR_CODIGO`.
Compatible con **Excel 2019** (sin `XLOOKUP`/`FILTER`); el libro se recalcula
solo al abrir (~10 s) y cada edición tarda ~4-5 s.

* `TOTALES` y `POR_CODIGO` usan `SUMPRODUCT` con igualdad de texto: `SUMIFS`/
  `COUNTIFS` convertirían el criterio `100148` a número y también contarían
  `100148.` (o leerían `0981E-00` como `981`).
* Lo que **no** es fórmula (cruce, `Observacion`, orden, colores de fila,
  `SIN_SISTEMA_SIN_ALMACEN` y las 4 hojas `CSV*`): lo escribe Python. Cambiar
  datos de origen exige **regenerar el reporte**, lo que descarta las
  correcciones manuales.
* **No agregar ni borrar filas** en las hojas de detalle: los rangos de las
  fórmulas cubren desde la fila 2 hasta la última fila que tenía el reporte.

Detalle de qué fórmula lleva cada hoja: [`docs/guia-reporte-diferencias.md`](../docs/guia-reporte-diferencias.md) §6.

## 6. Notas y casos especiales

* **Almacén vacío en el conteo:** se intenta cruzar por `Codigo + Serie` si eso
  apunta a un solo almacén; si no, queda en `SIN_ALMACEN`.
* **Varias ubicaciones para la misma clave:** se suman los conteos y se anota en
  `Observacion` (no es un error).
* **Una clave del sistema cruzada por dos conteos** (p. ej. un conteo con
  almacén vacío cruzado por `Codigo + Serie` + el conteo con el almacén real):
  las dos filas se marcan `Clave del sistema compartida con otro conteo`, para
  que se revise a mano (mismo stock físico contado dos veces).
* **Fila duplicada idéntica** (misma ubicación, mismo conteo): va a
  `REVISAR_DUPLICADO` en vez de sumarse en silencio.
* **`EXISTENCIA` con punto:** el sistema la trae como `DECIMAL(18,3)`, así que
  `19.000` significa **19** (verificado con el código `00205-00` / serie `0426045`).
  El script lo interpreta así.
* **Presentación sin "unidades por presentación":** se anota en `Observacion`
  porque el `Conteo Base` no habría convertido cajas a unidades.
* **Solo conteos activos:** el CSV de la app ya excluye los desactivados y se
  niega a descargarse si hay solicitudes de eliminación pendientes.

## 7. Pendiente (fase posterior)

* Afinar la estrategia para **códigos repetidos con variación caja ↔ unidad**
  (detectados 7 pares, p. ej. `P-4185-100M` ↔ `P-4185-100MC`).
* Endpoint `/api/analisis` + opción **Análisis** en el panel, para hacer este
  cruce desde el navegador sin instalar Python.
