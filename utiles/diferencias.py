#!/usr/bin/env python3
"""
Post-proceso de diferencias: conteos capturados en campo vs existencias del sistema.

Cruza el CSV exportado desde la app (contenidos capturados por los inventariadores)
contra la existencia que devuelve el sistema de almacen (EXEC QINVENTARIO_MINIMO)
y genera un reporte Excel con las categorias de diferencias.

Uso:
  python utiles/diferencias.py                         -> ventana grafica (tkinter)
  python utiles/diferencias.py conteos.csv             -> linea de comandos
  python utiles/diferencias.py conteos.csv --sistema QINVENTARIO_MINIMO.csv
  python utiles/diferencias.py conteos.csv --sp QINVENTARIO_MINIMO --server SERVIDOR\\INSTANCIA
  python utiles/diferencias.py conteos.csv --barrido "INVENTARIO DICIEMBRE 2026"

Las credenciales se leen de utiles/.env (ver utiles/.env.example).
Los argumentos de linea de comandos tienen prioridad sobre .env.

Requisitos:
  pip install pyodbc openpyxl
  ODBC Driver 17 for SQL Server (solo si se consulta SQL Server)
"""

import argparse
import csv
import os
import re
import sys
from datetime import datetime

try:
    import pyodbc
except ImportError:
    pyodbc = None

try:
    from openpyxl import Workbook
    from openpyxl.formatting.rule import CellIsRule, FormulaRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    Workbook = None

# En el .exe empaquetado (PyInstaller) los archivos se extraen a una carpeta
# temporal; la busqueda de .env se hace junto al ejecutable.
if getattr(sys, "frozen", False):
    AQUI = os.path.dirname(sys.executable)
else:
    AQUI = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# Configuracion por defecto (se sobrescribe con .env y con la linea de comandos)
# ---------------------------------------------------------------------------
DEFAULTS = {
    "SQL_DRIVER": "{ODBC Driver 17 for SQL Server}",
    "SQL_SERVER": "",
    "SQL_DATABASE": "",
    "SQL_AUTH": "windows",      # windows | sql
    "SQL_USER": "",
    "SQL_PASSWORD": "",
    "SQL_SP": "QINVENTARIO_MINIMO",
    "SQL_TIMEOUT": "60",
}

# Maestra ALMACEN (id -> descripcion). Se usa solo para igualar el formato entre
# el CSV de conteos (trae la descripcion) y el sistema (puede traer el codigo).
ALMACENES = {
    "0001": "ALMACEN PRINCIPAL",
    "0002": "MERCADERIA SEPARADA",
    "0003": "MERCADERIA EN DEMOSTRACION",
    "0004": "ALMACEN CONTRAMUESTRA",
    "0005": "ALMACEN COLOPLAST",
    "0007": "MERCADERIA VENCIDO Y/O DETER",
    "0010": "ALMACEN CUARENTENA",
    "0015": "ALMACEN CALLAO",
    "0016": "ALMACEN MAXIMO ABRIL",
    "0017": "ALMACEN SERVICIO TECNICO",
    "0018": "ALMACEN ACTIVO FIJO",
    "0020": "ALMACEN DIFERENCIAS INVENTARIO",
}

ESTADOS = [
    "IGUAL",
    "DIFERENCIA",
    "REVISAR_DUPLICADO",
    "SIN_SISTEMA",
    "SIN_CONTEO",
    "SIN_ALMACEN",
]

COLORES = {
    "IGUAL": ("C6EFCE", "006100"),
    "DIFERENCIA": ("FFC7CE", "9C0006"),
    "REVISAR_DUPLICADO": ("FFE699", "974706"),
    "SIN_SISTEMA": ("FFEB9C", "9C6500"),
    "SIN_CONTEO": ("DDEBF7", "1F4E79"),
    "SIN_ALMACEN": ("FCE4D6", "833C0C"),
}

CAMPOS = [
    ("codigo", "Codigo"),
    ("descripcion", "Descripcion"),
    ("marca", "Marca"),
    ("serie", "Serie/Lote"),
    ("almacen", "Almacen"),
    ("presentacion", "Presentacion"),
    ("factor", "Und x Present"),
    ("conteo", "Conteo"),
    ("base", "Conteo Base"),
    ("stock_fecha", "Stock a fecha"),
    ("diferencia", "Diferencia"),
    ("mov_post", "Mov. posterior"),
    ("fecha", "Fecha conteo"),
    ("estado", "Estado"),
    ("observacion", "Observacion"),
    ("ubicaciones", "Ubicaciones"),
    ("inventariadores", "Inventariadores"),
    ("filas", "Filas conteo"),
]

# La existencia actual ya no aporta al analisis: la unica hoja que la
# conserva es SIN_CONTEO (articulos con stock pendiente de regularizar).
_i_base = [i for i, (c, _) in enumerate(CAMPOS) if c == "base"][0]
CAMPOS_SIN_CONTEO = (CAMPOS[:_i_base + 1]
                     + [("existencia", "Existencia")]
                     + CAMPOS[_i_base + 1:])


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def cargar_env(ruta):
    """Lee un .env sencillo (KEY=VALUE, # comentarios) sin dependencias."""
    config = {}
    if not os.path.exists(ruta):
        return config
    with open(ruta, "r", encoding="utf-8-sig") as f:
        for linea in f:
            linea = linea.strip()
            if not linea or linea.startswith("#") or "=" not in linea:
                continue
            clave, valor = linea.split("=", 1)
            valor = valor.strip()
            if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in ("'", '"'):
                valor = valor[1:-1]
            config[clave.strip()] = valor
    return config


def sin_acentos(texto):
    import unicodedata
    return "".join(
        c for c in unicodedata.normalize("NFD", str(texto))
        if unicodedata.category(c) != "Mn"
    )


def norm_texto(valor):
    """Mayusculas + espacios colapsados (los nombres de almacen traen dobles espacios)."""
    if valor is None:
        return ""
    return re.sub(r"\s+", " ", str(valor)).strip().upper()


def norm_serie(valor):
    """Serie/lote comparable: '-' cuando no hay y sin ceros a la izquierda."""
    t = norm_texto(valor)
    if t in ("", "-", "NONE", "NULL"):
        return "-"
    t = t.lstrip("0")
    return t or "0"


# Descripcion normalizada -> descripcion canonica de ALMACENES, para igualar
# variantes como "MERCADERIA VENCIDO Y/O DETER." (maestra) vs "...DETER" (CSV).
_ALM_DESC = {norm_texto(v): v for v in ALMACENES.values()}


def norm_almacen(valor):
    """Iguala almacen: acepta codigo (0001) o descripcion (ALMACEN PRINCIPAL)."""
    t = norm_texto(valor)
    if t in ("", "NONE", "NULL"):
        return ""
    if t in ALMACENES:                     # codigo -> descripcion canonica
        return ALMACENES[t]
    if t in _ALM_DESC:                     # descripcion ya canonica
        return _ALM_DESC[t]
    if t.rstrip(".") in _ALM_DESC:         # "...DETER." -> "...DETER"
        return _ALM_DESC[t.rstrip(".")]
    return t


def parse_numero(valor):
    """
    Convierte EXISTENCIA/Conteo a numero.

    El sistema devuelve la existencia como DECIMAL(18,3): '19.000' significa 19
    (verificado con el codigo 00205-00 / serie 0426045 -> existencia 19).
    Por eso el punto SIEMPRE es separador decimal salvo que haya coma.
    """
    if valor is None:
        return 0.0
    s = str(valor).replace("\u00a0", "").replace(" ", "").strip()
    if s in ("", "-", "None", "null", "NULL"):
        return 0.0
    negativo = s.startswith("-")
    s = s.lstrip("+-")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        partes = s.split(",")
        if len(partes) == 2 and len(partes[1]) in (1, 2):
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    try:
        numero = float(s)
    except ValueError:
        return 0.0
    return -numero if negativo else numero


def num_bonito(valor):
    """Entero sin decimales cuando es exacto, si no dos decimales."""
    if valor is None:
        return ""
    if abs(valor - round(valor)) < 1e-9:
        return int(round(valor))
    return round(valor, 2)


def fecha_a_aammdd(valor):
    """
    Fecha del CSV de conteos a 'AAAAMMDD' para dbo.fn_stock_articulo.

    Acepta ISO ('2026-12-02T15:53:47.939343+00:00') y dd/mm/aaaa.  Las
    capturas van de 13:00 a 22:00 UTC (08:00 a 17:00 en Lima), asi que la
    fecha UTC es la misma que la fecha local.
    """
    t = (valor or "").strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        return "{:0>4}{:0>2}{:0>2}".format(
            int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})", t)
    if m:
        return "{:0>4}{:0>2}{:0>2}".format(
            int(m.group(3)), int(m.group(2)), int(m.group(1)))
    return ""


def clave(codigo, serie, almacen):
    return "{}|{}|{}".format(norm_texto(codigo), norm_serie(serie), norm_almacen(almacen))


def _conexion(config):
    """Conexion pyodbc a SQL Server a partir de la config (.env / CLI)."""
    partes = [
        "DRIVER={}".format(config["SQL_DRIVER"]),
        "SERVER={}".format(config["SQL_SERVER"]),
        "DATABASE={}".format(config["SQL_DATABASE"]),
        "TIMEOUT={}".format(config["SQL_TIMEOUT"]),
    ]
    if config["SQL_AUTH"].lower() == "sql":
        partes.append("UID={}".format(config["SQL_USER"]))
        partes.append("PWD={}".format(config["SQL_PASSWORD"]))
    else:
        partes.append("Trusted_Connection=yes")
    return pyodbc.connect(";".join(partes))


def ejecutar_sp(config, log=print):
    """Ejecuta el SP en SQL Server y devuelve filas como dict."""
    if pyodbc is None:
        sys.exit(
            "Error: pyodbc no esta instalado.\n"
            "  Ejecuta: pip install pyodbc\n"
            "  Tambien necesitas ODBC Driver 17 for SQL Server\n"
            "  (o usa --sistema archivo.csv para trabajar sin conexion)"
        )

    sp = config["SQL_SP"].strip()
    if not re.match(r"^[A-Za-z0-9_$.]+$", sp):
        sys.exit("Nombre de SP invalido: {!r}".format(sp))

    log("Conectando a {} / {} ...".format(config["SQL_SERVER"], config["SQL_DATABASE"]))
    try:
        conn = _conexion(config)
    except pyodbc.Error as e:
        sys.exit(
            "Error de conexion SQL Server:\n  {}\n\n"
            "Verifica:\n"
            "  1. ODBC Driver 17 esta instalado\n"
            "  2. El servidor y instancia son correctos\n"
            "  3. Estas en la red local (LAN)\n"
            "  4. Tienes permisos de acceso\n"
            "  (o usa --sistema archivo.csv)".format(e)
        )

    log("Ejecutando EXEC {} ...".format(sp))
    try:
        cursor = conn.cursor()
        cursor.execute("EXEC {}".format(sp))
        columnas = [d[0] for d in cursor.description]
        filas = [dict(zip(columnas, fila)) for fila in cursor.fetchall()]
    except pyodbc.Error as e:
        conn.close()
        sys.exit("Error al ejecutar EXEC {}:\n  {}".format(sp, e))
    conn.close()
    log("Registros del sistema: {}".format(len(filas)))
    return filas


def consultar_descripciones(config, log=print):
    """
    Descripciones de la maestra de articulos (AL0007ARTI), solo lectura.

    Devuelve {codigo_normalizado: descripcion}.  El exec del sistema no trae
    descripcion, por lo que las filas SIN_CONTEO salen sin ella; con esta
    consulta se recuperan (100% de los codigos del sistema, verificado).

    Si no hay conexion o la tabla no existe devuelve {} (no corta el reporte).
    """
    if (pyodbc is None or not config.get("SQL_SERVER")
            or not config.get("SQL_DATABASE")):
        return {}
    try:
        conn = _conexion(config)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT RTRIM(AR_CCODIGO), RTRIM(AR_CDESCRI) FROM AL0007ARTI")
        mapa = {}
        for codigo, descri in cursor.fetchall():
            k = norm_texto(codigo)
            if k and descri and k not in mapa:
                mapa[k] = descri.strip()
        conn.close()
        return mapa
    except pyodbc.Error as e:
        log("Sin descripcion de AL0007ARTI ({}): las filas SIN_CONTEO quedan "
            "sin descripcion.".format(e))
        return {}


def completar_descripciones(resultados, filas_conteo, config, log=print):
    """
    Rellena 'descripcion' (y 'marca') de las filas que salen vacias, sobre
    todo SIN_CONTEO: el exec del sistema no trae esas columnas.

    Orden: primero la maestra AL0007ARTI (descripcion del sistema) y, para lo
    que falte, lo capturado en el CSV de conteos (descripcion y marca que
    registro el inventariador para ese codigo en otra serie/almacen).

    Devuelve (con_maestra, con_conteo, sin_descripcion).
    """
    mapa_conteo = {}
    for f in filas_conteo:
        k = norm_texto(f.get("codigo"))
        if not k or k in mapa_conteo:
            continue
        mapa_conteo[k] = ((f.get("descripcion") or "").strip(),
                          (f.get("marca") or "").strip())

    mapa_arti = consultar_descripciones(config, log=log)

    maestra = conteo = sin = 0
    for r in resultados:
        if not r.get("descripcion"):
            k = norm_texto(r.get("codigo"))
            descri_arti = mapa_arti.get(k)
            descri_csv, marca_csv = mapa_conteo.get(k, ("", ""))
            if descri_arti:
                r["descripcion"] = descri_arti
                maestra += 1
            elif descri_csv:
                r["descripcion"] = descri_csv
                conteo += 1
            else:
                sin += 1
        if not r.get("marca"):
            k = norm_texto(r.get("codigo"))
            marca_csv = mapa_conteo.get(k, ("", ""))[1]
            if marca_csv:
                r["marca"] = marca_csv

    log("Descripciones completadas: {} de AL0007ARTI, {} del CSV de conteos; "
        "{} fila(s) sin descripcion.".format(maestra, conteo, sin))
    return maestra, conteo, sin


def leer_sistema_csv(ruta, log=print):
    """Lee un volcado manual del exec con columnas CODIGO,SERIE_LOTE,ALMACEN,EXISTENCIA."""
    with open(ruta, "r", encoding="utf-8-sig", newline="") as f:
        lector = csv.DictReader(f)
        if not lector.fieldnames:
            sys.exit("El archivo de sistema esta vacio: {}".format(ruta))
        mapa = {sin_acentos(h).strip().lower(): h for h in lector.fieldnames if h}
        requeridas = ["codigo", "serie_lote", "almacen", "existencia"]
        faltan = [c for c in requeridas if c not in mapa]
        if faltan:
            sys.exit(
                "El archivo de sistema no tiene las columnas {}.\n"
                "Encontradas: {}".format(faltan, list(lector.fieldnames))
            )
        filas = []
        for fila in lector:
            filas.append({
                "CODIGO": fila[mapa["codigo"]],
                "SERIE_LOTE": fila[mapa["serie_lote"]],
                "ALMACEN": fila[mapa["almacen"]],
                "EXISTENCIA": fila[mapa["existencia"]],
            })
    log("Registros del sistema (archivo): {}".format(len(filas)))
    return filas


# ---------------------------------------------------------------------------
# Lectura del CSV de conteos exportado desde la app
# ---------------------------------------------------------------------------
COLS_CONTEO = {
    "barrido": "barrido",
    "codigo": "codigo",
    "descripcion": "descripcion",
    "ubicacion": "ubicacion",
    "conteo": "conteo",
    "presentacion": "presentacion",
    "almacen": "almacen",
    "marca": "marca",
    "estado": "estado_articulo",
    "unidades x presentacion": "factor",
    "conteo base": "base",
    "serie/lote": "serie",
    "vencimiento": "vcto",
    "observacion": "observacion",
    "inventariador": "inventariador",
    "fecha": "fecha",
}


def leer_conteos(ruta, barrido_filtro=None, log=print):
    if not os.path.exists(ruta):
        sys.exit("No existe el CSV de conteos: {}".format(ruta))

    with open(ruta, "r", encoding="utf-8-sig", newline="") as f:
        lector = csv.DictReader(f)
        if not lector.fieldnames:
            sys.exit("El CSV de conteos esta vacio: {}".format(ruta))
        mapa = {}
        for h in lector.fieldnames:
            if not h:
                continue
            clave_h = sin_acentos(h).strip().lower()
            if clave_h in COLS_CONTEO:
                mapa[h] = COLS_CONTEO[clave_h]
        if "codigo" not in mapa.values():
            sys.exit(
                "El CSV no parece ser una exportacion de conteos de la app.\n"
                "Columnas encontradas: {}".format(list(lector.fieldnames))
            )

        filas = []
        for fila in lector:
            registro = {destino: (fila.get(origen) or "").strip()
                        for origen, destino in mapa.items()}
            if not registro.get("codigo"):
                continue
            filas.append(registro)

    if barrido_filtro:
        filtro = norm_texto(barrido_filtro)
        antes = len(filas)
        filas = [r for r in filas if norm_texto(r.get("barrido", "")) == filtro]
        log("Filtro de barrido {!r}: {} -> {} filas".format(barrido_filtro, antes, len(filas)))
        if not filas:
            sys.exit("Ningun registro coincide con el barrido {!r}.".format(barrido_filtro))

    log("Registros de conteo: {}".format(len(filas)))
    return filas


def detectar_barridos(filas):
    return sorted({f.get("barrido", "") for f in filas if f.get("barrido")})


# ---------------------------------------------------------------------------
# Agrupacion
# ---------------------------------------------------------------------------
def agrupar_sistema(filas):
    """
    Devuelve (sistema, advertencias).

    sistema[clave] = {'existencia', 'codigo', 'serie', 'serie_raw', 'almacen',
                      'descripcion', 'inconsiste'}; si el sistema repite una
    clave con existencias distintas se queda con la mayor y se marca
    'inconsistente'.  'descripcion' viene del SP (si el volcado es viejo y no
    la trae, queda vacia y el post-proceso la completa por otra via).
    """
    sistema = {}
    advertencias = []
    for fila in filas:
        codigo = fila.get("CODIGO")
        serie = fila.get("SERIE_LOTE")
        almacen = fila.get("ALMACEN")
        existencia = parse_numero(fila.get("EXISTENCIA"))
        descripcion = (fila.get("DESCRIPCION") or "").strip()
        k = clave(codigo, serie, almacen)
        if k in sistema:
            previa = sistema[k]["existencia"]
            if abs(previa - existencia) > 1e-9:
                sistema[k]["inconsistente"] = True
                if existencia > previa:
                    sistema[k]["existencia"] = existencia
                advertencias.append(
                    "{}: existencia inconsistente en el sistema ({} vs {})".format(
                        k, num_bonito(previa), num_bonito(existencia))
                )
            if descripcion and not sistema[k]["descripcion"]:
                sistema[k]["descripcion"] = descripcion
            continue
        sistema[k] = {
            "existencia": existencia,
            "codigo": norm_texto(codigo),
            "serie": norm_serie(serie),
            "serie_raw": "" if serie is None else str(serie).strip(),
            "almacen": norm_almacen(almacen),
            "descripcion": descripcion,
            "inconsistente": False,
        }
    return sistema, advertencias


def agrupar_conteos(filas):
    """
    Agrupa los conteos por codigo+serie+almacen.

    Devuelve grupos[clave] con el conteo y el conteo base sumados, las
    ubicaciones/inventariadores involucrados y los registros repetidos en la
    misma ubicacion (que despues se marcan como REVISAR_DUPLICADO).
    """
    grupos = {}
    for fila in filas:
        codigo = fila.get("codigo", "")
        serie = fila.get("serie", "")
        almacen = fila.get("almacen", "")
        k = clave(codigo, serie, almacen)

        conteo = parse_numero(fila.get("conteo"))
        base_raw = fila.get("base")
        factor = parse_numero(fila.get("factor"))
        if base_raw not in (None, ""):
            base = parse_numero(base_raw)
        else:
            base = conteo * (factor if factor else 1)

        grupo = grupos.get(k)
        if grupo is None:
            grupo = {
                "clave": k,
                "codigo": norm_texto(codigo),
                "descripcion": fila.get("descripcion", ""),
                "marca": fila.get("marca", ""),
                "serie": "" if norm_serie(serie) == "-" else str(serie).strip(),
                "serie_norm": norm_serie(serie),
                "almacen": norm_almacen(almacen),
                "almacen_vacio": not norm_almacen(almacen),
                "fecha": "",
                "presentaciones": [],
                "factores": [],
                "conteo": 0.0,
                "base": 0.0,
                "filas": 0,
                "duplicadas": 0,
                "ubicaciones": [],
                "inventariadores": [],
                "detalles": [],
            }
            grupos[k] = grupo

        grupo["conteo"] += conteo
        grupo["base"] += base
        grupo["filas"] += 1
        # La fecha del conteo (la mas temprana del grupo) es el corte para
        # recalcular el stock a ese dia con dbo.fn_stock_articulo.
        fecha = (fila.get("fecha") or "").strip()[:10]   # solo AAAA-MM-DD
        if fecha and (not grupo["fecha"] or fecha < grupo["fecha"]):
            grupo["fecha"] = fecha
        grupo["detalles"].append({
            "ubicacion": fila.get("ubicacion", ""),
            "conteo": conteo,
            "base": base,
            "presentacion": norm_texto(fila.get("presentacion", "")),
        })

        pres = norm_texto(fila.get("presentacion", ""))
        if pres and pres not in grupo["presentaciones"]:
            grupo["presentaciones"].append(pres)
        if factor and factor not in grupo["factores"]:
            grupo["factores"].append(factor)

        ubi = (fila.get("ubicacion") or "").strip()
        if ubi and ubi not in grupo["ubicaciones"]:
            grupo["ubicaciones"].append(ubi)
        inv = (fila.get("inventariador") or "").strip()
        if inv and inv not in grupo["inventariadores"]:
            grupo["inventariadores"].append(inv)

    # Varios registros en la MISMA ubicacion = captura dudosa (doble captura o
    # conteo contradictorio). Varios registros en ubicaciones distintas es normal.
    for grupo in grupos.values():
        por_ubicacion = {}
        for detalle in grupo["detalles"]:
            ubi = (detalle["ubicacion"] or "").strip() or "(sin ubicacion)"
            por_ubicacion[ubi] = por_ubicacion.get(ubi, 0) + 1
        repetidas = {u: n for u, n in por_ubicacion.items() if n > 1}
        grupo["ubicaciones_repetidas"] = repetidas
        grupo["duplicadas"] = sum(n - 1 for n in repetidas.values())

    return grupos


# ---------------------------------------------------------------------------
# Cruce
# ---------------------------------------------------------------------------
def indice_codigo_serie(sistema):
    """Indice codigo|serie -> claves de sistema (para cruzar sin depender del almacen)."""
    idx = {}
    for k in sistema:
        partes = k.split("|")
        idx.setdefault("{}|{}".format(partes[0], partes[1]), []).append(k)
    return idx


def cruzar(grupos_conteo, sistema, idx_codigo_serie=None):
    if idx_codigo_serie is None:
        idx_codigo_serie = indice_codigo_serie(sistema)

    resultados = []
    usadas = set()   # claves de sistema que ya tienen conteo (directo o por fallback)

    for k, grupo in grupos_conteo.items():
        obs = []
        reg = sistema.get(k)
        sistema_clave = k if reg is not None else None

        if reg is None and grupo["almacen_vacio"]:
            candidatos = idx_codigo_serie.get("{}|{}".format(grupo["codigo"], grupo["serie_norm"]), [])
            if len(candidatos) == 1:
                reg = sistema[candidatos[0]]
                sistema_clave = candidatos[0]
                usadas.add(candidatos[0])
                grupo["almacen"] = reg["almacen"]
                obs.append("Almacen vacio en el conteo; cruzado por Codigo + Serie")
            elif len(candidatos) > 1:
                obs.append(
                    "Almacen vacio y el Codigo+Serie existe en {} almacenes".format(len(candidatos))
                )

        if reg is None:
            estado = "SIN_ALMACEN" if grupo["almacen_vacio"] else "SIN_SISTEMA"
            if estado == "SIN_SISTEMA":
                obs.append("Contado pero no aparece en el sistema con ese almacen/serie")
            existencia = None
            diferencia = None
        else:
            usadas.add(k)
            existencia = reg["existencia"]
            diferencia = grupo["base"] - existencia
            if abs(diferencia) < 1e-9:
                diferencia = 0.0
                estado = "IGUAL"
            else:
                estado = "DIFERENCIA"
            if reg.get("inconsistente"):
                obs.append("El sistema devolvio existencias distintas para esta clave")
            if grupo["duplicadas"]:
                estado = "REVISAR_DUPLICADO"
                det = ", ".join(
                    "{} ({}x)".format(u, n)
                    for u, n in list(grupo["ubicaciones_repetidas"].items())[:3]
                )
                obs.append("Registros repetidos en la misma ubicacion: {}".format(det))
            elif grupo["filas"] > 1:
                obs.append(
                    "Contado en {} ubicacion(es); totales sumados".format(
                        len(grupo["ubicaciones"]))
                )

        # Presentacion CAJA sin factor: el conteo base no convierte cajas a unidades
        if grupo["presentaciones"] and not any(
            p in ("UNIDAD", "UND", "UNITS") for p in grupo["presentaciones"]
        ):
            if not grupo["factores"] or all(f <= 1 for f in grupo["factores"]):
                obs.append("Presentacion sin 'unidades por presentacion'; revisar conteo base")

        resultados.append({
            "codigo": grupo["codigo"],
            "descripcion": grupo["descripcion"],
            "marca": grupo["marca"],
            "serie": grupo["serie"] or "-",
            "almacen": grupo["almacen"] or "(vacio)",
            "presentacion": " / ".join(grupo["presentaciones"]),
            "factor": num_bonito(grupo["factores"][0]) if grupo["factores"] else "",
            "conteo": num_bonito(grupo["conteo"]),
            "base": num_bonito(grupo["base"]),
            "existencia": num_bonito(existencia) if existencia is not None else "",
            "diferencia": num_bonito(diferencia) if diferencia is not None else "",
            "stock_fecha": "",
            "mov_post": "",
            "fecha": grupo.get("fecha", ""),
            "estado": estado,
            "observacion": "; ".join(obs),
            "ubicaciones": ", ".join(grupo["ubicaciones"][:4]) + (
                " (+{})".format(len(grupo["ubicaciones"]) - 4) if len(grupo["ubicaciones"]) > 4 else ""),
            "inventariadores": ", ".join(grupo["inventariadores"][:2]) + (
                " (+{})".format(len(grupo["inventariadores"]) - 2)
                if len(grupo["inventariadores"]) > 2 else ""),
            "filas": grupo["filas"],
            "_sistema_clave": sistema_clave,
            # Serie tal como la tiene el sistema (para llamar a
            # dbo.fn_stock_articulo); None = la clave no esta en el sistema.
            "_serie_raw": reg["serie_raw"] if reg is not None else None,
            # Diferencia y estado CONTRA LA EXISTENCIA ACTUAL, para poder
            # explicar en el reporte que cambio entre el conteo y hoy.
            "_dif_hoy": diferencia if isinstance(diferencia, (int, float)) else None,
            "_estado_hoy": estado,
            "_delta_abs": abs(diferencia) if diferencia is not None else 0.0,
        })

    # Filas del sistema sin conteo
    for k, reg in sistema.items():
        if k in grupos_conteo or k in usadas:
            continue
        partes = k.split("|")
        resultados.append({
            "codigo": partes[0],
            "descripcion": reg.get("descripcion") or "",
            "marca": "",
            "serie": reg["serie_raw"] or "-",
            "almacen": reg["almacen"],
            "presentacion": "",
            "factor": "",
            "conteo": "",
            "base": "",
            "existencia": num_bonito(reg["existencia"]),
            "diferencia": "",
            "stock_fecha": "",
            "mov_post": "",
            "fecha": "",
            "estado": "SIN_CONTEO",
            "observacion": "En el sistema; aun no tiene conteo capturado",
            "ubicaciones": "",
            "inventariadores": "",
            "filas": 0,
            "_sistema_clave": k,
            "_serie_raw": reg["serie_raw"],
            "_dif_hoy": None,
            "_estado_hoy": "SIN_CONTEO",
            "_delta_abs": 0.0,
        })

    # Claves de sistema comparadas mas de una vez (p. ej. un conteo con almacen
    # vacio cruzado por Codigo+Serie y otro conteo con almacen real)
    por_clave = {}
    for r in resultados:
        sk = r.get("_sistema_clave")
        if sk:
            por_clave.setdefault(sk, []).append(r)
    for lista in por_clave.values():
        if len(lista) > 1:
            for r in lista:
                nota = "Clave del sistema compartida con otro conteo ({} cruces)".format(len(lista))
                r["observacion"] = (r["observacion"] + "; " + nota) if r["observacion"] else nota

    return resultados


# ---------------------------------------------------------------------------
# Salida
# ---------------------------------------------------------------------------
def resumen(resultados):
    tabla = {e: {"n": 0, "delta": 0.0} for e in ESTADOS}
    for r in resultados:
        c = tabla.setdefault(r["estado"], {"n": 0, "delta": 0.0})
        c["n"] += 1
        if r["estado"] == "DIFERENCIA" and isinstance(r["diferencia"], (int, float)):
            c["delta"] += r["diferencia"]
    return tabla


COLUMNAS_TOTALES = [
    ("grupo", "Grupo"),
    ("filas", "Filas"),
    ("base", "Conteo Base"),
    ("stock_fecha", "Stock a fecha"),
    ("diferencia", "Diferencia"),
    ("ambos", "Filas con ambos"),
    ("sin_sistema", "Sin sistema"),
    ("sin_conteo", "Sin conteo"),
]

# La tabla por serie/lote empieza con Codigo y Descripcion (columnas A y B),
# de modo que su 'Grupo' (la serie/lote) cae en la columna C, alineada con el
# 'Grupo' (almacen) de la otra tabla.
COLUMNAS_TOTALES_SERIE = [
    ("codigo", "Codigo"),
    ("descripcion", "Descripcion"),
] + COLUMNAS_TOTALES


def armar_totales(resultados, campo, excluir=None, con_articulo=False):
    """
    Totales agrupados por `campo` ('almacen' o 'serie').

    'Conteo Base' suma solo lo capturado, 'Stock a fecha' suma el stock
    calculado al dia de cada captura (para ver de donde sale cada numero) y
    'Diferencia' es la suma de las diferencias de cada fila, calculadas
    contra el Stock a fecha; por eso tambien se devuelve 'Filas con ambos'
    para saber sobre cuantas filas se calculo.  La existencia actual no se
    muestra ni se suma.

    `excluir` descarta un grupo (p. ej. '-' en serie/lote, que es un conteo
    sin serie).  `con_articulo` agrega Codigo y Descripcion de cada grupo.
    """
    grupos = {}
    for r in resultados:
        g = r.get(campo) or "(vacio)"
        if excluir is not None and g == excluir:
            continue
        t = grupos.get(g)
        if t is None:
            t = {"grupo": g, "filas": 0, "base": 0.0, "stock_fecha": 0.0,
                 "diferencia": 0.0, "ambos": 0, "sin_sistema": 0, "sin_conteo": 0}
            if con_articulo:
                t["_codigos"] = set()
                t["_descripciones"] = set()
            grupos[g] = t
        t["filas"] += 1
        if con_articulo:
            if r.get("codigo"):
                t["_codigos"].add(str(r["codigo"]))
            if r.get("descripcion"):
                t["_descripciones"].add(str(r["descripcion"]))
        # 'Conteo Base' y 'Stock a fecha' suman SOLO las filas comparables
        # (las que tienen Diferencia): los SIN_SISTEMA traen el total del
        # articulo en el almacen --que se repetiria una vez por clave contada--
        # y los SIN_ALMACEN no tienen stock, asi que ninguno de los dos se
        # suma.  Con eso 'Conteo Base - Stock a fecha' cierra con 'Diferencia'.
        if isinstance(r.get("diferencia"), (int, float)):
            t["diferencia"] += r["diferencia"]
            t["ambos"] += 1
            if isinstance(r.get("base"), (int, float)):
                t["base"] += r["base"]
            if isinstance(r.get("stock_fecha"), (int, float)):
                t["stock_fecha"] += r["stock_fecha"]
        if r["estado"] == "SIN_SISTEMA":
            t["sin_sistema"] += 1
        elif r["estado"] == "SIN_CONTEO":
            t["sin_conteo"] += 1

    if con_articulo:
        for t in grupos.values():
            codigos = sorted(t.pop("_codigos"))
            descripciones = sorted(t.pop("_descripciones"))
            t["codigo"] = ", ".join(codigos[:3]) + (
                " (+{})".format(len(codigos) - 3) if len(codigos) > 3 else "")
            t["descripcion"] = " / ".join(descripciones[:2]) + (
                " (+{})".format(len(descripciones) - 2) if len(descripciones) > 2 else "")
            if not t["codigo"]:
                t["codigo"] = ""
            if not t["descripcion"]:
                t["descripcion"] = ""

    filas = sorted(grupos.values(),
                   key=lambda t: (-abs(t["diferencia"] or 0.0), t["grupo"]))

    # Grupos sin ninguna fila comparable: no hay nada que comparar, asi que
    # 'Conteo Base', 'Stock a fecha' y 'Diferencia' quedan vacios (mejor
    # vacio que un cero enganoso).
    for t in filas:
        if t["ambos"] == 0:
            t["base"] = None
            t["stock_fecha"] = None
            t["diferencia"] = None

    columnas = ("filas", "base", "stock_fecha", "diferencia", "ambos",
                "sin_sistema", "sin_conteo")
    total = {"grupo": "TOTAL"}
    for c in columnas:
        total[c] = 0
    if con_articulo:
        total["codigo"] = ""
        total["descripcion"] = ""
    for t in filas:
        for c in columnas:
            total[c] += t[c] or 0
    filas.append(total)
    for t in filas:
        for c in ("base", "stock_fecha", "diferencia"):
            if t[c] is None:
                continue
            t[c] = num_bonito(t[c])
    return filas


COLUMNAS_CODIGO = [
    ("grupo", "Codigo"),
    ("descripcion", "Descripcion"),
    ("filas", "Filas"),
    ("base", "Conteo Base"),
    ("stock_fecha", "Stock a fecha"),
    ("diferencia", "Diferencia"),
    ("ambos", "Filas con ambos"),
    ("sin_sistema", "Sin sistema"),
    ("sin_conteo", "Sin conteo"),
]


def armar_totales_codigo(resultados):
    """
    Gran total por codigo de producto (todos los almacenes y series).

    Solo se listan los articulos CON conteo base (los que no se contaron no
    aportan a la diferencia).  'Conteo Base' y 'Stock a fecha' suman SOLO las
    filas comparables --las que tienen Diferencia--; los SIN_SISTEMA (cuyo
    'Stock a fecha' es el total del articulo en el almacen, que se repetiria
    una vez por clave contada) y los SIN_ALMACEN (sin stock) quedan fuera y se
    cuentan en 'Sin sistema'.  Asi 'Conteo Base - Stock a fecha' cierra con
    'Diferencia' en cada fila y en el TOTAL.  'Filas con ambos' indica sobre
    cuantas filas se calculo.

    La existencia actual no se muestra ni se suma.
    """
    grupos = {}
    for r in resultados:
        cod = r.get("codigo") or "(vacio)"
        g = grupos.get(cod)
        if g is None:
            g = {"grupo": cod, "descripcion": "", "filas": 0, "base": 0.0,
                 "stock_fecha": 0.0, "diferencia": 0.0, "ambos": 0,
                 "sin_sistema": 0, "sin_conteo": 0}
            grupos[cod] = g
        g["filas"] += 1
        if not g["descripcion"] and r.get("descripcion"):
            g["descripcion"] = r["descripcion"]
        # Igual que en TOTALES: base y stock solo de las filas comparables
        # (las que tienen Diferencia), para que Base - Stock = Diferencia.
        if isinstance(r.get("diferencia"), (int, float)):
            g["diferencia"] += r["diferencia"]
            g["ambos"] += 1
            if isinstance(r.get("base"), (int, float)):
                g["base"] += r["base"]
            if isinstance(r.get("stock_fecha"), (int, float)):
                g["stock_fecha"] += r["stock_fecha"]
        if isinstance(r.get("base"), (int, float)):
            g["_base_cruda"] = g.get("_base_cruda", 0.0) + r["base"]
        if r["estado"] == "SIN_SISTEMA":
            g["sin_sistema"] += 1
        elif r["estado"] == "SIN_CONTEO":
            g["sin_conteo"] += 1

    # Solo articulos con conteo base (el filtro mira lo capturado en total,
    # no solo lo comparable: un codigo que no esta en el sistema sigue en la
    # tabla, con 'Conteo Base' vacio y 'Sin sistema' lleno).
    filas = [t for t in grupos.values() if t.pop("_base_cruda", 0.0) > 0]
    for t in filas:
        if t["ambos"] == 0:
            t["base"] = None
            t["stock_fecha"] = None
            t["diferencia"] = None
    filas.sort(key=lambda t: (-abs(t["diferencia"] or 0.0), t["grupo"]))

    total = {"grupo": "TOTAL", "descripcion": "", "filas": 0, "base": 0.0,
             "stock_fecha": 0.0, "diferencia": 0.0, "ambos": 0,
             "sin_sistema": 0, "sin_conteo": 0}
    for t in filas:
        for c in ("filas", "base", "stock_fecha", "diferencia", "ambos",
                  "sin_sistema", "sin_conteo"):
            total[c] += t[c] or 0
    if total["ambos"] == 0:
        total["stock_fecha"] = None
        total["diferencia"] = None
    filas.append(total)
    for t in filas:
        for c in ("base", "stock_fecha", "diferencia"):
            if t[c] is None:
                continue
            t[c] = num_bonito(t[c])
    return filas


def revisar_sin_almacen(resultados, sistema, idx_codigo_serie):
    """
    Revisa los SIN_SISTEMA quitando el almacen de la clave: si el codigo+serie
    si existe en el sistema (en otro almacen), se muestra con esos almacenes.
    La 'Diferencia' se rellena despues con el Stock a fecha de esos almacenes
    (consultar_stock_fecha_sin_alm); la existencia actual no se muestra.
    """
    filas = []
    for r in resultados:
        if r["estado"] != "SIN_SISTEMA":
            continue

        candidatos = idx_codigo_serie.get(
            "{}|{}".format(norm_texto(r["codigo"]), norm_serie(r["serie"])), [])
        almacenes = []
        for k in candidatos:
            reg = sistema[k]
            almacenes.append(str(reg["almacen"]))

        if candidatos:
            existe = "Si"
            observacion = "El sistema lo tiene en: " + ", ".join(almacenes)
        else:
            existe = "No"
            observacion = "Tampoco aparece en el sistema ignorando el almacen"

        filas.append({
            "codigo": r["codigo"],
            "descripcion": r["descripcion"],
            "serie": r["serie"],
            "almacen_conteo": r["almacen"],
            "presentacion": r["presentacion"],
            "conteo": r["conteo"],
            "base": r["base"],
            "fecha": r.get("fecha", ""),
            "existe": existe,
            "almacenes_sistema": ", ".join(almacenes),
            "stock_fecha": "",
            "mov_post": "",
            "diferencia": "",
            "observacion": observacion,
            "_existe": existe == "Si",
            "_candidatos": list(candidatos),
            "_delta_abs": 0.0,
        })

    filas.sort(key=lambda f: (not f["_existe"], f["codigo"]))
    return filas


COLUMNAS_SIN_ALM = [
    ("codigo", "Codigo"),
    ("descripcion", "Descripcion"),
    ("serie", "Serie/Lote"),
    ("almacen_conteo", "Almacen (conteo)"),
    ("presentacion", "Presentacion"),
    ("conteo", "Conteo"),
    ("base", "Conteo Base"),
    ("fecha", "Fecha conteo"),
    ("existe", "Existe en sistema"),
    ("almacenes_sistema", "Almacen(es) del sistema"),
    ("stock_fecha", "Stock a fecha"),
    ("mov_post", "Mov. posterior"),
    ("diferencia", "Diferencia"),
    ("observacion", "Observacion"),
]


# ---------------------------------------------------------------------------
# Stock a la fecha del conteo (dbo.fn_stock_articulo en SQL Server)
# ---------------------------------------------------------------------------
def _mapa_almacenes(config):
    """
    Mapa descripcion/codigo de almacen -> codigo: la funcion espera el codigo
    char(4) y el reporte trae la descripcion.  Si falla la consulta se usa la
    maestra local ALMACENES.
    """
    conn = None
    try:
        conn = _conexion(config)
        cursor = conn.cursor()
        cursor.execute("SELECT A1_CALMA, A1_CDESCRI FROM AL0007ALMA")
        mapa = {}
        for cod, desc in cursor.fetchall():
            cod = str(cod).strip()
            mapa[norm_almacen(cod)] = cod
            mapa[norm_almacen(desc)] = cod
        return mapa
    except Exception:           # noqa: BLE001 - fallback a la maestra local
        return {norm_almacen(d): c for c, d in ALMACENES.items()}
    finally:
        if conn is not None:
            conn.close()


def _consultar_stock(config, ids, log=print):
    """
    Corre dbo.fn_stock_articulo para cada solicitud y devuelve
    {id: (stock_base, mov_posterior, stock_fecha)}; None si falla.

    ids: {(codigo, almacen, serie, fecha): id}  (varias filas del reporte
    pueden compartir la misma consulta).
    """
    conn = None
    try:
        conn = _conexion(config)
        cursor = conn.cursor()
        cursor.execute(
            "CREATE TABLE #stockq (id INT PRIMARY KEY, cod VARCHAR(100), "
            "alm VARCHAR(20), serie VARCHAR(200), fecha CHAR(8))")
        cursor.executemany(
            "INSERT INTO #stockq (id, cod, alm, serie, fecha) VALUES (?, ?, ?, ?, ?)",
            [(pid, cod, alm, serie, fecha)
             for (cod, alm, serie, fecha), pid in ids.items()])
        cursor.execute("""
            SELECT q.id, ISNULL(t.n_base, 0), ISNULL(t.n_mov, 0), ISNULL(t.n_fecha, 0)
            FROM #stockq q
            LEFT JOIN (
                SELECT q2.id,
                       SUM(r.stock_base)    AS n_base,
                       SUM(r.mov_posterior) AS n_mov,
                       SUM(r.stock_fecha)   AS n_fecha
                FROM #stockq q2
                CROSS APPLY dbo.fn_stock_articulo(q2.cod, q2.alm,
                                                  NULLIF(q2.serie, ''),
                                                  q2.fecha) r
                GROUP BY q2.id
            ) t ON t.id = q.id
        """)
        return {f[0]: (float(f[1]), float(f[2]), float(f[3]))
                for f in cursor.fetchall()}
    except Exception as e:      # noqa: BLE001 - el reporte no debe cortarse
        log("No se pudo calcular el stock a fecha: {}".format(e))
        return None
    finally:
        if conn is not None:
            conn.close()


def _serie_para_consulta(valor):
    """
    Serie lista para la funcion: la que tiene el SISTEMA (SR_CSERIE es
    char(18); el CSV trae series libres de hasta 97 chars que nunca
    cruzarian).  Vacio = TOTAL del articulo en el almacen.
    """
    if valor is None:
        return ""
    if norm_serie(valor) == "-":
        return ""
    return str(valor).strip()[:50]


def consultar_stock_fecha(config, resultados, log=print):
    """
    Recalcula la diferencia contra el stock al INICIO del dia del conteo,
    usando la funcion dbo.fn_stock_articulo de SQL Server:

      stock_fecha = stock al inicio del dia del conteo (reconstruccion
                    hacia atras desde el stock actual)
      diferencia  = Conteo Base - stock_fecha  (ESTA es la diferencia que
                    usa el reporte; la existencia actual queda como dato)
      mov_post    = movimientos del sistema entre el conteo y hoy

    Ademas reordena el estado (IGUAL / DIFERENCIA) segun esa diferencia.
    Solo consulta filas con fecha; SIN_CONTEO no tiene fecha y SIN_SISTEMA
    no se compara (su 'stock_fecha' es el total del articulo en el almacen).

    Si no hay conexion o la funcion no existe, deja las columnas vacias y
    la diferencia sigue contra la existencia actual (no corta el reporte).

    Devuelve (filas_calculadas, filas_sin_stock).
    """
    if pyodbc is None:
        log("Sin pyodbc: se omiten las columnas de stock a fecha.")
        return 0, 0
    if not config.get("SQL_SERVER") or not config.get("SQL_DATABASE"):
        log("Sin conexion a SQL Server: se omiten las columnas de stock a fecha.")
        return 0, 0

    pendientes = [r for r in resultados if r.get("fecha")]
    if not pendientes:
        return 0, 0

    mapa_alm = _mapa_almacenes(config)

    # Una solicitud por (codigo, almacen, serie, fecha): varias filas del
    # reporte pueden compartir la misma consulta.
    ids = {}
    filas = []              # (id, resultado)
    sin_almacen = 0
    codigos_largos = 0
    for r in pendientes:
        fecha = fecha_a_aammdd(r.get("fecha", ""))
        if not fecha:
            continue
        cod_alm = mapa_alm.get(norm_almacen(r.get("almacen", "")))
        if not cod_alm:
            sin_almacen += 1
            continue
        cod = norm_texto(r.get("codigo"))
        # dbo.fn_stock_articulo recibe VARCHAR(30); un codigo mas largo que
        # eso no existe en el sistema (el maximo real es 19) y solo provoca
        # error 8152 de truncamiento, asi que se omite.
        if len(cod) > 30:
            codigos_largos += 1
            continue
        # Serie: se pasa la que tiene el sistema; si la clave no esta en el
        # sistema se consulta vacio = TOTAL del articulo en el almacen.
        serie = _serie_para_consulta(r.get("_serie_raw"))
        solicitud = (cod, cod_alm, serie, fecha)
        if solicitud not in ids:
            ids[solicitud] = len(ids) + 1
        filas.append((ids[solicitud], r))

    if not filas:
        log("Stock a fecha: nada que calcular"
            " ({} filas con almacen sin mapear).".format(sin_almacen))
        return 0, sin_almacen

    por_id = _consultar_stock(config, ids, log)
    if por_id is None:
        return 0, sin_almacen + len(filas)

    rellenas = 0
    for pid, r in filas:
        if pid not in por_id:
            continue
        _base_sis, mov, stock = por_id[pid]
        conteo_base = parse_numero(r.get("base"))
        estado = r.get("estado")
        estado_hoy = r.get("_estado_hoy", estado)   # contra la existencia actual
        dif_hoy = r.get("_dif_hoy")
        r["stock_fecha"] = num_bonito(stock)
        r["mov_post"] = num_bonito(mov)
        rellenas += 1

        notas = []
        if estado == "SIN_SISTEMA":
            # La clave no esta en el sistema: 'stock_fecha' es el TOTAL del
            # articulo en el almacen (no de esta serie), asi que no se compara.
            # La comparacion real esta en la hoja SIN_SISTEMA_SIN_ALMACEN.
            nueva = None
        else:
            nueva = conteo_base - stock
            if estado in ("IGUAL", "DIFERENCIA"):
                if abs(nueva) < 1e-9:
                    nueva = 0.0
                    r["estado"] = "IGUAL"
                else:
                    r["estado"] = "DIFERENCIA"
                estado = r["estado"]
            r["diferencia"] = num_bonito(nueva)
            r["_delta_abs"] = abs(nueva)

        if nueva is not None and dif_hoy is not None and abs(mov) > 1e-9:
            if estado == "IGUAL" and estado_hoy == "DIFERENCIA":
                notas.append(
                    "Sin diferencia al momento del conteo: el movimiento posterior "
                    "({} unidades) explica la diferencia de hoy ({})".format(
                        num_bonito(mov), num_bonito(dif_hoy)))
            elif estado == "DIFERENCIA" and estado_hoy == "IGUAL":
                notas.append(
                    "A la fecha del conteo la diferencia era {}; hoy cuadra: el "
                    "sistema cambio {} unidades despues del conteo".format(
                        num_bonito(nueva), num_bonito(mov)))
            else:
                notas.append("El sistema cambio {} unidades despues del conteo".format(
                    num_bonito(mov)))
        if nueva is None and abs(mov) > 1e-9:
            # SIN_SISTEMA: no hay diferencia, pero si conviene saber que el
            # sistema movio unidades del articulo (total) despues del conteo.
            notas.append("El sistema cambio {} unidades del articulo en el "
                         "almacen despues del conteo".format(num_bonito(mov)))
        if (r.get("_serie_raw") is None
                and norm_serie(r.get("serie")) != "-"):
            notas.append("Stock a fecha = total del articulo en el almacen "
                         "(la clave no esta en el sistema)")
        if notas:
            r["observacion"] = ("; ".join([r["observacion"]] + notas)
                                if r.get("observacion") else "; ".join(notas))

    sin_stock = sin_almacen + codigos_largos + (len(filas) - rellenas)
    extra = ""
    if sin_stock:
        extra = "; {} filas sin stock a fecha".format(sin_stock)
    if codigos_largos:
        extra += "; {} con codigo de mas de 30 caracteres (fuera del limite de la funcion)".format(
            codigos_largos)
    log("Stock a fecha: {} filas calculadas ({} consultas distintas){}".format(
        rellenas, len(ids), extra))
    return rellenas, sin_stock


def consultar_stock_fecha_sin_alm(config, filas, sistema, log=print):
    """
    Rellena 'stock_fecha' y 'diferencia' de la hoja SIN_SISTEMA_SIN_ALMACEN:
    para cada fila que el sistema SI tiene (en otro almacen), consulta el
    stock al inicio del dia del conteo en esos almacenes y compara contra el
    Conteo Base.  Devuelve las filas calculadas.
    """
    if pyodbc is None or not filas:
        return 0
    if not config.get("SQL_SERVER") or not config.get("SQL_DATABASE"):
        return 0

    mapa_alm = _mapa_almacenes(config)
    ids = {}
    pendientes = []         # (id, fila, candidatos)
    for r in filas:
        # _existe es booleano (True = el sistema lo tiene en otro almacen)
        if r.get("_existe") is not True or not r.get("fecha"):
            continue
        fecha = fecha_a_aammdd(r["fecha"])
        if not fecha:
            continue
        consulta = []
        for k in r.get("_candidatos", []):
            reg = sistema.get(k)
            if reg is None:
                continue
            cod_alm = mapa_alm.get(norm_almacen(reg["almacen"]))
            if not cod_alm:
                continue
            solicitud = (norm_texto(r["codigo"]), cod_alm,
                         _serie_para_consulta(reg["serie_raw"]), fecha)
            if solicitud not in ids:
                ids[solicitud] = len(ids) + 1
            consulta.append(ids[solicitud])
        if consulta:
            pendientes.append((consulta, r))

    if not pendientes:
        return 0

    por_id = _consultar_stock(config, ids, log)
    if por_id is None:
        return 0

    rellenas = 0
    for consulta, r in pendientes:
        stock = 0.0
        mov = 0.0
        hallado = False
        for pid in consulta:
            if pid in por_id:
                _base, m, s = por_id[pid]
                stock += s
                mov += m
                hallado = True
        if not hallado:
            continue
        conteo_base = parse_numero(r.get("base"))
        r["stock_fecha"] = num_bonito(stock)
        r["mov_post"] = num_bonito(mov)
        r["diferencia"] = num_bonito(conteo_base - stock)
        r["_delta_abs"] = abs(conteo_base - stock)
        if abs(mov) > 1e-9:
            nota = "El sistema cambio {} unidades despues del conteo".format(
                num_bonito(mov))
            r["observacion"] = ("; ".join([r["observacion"], nota])
                                if r.get("observacion") else nota)
        rellenas += 1

    log("Stock a fecha (otros almacenes): {} filas calculadas".format(rellenas))
    return rellenas


def col_de(campos, campo):
    """Letra de columna (A, B, ...) de `campo` dentro de una lista de campos."""
    for i, (c, _) in enumerate(campos, start=1):
        if c == campo:
            return get_column_letter(i)
    return None


def _indice_de(campos, campo):
    """Indice (1-based) de `campo` dentro de una lista de campos."""
    for i, (c, _) in enumerate(campos, start=1):
        if c == campo:
            return i
    return None


def rango_hoja(hoja, letra, ultima_fila):
    """Referencia absoluta de una columna de detalle: `TODO!$E$2:$E$2036`."""
    return "{}!${}$2:${}${}".format(hoja, letra, letra, ultima_fila)


def formula_diferencia(fila, campos, registro):
    """
    Celda 'Diferencia' como FORMULA de Excel: Conteo Base - Stock a fecha.

    Si se corrige el 'Stock a fecha' a mano, la diferencia se recalcula sola
    al abrir el libro (Excel 2019: solo IF/ISNUMBER/ABS, sin funciones de
    versiones nuevas).  Las filas que no se comparan (SIN_SISTEMA) y las que
    aun no tienen stock se quedan con el valor estatico del reporte.
    """
    if registro.get("estado") == "SIN_SISTEMA":
        return registro.get("diferencia", "")
    if not isinstance(registro.get("base"), (int, float)):
        return registro.get("diferencia", "")
    base = col_de(campos, "base")
    stock = col_de(campos, "stock_fecha")
    if not base or not stock:
        return registro.get("diferencia", "")
    py = registro.get("diferencia", "")
    # Sin stock a fecha calculado se conserva el numero del reporte (la
    # diferencia contra la existencia actual) como respaldo.
    respaldo = '""' if py in (None, "") else repr(py)
    return '=IF(ISNUMBER({s}{f}),{b}{f}-{s}{f},{respaldo})'.format(
        s=stock, b=base, f=fila, respaldo=respaldo)


def formula_estado(fila, campos, registro):
    """
    Celda 'Estado' como FORMULA: IGUAL / DIFERENCIA segun la diferencia que
    se ve en la propia fila, asi que tambien cambia si se corrige el stock.

    Los estados que no dependen del stock (SIN_CONTEO, SIN_SISTEMA,
    SIN_ALMACEN, REVISAR_DUPLICADO) quedan estaticos: los decide Python al
    cruzar y una correccion de stock no los deberia mover.
    """
    if registro.get("estado") not in ("IGUAL", "DIFERENCIA"):
        return registro.get("estado", "")
    base = col_de(campos, "base")
    stock = col_de(campos, "stock_fecha")
    dif = col_de(campos, "diferencia")
    if not (base and stock and dif):
        return registro.get("estado", "")
    return ('=IF(AND(ISNUMBER({b}{f}),ISNUMBER({s}{f})),'
            'IF(ABS({d}{f})<0.000001,"IGUAL","DIFERENCIA"),'
            '"{e}")').format(b=base, s=stock, d=dif, f=fila,
                             e=registro.get("estado"))


def formulas_grupo(fila, celda_grupo, campo_grupo, col_ambos,
                   n_todo, n_conteo, letras_todo, letras_conteo):
    """
    Formulas de una fila agrupada (TOTALES o POR_CODIGO).

    Se usa SUMPRODUCT con igualdad de texto y NO COUNTIFS/SUMIFS: Excel
    convierte el criterio a numero si parece serlo, asi que el criterio
    "100148" tambien contaria "100148." y "0981E-00" se leeria como 981
    (verificado en Excel 2019), mientras que Python agrupa texto con texto.

    Las sumas van como DOS argumentos de SUMPRODUCT y no multiplicando
    arrays: la columna 'Diferencia' es una formula que devuelve "" cuando
    la fila no se compara, y multiplicar un array con texto da #¡VALOR!
    (SUMPRODUCT en cambio toma el texto como 0).  `(rango=criterio)` da un
    array de VERDADERO/FALSO y `--` o `*ISNUMBER(...)` lo pasan a numeros.

    `campo_grupo` es la columna por la que se agrupa ('almacen', 'serie' o
    'codigo') y `col_ambos` la letra de la columna 'Filas con ambos' de la
    MISMA tabla: si no hay ninguna fila comparable, 'Conteo Base', 'Stock a
    fecha' y 'Diferencia' quedan vacios (no un cero enganoso).
    """
    g_t = rango_hoja("TODO", letras_todo[campo_grupo], n_todo)
    g_c = rango_hoja("SIN_CONTEO", letras_conteo[campo_grupo], n_conteo)
    base = rango_hoja("TODO", letras_todo["base"], n_todo)
    stock = rango_hoja("TODO", letras_todo["stock_fecha"], n_todo)
    dif = rango_hoja("TODO", letras_todo["diferencia"], n_todo)
    estado = rango_hoja("TODO", letras_todo["estado"], n_todo)

    def suma(rango):
        """Suma `rango` SOLO de las filas comparables del grupo: la fila es
        del grupo y su 'Diferencia' es numero.  Los SIN_SISTEMA (aunque
        tengan 'Stock a fecha' = total del articulo en el almacen) y los
        SIN_ALMACEN no entran, asi que 'Conteo Base - Stock a fecha' cierra
        con 'Diferencia'."""
        return "({g}={c})*ISNUMBER({d}),{r}".format(
            g=g_t, c=celda_grupo, d=dif, r=rango)

    return {
        "filas": "=SUMPRODUCT(--({g}={c}))+SUMPRODUCT(--({gc}={c}))".format(
            g=g_t, gc=g_c, c=celda_grupo),
        "base": '=IF({a}{f}=0,"",SUMPRODUCT({s}))'.format(
            a=col_ambos, f=fila, s=suma(base)),
        "stock_fecha": '=IF({a}{f}=0,"",SUMPRODUCT({s}))'.format(
            a=col_ambos, f=fila, s=suma(stock)),
        "diferencia": '=IF({a}{f}=0,"",SUMPRODUCT({s}))'.format(
            a=col_ambos, f=fila, s=suma(dif)),
        "ambos": "=SUMPRODUCT(({g}={c})*ISNUMBER({d}))".format(
            g=g_t, c=celda_grupo, d=dif),
        "sin_sistema": '=SUMPRODUCT(({g}={c})*({e}="SIN_SISTEMA"))'.format(
            g=g_t, c=celda_grupo, e=estado),
        "sin_conteo": "=SUMPRODUCT(--({gc}={c}))".format(gc=g_c, c=celda_grupo),
    }


def _valores_agrupados(tabla, columnas, fila_ini, columna_ini, col_grupo,
                       campo_grupo, n_todo, n_conteo, letras_todo,
                       letras_conteo, guarda_total):
    """
    Convierte una tabla resumida (TOTALES / POR_CODIGO) en los valores que
    escribe `escribir_bloque`: el grupo (y Codigo/Descripcion) queda estatico
    y las columnas numericas se escriben como formulas, de modo que si se
    corrige un 'Stock a fecha' en las hojas de detalle la tabla se
    recalcula sola al abrir el libro.

    La ultima fila es el TOTAL: cada columna se suma con =SUM(...); con
    `guarda_total` (POR_CODIGO) 'Stock a fecha' y 'Diferencia' quedan vacios
    si no hubo ninguna fila con ambos datos, igual que en el resto de filas.
    """
    if not tabla:
        return []
    idx_total = next((i for i, t in enumerate(tabla)
                      if t.get("grupo") == "TOTAL"), len(tabla) - 1)
    # Ultima fila de datos (el TOTAL no se suma a si mismo).
    fin_suma = fila_ini + idx_total - 1
    letras = {k: get_column_letter(columna_ini + i)
              for i, (k, _) in enumerate(columnas)}
    col_ambos = letras.get("ambos", "H")
    salida = []
    for i, t in enumerate(tabla):
        fila = fila_ini + i
        es_total = i == idx_total
        formulas = formulas_grupo(
            fila, "${}{}".format(col_grupo, fila), campo_grupo, col_ambos,
            n_todo, n_conteo, letras_todo, letras_conteo)
        valores = []
        for k, _ in columnas:
            if k in ("grupo", "codigo", "descripcion"):
                valores.append(t.get(k, ""))
            elif es_total and fin_suma < fila_ini:
                valores.append(0)
            elif es_total:
                letra = letras[k]
                if guarda_total and k in ("stock_fecha", "diferencia"):
                    valores.append('=IF({a}{f}=0,"",SUM({l}{i}:{l}{u}))'.format(
                        a=col_ambos, f=fila, l=letra, i=fila_ini, u=fin_suma))
                else:
                    valores.append("=SUM({l}{i}:{l}{u})".format(
                        l=letra, i=fila_ini, u=fin_suma))
            else:
                valores.append(formulas.get(k, t.get(k, "")))
        salida.append(valores)
    return salida


# ---------------------------------------------------------------------------
# Volcado del CSV: hojas CSV, CSV_CON_STOCK, CSV_POR_ALMACEN, CSV_POR_CODIGO
# ---------------------------------------------------------------------------
COLUMNAS_CSV = [
    ("barrido", "Barrido"),
    ("codigo", "Codigo"),
    ("descripcion", "Descripcion"),
    ("ubicacion", "Ubicacion"),
    ("conteo", "Conteo"),
    ("presentacion", "Presentacion"),
    ("almacen", "Almacen"),
    ("marca", "Marca"),
    ("estado_articulo", "Estado"),
    ("factor", "Unidades x Presentacion"),
    ("base", "Conteo Base"),
    ("serie", "Serie/Lote"),
    ("vcto", "Vencimiento"),
    ("observacion", "Observacion"),
    ("inventariador", "Inventariador"),
    ("fecha", "Fecha"),
]
_CAMPOS_NUM_CSV = ("conteo", "factor", "base")


def _valor_csv(campo, valor):
    """Celda del volcado: lo numerico como numero (para poder sumar), el resto tal cual."""
    valor = "" if valor is None else valor
    if campo in _CAMPOS_NUM_CSV:
        n = parse_numero(valor)
        return n if n is not None else ""
    return valor


def _concatena(valores, maximo=4):
    """Valores distintos en orden de aparicion, unidos con ', ' y (+N) al final."""
    vistos = []
    for v in valores:
        v = (v or "").strip()
        if v and v not in vistos:
            vistos.append(v)
    if len(vistos) <= maximo:
        return ", ".join(vistos)
    return ", ".join(vistos[:maximo]) + " (+{})".format(len(vistos) - maximo)


def _fecha_corta(valor):
    """'2026-12-03T16:15:47+00:00' -> '2026-12-03' (ordena lexicografico)."""
    return (valor or "")[:10]


def _suma_campo(filas, campo):
    total = 0.0
    for _, f in filas:
        n = parse_numero(f.get(campo))
        if n is not None:
            total += n
    return total


def _grupos_csv(filas, clave_fn):
    """Agrupa por `clave_fn` devolviendo [(clave, [(indice, fila), ...])] en
    orden de aparicion (asi 'la primera' es la primera del CSV)."""
    grupos = {}
    orden = []
    for i, f in enumerate(filas):
        k = clave_fn(f)
        if k not in grupos:
            grupos[k] = []
            orden.append(k)
        grupos[k].append((i, f))
    return [(k, grupos[k]) for k in orden]


def _serie_raw_csv(fila, sistema):
    """Serie tal como la tiene el sistema para esta fila; None = la clave no
    esta en el sistema (igual que en el cruce: se consulta el TOTAL)."""
    reg = sistema.get(clave(fila.get("codigo"), fila.get("serie"),
                            fila.get("almacen")))
    return reg["serie_raw"] if reg is not None else None


def _solicitud_stock(codigo, almacen, serie_raw, fecha, mapa_alm):
    """(codigo, almacen, serie, fecha) listo para dbo.fn_stock_articulo.

    Misma logica que `consultar_stock_fecha`: fecha valida, almacen mapeable,
    codigo de hasta 30 caracteres y serie = la del sistema (si la clave no
    esta en el sistema se consulta vacio = TOTAL del articulo en el almacen).
    Devuelve None cuando no se puede consultar.
    """
    f = fecha_a_aammdd(fecha)
    if not f:
        return None
    cod_alm = mapa_alm.get(norm_almacen(almacen))
    if not cod_alm:
        return None
    cod = norm_texto(codigo)
    if len(cod) > 30:
        return None
    return (cod, cod_alm, _serie_para_consulta(serie_raw), f)


def _stock_filas_csv(pedidos, resultados, sistema, config, log=print):
    """
    `pedidos`: [(id, codigo, almacen, serie_raw, fecha)] ->
    {id: stock a fecha}.

    Reutiliza los valores ya calculados por el cruce y consulta lo que falte
    en una sola tanda.  Devuelve {} si no hay conexion (las hojas quedan sin
    'Stock a fecha', sin cortar el reporte).
    """
    if not pedidos:
        return {}
    if (pyodbc is None or not config.get("SQL_SERVER")
            or not config.get("SQL_DATABASE")):
        log("Sin conexion a SQL Server: las hojas del CSV quedan sin 'Stock a fecha'.")
        return {}

    mapa_alm = _mapa_almacenes(config)

    cache = {}
    for r in resultados:
        if not isinstance(r.get("stock_fecha"), (int, float)):
            continue
        sol = _solicitud_stock(r.get("codigo"), r.get("almacen"),
                               r.get("_serie_raw"), r.get("fecha"), mapa_alm)
        if sol is not None:
            cache[sol] = r["stock_fecha"]

    ids = {}
    faltan = []
    salidas = {}
    sin_consulta = 0
    for pid, cod, alm, serie_raw, fecha in pedidos:
        sol = _solicitud_stock(cod, alm, serie_raw, fecha, mapa_alm)
        if sol is None:
            sin_consulta += 1
            continue
        if sol in cache:
            salidas[pid] = cache[sol]
            continue
        if sol not in ids:
            ids[sol] = len(ids) + 1
        faltan.append((ids[sol], pid))

    if ids:
        por_id = _consultar_stock(config, ids, log)
        if por_id:
            for iid, pid in faltan:
                if iid in por_id:
                    salidas[pid] = por_id[iid][2]

    extra = "; {} sin almacén mapeable/fecha/codigo largo".format(sin_consulta) \
        if sin_consulta else ""
    log("Stock a fecha (hojas del CSV): {} de {} filas con valor "
        "({} consultas nuevas){}".format(len(salidas), len(pedidos), len(ids), extra))
    return salidas


def preparar_hojas_csv(filas, resultados, sistema, config, con_stock=True,
                       log=print):
    """
    Las 4 hojas con el volcado del CSV:

      CSV             volcado tal cual sale de la app
      CSV_CON_STOCK   lo mismo + 'Stock a fecha' (solo en la PRIMERA fila de
                      cada Codigo + Serie/Lote; el resto queda vacio para no
                      repetir el mismo numero)
      CSV_POR_ALMACEN agrupado por almacen + 'Stock a fecha' (suma con la
                      serie/lote deduplicada dentro del almacen), fecha mas
                      antigua y ubicaciones concatenadas
      CSV_POR_CODIGO  agrupado por codigo + 'Stock a fecha' (suma con la
                      serie/lote deduplicada dentro del codigo), fecha mas
                      antigua y series/lotes concatenados

    El stock se calcula con la MISMA clave que el resto del reporte
    (dbo.fn_stock_articulo por codigo + almacen + serie + fecha de esa fila).
    """
    campos = [c for c, _ in COLUMNAS_CSV]
    encabezados = [t for _, t in COLUMNAS_CSV]
    hojas = []

    # 1) Volcado tal cual
    hojas.append({
        "nombre": "CSV",
        "titulo": "VOLCADO DEL CSV DE CONTEOS",
        "nota": ("Las {} filas que entran al reporte, tal cual salen de la app "
                 "(sin agrupar). El 'Stock a fecha' esta en la hoja "
                 "CSV_CON_STOCK.").format(len(filas)),
        "encabezados": encabezados,
        "filas": [[_valor_csv(c, f.get(c)) for c in campos] for f in filas],
    })

    # 2) Volcado + stock a fecha: solo en la primera fila de cada
    #    Codigo + Serie/Lote.
    pedidos = []
    marcas = {}          # (hoja, clave) -> [pid, ...]

    def pedir(f):
        pid = len(pedidos)
        pedidos.append((pid, f.get("codigo"), f.get("almacen"),
                        _serie_raw_csv(f, sistema), f.get("fecha")))
        return pid

    stock_filas = {}     # indice de fila -> pid  (hoja CSV_CON_STOCK)
    for k, grupo in _grupos_csv(
            filas, lambda f: (norm_texto(f.get("codigo")),
                              norm_serie(f.get("serie")))):
        stock_filas[grupo[0][0]] = pedir(grupo[0][1])

    filas2 = []
    for i, f in enumerate(filas):
        filas2.append([_valor_csv(c, f.get(c)) for c in campos] + [""])
    hojas.append({
        "nombre": "CSV_CON_STOCK",
        "titulo": "VOLCADO DEL CSV + STOCK A FECHA",
        "nota": ("Mismo volcado que la hoja CSV, con 'Stock a fecha' (stock del "
                 "sistema al inicio del dia de esa captura, dbo.fn_stock_articulo) "
                 "solo en la PRIMERA fila de cada Codigo + Serie/Lote: si el mismo "
                 "codigo/lote esta repetido, el resto queda vacio para no sumar dos "
                 "veces el mismo numero. Como en las hojas de detalle, si la clave "
                 "no esta en el sistema el valor es el TOTAL del articulo en el "
                 "almacen. Filas sin valor: almacen sin mapear, fecha faltante o "
                 "codigo de mas de 30 caracteres."),
        "encabezados": encabezados + ["Stock a fecha"],
        "filas": filas2,
        "_stock_filas": stock_filas,
        "_col_stock": len(encabezados) + 1,
    })

    # 3) Agrupado por almacen: stock deduplicado por Codigo + Serie/Lote
    #    dentro del almacen.
    grupos_alm = _grupos_csv(
        filas, lambda f: norm_almacen(f.get("almacen")) or "(vacio)")
    filas3 = []
    for k, grupo in grupos_alm:
        pids = []
        vistos = set()
        for i, f in grupo:
            clave_f = (norm_texto(f.get("codigo")), norm_serie(f.get("serie")))
            if clave_f in vistos:
                continue
            vistos.add(clave_f)
            # Solo las claves que el sistema conoce: las SIN_SISTEMA traen el
            # TOTAL del articulo en el almacen, que repetiria el mismo numero.
            if _serie_raw_csv(f, sistema) is None:
                continue
            pids.append(pedir(f))
        marcas[("alm", k)] = pids
        filas3.append((k, [
            k,
            len(grupo),
            len({norm_texto(f.get("codigo")) for _, f in grupo}),
            num_bonito(_suma_campo(grupo, "conteo")),
            num_bonito(_suma_campo(grupo, "base")),
            "",                                   # stock (se rellena despues)
            min(_fecha_corta(f.get("fecha")) for _, f in grupo),
            _concatena([f.get("ubicacion") for _, f in grupo], 4),
            _concatena([f.get("inventariador") for _, f in grupo], 2),
        ]))
    # Se ordena la pareja (clave, fila) junto: si se ordena la fila sola, el
    # zip con las claves de mas abajo le asigna el stock de OTRO almacen.
    filas3.sort(key=lambda p: (-(p[1][4] or 0), p[0]))
    hojas.append({
        "nombre": "CSV_POR_ALMACEN",
        "titulo": "CSV AGRUPADO POR ALMACEN + STOCK A FECHA",
        "nota": ("Una fila por almacen. 'Stock a fecha' = suma del stock de cada "
                 "Codigo + Serie/Lote del almacen, SOLO de las claves que el "
                 "sistema conoce (las que no estan, SIN_SISTEMA, quedan fuera: su "
                 "valor seria el total del articulo y repetiria el mismo numero); "
                 "cada par cuenta una sola vez, con la fecha de su primera "
                 "captura. 'Fecha mas antigua' es la primera captura del almacen y "
                 "'Ubicaciones' une las distintas ubicaciones contadas. Conteo = "
                 "suma en la presentacion capturada; Conteo Base = suma en "
                 "unidades."),
        "encabezados": ["Almacen", "Filas", "Codigos", "Conteo", "Conteo Base",
                        "Stock a fecha", "Fecha mas antigua", "Ubicaciones",
                        "Inventariadores"],
        "filas": [r for _, r in filas3],
        "_stock_grupos": ("alm", [k for k, _ in filas3]),
        "_col_stock": 6,
    })

    # 4) Agrupado por codigo: stock deduplicado por Serie/Lote dentro del
    #    codigo, con todas sus series/lotes concatenadas.
    grupos_cod = _grupos_csv(filas, lambda f: norm_texto(f.get("codigo")))
    filas4 = []
    for k, grupo in grupos_cod:
        pids = []
        vistos = set()
        for i, f in grupo:
            serie_f = norm_serie(f.get("serie"))
            if serie_f in vistos:
                continue
            vistos.add(serie_f)
            # Solo las claves que el sistema conoce (mismo criterio que
            # TOTALES/POR_CODIGO): la SIN_SISTEMA traeria el total del
            # articulo en el almacen.
            if _serie_raw_csv(f, sistema) is None:
                continue
            pids.append(pedir(f))
        marcas[("cod", k)] = pids
        primera = grupo[0][1]
        filas4.append((k, [
            primera.get("codigo") or k,
            primera.get("descripcion") or "",
            primera.get("marca") or "",
            len(grupo),
            num_bonito(_suma_campo(grupo, "conteo")),
            num_bonito(_suma_campo(grupo, "base")),
            "",                                   # stock (se rellena despues)
            min(_fecha_corta(f.get("fecha")) for _, f in grupo),
            _concatena([f.get("serie") for _, f in grupo], 12),
            _concatena([f.get("almacen") for _, f in grupo], 6),
        ]))
    filas4.sort(key=lambda p: (-(p[1][5] or 0), norm_texto(p[1][0])))
    hojas.append({
        "nombre": "CSV_POR_CODIGO",
        "titulo": "CSV AGRUPADO POR CODIGO + STOCK A FECHA",
        "nota": ("Una fila por codigo de producto. 'Stock a fecha' = suma del stock "
                 "de cada Serie/Lote del codigo, SOLO de las series que el sistema "
                 "conoce (las que no estan, SIN_SISTEMA, quedan fuera: su valor "
                 "seria el total del articulo y repetiria el mismo numero); cada "
                 "serie cuenta una sola vez, con la fecha de su primera captura. "
                 "'Fecha mas antigua' es la primera captura del codigo y "
                 "'Series/Lotes' une todas las series o lotes contados. Conteo = "
                 "suma en la presentacion capturada; Conteo Base = suma en "
                 "unidades."),
        "encabezados": ["Codigo", "Descripcion", "Marca", "Filas", "Conteo",
                        "Conteo Base", "Stock a fecha", "Fecha mas antigua",
                        "Series/Lotes", "Almacenes"],
        "filas": [r for _, r in filas4],
        "_stock_grupos": ("cod", [k for k, _ in filas4]),
        "_col_stock": 7,
    })

    # ---- Stock a fecha (una sola tanda de consultas) ----
    if con_stock:
        stocks = _stock_filas_csv(pedidos, resultados, sistema, config, log=log)
    else:
        stocks = {}
        log("Stock a fecha desactivado (--sin-stock-fecha): hojas del CSV sin stock.")

    i_pid = hojas[1]["_col_stock"] - 1
    for i, pid in hojas[1].get("_stock_filas", {}).items():
        if pid in stocks:
            hojas[1]["filas"][i][i_pid] = num_bonito(stocks[pid])

    for hoja in hojas[2:]:
        tipo, claves = hoja["_stock_grupos"]
        i_col = hoja["_col_stock"] - 1
        for fila, k in zip(hoja["filas"], claves):
            valores = [stocks[pid] for pid in marcas.get((tipo, k), [])
                       if pid in stocks]
            if valores:
                fila[i_col] = num_bonito(sum(valores))

    for hoja in hojas:
        for clave_h in ("_stock_filas", "_stock_grupos", "_col_stock"):
            hoja.pop(clave_h, None)

    return hojas


def escribir_bloque(hoja, fila_titulo, titulo, encabezados, filas,
                    cabecera_fill, cabecera_font, borde, resaltar_ultima=False,
                    columna=1):
    """Escribe un titulo + tabla de encabezados + filas y devuelve la siguiente fila."""
    hoja.cell(row=fila_titulo, column=columna, value=titulo).font = Font(
        bold=True, size=12, color="1F4E79")
    fila = fila_titulo + 1
    for i, encabezado in enumerate(encabezados, start=columna):
        celda = hoja.cell(row=fila, column=i, value=encabezado)
        celda.fill = cabecera_fill
        celda.font = cabecera_font
        celda.alignment = Alignment(horizontal="center", vertical="center")
        celda.border = borde
    fila += 1
    ultima = fila + len(filas) - 1
    for registro in filas:
        for i, valor in enumerate(registro, start=columna):
            celda = hoja.cell(row=fila, column=i, value=valor)
            celda.border = borde
            if resaltar_ultima and fila == ultima:
                celda.font = Font(bold=True)
                celda.fill = PatternFill("solid", fgColor="DDEBF7")
        fila += 1
    return fila + 1


def escribir_excel(resultados, tabla, ruta, meta, totales_almacen, totales_serie,
                   sin_sistema_sin_alm, totales_codigo, hojas_csv=None):
    wb = Workbook()
    delgado = Side(style="thin", color="BFBFBF")
    borde = Border(left=delgado, right=delgado, top=delgado, bottom=delgado)
    cabecera_fill = PatternFill("solid", fgColor="1F4E79")
    cabecera_font = Font(color="FFFFFF", bold=True)

    # Filas de cada hoja de detalle.  RESUMEN, TOTALES y POR_CODIGO son
    # formulas que apuntan a estas hojas, asi que se calculan primero.
    hojas = [
        ("DIFERENCIAS", CAMPOS,
         [r for r in resultados if r["estado"] in ("DIFERENCIA", "REVISAR_DUPLICADO", "SIN_ALMACEN")],
         lambda r: -r["_delta_abs"]),
        ("SIN_SISTEMA", CAMPOS,
         [r for r in resultados if r["estado"] == "SIN_SISTEMA"],
         lambda r: r["codigo"]),
        # Unica hoja con la columna Existencia (stock pendiente de regularizar).
        ("SIN_CONTEO", CAMPOS_SIN_CONTEO,
         [r for r in resultados if r["estado"] == "SIN_CONTEO"],
         lambda r: r["codigo"]),
        ("TODO", CAMPOS,
         [r for r in resultados if isinstance(r.get("base"), (int, float))],
         lambda r: (ESTADOS.index(r["estado"]) if r["estado"] in ESTADOS else 99, r["codigo"])),
    ]
    # Ultima fila de datos de las dos hojas que alimentan las formulas.
    n_todo = len(hojas[3][2]) + 1
    n_conteo = len(hojas[2][2]) + 1
    letras_todo = {c: col_de(CAMPOS, c) for c in
                   ("codigo", "serie", "almacen", "base", "stock_fecha",
                    "diferencia", "estado")}
    letras_conteo = {c: col_de(CAMPOS_SIN_CONTEO, c) for c in
                     ("codigo", "serie", "almacen", "base", "stock_fecha",
                      "diferencia", "estado")}

    # ---- Hoja RESUMEN ----
    ws = wb.active
    ws.title = "RESUMEN"
    ws["A1"] = "REPORTE DE DIFERENCIAS - CONTEOS vs SISTEMA"
    ws["A1"].font = Font(size=14, bold=True, color="1F4E79")
    fila = 3
    for etiqueta, valor in meta:
        ws.cell(row=fila, column=1, value=etiqueta).font = Font(bold=True)
        ws.cell(row=fila, column=2, value=valor)
        fila += 1

    fila += 1
    ws.cell(row=fila, column=1, value="Estado").font = cabecera_font
    ws.cell(row=fila, column=1).fill = cabecera_fill
    ws.cell(row=fila, column=2, value="Registros").font = cabecera_font
    ws.cell(row=fila, column=2).fill = cabecera_fill
    ws.cell(row=fila, column=3, value="Suma diferencia").font = cabecera_font
    ws.cell(row=fila, column=3).fill = cabecera_fill
    fila += 1
    # Conteos y suma de diferencias como formulas: si una fila cambia de
    # IGUAL a DIFERENCIA al corregir un 'Stock a fecha', el RESUMEN se
    # actualiza solo al abrir el libro.
    est_todo = rango_hoja("TODO", letras_todo["estado"], n_todo)
    est_conteo = rango_hoja("SIN_CONTEO", letras_conteo["estado"], n_conteo)
    dif_todo = rango_hoja("TODO", letras_todo["diferencia"], n_todo)
    for estado in ESTADOS:
        c = tabla.get(estado, {"n": 0, "delta": 0.0})
        ws.cell(row=fila, column=1, value=estado)
        ws.cell(row=fila, column=2,
                value="=COUNTIFS({},$A{})+COUNTIFS({},$A{})".format(
                    est_todo, fila, est_conteo, fila))
        if estado == "DIFERENCIA":
            ws.cell(row=fila, column=3,
                    value="=SUMIFS({},{},$A{})".format(dif_todo, est_todo, fila))
        else:
            ws.cell(row=fila, column=3, value="")
        fondo, texto = COLORES.get(estado, ("FFFFFF", "000000"))
        ws.cell(row=fila, column=1).fill = PatternFill("solid", fgColor=fondo)
        ws.cell(row=fila, column=1).font = Font(color=texto, bold=True)
        fila += 1

    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 46
    ws.column_dimensions["C"].width = 18

    # ---- Hoja TOTALES ----
    ws = wb.create_sheet("TOTALES")
    ws["A1"] = "TOTALES POR ALMACEN Y POR SERIE / LOTE"
    ws["A1"].font = Font(size=14, bold=True, color="1F4E79")
    ws["A2"] = ("'Conteo Base' y 'Stock a fecha' suman SOLO las filas comparables del "
                "grupo (las que tienen 'Diferencia'): los SIN_SISTEMA --cuyo 'Stock a "
                "fecha' es el total del articulo en el almacen, que se repetiria una vez "
                "por clave contada-- y los SIN_ALMACEN quedan fuera y se cuentan en "
                "'Sin sistema', asi que Conteo Base - Stock a fecha CIERRA con "
                "'Diferencia' ('Filas con ambos' dice sobre cuantas filas). 'Stock a "
                "fecha' es el stock al inicio del dia de cada captura "
                "(dbo.fn_stock_articulo). Las columnas de numero son FORMULAS sobre las "
                "hojas de detalle: si corriges un 'Stock a fecha' a mano, este resumen se "
                "recalcula al abrirlo en Excel. En la tabla por serie/lote van primero "
                "Codigo y Descripcion y no se consideran las filas sin serie ('-').")
    ws["A2"].font = Font(italic=True, color="595959")

    # La tabla por serie/lote empieza en la columna A (Codigo, Descripcion,
    # Grupo, ...); la de almacen empieza en la columna C para que su 'Grupo'
    # quede alineado con el de la otra tabla (A y B quedan vacias).  En ambas
    # el grupo cae en la columna C: de ahi salen las referencias $C de las
    # formulas.  Los datos empiezan dos filas debajo del titulo (6 y, tras la
    # primera tabla, fila + 2).
    encabezados_serie = [e for _, e in COLUMNAS_TOTALES_SERIE]
    valores_serie = _valores_agrupados(
        totales_serie, COLUMNAS_TOTALES_SERIE, 6, 1, "C", "serie",
        n_todo, n_conteo, letras_todo, letras_conteo, guarda_total=False)
    fila = escribir_bloque(
        ws, 4, "POR SERIE / LOTE  (sin series '-')", encabezados_serie,
        valores_serie,
        cabecera_fill, cabecera_font, borde, resaltar_ultima=True)
    encabezados_tot = [e for _, e in COLUMNAS_TOTALES]
    valores_alm = _valores_agrupados(
        totales_almacen, COLUMNAS_TOTALES, fila + 2, 3, "C", "almacen",
        n_todo, n_conteo, letras_todo, letras_conteo, guarda_total=False)
    escribir_bloque(
        ws, fila, "POR ALMACEN", encabezados_tot,
        valores_alm,
        cabecera_fill, cabecera_font, borde, resaltar_ultima=True, columna=3)

    anchos_tot = {"Codigo": 24, "Descripcion": 52, "Grupo": 34, "Filas": 8,
                  "Conteo Base": 14, "Stock a fecha": 15, "Diferencia": 14,
                  "Filas con ambos": 17, "Sin sistema": 12, "Sin conteo": 12}
    for i, encabezado in enumerate(encabezados_serie, start=1):
        ws.column_dimensions[get_column_letter(i)].width = anchos_tot.get(encabezado, 14)
    # La tabla por almacen se escribe a partir de la columna C: respeta el
    # ancho ya puesto si comparte encabezado.
    for i, encabezado in enumerate(encabezados_tot, start=3):
        letra = get_column_letter(i)
        ws.column_dimensions[letra].width = max(
            ws.column_dimensions[letra].width or 0, anchos_tot.get(encabezado, 14))

    # ---- Hoja POR_CODIGO (gran total por producto) ----
    ws = wb.create_sheet("POR_CODIGO")
    ws["A1"] = "GRAN TOTAL POR CODIGO DE PRODUCTO"
    ws["A1"].font = Font(size=14, bold=True, color="1F4E79")
    ws["A2"] = ("Solo articulos CON conteo base (los que no se contaron no aportan). "
                "'Conteo Base' y 'Stock a fecha' suman SOLO las filas comparables (las "
                "que tienen 'Diferencia'): los SIN_SISTEMA y los SIN_ALMACEN quedan fuera "
                "y se cuentan en 'Sin sistema', asi que Conteo Base - Stock a fecha "
                "CIERRA con 'Diferencia' en cada fila y en el TOTAL. 'Stock a fecha' es "
                "el stock calculado al dia de cada captura (dbo.fn_stock_articulo). Las "
                "columnas de numero son FORMULAS sobre las hojas de detalle: si corriges "
                "un 'Stock a fecha' a mano se recalculan al abrirlo en Excel. Las series "
                "sin conteo se muestran pero no aportan diferencia.")
    ws["A2"].font = Font(italic=True, color="595959")

    encabezados_cod = [e for _, e in COLUMNAS_CODIGO]
    valores_cod = _valores_agrupados(
        totales_codigo, COLUMNAS_CODIGO, 6, 1, "A", "codigo",
        n_todo, n_conteo, letras_todo, letras_conteo, guarda_total=True)
    escribir_bloque(
        ws, 4, "POR CODIGO DE PRODUCTO", encabezados_cod,
        valores_cod,
        cabecera_fill, cabecera_font, borde, resaltar_ultima=True)

    # Diferencia en verde (0) / rojo (!= 0) con formato condicional, para que
    # el color siga a la formula; se salta el TOTAL (ultima fila).
    col_dif = encabezados_cod.index("Diferencia") + 1
    letra_dif = get_column_letter(col_dif)
    if ws.max_row > 6:
        rango_dif = "{0}6:{0}{1}".format(letra_dif, ws.max_row - 1)
        ancla = "{0}6".format(letra_dif)
        ws.conditional_formatting.add(rango_dif, FormulaRule(
            formula=["AND(ISNUMBER({0}),ABS({0})<0.000001)".format(ancla)],
            fill=PatternFill(start_color="C6EFCE", end_color="C6EFCE",
                             fill_type="solid"),
            font=Font(color="006100", bold=True)))
        ws.conditional_formatting.add(rango_dif, FormulaRule(
            formula=["AND(ISNUMBER({0}),ABS({0})>=0.000001)".format(ancla)],
            fill=PatternFill(start_color="FFC7CE", end_color="FFC7CE",
                             fill_type="solid"),
            font=Font(color="9C0006", bold=True)))

    anchos_cod = {"Codigo": 22, "Descripcion": 52, "Filas": 8, "Conteo Base": 14,
                  "Stock a fecha": 15, "Diferencia": 14, "Filas con ambos": 17,
                  "Sin sistema": 12, "Sin conteo": 12}
    for i, encabezado in enumerate(encabezados_cod, start=1):
        ws.column_dimensions[get_column_letter(i)].width = anchos_cod.get(encabezado, 14)
    ws.freeze_panes = "A6"
    if ws.max_row > 6:
        ws.auto_filter.ref = "A5:{}{}".format(
            get_column_letter(len(encabezados_cod)), ws.max_row - 1)

    # ---- Hojas de detalle ----
    # 'TODO' solo muestra lo que tiene Conteo Base: los SIN_CONTEO (en el
    # sistema, sin captura) se quedan en su propia hoja.  Las columnas
    # 'Diferencia' y 'Estado' se escriben como formulas (ver arriba).
    for nombre, campos, filas, orden in hojas:
        hoja = wb.create_sheet(nombre)
        hoja.append([encabezado for _, encabezado in campos])
        for i, (_, encabezado) in enumerate(campos, start=1):
            celda = hoja.cell(row=1, column=i)
            celda.fill = cabecera_fill
            celda.font = cabecera_font
            celda.alignment = Alignment(horizontal="center", vertical="center")
            celda.border = borde

        filas_ordenadas = sorted(filas, key=orden)
        for i, registro in enumerate(filas_ordenadas):
            fila_idx = 2 + i
            valores = []
            for campo, _ in campos:
                valor = registro.get(campo, "")
                if campo == "diferencia":
                    valor = formula_diferencia(fila_idx, campos, registro)
                elif campo == "estado":
                    valor = formula_estado(fila_idx, campos, registro)
                valores.append(valor)
            hoja.append(valores)

        # Colores por estado: el relleno estatico pinta el estado que trae
        # el reporte y el formato condicional lo sigue si la formula cambia.
        col_estado = _indice_de(campos, "estado")
        for i, registro in enumerate(filas_ordenadas):
            fila_idx = 2 + i
            fondo, texto = COLORES.get(registro.get("estado"), ("FFFFFF", "000000"))
            celda = hoja.cell(row=fila_idx, column=col_estado)
            celda.fill = PatternFill("solid", fgColor=fondo)
            celda.font = Font(color=texto, bold=True)
            for col_idx in range(1, len(campos) + 1):
                hoja.cell(row=fila_idx, column=col_idx).border = borde

        letra_estado = get_column_letter(col_estado)
        rango_estado = "{0}2:{0}{1}".format(letra_estado, hoja.max_row)
        for estado, (fondo, texto) in COLORES.items():
            hoja.conditional_formatting.add(rango_estado, CellIsRule(
                operator="equal", formula=['"{}"'.format(estado)],
                fill=PatternFill(start_color=fondo, end_color=fondo,
                                 fill_type="solid"),
                font=Font(color=texto, bold=True)))

        # Anchos
        anchos = {
            "Codigo": 16, "Descripcion": 52, "Marca": 24, "Serie/Lote": 14,
            "Almacen": 30, "Presentacion": 14, "Und x Present": 13, "Conteo": 10,
            "Conteo Base": 12, "Existencia": 12, "Diferencia": 12,
            "Stock a fecha": 14,
            "Mov. posterior": 14,
            "Fecha conteo": 13,
            "Estado": 20,
            "Observacion": 62, "Ubicaciones": 26, "Inventariadores": 30, "Filas conteo": 12,
        }
        for i, (_, encabezado) in enumerate(campos, start=1):
            hoja.column_dimensions[get_column_letter(i)].width = anchos.get(encabezado, 16)

        hoja.freeze_panes = "A2"
        if hoja.max_row > 1:
            hoja.auto_filter.ref = "A1:{}{}".format(get_column_letter(len(campos)), hoja.max_row)

    # ---- Hoja SIN_SISTEMA_SIN_ALMACEN ----
    hoja = wb.create_sheet("SIN_SISTEMA_SIN_ALMACEN")
    hoja["A1"] = "CONTADO PERO NO ESTA EN EL SISTEMA (cruzado sin considerar el almacen)"
    hoja["A1"].font = Font(size=13, bold=True, color="1F4E79")
    hoja["A2"] = ("'Diferencia' = Conteo Base - Stock a fecha en los almacenes donde el "
                  "sistema si tiene el articulo (cuando se calculo; si la fila no tiene "
                  "fecha o no se pudo consultar, queda vacia). Es una formula: si corriges "
                  "el 'Stock a fecha' se recalcula al abrir el libro en Excel.")
    hoja["A2"].font = Font(italic=True, color="595959")
    encabezados_sin_alm = [e for _, e in COLUMNAS_SIN_ALM]
    # Los datos empiezan en la fila 5 (titulo 3, encabezados 4).
    col_base_sla = col_de(COLUMNAS_SIN_ALM, "base")
    col_stock_sla = col_de(COLUMNAS_SIN_ALM, "stock_fecha")
    valores_sin_alm = []
    for i, r in enumerate(sin_sistema_sin_alm):
        fila_idx = 5 + i
        valores = []
        for c, _ in COLUMNAS_SIN_ALM:
            valor = r.get(c, "")
            if c == "diferencia":
                valor = ('=IF(AND(ISNUMBER({b}{f}),ISNUMBER({s}{f})),'
                         '{b}{f}-{s}{f},"")').format(
                    b=col_base_sla, s=col_stock_sla, f=fila_idx)
            valores.append(valor)
        valores_sin_alm.append(valores)
    escribir_bloque(
        hoja, 3, "Se busca por Codigo + Serie/Lote en cualquier almacen",
        encabezados_sin_alm,
        valores_sin_alm,
        cabecera_fill, cabecera_font, borde)

    col_existe = encabezados_sin_alm.index("Existe en sistema") + 1
    for fila_idx in range(5, hoja.max_row + 1):
        celda = hoja.cell(row=fila_idx, column=col_existe)
        if celda.value == "Si":
            celda.fill = PatternFill("solid", fgColor="C6EFCE")
            celda.font = Font(color="006100", bold=True)
        elif celda.value == "No":
            celda.fill = PatternFill("solid", fgColor="FFEB9C")
            celda.font = Font(color="9C6500", bold=True)

    anchos_sin_alm = {
        "Codigo": 16, "Descripcion": 50, "Serie/Lote": 14, "Almacen (conteo)": 30,
        "Presentacion": 13, "Conteo": 10, "Conteo Base": 12, "Fecha conteo": 13,
        "Existe en sistema": 17, "Almacen(es) del sistema": 44,
        "Stock a fecha": 14, "Mov. posterior": 14, "Diferencia": 12,
        "Observacion": 56,
    }
    for i, encabezado in enumerate(encabezados_sin_alm, start=1):
        hoja.column_dimensions[get_column_letter(i)].width = anchos_sin_alm.get(encabezado, 16)
    hoja.freeze_panes = "A5"
    if hoja.max_row > 4:
        hoja.auto_filter.ref = "A4:{}{}".format(
            get_column_letter(len(encabezados_sin_alm)), hoja.max_row)

    # ---- Hojas con el volcado del CSV (crudo y agrupados) ----
    for hoja_csv in (hojas_csv or []):
        ws = wb.create_sheet(hoja_csv["nombre"])
        ws["A1"] = hoja_csv["titulo"]
        ws["A1"].font = Font(size=14, bold=True, color="1F4E79")
        ws["A2"] = hoja_csv["nota"]
        ws["A2"].font = Font(italic=True, color="595959")
        enc_csv = hoja_csv["encabezados"]
        escribir_bloque(
            ws, 4, hoja_csv["nombre"], enc_csv, hoja_csv["filas"],
            cabecera_fill, cabecera_font, borde)
        for i, encabezado in enumerate(enc_csv, start=1):
            ancho = len(str(encabezado))
            for fila in hoja_csv["filas"][:400]:
                valor = fila[i - 1] if i - 1 < len(fila) else ""
                ancho = max(ancho, len(str(valor)) if valor is not None else 0)
            ws.column_dimensions[get_column_letter(i)].width = min(
                max(ancho + 2, 10), 46)
        for fila in ws.iter_rows(min_row=6, max_row=ws.max_row,
                                 max_col=len(enc_csv)):
            for celda in fila:
                if isinstance(celda.value, (int, float)):
                    celda.number_format = "#,##0.###"
        ws.freeze_panes = "A6"
        if ws.max_row > 5:
            ws.auto_filter.ref = "A5:{}{}".format(
                get_column_letter(len(enc_csv)), ws.max_row)

    # openpyxl escribe las formulas sin valor calculado: se pide a Excel que
    # recalcule todo al abrir (necesario tambien para LibreOffice).
    try:
        wb.calculation.fullCalcOnLoad = True
    except AttributeError:
        pass
    wb.save(ruta)


def escribir_csvs(resultados, tabla, ruta_base):
    """Alternativa cuando openpyxl no esta instalado."""
    rutas = []
    grupos = {
        "_diferencias": ([r for r in resultados
                          if r["estado"] in ("DIFERENCIA", "REVISAR_DUPLICADO", "SIN_ALMACEN")], CAMPOS),
        "_sin_sistema": ([r for r in resultados if r["estado"] == "SIN_SISTEMA"], CAMPOS),
        "_sin_conteo": ([r for r in resultados if r["estado"] == "SIN_CONTEO"],
                        CAMPOS_SIN_CONTEO),
        "_todo": ([r for r in resultados if isinstance(r.get("base"), (int, float))], CAMPOS),
    }
    for sufijo, (filas, campos) in grupos.items():
        ruta = ruta_base + sufijo + ".csv"
        with open(ruta, "w", encoding="utf-8-sig", newline="") as f:
            escritor = csv.DictWriter(f, fieldnames=[c for c, _ in campos], extrasaction="ignore")
            escritor.writeheader()
            for fila in filas:
                escritor.writerow({c: fila.get(c, "") for c, _ in campos})
        rutas.append(ruta)
    return rutas


# ---------------------------------------------------------------------------
# Configuracion y ejecucion
# ---------------------------------------------------------------------------
def ruta_env():
    """Primera ruta de .env que exista: junto al script/.exe, su carpeta padre,
    o el directorio de trabajo. Asi el .exe empaquetado (utiles/dist/) tambien
    encuentra utiles/.env, y al distribuirlo basta poner .env junto al .exe."""
    candidatos = [
        os.path.join(AQUI, ".env"),
        os.path.join(os.path.dirname(AQUI), ".env"),
        os.path.join(os.getcwd(), ".env"),
    ]
    for ruta in candidatos:
        if os.path.exists(ruta):
            return ruta
    return candidatos[0]


def construir_config(args=None):
    """Defaults <- utiles/.env <- argumentos de linea de comandos."""
    config = dict(DEFAULTS)
    config.update(cargar_env(ruta_env()))
    if args is not None:
        if args.sp:
            config["SQL_SP"] = args.sp
        if args.server:
            config["SQL_SERVER"] = args.server
        if args.database:
            config["SQL_DATABASE"] = args.database
        if args.driver:
            config["SQL_DRIVER"] = args.driver
        if args.user and args.password:
            config["SQL_AUTH"] = "sql"
            config["SQL_USER"] = args.user
            config["SQL_PASSWORD"] = args.password
    return config


def ejecutar(ruta_conteos, ruta_sistema=None, barrido=None, salida=None,
             config=None, stock_fecha=True, log=print):
    """Corre todo el circuito y devuelve la ruta del reporte generado."""
    if not ruta_conteos:
        raise SystemExit("Falta el CSV de conteos.")
    if not os.path.exists(ruta_conteos):
        raise SystemExit("No existe el CSV de conteos: {}".format(ruta_conteos))
    if ruta_sistema and not os.path.exists(ruta_sistema):
        raise SystemExit("No existe el CSV del sistema: {}".format(ruta_sistema))
    if config is None:
        config = construir_config()

    # 1. Sistema
    if ruta_sistema:
        filas_sistema = leer_sistema_csv(ruta_sistema, log=log)
        origen = os.path.basename(ruta_sistema)
    else:
        if not config["SQL_SERVER"] or not config["SQL_DATABASE"]:
            raise SystemExit(
                "Falta la conexion a SQL Server.\n"
                "Copia utiles/.env.example a utiles/.env y completa SQL_SERVER y SQL_DATABASE,\n"
                "o indica un CSV del sistema con el volcado del exec."
            )
        filas_sistema = ejecutar_sp(config, log=log)
        origen = "EXEC {} @ {}".format(config["SQL_SP"], config["SQL_SERVER"])

    sistema, advertencias = agrupar_sistema(filas_sistema)
    log("Claves de sistema (deduplicadas): {}".format(len(sistema)))
    if advertencias:
        log("Advertencias: {}".format(len(advertencias)))
        for a in advertencias[:10]:
            log("  - " + a)

    # 2. Conteos
    filas_conteo = leer_conteos(ruta_conteos, barrido, log=log)
    if not filas_conteo:
        raise SystemExit("El CSV de conteos no tiene registros.")
    barridos = detectar_barridos(filas_conteo)
    grupos = agrupar_conteos(filas_conteo)
    log("Claves de conteo: {}".format(len(grupos)))

    # 3. Cruce
    idx = indice_codigo_serie(sistema)
    resultados = cruzar(grupos, sistema, idx)

    # 3a. Descripcion/marca de las filas sin ellas (SIN_CONTEO): el exec del
    #     sistema no trae esas columnas.  Maestra AL0007ARTI + CSV de conteos.
    completar_descripciones(resultados, filas_conteo, config, log=log)

    # 3b. Stock al inicio del dia del conteo (dbo.fn_stock_articulo).  A partir
    #     de aqui 'Diferencia' y el estado salen de AHORA, no de la existencia
    #     actual: la diferencia es al dia de la captura.
    if stock_fecha:
        n_stock, sin_stock = consultar_stock_fecha(config, resultados, log=log)
    else:
        n_stock, sin_stock = 0, 0

    tabla = resumen(resultados)

    log("")
    log("=== RESUMEN ===")
    for estado in ESTADOS:
        c = tabla.get(estado, {"n": 0, "delta": 0.0})
        extra = ""
        if estado == "DIFERENCIA":
            extra = "   (suma de diferencias: {})".format(num_bonito(c["delta"]))
        log("  {:<20} {:>6}{}".format(estado, c["n"], extra))

    # 4. Hojas nuevas
    totales_almacen = armar_totales(resultados, "almacen")
    # Por serie/lote se excluye '-' (conteo sin serie) y se agrega el articulo.
    totales_serie = armar_totales(resultados, "serie", excluir="-", con_articulo=True)
    sin_sistema_sin_alm = revisar_sin_almacen(resultados, sistema, idx)
    if stock_fecha:
        consultar_stock_fecha_sin_alm(config, sin_sistema_sin_alm, sistema, log=log)
        # Con el stock a fecha ya calculado se puede ordenar por magnitud.
        sin_sistema_sin_alm.sort(
            key=lambda f: (not f["_existe"], -f["_delta_abs"], f["codigo"]))
    totales_codigo = armar_totales_codigo(resultados)
    # Filas que entran a la hoja TODO: solo las que tienen Conteo Base.
    filas_todo = [r for r in resultados if isinstance(r.get("base"), (int, float))]

    # 4b. Hojas con el volcado del CSV (crudo y agrupados) + stock a fecha.
    hojas_csv = None
    if Workbook is not None:
        hojas_csv = preparar_hojas_csv(
            filas_conteo, resultados, sistema, config,
            con_stock=stock_fecha, log=log)

    # 5. Salida
    if salida:
        ruta_salida = salida
    else:
        ruta_salida = os.path.join(os.path.dirname(os.path.abspath(ruta_conteos)),
                                   "reporte_diferencias.xlsx")

    meta = [
        ("Generado", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("CSV de conteos", os.path.basename(ruta_conteos)),
        ("Filas de conteo", len(filas_conteo)),
        ("Claves de conteo", len(grupos)),
        ("Origen del sistema", origen),
        ("Claves de sistema", len(sistema)),
        ("Barridos presentes", ", ".join(barridos) if barridos else "-"),
        ("Filas en TODO (solo con Conteo Base)",
         "{} de {}".format(len(filas_todo), len(resultados))),
    ]
    if stock_fecha:
        meta.append((
            "Base de la diferencia",
            "Stock a fecha (dbo.fn_stock_articulo), al inicio del dia de cada captura"))
        if n_stock:
            meta.append(("Filas con stock a fecha", n_stock))
        elif sin_stock:
            meta.append((
                "Stock a fecha",
                "no calculado: la diferencia quedo contra la existencia actual"))
        if sin_stock:
            meta.append((
                "Filas sin stock a fecha",
                "{} (almacen sin mapear): diferencia contra la existencia actual".format(
                    sin_stock)))
    else:
        meta.append((
            "Base de la diferencia",
            "Existencia actual (--sin-stock-fecha: sin recalcular al dia del conteo)"))

    if Workbook is not None:
        escribir_excel(resultados, tabla, ruta_salida, meta,
                       totales_almacen, totales_serie, sin_sistema_sin_alm,
                       totales_codigo, hojas_csv=hojas_csv)
        log("")
        log("Reporte generado: {}".format(ruta_salida))
    else:
        base = os.path.splitext(ruta_salida)[0]
        rutas = escribir_csvs(resultados, tabla, base)
        log("")
        log("openpyxl no esta instalado; se generaron CSV en vez de Excel.")
        log("  pip install openpyxl   -> para obtener el reporte en Excel")
        for r in rutas:
            log("  " + r)
        ruta_salida = rutas[0] if rutas else ruta_salida

    return ruta_salida


# ---------------------------------------------------------------------------
# Ventana grafica
# ---------------------------------------------------------------------------
def modo_gui(contenedor=None):
    """Interfaz grafica: elegir los archivos, generar el reporte y ver el log.

    Si se pasa `contenedor` (p. ej. una pestaña de app_inventario.py) se monta
    ahi y NO entra a mainloop; sin contenedor crea su propia ventana.
    """
    import queue
    import threading
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
    except ImportError:
        sys.exit(
            "tkinter no esta disponible en esta instalacion de Python.\n"
            "Usa la linea de comandos:\n"
            "  python utiles/diferencias.py conteos.csv"
        )

    propio = contenedor is None
    if propio:
        contenedor = tk.Tk()
        contenedor.title("Diferencias: conteos vs sistema de almacen")
        contenedor.geometry("840x620")
    raiz = contenedor.winfo_toplevel()

    config = construir_config()
    cola = queue.Queue()
    ultima = {"ruta": None}

    marco = ttk.Frame(contenedor, padding=12)
    marco.pack(fill="both", expand=True)
    marco.columnconfigure(1, weight=1)
    marco.rowconfigure(7, weight=1)

    def explorar(var, guardar=False, titulo="Seleccionar archivo"):
        if guardar:
            ruta = filedialog.asksaveasfilename(
                title=titulo, defaultextension=".xlsx",
                filetypes=[("Excel", "*.xlsx"), ("Todos", "*.*")])
        else:
            ruta = filedialog.askopenfilename(
                title=titulo, filetypes=[("CSV", "*.csv"), ("Todos", "*.*")])
        if ruta:
            var.set(ruta)

    var_conteos = tk.StringVar()
    var_sistema = tk.StringVar()
    var_barrido = tk.StringVar()
    var_salida = tk.StringVar()
    var_estado = tk.StringVar(value="Listo")

    ttk.Label(marco, text="CSV de conteos (app):").grid(row=0, column=0, sticky="w", pady=4)
    ttk.Entry(marco, textvariable=var_conteos).grid(
        row=0, column=1, sticky="ew", pady=4, padx=(6, 6))
    ttk.Button(marco, text="...", width=4,
               command=lambda: explorar(var_conteos)).grid(row=0, column=2)

    ttk.Label(marco, text="CSV del sistema:").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Entry(marco, textvariable=var_sistema).grid(
        row=1, column=1, sticky="ew", pady=4, padx=(6, 6))
    ttk.Button(marco, text="...", width=4,
               command=lambda: explorar(var_sistema)).grid(row=1, column=2)
    ttk.Label(marco, text="vacio = consultar SQL Server (.env)",
              foreground="#666666").grid(row=1, column=3, sticky="w", padx=(4, 0))

    ttk.Label(marco, text="Barrido (opcional):").grid(row=2, column=0, sticky="w", pady=4)
    ttk.Entry(marco, textvariable=var_barrido).grid(
        row=2, column=1, sticky="ew", pady=4, padx=(6, 6))
    ttk.Label(marco, text="vacio = todos los del CSV",
              foreground="#666666").grid(row=2, column=3, sticky="w", padx=(4, 0))

    ttk.Label(marco, text="Reporte de salida:").grid(row=3, column=0, sticky="w", pady=4)
    ttk.Entry(marco, textvariable=var_salida).grid(
        row=3, column=1, sticky="ew", pady=4, padx=(6, 6))
    ttk.Button(marco, text="...", width=4,
               command=lambda: explorar(var_salida, guardar=True,
                                        titulo="Guardar reporte como")
               ).grid(row=3, column=2)
    ttk.Label(marco, text="vacio = junto al CSV de conteos",
              foreground="#666666").grid(row=3, column=3, sticky="w", padx=(4, 0))

    botones = ttk.Frame(marco)
    botones.grid(row=4, column=0, columnspan=4, sticky="w", pady=(12, 4))
    btn_generar = ttk.Button(botones, text="Generar reporte")
    btn_generar.pack(side="left")
    btn_abrir = ttk.Button(botones, text="Abrir reporte", state="disabled")
    btn_abrir.pack(side="left", padx=(8, 0))

    ttk.Label(marco, textvariable=var_estado).grid(
        row=5, column=0, columnspan=4, sticky="w", pady=(4, 0))

    if config["SQL_SERVER"]:
        estado_sql = "SQL Server: {} / {}  (utiles/.env)".format(
            config["SQL_SERVER"], config["SQL_DATABASE"])
    else:
        estado_sql = "SQL Server sin configurar: completa utiles/.env o usa un CSV del sistema"
    ttk.Label(marco, text=estado_sql, foreground="#666666").grid(
        row=6, column=0, columnspan=4, sticky="w", pady=(2, 6))

    caja = ttk.Frame(marco)
    caja.grid(row=7, column=0, columnspan=4, sticky="nsew")
    caja.rowconfigure(0, weight=1)
    caja.columnconfigure(0, weight=1)
    texto = tk.Text(caja, height=14, wrap="word")
    texto.grid(row=0, column=0, sticky="nsew")
    scroll = ttk.Scrollbar(caja, command=texto.yview)
    scroll.grid(row=0, column=1, sticky="ns")
    texto.configure(yscrollcommand=scroll.set)

    def log(mensaje):
        cola.put(str(mensaje))

    def trabajo(valores):
        try:
            ruta = ejecutar(config=config, log=log, **valores)
            cola.put("LISTO|" + ruta)
        except SystemExit as e:
            cola.put("ERROR|" + (str(e) or "Operacion cancelada."))
        except Exception as e:      # noqa: BLE001 - se muestra en la ventana
            cola.put("ERROR|" + "{}: {}".format(type(e).__name__, e))

    def generar():
        if not var_conteos.get().strip():
            messagebox.showwarning("Falta el CSV",
                                   "Selecciona el CSV de conteos descargado de la app.")
            return
        valores = {
            "ruta_conteos": var_conteos.get().strip(),
            "ruta_sistema": var_sistema.get().strip() or None,
            "barrido": var_barrido.get().strip() or None,
            "salida": var_salida.get().strip() or None,
        }
        texto.delete("1.0", "end")
        btn_abrir.config(state="disabled")
        btn_generar.config(state="disabled")
        var_estado.set("Generando el reporte...")
        threading.Thread(target=trabajo, args=(valores,), daemon=True).start()

    def abrir():
        if not ultima["ruta"]:
            return
        try:
            os.startfile(ultima["ruta"])
        except AttributeError:
            messagebox.showinfo("Reporte generado", ultima["ruta"])

    def vaciar():
        while True:
            try:
                mensaje = cola.get_nowait()
            except queue.Empty:
                break
            if mensaje.startswith("LISTO|"):
                ruta = mensaje.split("|", 1)[1]
                ultima["ruta"] = ruta
                var_estado.set("Reporte generado: " + os.path.basename(ruta))
                btn_generar.config(state="normal")
                btn_abrir.config(state="normal")
                continue
            if mensaje.startswith("ERROR|"):
                error = mensaje.split("|", 1)[1]
                var_estado.set("No se pudo generar el reporte")
                btn_generar.config(state="normal")
                texto.insert("end", "ERROR: " + error + "\n")
                texto.see("end")
                messagebox.showerror("No se pudo generar", error)
                continue
            texto.insert("end", mensaje + "\n")
            texto.see("end")
        raiz.after(100, vaciar)

    btn_generar.config(command=generar)
    btn_abrir.config(command=abrir)
    raiz.after(100, vaciar)
    if propio:
        raiz.mainloop()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Cruza los conteos capturados contra las existencias del sistema "
                    "(sin argumentos abre la ventana grafica)"
    )
    parser.add_argument("conteos", nargs="?",
                        help="CSV exportado desde la app (Descargar capturas)")
    parser.add_argument("--sistema", default=None,
                        help="CSV del exec (CODIGO,SERIE_LOTE,ALMACEN,EXISTENCIA) en vez de consultar SQL Server")
    parser.add_argument("--salida", "-o", default=None,
                        help="Archivo de salida (default: reporte_diferencias.xlsx junto al CSV)")
    parser.add_argument("--barrido", default=None,
                        help="Filtrar por nombre de barrido")
    parser.add_argument("--sp", default=None, help="Nombre del SP (default: QINVENTARIO_MINIMO)")
    parser.add_argument("--sin-stock-fecha", action="store_true",
                        help="No calcular las columnas de stock a fecha del conteo "
                             "(dbo.fn_stock_articulo)")
    parser.add_argument("--server", default=None, help="Servidor SQL (ej: MI_SERVIDOR\\SQLEXPRESS)")
    parser.add_argument("--database", default=None, help="Nombre de la base de datos")
    parser.add_argument("--driver", default=None, help="Driver ODBC")
    parser.add_argument("--user", default=None, help="Usuario SQL (si no usa Windows Auth)")
    parser.add_argument("--password", default=None, help="Password SQL")
    args = parser.parse_args()

    if not args.conteos:
        modo_gui()
        return

    ejecutar(
        ruta_conteos=args.conteos,
        ruta_sistema=args.sistema,
        barrido=args.barrido,
        salida=args.salida,
        config=construir_config(args),
        stock_fecha=not args.sin_stock_fecha,
        log=print,
    )


if __name__ == "__main__":
    main()
