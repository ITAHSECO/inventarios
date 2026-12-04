#!/usr/bin/env python3
"""
Post-proceso de diferencias: conteos capturados en campo vs existencias del sistema.

Cruza el CSV exportado desde la app (contenidos capturados por los inventariadores)
contra la existencia que devuelve el sistema de almacen (EXEC QINVENTARIO_MINIMO)
y genera un reporte Excel con las categorias de diferencias.

Uso:
  python utiles/diferencias.py conteos.csv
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
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    Workbook = None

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
    ("existencia", "Existencia"),
    ("diferencia", "Diferencia"),
    ("estado", "Estado"),
    ("observacion", "Observacion"),
    ("ubicaciones", "Ubicaciones"),
    ("inventariadores", "Inventariadores"),
    ("filas", "Filas conteo"),
]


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


def norm_almacen(valor):
    """Iguala almacen: acepta codigo (0001) o descripcion (ALMACEN PRINCIPAL)."""
    t = norm_texto(valor)
    if t in ("", "NONE", "NULL"):
        return ""
    if t in ALMACENES:
        return ALMACENES[t]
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


def clave(codigo, serie, almacen):
    return "{}|{}|{}".format(norm_texto(codigo), norm_serie(serie), norm_almacen(almacen))


def ejecutar_sp(config):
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

    print("Conectando a {} / {} ...".format(config["SQL_SERVER"], config["SQL_DATABASE"]))
    try:
        conn = pyodbc.connect(";".join(partes))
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

    print("Ejecutando EXEC {} ...".format(sp))
    try:
        cursor = conn.cursor()
        cursor.execute("EXEC {}".format(sp))
        columnas = [d[0] for d in cursor.description]
        filas = [dict(zip(columnas, fila)) for fila in cursor.fetchall()]
    except pyodbc.Error as e:
        conn.close()
        sys.exit("Error al ejecutar EXEC {}:\n  {}".format(sp, e))
    conn.close()
    print("Registros del sistema: {}".format(len(filas)))
    return filas


def leer_sistema_csv(ruta):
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
    print("Registros del sistema (archivo): {}".format(len(filas)))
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


def leer_conteos(ruta, barrido_filtro=None):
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
        print("Filtro de barrido {!r}: {} -> {} filas".format(barrido_filtro, antes, len(filas)))
        if not filas:
            sys.exit("Ningun registro coincide con el barrido {!r}.".format(barrido_filtro))

    print("Registros de conteo: {}".format(len(filas)))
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
                      'inconsistente'}; si el sistema repite una clave con
    existencias distintas se queda con la mayor y se marca 'inconsistente'.
    """
    sistema = {}
    advertencias = []
    for fila in filas:
        codigo = fila.get("CODIGO")
        serie = fila.get("SERIE_LOTE")
        almacen = fila.get("ALMACEN")
        existencia = parse_numero(fila.get("EXISTENCIA"))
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
            continue
        sistema[k] = {
            "existencia": existencia,
            "codigo": norm_texto(codigo),
            "serie": norm_serie(serie),
            "serie_raw": "" if serie is None else str(serie).strip(),
            "almacen": norm_almacen(almacen),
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
def cruzar(grupos_conteo, sistema):
    idx_codigo_serie = {}
    for k in sistema:
        partes = k.split("|")
        idx_codigo_serie.setdefault("{}|{}".format(partes[0], partes[1]), []).append(k)

    resultados = []
    usadas = set()   # claves de sistema que ya tienen conteo (directo o por fallback)

    for k, grupo in grupos_conteo.items():
        obs = []
        reg = sistema.get(k)

        if reg is None and grupo["almacen_vacio"]:
            candidatos = idx_codigo_serie.get("{}|{}".format(grupo["codigo"], grupo["serie_norm"]), [])
            if len(candidatos) == 1:
                reg = sistema[candidatos[0]]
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
            "estado": estado,
            "observacion": "; ".join(obs),
            "ubicaciones": ", ".join(grupo["ubicaciones"][:4]) + (
                " (+{})".format(len(grupo["ubicaciones"]) - 4) if len(grupo["ubicaciones"]) > 4 else ""),
            "inventariadores": ", ".join(grupo["inventariadores"][:2]) + (
                " (+{})".format(len(grupo["inventariadores"]) - 2)
                if len(grupo["inventariadores"]) > 2 else ""),
            "filas": grupo["filas"],
            "_sistema_clave": k if reg is not None else None,
            "_delta_abs": abs(diferencia) if diferencia is not None else 0.0,
        })

    # Filas del sistema sin conteo
    for k, reg in sistema.items():
        if k in grupos_conteo or k in usadas:
            continue
        partes = k.split("|")
        resultados.append({
            "codigo": partes[0],
            "descripcion": "",
            "marca": "",
            "serie": reg["serie_raw"] or "-",
            "almacen": reg["almacen"],
            "presentacion": "",
            "factor": "",
            "conteo": "",
            "base": "",
            "existencia": num_bonito(reg["existencia"]),
            "diferencia": "",
            "estado": "SIN_CONTEO",
            "observacion": "En el sistema; aun no tiene conteo capturado",
            "ubicaciones": "",
            "inventariadores": "",
            "filas": 0,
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
                nota = "Existencia compartida con otro conteo ({} cruces)".format(len(lista))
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


def escribir_excel(resultados, tabla, ruta, meta):
    wb = Workbook()
    delgado = Side(style="thin", color="BFBFBF")
    borde = Border(left=delgado, right=delgado, top=delgado, bottom=delgado)
    cabecera_fill = PatternFill("solid", fgColor="1F4E79")
    cabecera_font = Font(color="FFFFFF", bold=True)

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
    for estado in ESTADOS:
        c = tabla.get(estado, {"n": 0, "delta": 0.0})
        ws.cell(row=fila, column=1, value=estado)
        ws.cell(row=fila, column=2, value=c["n"])
        ws.cell(row=fila, column=3, value=num_bonito(c["delta"]) if estado == "DIFERENCIA" else "")
        fondo, texto = COLORES.get(estado, ("FFFFFF", "000000"))
        ws.cell(row=fila, column=1).fill = PatternFill("solid", fgColor=fondo)
        ws.cell(row=fila, column=1).font = Font(color=texto, bold=True)
        fila += 1

    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 46
    ws.column_dimensions["C"].width = 18

    # ---- Hojas de detalle ----
    hojas = [
        ("DIFERENCIAS",
         [r for r in resultados if r["estado"] in ("DIFERENCIA", "REVISAR_DUPLICADO", "SIN_ALMACEN")],
         lambda r: -r["_delta_abs"]),
        ("SIN_SISTEMA",
         [r for r in resultados if r["estado"] == "SIN_SISTEMA"],
         lambda r: r["codigo"]),
        ("SIN_CONTEO",
         [r for r in resultados if r["estado"] == "SIN_CONTEO"],
         lambda r: r["codigo"]),
        ("TODO", resultados,
         lambda r: (ESTADOS.index(r["estado"]) if r["estado"] in ESTADOS else 99, r["codigo"])),
    ]

    for nombre, filas, orden in hojas:
        hoja = wb.create_sheet(nombre)
        hoja.append([encabezado for _, encabezado in CAMPOS])
        for i, (_, encabezado) in enumerate(CAMPOS, start=1):
            celda = hoja.cell(row=1, column=i)
            celda.fill = cabecera_fill
            celda.font = cabecera_font
            celda.alignment = Alignment(horizontal="center", vertical="center")
            celda.border = borde

        for registro in sorted(filas, key=orden):
            hoja.append([registro.get(campo, "") for campo, _ in CAMPOS])

        # Colores por estado
        col_estado = [c for c, (campo, _) in enumerate(CAMPOS, start=1) if campo == "estado"][0]
        for fila_idx in range(2, hoja.max_row + 1):
            celda = hoja.cell(row=fila_idx, column=col_estado)
            fondo, texto = COLORES.get(celda.value, ("FFFFFF", "000000"))
            celda.fill = PatternFill("solid", fgColor=fondo)
            celda.font = Font(color=texto, bold=True)
            for col_idx in range(1, len(CAMPOS) + 1):
                hoja.cell(row=fila_idx, column=col_idx).border = borde

        # Anchos
        anchos = {
            "Codigo": 16, "Descripcion": 52, "Marca": 24, "Serie/Lote": 14,
            "Almacen": 30, "Presentacion": 14, "Und x Present": 13, "Conteo": 10,
            "Conteo Base": 12, "Existencia": 12, "Diferencia": 12, "Estado": 20,
            "Observacion": 62, "Ubicaciones": 26, "Inventariadores": 30, "Filas conteo": 12,
        }
        for i, (_, encabezado) in enumerate(CAMPOS, start=1):
            hoja.column_dimensions[get_column_letter(i)].width = anchos.get(encabezado, 16)

        hoja.freeze_panes = "A2"
        if hoja.max_row > 1:
            hoja.auto_filter.ref = "A1:{}{}".format(get_column_letter(len(CAMPOS)), hoja.max_row)

    wb.save(ruta)


def escribir_csvs(resultados, tabla, ruta_base):
    """Alternativa cuando openpyxl no esta instalado."""
    rutas = []
    grupos = {
        "_diferencias": [r for r in resultados if r["estado"] in ("DIFERENCIA", "REVISAR_DUPLICADO", "SIN_ALMACEN")],
        "_sin_sistema": [r for r in resultados if r["estado"] == "SIN_SISTEMA"],
        "_sin_conteo": [r for r in resultados if r["estado"] == "SIN_CONTEO"],
        "_todo": resultados,
    }
    for sufijo, filas in grupos.items():
        ruta = ruta_base + sufijo + ".csv"
        with open(ruta, "w", encoding="utf-8-sig", newline="") as f:
            escritor = csv.DictWriter(f, fieldnames=[c for c, _ in CAMPOS], extrasaction="ignore")
            escritor.writeheader()
            for fila in filas:
                escritor.writerow({c: fila.get(c, "") for c, _ in CAMPOS})
        rutas.append(ruta)
    return rutas


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Cruza los conteos capturados contra las existencias del sistema"
    )
    parser.add_argument("conteos", help="CSV exportado desde la app (Descargar capturas)")
    parser.add_argument("--sistema", default=None,
                        help="CSV del exec (CODIGO,SERIE_LOTE,ALMACEN,EXISTENCIA) en vez de consultar SQL Server")
    parser.add_argument("--salida", "-o", default=None,
                        help="Archivo de salida (default: reporte_diferencias.xlsx junto al CSV)")
    parser.add_argument("--barrido", default=None,
                        help="Filtrar por nombre de barrido")
    parser.add_argument("--sp", default=None, help="Nombre del SP (default: QINVENTARIO_MINIMO)")
    parser.add_argument("--server", default=None, help="Servidor SQL (ej: MI_SERVIDOR\\SQLEXPRESS)")
    parser.add_argument("--database", default=None, help="Nombre de la base de datos")
    parser.add_argument("--driver", default=None, help="Driver ODBC")
    parser.add_argument("--user", default=None, help="Usuario SQL (si no usa Windows Auth)")
    parser.add_argument("--password", default=None, help="Password SQL")
    args = parser.parse_args()

    if not os.path.exists(args.conteos):
        sys.exit("No existe el CSV de conteos: {}".format(args.conteos))
    if args.sistema and not os.path.exists(args.sistema):
        sys.exit("No existe el CSV del sistema: {}".format(args.sistema))

    # 1. Configuracion: .env <- argumentos
    config = dict(DEFAULTS)
    config.update(cargar_env(os.path.join(AQUI, ".env")))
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

    # 2. Sistema
    if args.sistema:
        filas_sistema = leer_sistema_csv(args.sistema)
        origen = os.path.basename(args.sistema)
    else:
        if not config["SQL_SERVER"] or not config["SQL_DATABASE"]:
            sys.exit(
                "Falta la conexion a SQL Server.\n"
                "Copia utiles/.env.example a utiles/.env y completa SQL_SERVER y SQL_DATABASE,\n"
                "o pasa --sistema archivo.csv con el volcado del exec."
            )
        filas_sistema = ejecutar_sp(config)
        origen = "EXEC {} @ {}".format(config["SQL_SP"], config["SQL_SERVER"])

    sistema, advertencias = agrupar_sistema(filas_sistema)
    print("Claves de sistema (deduplicadas): {}".format(len(sistema)))
    if advertencias:
        print("Advertencias: {}".format(len(advertencias)))
        for a in advertencias[:10]:
            print("  - " + a)

    # 3. Conteos
    filas_conteo = leer_conteos(args.conteos, args.barrido)
    if not filas_conteo:
        sys.exit("El CSV de conteos no tiene registros.")
    barridos = detectar_barridos(filas_conteo)
    grupos = agrupar_conteos(filas_conteo)
    print("Claves de conteo: {}".format(len(grupos)))

    # 4. Cruce
    resultados = cruzar(grupos, sistema)
    tabla = resumen(resultados)

    print("\n=== RESUMEN ===")
    for estado in ESTADOS:
        c = tabla.get(estado, {"n": 0, "delta": 0.0})
        extra = ""
        if estado == "DIFERENCIA":
            extra = "   (suma de diferencias: {})".format(num_bonito(c["delta"]))
        print("  {:<20} {:>6}{}".format(estado, c["n"], extra))

    # 5. Salida
    if args.salida:
        salida = args.salida
    else:
        salida = os.path.join(os.path.dirname(os.path.abspath(args.conteos)),
                              "reporte_diferencias.xlsx")

    meta = [
        ("Generado", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("CSV de conteos", os.path.basename(args.conteos)),
        ("Filas de conteo", len(filas_conteo)),
        ("Claves de conteo", len(grupos)),
        ("Origen del sistema", origen),
        ("Claves de sistema", len(sistema)),
        ("Barridos presentes", ", ".join(barridos) if barridos else "-"),
    ]

    if Workbook is not None:
        escribir_excel(resultados, tabla, salida, meta)
        print("\nReporte generado: {}".format(salida))
    else:
        base = os.path.splitext(salida)[0]
        rutas = escribir_csvs(resultados, tabla, base)
        print("\nopenpyxl no esta instalado; se generaron CSV en vez de Excel.")
        print("  pip install openpyxl   -> para obtener el reporte en Excel")
        for r in rutas:
            print("  " + r)


if __name__ == "__main__":
    main()
