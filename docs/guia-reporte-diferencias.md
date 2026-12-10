# Guía de uso del reporte de diferencias (`reporte_diferencias.xlsx`)

Esta guía explica **cómo se lee** el reporte: qué significa cada tabla, cómo sale
cada número y qué criterio se aplicó para incluir o excluir filas y campos.

> Para **cómo se genera** (requisitos, credenciales, comandos, `.exe`) ver
> [`utiles/LEEME_diferencias.md`](../utiles/LEEME_diferencias.md).

---

## 1. De dónde sale el reporte

```
CSV de conteos (app)  +  EXEC QINVENTARIO_MINIMO (SQL Server LAN)
        →  cruce por clave  →  stock a la fecha del conteo  →  reporte_diferencias.xlsx
```

| Fuente | Qué aporta | Criterio |
|---|---|---|
| **CSV de conteos** (app) | Lo que se **contó en campo**: código, serie/lote, almacén, conteo, presentación, fecha, inventariador | Solo registros **activos**; la app no lo descarga si hay solicitudes de eliminación pendientes (409) |
| **`EXEC QINVENTARIO_MINIMO`** (RSFACCAR) | Lo que **dice el sistema**: `CODIGO, DESCRIPCION, SERIE_LOTE, ALMACEN, EXISTENCIA` | Se ejecuta completo; si una clave aparece repetida con existencias distintas se queda con la **mayor** y se marca como inconsistente |
| **`dbo.fn_stock_articulo`** | El **stock al inicio del día en que se contó** (base para la diferencia) | Se consulta por cada clave que tiene fecha de captura y almacén mapeable |

**Clave de cruce:** `Codigo + Serie/Lote + Almacen`, con normalización (mayúsculas,
espacios colapsados, ceros a la izquierda de la serie, `0001 ↔ ALMACEN PRINCIPAL`).

---

## 2. Cómo se calcula la Diferencia

### Paso 1 — Agrupar los conteos

Los registros del CSV se agrupan por la clave de cruce y se suman:

* **`Conteo Base`** = la columna `Conteo Base` del CSV; si no viene, se calcula
  `Conteo × Und x Present`.
  > ⚠️ Se compara **`Conteo Base`**, nunca `Conteo`: `EXISTENCIA` está en unidades y
  > `Conteo` en la presentación (cajas/unidades). En datos reales, de las claves
  > capturadas en `CAJA`, 84 coinciden con `Conteo Base` y solo 7 con `Conteo`.
* Varias **ubicaciones** con la misma clave → se **suman** (se anota en `Observacion`).
* Varios **barridos** con la misma clave → también se suman.
* **Fecha de corte** = la fecha **más temprana** del grupo.

### Paso 2 — Stock a la fecha del conteo

`Stock a fecha` = stock del sistema **al inicio del día de la captura**, calculado
por `dbo.fn_stock_articulo` (reconstrucción hacia atrás: stock actual − movimientos
posteriores al corte). La fecha de corte es el **inicio** del día, así que los
movimientos de ese día ya se descuentan.

Se consulta **una vez por cada** `(Codigo, Almacen, Serie, fecha)` distinto.

### Paso 3 — La diferencia

```
Diferencia = Conteo Base − Stock a fecha
```

| Resultado | Significado |
|---|---|
| `0` (verde) | Cuadró el día de la captura |
| **positivo** | Se contó **de más** (hay más unidades en campo que en el sistema) |
| **negativo** | Se contó **de menos** |

`Mov. posterior` (unidades que el sistema movió **después** del conteo) ayuda a
explicar por qué hoy el número dista del de la fecha del conteo; se anota en
`Observacion` cuando cambia el estado entre hoy y la fecha del conteo.

### Qué se compara y qué no

* **Sí:** `Conteo Base` contra `Stock a fecha`.
* **No:** `EXISTENCIA` actual. **No entra en ningún cálculo** y solo se muestra en
  la hoja `SIN_CONTEO` (artículos con stock pendiente de regularizar).

### Cuándo la diferencia NO se puede calcular

| Caso | Qué queda en el reporte |
|---|---|
| `SIN_CONTEO` (no se contó) | `Stock a fecha` y `Diferencia` **vacías**; sí muestra `Existencia` |
| `SIN_SISTEMA` (la clave no está en el sistema) | `Diferencia` **vacía**; `Stock a fecha` = **total del artículo en el almacén** (se avisa en `Observacion`). La comparación real está en `SIN_SISTEMA_SIN_ALMACEN` |
| Almacén vacío que no se pudo resolver (`SIN_ALMACEN`) | Ambas vacías |
| Almacén sin mapear / código de más de 30 caracteres | Se omite el cálculo y se conserva la diferencia **contra la existencia actual**; el `RESUMEN` lo indica |

---

## 3. Estados: criterio de asignación

Se evalúan **en este orden** (el primero que aplica gana):

| Estado | Criterio | Qué revisar |
|---|---|---|
| `REVISAR_DUPLICADO` | Hay **dos o más registros en la misma ubicación** para la misma clave: posible doble captura. **Pasa por encima** de `IGUAL`/`DIFERENCIA` y no se recalcula después | Revisar a mano; `Observacion` indica la ubicación repetida |
| `SIN_ALMACEN` | La clave **no está en el sistema** y el conteo venía **sin almacén**, sin que hubiera un único candidato por `Codigo + Serie` | Asignar el almacén al conteo |
| `SIN_SISTEMA` | Se contó algo que **el sistema no lista** con ese almacén/serie | Ver hoja `SIN_SISTEMA_SIN_ALMACEN` |
| `IGUAL` | La clave está en el sistema y `Conteo Base − Stock a fecha = 0` | — |
| `DIFERENCIA` | La clave está en el sistema y la diferencia **no** es 0 | Hoja `DIFERENCIAS` |
| `SIN_CONTEO` | El sistema la lista y **todavía no tiene conteo** capturado | Hoja `SIN_CONTEO` |

Notas:

* `IGUAL` / `DIFERENCIA` se calculan **contra el `Stock a fecha`**; si no hay
  conexión a SQL Server, se calculan contra la existencia actual y el `RESUMEN` lo
  indica.
* **Almacén vacío con un único candidato** por `Codigo + Serie`: se cruza igual y se
  anota `Almacen vacio en el conteo; cruzado por Codigo + Serie`.
* **Una clave del sistema cruzada dos veces** (p. ej. un conteo sin almacén + el
  conteo con el almacén real): ambas filas se anotan
  `Clave del sistema compartida con otro conteo (N cruces)` para revisión manual.
* El **color** de la columna `Estado` identifica el estado en todas las hojas de
  detalle.

---

## 4. Columnas de las hojas de detalle

Aplica a `DIFERENCIAS`, `SIN_SISTEMA`, `SIN_CONTEO` y `TODO`:

| Columna | De dónde sale / criterio |
|---|---|
| `Codigo`, `Descripcion`, `Marca` | Del CSV de conteos. En `SIN_CONTEO` vienen del sistema: `Descripcion` la recupera el reporte (columna `DESCRIPCION` del SP; si el volcado del exec es viejo, desde la maestra `AL0007ARTI` y en último caso desde el CSV). `Marca` no la trae el sistema: se completa con la marca capturada para ese código en otra serie/almacén |
| `Serie/Lote` | Del CSV; `-` cuando el artículo no maneja serie/lote |
| `Almacen` | Del CSV, normalizado a descripción; `(vacio)` si no venía |
| `Presentacion` | Presentaciones del grupo unidas con ` / ` |
| `Und x Present` | Primer factor `unidades_por_presentacion` del grupo; vacío si no hay |
| `Conteo` | **Suma** de lo capturado **en la presentación** (ej. 23 cajas). *No se compara contra nada* |
| `Conteo Base` | **Suma** de lo capturado **en unidades** (23 cajas × 72 = 1,650). Es lo que se compara |
| `Existencia` | **Solo en `SIN_CONTEO`**: stock actual del sistema, pendiente de regularizar |
| `Stock a fecha` | Ver §2; vacío cuando no se pudo calcular |
| `Diferencia` | `Conteo Base − Stock a fecha`; vacío en `SIN_SISTEMA`, `SIN_CONTEO`, `SIN_ALMACEN` |
| `Mov. posterior` | Unidades que el sistema movió **después** de la fecha del conteo (entran +, salen −) |
| `Fecha conteo` | Fecha **más temprana** del grupo (`AAAA-MM-DD`); es el corte usado |
| `Estado` | Ver §3 |
| `Observacion` | Notas automáticas del cruce (duplicados, ubicaciones sumadas, movimientos posteriores, claves compartidas) |
| `Ubicaciones` | Hasta 4 ubicaciones, luego `(+N)` |
| `Inventariadores` | Hasta 2 nombres, luego `(+N)` |
| `Filas conteo` | Cuántos registros del CSV se agruparon en esta fila |

---

## 5. Cada hoja del reporte

### `RESUMEN`

Metadatos de la corrida (fecha, archivo, origen del sistema, barridos) y el
conteo por estado con la **suma de diferencias**.

* `Base de la diferencia` → dice si se usó `Stock a fecha` o la existencia actual.
* `Filas con stock a fecha` / `Filas sin stock a fecha` → cuántas filas pudieron
  calcularse (las que no, quedan contra la existencia actual).
* `Filas en TODO (solo con Conteo Base)` → `N de M` filas del cruce.
* La **suma de diferencias** solo se muestra en la fila `DIFERENCIA`.

### `TOTALES`

Dos tablas apiladas con el **mismo conjunto de columnas**:

`Grupo` · `Filas` · `Conteo Base` · `Stock a fecha` · `Diferencia` ·
`Filas con ambos` · `Sin sistema` · `Sin conteo` · fila `TOTAL`

| Columna | Criterio |
|---|---|
| `Filas` | Cuántas filas del cruce hay en el grupo |
| `Conteo Base` | Suma de las filas **comparables** del grupo (las que tienen `Diferencia`) |
| `Stock a fecha` | Suma del stock calculado **solo sobre esas mismas filas** |
| `Diferencia` | Suma de (`Conteo Base − Stock a fecha`) fila por fila → como base y stock salen de las mismas filas, **`Conteo Base − Stock a fecha` CIERRA con la `Diferencia`**. `Filas con ambos` dice sobre cuántas filas |
| `Sin sistema` / `Sin conteo` | Cuántas filas del grupo tienen ese estado |

Los `SIN_SISTEMA` y los `SIN_ALMACEN` **quedan fuera** de `Conteo Base` y
`Stock a fecha`: el stock de un `SIN_SISTEMA` es el *total del artículo en el
almacén*, que se repetiría una vez por clave contada. Siguen visibles en sus
hojas, en `SIN_SISTEMA_SIN_ALMACEN` y contados en la columna `Sin sistema`.

**Tabla 1 — por serie/lote** (empieza en la columna A):

* Columnas **`Codigo` y `Descripcion` primero** (A y B), luego el resto.
* **Agrupación por `Serie/Lote`**; se **excluyen las filas sin serie (`-`)**, que son
  conteos sin lote.
* Orden: por magnitud de la diferencia (`|Diferencia|` descendente).
* Si un grupo no tiene ninguna fila comparable, `Conteo Base`, `Stock a fecha` y
  `Diferencia` quedan **vacías** (no un cero engañoso), pero la fila se lista
  igual (con `Filas`, `Sin sistema` y `Sin conteo`).

**Tabla 2 — por almacén** (empieza en la **columna C**, para que su `Grupo` quede
alineado con el de la tabla anterior):

* **Agrupación por `Almacen`**, sin excluir nada.
* Mismas columnas y mismo orden.

La fila `TOTAL` (resaltada en azul claro) suma cada columna; en `Diferencia` y
`Stock a fecha` suma solo lo que tiene valor.

### `POR_CODIGO`

Gran total **por código de producto** (todos los almacenes y series juntos).

| Columna | Criterio |
|---|---|
| `Codigo` / `Descripcion` | El código agrupado y su primera descripción |
| `Filas` | Cuántas filas del cruce tiene ese código |
| `Conteo Base` | Suma de las filas **comparables** (las que tienen `Diferencia`) |
| `Stock a fecha` | Suma del stock calculado **solo sobre esas mismas filas** |
| `Diferencia` | Suma de la diferencia de cada fila (al día de su propia captura) → `Conteo Base − Stock a fecha` **cierra** con ella |
| `Filas con ambos` | Sobre cuántas filas se calculó |

* **Solo entran los artículos con `Conteo Base > 0`** (los que no se contaron no
  aportan a la diferencia). La base que se filtra es **toda** la capturada; los
  `SIN_SISTEMA` y `SIN_ALMACEN` no aportan base ni stock (ver §5 `TOTALES`).
* Si un código no tiene ninguna fila comparable, `Conteo Base`, `Stock a fecha` y
  `Diferencia` quedan **vacías** (el código se lista igual).
* Orden: por magnitud de la diferencia; `Diferencia` en **verde** cuando es 0 y
  **roja** cuando no; fila `TOTAL` resaltada.

### `DIFERENCIAS`

Filas con estado `DIFERENCIA` + `REVISAR_DUPLICADO` + `SIN_ALMACEN`, de **mayor a
menor diferencia** (por valor absoluto). Columnas = tabla §4.

* Los `REVISAR_DUPLICADO` llevan `Diferencia` calculada, pero el valor hay que
  **validarlo a mano** antes de actuar.
* Los `SIN_ALMACEN` tienen `Diferencia` vacía (no se pudo consultar sin almacén).

### `SIN_SISTEMA`

Filas con estado `SIN_SISTEMA`, ordenadas por código. Columnas = tabla §4.

* `Diferencia` **vacía**: la clave no está en el sistema, no hay contra qué comparar.
* `Stock a fecha` = **total del artículo en ese almacén** (no de esa serie), con la
  nota correspondiente en `Observacion`.
* La comparación real —cuando el artículo sí está en otro almacén— está en
  `SIN_SISTEMA_SIN_ALMACEN`.

### `SIN_CONTEO`

Filas con estado `SIN_CONTEO` (en el sistema, sin captura), ordenadas por código.

* **Única hoja con la columna `Existencia`**: es el stock actual que queda por
  regularizar.
* `Conteo`, `Conteo Base`, `Fecha conteo`, `Stock a fecha` y `Diferencia` quedan
  **vacías** (no hay captura).
* `Descripcion` se recupera del sistema (columna `DESCRIPCION` del SP; con
  volcados viejos del exec, de la maestra `AL0007ARTI`). `Marca` no la trae el
  sistema: se toma de la marca capturada para ese código en otra serie/almacén;
  si el código no aparece en ninguna parte, queda vacía (dato inexistente, no
  se inventa).

### `TODO`

El cruce completo, **solo con las filas que tienen `Conteo Base`** (los
`SIN_CONTEO` se quedan en su hoja).

* Incluye `IGUAL`, `DIFERENCIA`, `REVISAR_DUPLICADO`, `SIN_SISTEMA` y
  `SIN_ALMACEN` que tengan conteo.
* Orden: por estado (siguiendo el orden de §3) y luego por código.
* Sirve para filtrar/ordenar a gusto (tiene autofiltro y panel congelado).

### `SIN_SISTEMA_SIN_ALMACEN`

Re-chequeo de **todos** los `SIN_SISTEMA`, cruzados **por `Codigo + Serie/Lote`
ignorando el almacén**.

| Columna | Criterio |
|---|---|
| `Almacen (conteo)` | El almacén que trajo el conteo (puede no existir en el sistema) |
| `Existe en sistema` | `Si` (verde) si el código+serie está en otro almacén; `No` (amarillo) si tampoco |
| `Almacen(es) del sistema` | Dónde lo tiene el sistema |
| `Stock a fecha` | Stock al inicio del día del conteo **sumado en todos esos almacenes** |
| `Diferencia` | `Conteo Base − Stock a fecha` (solo si el sistema lo tiene y había fecha) |
| `Observacion` | `El sistema lo tiene en: …` o `Tampoco aparece en el sistema ignorando el almacen` |

* Orden: primero `Existe en sistema = Si`, luego por magnitud de la diferencia.
* Sirve para separar **"de verdad no existe"** de **"está en el almacén equivocado"**.

### `CSV`, `CSV_CON_STOCK`, `CSV_POR_ALMACEN`, `CSV_POR_CODIGO`

Volcado del CSV de conteos (`utiles/conteos.csv`) con la misma lógica de stock
(`dbo.fn_stock_articulo` por `Codigo + Serie/Lote + Almacén + fecha` de la fila).

| Hoja | Qué muestra |
|---|---|
| `CSV` | Las filas del CSV **tal cual salen de la app**, sin agrupar (las 16 columnas originales) |
| `CSV_CON_STOCK` | Lo mismo + `Stock a fecha` **solo en la primera fila de cada `Codigo + Serie/Lote`**: si la clave está repetida, el resto queda vacío para no sumar dos veces el mismo número |
| `CSV_POR_ALMACEN` | Una fila por almacén: filas, códigos, `Conteo`, `Conteo Base`, `Stock a fecha`, **fecha más antigua** y **ubicaciones concatenadas** (+N cuando hay más de 4) |
| `CSV_POR_CODIGO` | Una fila por código: filas, `Conteo`, `Conteo Base`, `Stock a fecha`, **fecha más antigua**, **series/lotes concatenados** y almacenes |

Reglas de `Stock a fecha` en estas hojas:

* En `CSV_CON_STOCK` el valor es el de **esa fila** (clave completa), incluidos
  los `SIN_SISTEMA`, que traen el total del artículo en el almacén (igual que en
  la hoja `SIN_SISTEMA`).
* En `CSV_POR_ALMACEN` suma el stock de cada `Codigo + Serie/Lote` del almacén
  **deduplicado** (cada par una sola vez, con la fecha de su primera captura) y
  **solo de las claves que el sistema conoce**: las `SIN_SISTEMA` quedan fuera
  porque su valor repetiría el total del artículo.
* En `CSV_POR_CODIGO` suma el stock de cada `Serie/Lote` del código
  **deduplicado por serie** (solo la primera aparición, con su fecha) y también
  **solo de las claves en el sistema**.
* Filas sin valor: almacén sin mapear, fecha faltante o código de más de 30
  caracteres.
* Son **volcados estáticos** (sin fórmulas): las columnas numéricas se pueden
  sumar/filtrar en Excel, pero no se recalculan al editar.

---

## 6. Fórmulas de Excel: qué se recalcula solo

El reporte no es una foto fija: las celdas de **Diferencia**, **Estado**,
**TOTALES**, **POR_CODIGO** y **RESUMEN** son **fórmulas de Excel**, así que si
corregís a mano la columna `Stock a fecha` (o `Conteo Base`) todo el libro se
recalcula solo. Se usa **Excel 2019** como mínimo: solo `IF`, `AND`, `ABS`,
`ISNUMBER`, `COUNTIFS`, `SUMIFS` y `SUMPRODUCT` — nada de `XLOOKUP`, `FILTER`
ni funciones de Office 365.

| Hoja | Qué es fórmula | Qué se recalcula |
|---|---|---|
| `DIFERENCIAS`, `SIN_SISTEMA`, `SIN_CONTEO`, `TODO`, `SIN_SISTEMA_SIN_ALMACEN` | `Diferencia` y `Estado` | `Diferencia = Conteo Base − Stock a fecha`; `Estado` pasa de `IGUAL` a `DIFERENCIA` y viceversa |
| `RESUMEN` | Conteo por estado y suma de diferencias | Los 6 estados y la suma de la fila `DIFERENCIA` |
| `TOTALES` | Las 7 columnas numéricas de cada tabla (y su fila `TOTAL`) | Sumas por serie/lote y por almacén |
| `POR_CODIGO` | Las 7 columnas numéricas (y su fila `TOTAL`) | Sumas por código de producto |
| `CSV`, `CSV_CON_STOCK`, `CSV_POR_ALMACEN`, `CSV_POR_CODIGO` | Nada: son volcados estáticos | — |
| Cómo se generó | — | Todo lo demás (cruce, `Observacion`, orden, colores de fila) lo escribe Python y **no** se recalcula |

Detalle de las fórmulas:

* **`Diferencia`** = `SI(ES.NUMERO(Stock); Base − Stock; <valor calculado por Python>)`.
  Cuando la fila no tiene los dos datos, la fórmula devuelve el valor estático que
  escribió Python (vacío en `SIN_CONTEO`, `SIN_ALMACEN`, `SIN_SISTEMA`).
* **`Estado`** = solo cambia entre `IGUAL` y `DIFERENCIA`
  (`SI(Y(ES.NUMERO(Base); ES.NUMERO(Stock)); SI(ABS(Dif)<0,000001;"IGUAL";
  "DIFERENCIA"); <estado de Python>)`). `REVISAR_DUPLICADO`, `SIN_SISTEMA`,
  `SIN_CONTEO` y `SIN_ALMACEN` **no se tocan**: son decisiones de Python que una
  corrección de stock no cambia.
* **`RESUMEN`** = `COUNTIFS`/`SUMIFS` por estado sobre `TODO` y `SIN_CONTEO`.
* **`TOTALES` y `POR_CODIGO`** = `SUMPRODUCT` con igualdad de texto. No se usa
  `SUMIFS`/`COUNTIFS` acá porque **Excel convierte el criterio a número si parece
  serlo**: el criterio `100148` también contaría `100148.` y `0981E-00` se
  leería como `981` (verificado en Excel 2019), mientras que Python agrupa
  texto con texto. `SUMPRODUCT` con **dos argumentos** toma las celdas de texto
  como `0` en vez de devolver `#¡VALOR!`.
* La fila `TOTAL` es `=SUMA(<la columna de arriba>)`: no se incluye a sí misma.
* El archivo se guarda con `fullCalcOnLoad`, así que **Excel recalcula al abrirlo**
  (tarda ~10 s la primera vez; una edición posterior tarda ~4-5 s).

Reglas para no romper las fórmulas:

* **No agregar ni borrar filas** en las hojas de detalle: los rangos van de la
  fila 2 a la última fila que tenía el reporte. Filtrar, ordenar o editar celdas
  está bien.
* **`SIN_SISTEMA_SIN_ALMACEN`** y las columnas `Observacion`, `Ubicaciones`,
  `Inventariadores`, `Fecha conteo`, `Mov. posterior` son **estáticas**: si
  cambiás datos de origen hay que **regenerar el reporte** (§9), lo que
  descarta las correcciones manuales de `Stock a fecha`.

---

## 7. Resumen de criterios de exclusión

| Qué | Dónde | Criterio |
|---|---|---|
| Filas sin serie (`-`) | `TOTALES` (tabla por serie/lote) | Excluidas: son conteos sin lote |
| Artículos sin `Conteo Base` | `POR_CODIGO` | Excluidos: no aportan a la diferencia |
| `SIN_SISTEMA` y `SIN_ALMACEN` | `TOTALES`, `POR_CODIGO` y `CSV_POR_*` (`Stock a fecha`) | Excluidos de `Conteo Base`/`Stock a fecha` de los agregados: su stock es el total del artículo en el almacén y se repetiría. Siguen en sus hojas y en la columna `Sin sistema` |
| `SIN_CONTEO` | `TODO` | Excluidos: se quedan en su hoja |
| `EXISTENCIA` | Todas las hojas | Excluida de todo cálculo; **solo** se muestra en `SIN_CONTEO` |
| Códigos de más de 30 caracteres | Cálculo de `Stock a fecha` | Se omiten (límite de `dbo.fn_stock_articulo`, `VARCHAR(30)`; el máximo real en el sistema es 19) y se avisa en el log |
| Almacén sin mapear / vacío | Cálculo de `Stock a fecha` | Se omite; la diferencia queda contra la existencia actual y el `RESUMEN` lo indica |

---

## 8. Ejemplo de lectura (reporte del 2026-12-09)

| Concepto | Valor |
|---|---|
| Filas de conteo → claves de conteo | 2,355 → 2,035 |
| Claves de sistema | 3,998 |
| Filas con `Stock a fecha` calculado | 1,930 (+247 en `SIN_SISTEMA_SIN_ALMACEN`) |
| Filas sin `Stock a fecha` | 105 (almacén sin mapear/vacío o código > 30) |
| Estados | `IGUAL` 597 · `DIFERENCIA` 340 (suma 91,511) · `REVISAR_DUPLICADO` 121 · `SIN_SISTEMA` 960 · `SIN_CONTEO` 2,945 · `SIN_ALMACEN` 17 |
| Filas en `TODO` | 2,035 de 4,980 |

**Cómo leer una fila de `DIFERENCIAS`:**

```
AT-200-SLFB · ALMACEN PRINCIPAL · UNIDAD · Fecha conteo 2026-12-07
Conteo 18,000  |  Conteo Base 18,000  |  Stock a fecha 9  |  Diferencia +17,991
→ El día 7 de diciembre el sistema tenía 9 unidades y en campo se contaron 18,000:
  faltan 17,991 unidades por justificar.  Se contó en 2 ubicaciones (2-2-A, 2-2-B).
```

---

## 9. Regenerar el reporte

```powershell
python utiles\diferencias.py utiles\conteos.csv -o utiles\reporte_diferencias.xlsx
```

O desde `utiles\dist\InventarioApp.exe` → pestaña **Diferencias**.

Documentación de instalación, comandos y casos especiales:
[`utiles/LEEME_diferencias.md`](../utiles/LEEME_diferencias.md).
