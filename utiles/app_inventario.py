#!/usr/bin/env python3
"""
App unificada de inventario (ventana grafica con pestañas).

Pestañas:
  1. Diferencias    - cruza los conteos capturados vs el sistema y genera el Excel
  2. Exportar planilla - ejecuta el SP y genera el CSV para carga masiva

Uso:
  python utiles/app_inventario.py              -> ventana grafica
  python utiles/diferencias.py conteos.csv     -> CLI de diferencias (se mantiene)
  python utiles/exportar_planilla.py --barrido X -> CLI de planilla (se mantiene)

La conexion a SQL Server se lee de utiles/.env (ver utiles/.env.example).

Requisitos:
  pip install pyodbc openpyxl
  ODBC Driver 17 for SQL Server (solo si se consulta SQL Server)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import diferencias          # noqa: E402
import exportar_planilla    # noqa: E402


def crear_pestana_diferencias(notebook):
    """Monta la GUI de diferencias (reutilizada tal cual) en una pestana."""
    from tkinter import ttk
    pagina = ttk.Frame(notebook, padding=4)
    notebook.add(pagina, text="  Diferencias  ")
    diferencias.modo_gui(contenedor=pagina)
    return pagina


def crear_pestana_planilla(notebook):
    """Pestaña: exportar el SP a CSV para carga masiva en planillas."""
    import queue
    import threading
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    config = exportar_planilla.construir_config()
    cola = queue.Queue()
    ultima = {"ruta": None}

    pagina = ttk.Frame(notebook, padding=12)
    notebook.add(pagina, text="  Exportar planilla  ")
    pagina.columnconfigure(1, weight=1)
    pagina.rowconfigure(6, weight=1)

    var_barrido = tk.StringVar()
    var_sp = tk.StringVar(value="QINVENTARIO")
    var_salida = tk.StringVar()
    var_estado = tk.StringVar(value="Listo")

    ttk.Label(pagina, text="Barrido destino:").grid(row=0, column=0, sticky="w", pady=4)
    ttk.Entry(pagina, textvariable=var_barrido).grid(
        row=0, column=1, sticky="ew", pady=4, padx=(6, 6))
    ttk.Label(pagina, text='nombre del barrido en la app (ej: INVENTARIO DICIEMBRE 2026)',
              foreground="#666666").grid(row=0, column=2, sticky="w", padx=(4, 0))

    ttk.Label(pagina, text="Stored procedure:").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Entry(pagina, textvariable=var_sp).grid(
        row=1, column=1, sticky="ew", pady=4, padx=(6, 6))
    ttk.Label(pagina, text="default QINVENTARIO",
              foreground="#666666").grid(row=1, column=2, sticky="w", padx=(4, 0))

    ttk.Label(pagina, text="CSV de salida:").grid(row=2, column=0, sticky="w", pady=4)
    ttk.Entry(pagina, textvariable=var_salida).grid(
        row=2, column=1, sticky="ew", pady=4, padx=(6, 6))
    ttk.Button(pagina, text="...", width=4, command=lambda: explorar()).grid(row=2, column=2)
    ttk.Label(pagina, text="vacio = planilla_BARRIDO.csv",
              foreground="#666666").grid(row=2, column=3, sticky="w", padx=(4, 0))

    def explorar():
        ruta = filedialog.asksaveasfilename(
            title="Guardar CSV como", defaultextension=".csv",
            filetypes=[("CSV", "*.csv"), ("Todos", "*.*")])
        if ruta:
            var_salida.set(ruta)

    botones = ttk.Frame(pagina)
    botones.grid(row=3, column=0, columnspan=4, sticky="w", pady=(12, 4))
    btn_exportar = ttk.Button(botones, text="Exportar CSV")
    btn_exportar.pack(side="left")
    btn_abrir = ttk.Button(botones, text="Abrir CSV", state="disabled")
    btn_abrir.pack(side="left", padx=(8, 0))

    ttk.Label(pagina, textvariable=var_estado).grid(
        row=4, column=0, columnspan=4, sticky="w", pady=(4, 0))

    if config["SQL_SERVER"]:
        estado_sql = "SQL Server: {} / {}  (utiles/.env)".format(
            config["SQL_SERVER"], config["SQL_DATABASE"])
    else:
        estado_sql = "SQL Server sin configurar: completa utiles/.env"
    ttk.Label(pagina, text=estado_sql, foreground="#666666").grid(
        row=5, column=0, columnspan=4, sticky="w", pady=(2, 6))

    caja = ttk.Frame(pagina)
    caja.grid(row=6, column=0, columnspan=4, sticky="nsew")
    caja.rowconfigure(0, weight=1)
    caja.columnconfigure(0, weight=1)
    texto = tk.Text(caja, height=14, wrap="word")
    texto.grid(row=0, column=0, sticky="nsew")
    scroll = ttk.Scrollbar(caja, command=texto.yview)
    scroll.grid(row=0, column=1, sticky="ns")
    texto.configure(yscrollcommand=scroll.set)

    raiz = pagina.winfo_toplevel()

    def log(mensaje):
        cola.put(str(mensaje))

    def trabajo(valores):
        try:
            ruta = exportar_planilla.export(config=config, log=log, **valores)
            cola.put("LISTO|" + ruta)
        except SystemExit as e:
            cola.put("ERROR|" + (str(e) or "Operacion cancelada."))
        except Exception as e:      # noqa: BLE001 - se muestra en la ventana
            cola.put("ERROR|" + "{}: {}".format(type(e).__name__, e))

    def exportar():
        if not var_barrido.get().strip():
            messagebox.showwarning("Falta el barrido",
                                   "Escribe el nombre del barrido destino.")
            return
        salida = var_salida.get().strip()
        if not salida:
            salida = "planilla_{}.csv".format(
                var_barrido.get().strip().replace(" ", "_"))
        valores = {
            "barrido": var_barrido.get().strip(),
            "output_file": salida,
            "sp_name": var_sp.get().strip() or "QINVENTARIO",
        }
        texto.delete("1.0", "end")
        btn_abrir.config(state="disabled")
        btn_exportar.config(state="disabled")
        var_estado.set("Exportando...")
        threading.Thread(target=trabajo, args=(valores,), daemon=True).start()

    def abrir():
        if not ultima["ruta"]:
            return
        try:
            os.startfile(ultima["ruta"])
        except AttributeError:
            messagebox.showinfo("CSV generado", ultima["ruta"])

    def vaciar():
        while True:
            try:
                mensaje = cola.get_nowait()
            except queue.Empty:
                break
            if mensaje.startswith("LISTO|"):
                ruta = mensaje.split("|", 1)[1]
                ultima["ruta"] = ruta
                var_estado.set("CSV generado: " + os.path.basename(ruta))
                btn_exportar.config(state="normal")
                btn_abrir.config(state="normal")
                continue
            if mensaje.startswith("ERROR|"):
                error = mensaje.split("|", 1)[1]
                var_estado.set("No se pudo exportar")
                btn_exportar.config(state="normal")
                texto.insert("end", "ERROR: " + error + "\n")
                texto.see("end")
                messagebox.showerror("No se pudo exportar", error)
                continue
            texto.insert("end", mensaje + "\n")
            texto.see("end")
        raiz.after(100, vaciar)

    btn_exportar.config(command=exportar)
    btn_abrir.config(command=abrir)
    raiz.after(100, vaciar)
    return pagina


def main():
    try:
        import tkinter as tk
        from tkinter import ttk
    except ImportError:
        sys.exit(
            "tkinter no esta disponible en esta instalacion de Python.\n"
            "Usa la linea de comandos:\n"
            "  python utiles/diferencias.py conteos.csv\n"
            "  python utiles/exportar_planilla.py --barrido NOMBRE"
        )

    raiz = tk.Tk()
    raiz.title("Inventario: diferencias y planillas")
    raiz.geometry("920x680")

    notebook = ttk.Notebook(raiz)
    notebook.pack(fill="both", expand=True)

    crear_pestana_diferencias(notebook)
    crear_pestana_planilla(notebook)

    raiz.mainloop()


if __name__ == "__main__":
    main()
