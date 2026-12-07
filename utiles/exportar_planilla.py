"""
Exporta inventario desde SQL Server 2014 a CSV para carga masiva en planillas.
Solo funciona en red local.

La conexion se lee de utiles/.env (mismo archivo que usa diferencias.py):
  SQL_SERVER, SQL_DATABASE, SQL_AUTH (windows|sql), SQL_USER, SQL_PASSWORD, SQL_DRIVER

Uso:
  python utiles/exportar_planilla.py --barrido "BARRIDO-001" --output planilla.csv

Requisitos:
  pip install pyodbc
  ODBC Driver 17 for SQL Server (https://docs.microsoft.com/en-us/sql/connect/odbc/download-odbc-driver-for-sql-server)
"""

import argparse
import csv
import os
import sys
from datetime import datetime

try:
    import pyodbc
except ImportError:
    print("Error: pyodbc no esta instalado.")
    print("Ejecuta: pip install pyodbc")
    print("Tambien necesitas ODBC Driver 17 for SQL Server")
    sys.exit(1)

# Para reutilizar cargar_env / DEFAULTS / ruta_env sin duplicar codigo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from diferencias import DEFAULTS, cargar_env, ruta_env  # noqa: E402

# Mapeo: columnas SP → columnas CSV planilla
COLUMN_MAP = {
    "ID_ALM": "id_alm",
    "ID_MARCA": "id_marca",
    "ID_CATEGORIA": "id_categoria",
    "CODIGO": "codigo",
    "COD.FAB": "cod_fab",
    "EXISTENCIA": "existencia",
    "ARTICULO": "descripcion",
    "CUNIDAD": "cunidad",
    "SERIE_LOTE": "serie_lote",
    "VCTO": "vcto",
    "MANEJA_SERIE_LOTE": "maneja_serie_lote",
}


def construir_config(args=None):
    """Defaults <- utiles/.env <- argumentos de linea de comandos."""
    config = dict(DEFAULTS)
    config.update(cargar_env(ruta_env()))
    if args is not None:
        if args.server:
            config["SQL_SERVER"] = args.server
        if args.database:
            config["SQL_DATABASE"] = args.database
        if args.user and args.password:
            config["SQL_AUTH"] = "sql"
            config["SQL_USER"] = args.user
            config["SQL_PASSWORD"] = args.password
    return config


def build_connection_string(config):
    """Cadena de conexion ODBC a partir de la config (compatibilidad)."""
    partes = [
        "DRIVER={}".format(config.get("SQL_DRIVER", "{ODBC Driver 17 for SQL Server}")),
        "SERVER={}".format(config["SQL_SERVER"]),
        "DATABASE={}".format(config["SQL_DATABASE"]),
        "TIMEOUT={}".format(config.get("SQL_TIMEOUT", "60")),
    ]
    if config.get("SQL_AUTH", "windows").lower() == "sql":
        partes.append("UID={}".format(config.get("SQL_USER", "")))
        partes.append("PWD={}".format(config.get("SQL_PASSWORD", "")))
    else:
        partes.append("Trusted_Connection=yes")
    return ";".join(partes)


def normalize_date(value):
    """Convierte varios formatos de fecha a YYYY-MM-DD."""
    if not value or str(value).strip() in ("", "0", "None"):
        return ""
    value = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return value


def normalize_boolean(value):
    """Convierte a true/false para JSON."""
    if value is None:
        return "false"
    v = str(value).strip().lower()
    if v in ("1", "true", "si", "sí", "yes"):
        return "true"
    return "false"


def normalize_string(value):
    """Limpia y formatea a mayusculas."""
    if value is None:
        return ""
    return str(value).strip().upper()


def export(config, barrido, output_file, sp_name="QINVENTARIO", log=print):
    """Ejecuta el SP y escribe el CSV. Devuelve la ruta generada."""
    if not config.get("SQL_SERVER") or not config.get("SQL_DATABASE"):
        raise SystemExit(
            "Falta la conexion a SQL Server.\n"
            "Copia utiles/.env.example a utiles/.env y completa SQL_SERVER y SQL_DATABASE."
        )

    conn_str = build_connection_string(config)
    log("Conectando a {} / {} ...".format(config["SQL_SERVER"], config["SQL_DATABASE"]))

    try:
        conn = pyodbc.connect(conn_str)
    except pyodbc.Error as e:
        raise SystemExit(
            "Error de conexion SQL Server:\n  {}\n\n"
            "Verifica:\n"
            "  1. ODBC Driver 17 esta instalado\n"
            "  2. El servidor y instancia son correctos\n"
            "  3. Estas en la red local (LAN)\n"
            "  4. Tienes permisos de acceso".format(e)
        )

    cursor = conn.cursor()
    log("Ejecutando SP: {} ...".format(sp_name))

    try:
        cursor.execute("EXEC {}".format(sp_name))
    except pyodbc.Error as e:
        conn.close()
        raise SystemExit("Error al ejecutar SP {}:\n  {}".format(sp_name, e))

    columns = [desc[0] for desc in cursor.description]
    log("Columnas recibidas: {}".format(", ".join(columns)))

    rows = cursor.fetchall()
    log("Registros obtenidos: {}".format(len(rows)))

    if len(rows) == 0:
        conn.close()
        raise SystemExit("No se obtuvieron registros. Verifica que el SP retorna datos.")

    # Verificar que las columnas mapeadas existen
    missing = [col for col in COLUMN_MAP.keys() if col not in columns]
    if missing:
        log("Advertencia: columnas no encontradas en el resultado del SP:")
        for m in missing:
            log("  - {}".format(m))
        log("Columnas disponibles: {}".format(", ".join(columns)))
        valid_map = {k: v for k, v in COLUMN_MAP.items() if k in columns}
    else:
        valid_map = COLUMN_MAP

    # Mapear datos
    csv_headers = list(valid_map.values())
    mapped_rows = []

    for row in rows:
        row_dict = dict(zip(columns, row))
        csv_row = {}
        for src_col, dst_col in valid_map.items():
            value = row_dict.get(src_col)

            if dst_col == "vcto":
                csv_row[dst_col] = normalize_date(value)
            elif dst_col == "maneja_serie_lote":
                csv_row[dst_col] = normalize_boolean(value)
            elif dst_col == "existencia":
                try:
                    csv_row[dst_col] = float(value) if value else 0
                except (ValueError, TypeError):
                    csv_row[dst_col] = 0
            elif dst_col == "codigo" or dst_col == "id_alm":
                csv_row[dst_col] = normalize_string(value)
            else:
                csv_row[dst_col] = normalize_string(value) if value else ""

        mapped_rows.append(csv_row)

    conn.close()

    # Escribir CSV
    log("Generando CSV: {}".format(output_file))
    with open(output_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=csv_headers)
        writer.writeheader()
        writer.writerows(mapped_rows)

    log("Exportacion completada: {} registros".format(len(mapped_rows)))
    return output_file


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Exportar inventario SQL Server a CSV para carga masiva"
    )
    parser.add_argument(
        "--barrido", required=True,
        help="Nombre del barrido destino (ej: BARRIDO-001)"
    )
    parser.add_argument(
        "--output", "-o", default=None,
        help="Archivo CSV de salida (default: planilla_BARRIDO.csv)"
    )
    parser.add_argument(
        "--sp", default="QINVENTARIO",
        help="Nombre del SP (default: QINVENTARIO)"
    )
    parser.add_argument(
        "--server", default=None,
        help="Servidor SQL (ej: MI_SERVIDOR\\SQLEXPRESS)"
    )
    parser.add_argument(
        "--database", default=None,
        help="Nombre de la base de datos"
    )
    parser.add_argument(
        "--user", default=None,
        help="Usuario SQL (si no usa Windows Auth)"
    )
    parser.add_argument(
        "--password", default=None,
        help="Password SQL (si no usa Windows Auth)"
    )
    args = parser.parse_args()

    config = construir_config(args)
    output = args.output or "planilla_{}.csv".format(args.barrido.replace(" ", "_"))

    export(config, args.barrido, output, args.sp, log=print)
    print('\nPara subir al sistema, usa:')
    print('  Barrido: "{}"'.format(args.barrido))
    print("  CSV: {}".format(output))
