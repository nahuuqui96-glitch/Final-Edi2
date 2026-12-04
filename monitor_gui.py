#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
monitor_gui.py - Interfaz grafica (Tkinter) para consultar el estado de URLs.

Lanza el script de Linux "estado_url.sh" (via WSL o bash) y ofrece 3 modos:

  1. CURL crudo  -> devuelve la curl "como viene" (cabeceras + cuerpo) y
                    permite elegir que PARTE ver: cabeceras, cuerpo, linea
                    de estado, redirecciones, traza de conexion o tiempos
  2. Solo estado -> devuelve unicamente el codigo HTTP, con luz de color
  3. Monitoreo   -> hace polling continuo de la pagina, abre un widget
                    siempre visible con el estado en vivo y guarda un
                    historial de caidas. Suena una ALERTA al caer.

Sin dependencias externas: solo Python 3 + Tkinter.
"""

import os
import queue
import re
import shutil
import subprocess
import threading
import time
import tkinter as tk
from tkinter import messagebox, scrolledtext

# ---------------------------------------------------------------
# Configuracion
# ---------------------------------------------------------------
# Evita que Windows abra una ventana de consola al lanzar wsl.exe/bash
# desde una aplicacion sin consola (pythonw). Ver: CREATE_NO_WINDOW.
FLAGS_PROCESO = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_WIN = os.path.join(BASE_DIR, "estado_url.sh")

# Paleta
BG        = "#1e1e2e"   # fondo general
PANEL     = "#28283c"   # paneles
FG        = "#e0e0e8"   # texto principal
FG_DIM    = "#8a8fa8"   # texto secundario
CONSOLE   = "#11111b"   # fondo de la consola
ACCENT    = "#7aa2f7"   # acento (botones)

LUZ_APAGADA  = "#555555"  # gris   - sin consultar / detenido
LUZ_OK       = "#2ecc71"  # verde  - 2xx/3xx (arriba)
LUZ_AVISO    = "#f1c40f"  # amarillo - 4xx
LUZ_ERROR    = "#e74c3c"  # rojo   - 5xx / caida
LUZ_ERROR_OFF = "#7b241c" # rojo apagado (parpadeo de alerta)

# Tope de salida cruda para no congelar la interfaz con paginas gigantes
MAX_SALIDA = 60_000
# Lineas mas largas que esto se trozan al mostrarlas (una linea gigante
# hace que Tk tarde segundos en recomponer el dibujo -> app "sin respuesta")
MAX_LINEA = 300
# El registro nunca supera estas lineas (si lo hace, se corta lo mas viejo)
MAX_REGISTRO = 10000
CORTE_REGISTRO = 2000

# Vistas del modo "CURL crudo": (etiqueta en la interfaz, valor que entiende
# estado_url.sh, ayuda corta que se muestra al lado del selector).
VISTAS = [
    ("Todo (cabeceras + cuerpo)", "todo",
     "curl -i: la respuesta completa, tal como llega"),
    ("Solo cabeceras", "cabeceras",
     "curl -D -: cabeceras de respuesta y de cada salto"),
    ("Solo cuerpo", "cuerpo",
     "curl sin -i: unicamente el HTML / texto de la pagina"),
    ("Solo linea de estado", "estado",
     "grep '^HTTP/': el codigo de cada salto (200, 301, 404...)"),
    ("Redirecciones", "redirecciones",
     "grep 'HTTP/' + 'Location:': la cadena de saltos"),
    ("Traza de conexion", "traza",
     "curl -v: DNS, IP, TLS, peticion y respuesta paso a paso"),
    ("Tiempos y tamanos", "tiempos",
     "curl -w: DNS, TCP, TLS, primer byte, total y bytes"),
]

# ---------------------------------------------------------------
# Ejecutor: WSL primero, si no hay, bash (MSYS/Git Bash)
# ---------------------------------------------------------------
def detectar_ejecutor():
    """Devuelve (tipo, funcion_que_convierte_ruta_windows) o (None, None)."""
    if shutil.which("wsl"):
        def a_wsl(p):
            p = p.replace("\\", "/")
            return "/mnt/" + p[0].lower() + p[2:]
        return "wsl", a_wsl
    if shutil.which("bash"):
        return "bash", lambda p: p.replace("\\", "/")
    return None, None


EJECUTOR, CONVERTIR = detectar_ejecutor()
RUTA_SCRIPT = CONVERTIR(SCRIPT_WIN) if CONVERTIR else None


def correr_script(modo, url, timeout=10, vista=None):
    """Ejecuta estado_url.sh en 'Linux'. Devuelve (stdout, stderr, returncode).

    'vista' solo se usa en el modo raw: es la parte de la respuesta que se
    quiere ver (todo, cabeceras, cuerpo, estado, redirecciones, traza, tiempos).
    """
    if EJECUTOR is None:
        raise RuntimeError(
            "No se encontro WSL ni bash para ejecutar el script de Linux.\n"
            "Instale WSL (wsl --install) o Git Bash."
        )
    if EJECUTOR == "wsl":
        cmd = ["wsl", "-e", "bash", RUTA_SCRIPT, modo, url, str(timeout)]
    else:
        cmd = ["bash", RUTA_SCRIPT, modo, url, str(timeout)]
    if vista:
        cmd.append(vista)

    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout + 20,   # margen para el arranque de WSL
        creationflags=FLAGS_PROCESO,   # sin ventana de consola en Windows
    )
    return proc.stdout, proc.stderr, proc.returncode


_host_wsl_cache = []


def host_wsl():
    """IP del host Windows tal como la ve WSL (puerta de enlace por defecto)."""
    if not _host_wsl_cache:
        try:
            out = subprocess.run(
                ["wsl", "-e", "bash", "-c", "ip route show default | awk '{print $3}'"],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=30,
                creationflags=FLAGS_PROCESO)   # sin ventana de consola
            lineas = out.stdout.strip().splitlines()
            ip = lineas[0].strip() if lineas else ""
            _host_wsl_cache.append(
                ip if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip) else "")
        except Exception:
            _host_wsl_cache.append("")
    return _host_wsl_cache[0]


def preparar_url(url):
    """
    WSL tiene su propio loopback: si la URL apunta a 127.0.0.1/localhost,
    el curl que corre dentro de WSL NO llegaria al servidor de Windows.
    En ese caso lo reescribimos a la IP del host.
    Devuelve (url_final, nota_o_None).
    """
    if EJECUTOR != "wsl":
        return url, None
    m = re.match(r"^(https?://)(127\.0\.0\.1|localhost|\[::1\])(:\d+)?(/.*)?$",
                 url, re.IGNORECASE)
    if not m:
        return url, None
    ip = host_wsl()
    if not ip:
        return url, None
    nueva = "%s%s%s%s" % (m.group(1), ip, m.group(3) or "", m.group(4) or "")
    return nueva, ("[i] %s -> %s  (host de Windows visto desde WSL)\n"
                   % (m.group(2), ip))


def clasificar(codigo):
    """Codigo HTTP -> (color de luz, texto corto)."""
    if codigo in ("000", "", None) or not str(codigo).isdigit():
        return LUZ_ERROR, "SIN RESPUESTA"
    codigo = int(codigo)
    if 200 <= codigo < 400:
        return LUZ_OK, str(codigo)
    if 400 <= codigo < 500:
        return LUZ_AVISO, str(codigo)
    return LUZ_ERROR, str(codigo)


def extraer_codigo(raw):
    """Saca el codigo HTTP de una salida de curl.

    Primero busca el marcador que imprime estado_url.sh al final
    ('--- curl: http_code=200 ---'), que aparece en TODAS las vistas.
    Si no esta, cae al ultimo 'HTTP/x.x <codigo>' de la respuesta cruda.
    """
    marcas = re.findall(r"http_code\s*[:=]\s*(\d{3})", raw)
    if marcas:
        return marcas[-1]
    matches = re.findall(r"HTTP/\d(?:\.\d)?\s+(\d{3})", raw)
    return matches[-1] if matches else "000"


def nombre_vista(valor):
    """Valor interno ('cabeceras') -> etiqueta linda para la consola."""
    for etiqueta, val, _ayuda in VISTAS:
        if val == valor:
            return etiqueta
    return valor


# ---------------------------------------------------------------
# Interfaz
# ---------------------------------------------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Monitor de URLs - curl (WSL / Linux)")
        self.geometry("880x640")
        self.minsize(760, 540)
        self.configure(bg=BG)

        # Estado
        self.cola = queue.Queue()
        self.stop_event = threading.Event()
        self.monitoreando = False
        self.abajo = False          # la pagina esta caida?
        self.blink_on = True
        self.checks = 0
        self.caidas = 0
        self.url_actual = ""
        self.down_since = ""
        self.down_ts = None          # epoch del inicio de la caida actual
        self.ultimo_codigo = "-"
        self.ultima_duracion = "—"
        self.intervalo_actual = 5
        self.ultimos = []            # ultimos codigos para el widget
        self.sesion_mon = 0          # identifica cada monitoreo iniciado
        self._widget = None          # ventana flotante del monitoreo
        self._widget_ui = {}
        self._raw_hecho = False     # ya se hizo al menos un CURL crudo?

        self._construir_ui()
        self.after(100, self._procesar_cola)
        self.after(500, self._parpadear)
        self.after(1000, self._tick_widget)

        if EJECUTOR is None:
            self.consola(
                "[!] No se encontro WSL ni bash: no se podran lanzar los scripts.\n"
                "    Instale WSL con:  wsl --install\n", "err")
        else:
            self.consola(
                f"[i] Ejecutor listo: {EJECUTOR.upper()}  ->  {SCRIPT_WIN}\n"
                "[i] Ingrese una URL y elija un modo.\n"
                "[i] En 'CURL crudo' puede filtrar la respuesta por parte\n"
                "    con el selector 'Vista del CURL crudo'.\n\n", "info")

    # ---------- UI ----------
    def _construir_ui(self):
        # --- Fila 1: URL + timeout ---
        fila_url = tk.Frame(self, bg=BG)
        fila_url.pack(fill="x", padx=12, pady=(12, 6))

        tk.Label(fila_url, text="URL:", bg=BG, fg=FG,
                 font=("Segoe UI", 10, "bold")).pack(side="left")

        self.var_url = tk.StringVar(value="https://www.google.com")
        self.entry_url = tk.Entry(fila_url, textvariable=self.var_url,
                                  bg=PANEL, fg=FG, insertbackground=FG,
                                  relief="flat", font=("Consolas", 10))
        self.entry_url.pack(side="left", fill="x", expand=True, padx=(6, 10), ipady=5)
        self.entry_url.bind("<Return>", lambda e: self.modo_estado())

        tk.Label(fila_url, text="Timeout:", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 9)).pack(side="left")
        self.var_timeout = tk.IntVar(value=10)
        tk.Spinbox(fila_url, from_=2, to=60, width=3, textvariable=self.var_timeout,
                   bg=PANEL, fg=FG, buttonbackground=PANEL, relief="flat",
                   font=("Consolas", 9)).pack(side="left", padx=(4, 0), ipady=3)

        # --- Fila 2: botones ---
        fila_btn = tk.Frame(self, bg=BG)
        fila_btn.pack(fill="x", padx=12, pady=6)

        estilo = dict(bg=PANEL, fg=FG, activebackground=ACCENT, activeforeground="#ffffff",
                      relief="flat", font=("Segoe UI", 10, "bold"), padx=14, pady=6, cursor="hand2")

        self.btn_raw = tk.Button(fila_btn, text="1. CURL crudo", command=self.modo_raw, **estilo)
        self.btn_raw.pack(side="left", padx=(0, 8))

        self.btn_estado = tk.Button(fila_btn, text="2. Solo estado", command=self.modo_estado, **estilo)
        self.btn_estado.pack(side="left", padx=(0, 8))

        self.btn_mon = tk.Button(fila_btn, text="3. Iniciar monitoreo",
                                 command=self.toggle_monitoreo, **estilo)
        self.btn_mon.pack(side="left")

        # Intervalo del monitoreo
        tk.Label(fila_btn, text="   Cada:", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 9)).pack(side="left", padx=(14, 2))
        self.var_intervalo = tk.IntVar(value=5)
        tk.Spinbox(fila_btn, from_=1, to=300, width=3, textvariable=self.var_intervalo,
                   bg=PANEL, fg=FG, buttonbackground=PANEL, relief="flat",
                   font=("Consolas", 9)).pack(side="left", ipady=3)
        tk.Label(fila_btn, text="seg", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 9)).pack(side="left")

        self.btn_limpiar = tk.Button(fila_btn, text="Limpiar registro",
                                     command=self.limpiar_registro, **estilo)
        self.btn_limpiar.pack(side="right")

        # --- Fila 2b: vista (filtro) del CURL crudo ---
        fila_vista = tk.Frame(self, bg=PANEL,
                              highlightbackground="#3a3a52", highlightthickness=1)
        fila_vista.pack(fill="x", padx=12, pady=(0, 6))

        tk.Label(fila_vista, text="Vista del CURL crudo:", bg=PANEL, fg=FG,
                 font=("Segoe UI", 9, "bold")).pack(side="left",
                                                    padx=(10, 6), pady=6)

        self.var_vista = tk.StringVar(value=VISTAS[0][0])
        self.opt_vista = tk.OptionMenu(
            fila_vista, self.var_vista,
            *[etiqueta for etiqueta, _val, _ayuda in VISTAS],
            command=lambda _e=None: self._vista_cambiada())
        self.opt_vista.config(bg=CONSOLE, fg=FG, activebackground=ACCENT,
                              activeforeground="#ffffff", relief="flat",
                              highlightthickness=0, font=("Segoe UI", 9),
                              cursor="hand2", width=26, anchor="w")
        self.opt_vista["menu"].config(bg=PANEL, fg=FG, activebackground=ACCENT,
                                      activeforeground="#ffffff",
                                      font=("Segoe UI", 9))
        self.opt_vista.pack(side="left", pady=6)

        self.lbl_vista = tk.Label(fila_vista, text="", bg=PANEL, fg=FG_DIM,
                                  font=("Consolas", 8), anchor="w")
        self.lbl_vista.pack(side="left", fill="x", expand=True,
                            padx=(10, 8), pady=6)

        # --- Fila 3: luz + estado + barra de info ---
        fila_luz = tk.Frame(self, bg=PANEL, highlightbackground="#3a3a52", highlightthickness=1)
        fila_luz.pack(fill="x", padx=12, pady=(6, 6))

        self.canvas = tk.Canvas(fila_luz, width=52, height=52, bg=PANEL,
                                highlightthickness=0)
        self.canvas.pack(side="left", padx=12, pady=8)
        self.luz = self.canvas.create_oval(6, 6, 46, 46, fill=LUZ_APAGADA,
                                           outline="#000000", width=2)

        col_txt = tk.Frame(fila_luz, bg=PANEL)
        col_txt.pack(side="left", fill="both", expand=True, pady=8)

        self.lbl_estado = tk.Label(col_txt, text="SIN CONSULTA", bg=PANEL, fg=FG_DIM,
                                   font=("Segoe UI", 15, "bold"), anchor="w")
        self.lbl_estado.pack(fill="x")

        self.lbl_info = tk.Label(col_txt, text="Monitoreo detenido", bg=PANEL, fg=FG_DIM,
                                 font=("Consolas", 9), anchor="w")
        self.lbl_info.pack(fill="x")

        self.lbl_caidas = tk.Label(fila_luz, text="Caídas: 0", bg=PANEL, fg=FG_DIM,
                                   font=("Segoe UI", 10), padx=12)
        self.lbl_caidas.pack(side="right")

        # --- Consola ---
        self.consola_txt = scrolledtext.ScrolledText(
            self, bg=CONSOLE, fg="#c0c8d8", relief="flat",
            font=("Consolas", 9), insertbackground=FG, wrap="word")
        self.consola_txt.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self.consola_txt.tag_config("info", foreground="#8a8fa8")
        self.consola_txt.tag_config("prompt", foreground="#7aa2f7")
        self.consola_txt.tag_config("raw", foreground="#c0c8d8")
        self.consola_txt.tag_config("ok", foreground="#2ecc71")
        self.consola_txt.tag_config("warn", foreground="#f1c40f")
        self.consola_txt.tag_config("err", foreground="#e74c3c")
        self.consola_txt.tag_config("title", foreground="#e0e0e8",
                                    font=("Consolas", 9, "bold"))

        # Texto de ayuda inicial del selector de vistas
        self._vista_cambiada()

    # ---------- Selector de vista (filtro del CURL crudo) ----------
    def _vista_actual(self):
        """Etiqueta elegida -> valor que entiende estado_url.sh."""
        etiqueta = self.var_vista.get()
        for lbl, valor, _ayuda in VISTAS:
            if lbl == etiqueta:
                return valor
        return "todo"

    def _vista_cambiada(self):
        """Actualiza la ayuda de la fila y avisa en la consola."""
        etiqueta = self.var_vista.get()
        ayuda = ""
        for lbl, _valor, txt in VISTAS:
            if lbl == etiqueta:
                ayuda = txt
                break
        self.lbl_vista.config(text=ayuda)
        self.consola(f"[i] Vista del CURL crudo: {etiqueta}  ({ayuda})\n", "info")
        if self._raw_hecho:
            self.consola("[i] Pulse '1. CURL crudo' para consultar con "
                         "esta vista.\n", "info")

    # ---------- Utilidades ----------
    def consola(self, texto, tag="raw"):
        # Trozar lineas larguisimas: una linea de cientos de miles de
        # caracteres congela el redibujado de Tkinter
        if texto:
            partes = []
            for linea in texto.split("\n"):
                while len(linea) > MAX_LINEA:
                    partes.append(linea[:MAX_LINEA])
                    linea = linea[MAX_LINEA:]
                partes.append(linea)
            texto = "\n".join(partes)

        self.consola_txt.insert("end", texto, tag)

        # No dejar crecer el registro sin limite
        try:
            lineas = int(self.consola_txt.index("end-1c").split(".")[0])
            if lineas > MAX_REGISTRO:
                self.consola_txt.delete("1.0", "%d.0" % (CORTE_REGISTRO + 1))
        except Exception:
            pass

        self.consola_txt.see("end")

    def _url_valida(self):
        url = self.var_url.get().strip()
        if not url:
            messagebox.showinfo("Falta la URL", "Ingrese una URL para consultar.")
            return None
        return url

    def _poner_luz(self, color, texto, subtexto=None):
        self.canvas.itemconfig(self.luz, fill=color)
        self.lbl_estado.config(text=texto,
                               fg=FG if color != LUZ_APAGADA else FG_DIM)
        if subtexto is not None:
            self.lbl_info.config(text=subtexto)

    def _set_ocupado(self, ocupado):
        estado = "disabled" if ocupado else "normal"
        self.btn_raw.config(state=estado)
        self.btn_estado.config(state=estado)

    def limpiar_registro(self):
        """Borra toda la salida de la consola."""
        self.consola_txt.delete("1.0", "end")
        self.consola("[i] Registro limpiado.\n", "info")

    # ---------- Modo 1: CURL crudo ----------
    def modo_raw(self):
        url = self._url_valida()
        if not url:
            return
        timeout = self.var_timeout.get()      # se lee SIEMPRE en el hilo principal
        vista = self._vista_actual()          # idem: la vista elegida
        self._set_ocupado(True)
        self.consola(f"$ curl (raw / {vista}) {url}\n", "prompt")
        threading.Thread(target=self._hilo_raw, args=(url, timeout, vista),
                         daemon=True).start()

    def _hilo_raw(self, url, timeout, vista):
        try:
            # preparar_url puede tardar (arranca WSL): va en el hilo de trabajo
            url, nota = preparar_url(url)
            out, err, rc = correr_script("raw", url, timeout, vista)
        except Exception as e:
            self.cola.put(("error", str(e)))
            return
        self.cola.put(("raw", out, err, rc, nota, vista))

    # ---------- Modo 2: Solo estado ----------
    def modo_estado(self):
        url = self._url_valida()
        if not url:
            return
        timeout = self.var_timeout.get()      # se lee SIEMPRE en el hilo principal
        self._set_ocupado(True)
        self.consola(f"$ curl (status) {url}\n", "prompt")
        threading.Thread(target=self._hilo_estado, args=(url, timeout),
                         daemon=True).start()

    def _hilo_estado(self, url, timeout):
        try:
            url, nota = preparar_url(url)
            out, err, rc = correr_script("status", url, timeout)
        except Exception as e:
            self.cola.put(("error", str(e)))
            return
        self.cola.put(("estado", out, err, rc, nota))

    # ---------- Modo 3: Monitoreo ----------
    def toggle_monitoreo(self):
        if not self.monitoreando:
            url = self._url_valida()
            if not url:
                return
            timeout = self.var_timeout.get()      # se leen en el hilo principal
            intervalo = self.var_intervalo.get()  # y se PASAN a los hilos
            self.monitoreando = True
            self.url_actual = url
            self.stop_event.clear()
            self.checks = 0
            self.caidas = 0
            self.abajo = False
            self.down_since = ""
            self.down_ts = None
            self.ultimo_codigo = "-"
            self.ultima_duracion = "—"
            self.intervalo_actual = intervalo
            self.ultimos = []
            self.sesion_mon += 1
            self.btn_mon.config(text="Detener monitoreo", bg="#8b2e2e")
            self._set_ocupado(True)
            self.consola(f"\n=== MONITOREO INICIADO: {url} "
                         f"(cada {intervalo}s) ===\n", "title")
            # Widget flotante: queda visible todo el monitoreo, sin
            # ventanas de alerta que haya que cerrar a cada rato.
            self._abrir_widget(url, intervalo)
            threading.Thread(target=self._hilo_monitoreo,
                             args=(url, timeout, intervalo, self.sesion_mon),
                             daemon=True).start()
        else:
            # Si se detiene en plena caida, dejarla registrada en el widget
            if self.abajo and self.down_ts:
                seg = int(time.time() - self.down_ts)
                self.ultima_duracion = self._formato_duracion(seg)
                self._widget_historial(
                    "%s  DETENIDO  seguía caída (%s)" %
                    (time.strftime("%H:%M:%S"), self.ultima_duracion), "warn")
            self.monitoreando = False
            self.stop_event.set()
            self.abajo = False
            self.down_ts = None
            self.btn_mon.config(text="3. Iniciar monitoreo", bg=PANEL)
            self._set_ocupado(False)
            self._poner_luz(LUZ_APAGADA, "MONITOREO DETENIDO",
                            "Monitoreo detenido por el usuario")
            self.consola("=== MONITOREO DETENIDO ===\n\n", "title")
            self._widget_parado()

    def _hilo_monitoreo(self, url, timeout, intervalo, sesion):
        # Nada de Tkinter dentro de este hilo: solo los valores pasados
        url, nota = preparar_url(url)          # se hace una vez, aqui
        if nota:
            self.cola.put(("nota", nota))
        while not self.stop_event.is_set():
            try:
                out, err, rc = correr_script("check", url, timeout)
                codigo = out.strip().splitlines()[-1].strip() if out.strip() else "000"
                if not codigo.isdigit():
                    codigo = "000"
                arriba = rc == 0
                detalle = "" if arriba else (err.strip().splitlines()[-1] if err.strip() else "")
            except Exception as e:
                codigo, arriba, detalle = "000", False, str(e)

            self.cola.put(("chequeo", codigo, arriba,
                           time.strftime("%H:%M:%S"), detalle, sesion))

            # Espera interrumpible
            self.stop_event.wait(intervalo)

    # ---------- Cola de resultados (hilo de la GUI) ----------
    def _procesar_cola(self):
        try:
            while True:
                msg = self.cola.get_nowait()
                self._manejar(msg)
        except queue.Empty:
            pass
        self.after(100, self._procesar_cola)

    def _manejar(self, msg):
        tipo = msg[0]

        if tipo == "nota":
            self.consola(msg[1], "info")

        elif tipo == "error":
            self.consola(f"[ERROR] {msg[1]}\n", "err")
            self._set_ocupado(False)
            self._poner_luz(LUZ_ERROR, "ERROR", "Error al ejecutar el script")

        elif tipo == "raw":
            _, out, err, rc, nota, vista = msg
            if nota:
                self.consola(nota, "info")
            if out:
                if len(out) > MAX_SALIDA:
                    out = (out[:MAX_SALIDA]
                           + f"\n... [salida truncada: {len(out):,} caracteres] ...\n")
                self.consola(out if out.endswith("\n") else out + "\n", "raw")
            if err.strip():
                self.consola(f"[curl stderr] {err.strip()}\n", "warn")
            codigo = extraer_codigo(out)
            color, txt = clasificar(codigo)
            resumen = f"vista: {nombre_vista(vista)}"
            if rc == 0:
                self._poner_luz(color, f"HTTP {txt}",
                                f"CURL crudo OK ({resumen})")
                self.consola(f"[OK] curl finalizo (exit 0, HTTP {txt}, {resumen})\n\n", "ok")
            else:
                self._poner_luz(LUZ_ERROR,
                                "SIN RESPUESTA" if codigo == "000" else f"HTTP {txt}",
                                f"curl fallo (exit {rc}) - {resumen}")
                self.consola(f"[FALLO] curl finalizo con exit {rc} "
                             f"(HTTP {txt}, {resumen})\n\n", "err")
                if nota:
                    self.consola(
                        "[i] El curl corrio en WSL y no llego al host de Windows.\n"
                        "    Si el servidor de prueba esta en Windows, permita\n"
                        "    python.exe en el Firewall (Redes privadas).\n", "info")
            self._raw_hecho = True
            self._set_ocupado(False)

        elif tipo == "estado":
            _, out, err, rc, nota = msg
            if nota:
                self.consola(nota, "info")
            codigo = out.strip().splitlines()[-1].strip() if out.strip() else "000"
            color, txt = clasificar(codigo)
            etiqueta = {"200": "OK", "301": "REDIRECCION", "302": "REDIRECCION",
                        "304": "SIN CAMBIOS", "404": "NO ENCONTRADO",
                        "403": "PROHIBIDO", "500": "ERROR SERVIDOR",
                        "502": "GATEWAY MALO", "503": "SERVICIO NO DISP."}.get(codigo, "")
            if codigo != "000":
                # Respondio: puede ser 2xx, 4xx o 5xx (la luz ya lo indica)
                self.consola(f"    Estado: {txt} {etiqueta}\n\n",
                             "ok" if color == LUZ_OK else "warn")
                self._poner_luz(color, f"HTTP {txt}",
                                f"Estado unico - {etiqueta or 'respuesta'}")
            else:
                self.consola(f"    Estado: {txt}  (sin respuesta / error)\n\n", "err")
                if nota:
                    self.consola(
                        "[i] El curl corrio en WSL y no llego al host de Windows.\n"
                        "    Si el servidor de prueba esta en Windows, permita\n"
                        "    python.exe en el Firewall (Redes privadas).\n", "info")
                self._poner_luz(LUZ_ERROR, "SIN RESPUESTA",
                                "La pagina no responde")
            self._set_ocupado(False)

        elif tipo == "chequeo":
            if not self.monitoreando:
                return          # chequeo tardio de un monitoreo ya detenido
            _, codigo, arriba, hora, detalle, sesion = msg
            if sesion != self.sesion_mon:
                return          # chequeo de una sesion anterior
            self.checks += 1
            self.ultimo_codigo = codigo
            color, txt = clasificar(codigo)

            if arriba and self.abajo:
                # Recuperacion
                self.abajo = False
                if self.down_ts:
                    self.ultima_duracion = self._formato_duracion(
                        time.time() - self.down_ts)
                self.down_ts = None
                self.consola(f"[{hora}] RECUPERADA - HTTP {txt} "
                             f"(estuvo caida desde {self.down_since})\n", "ok")
                self._poner_luz(color, f"HTTP {txt}",
                                f"Recuperada a las {hora} | chequeo #{self.checks}")
                self._widget_historial(
                    f"{hora}  RECUPERA  HTTP {txt}  "
                    f"(caída de {self.ultima_duracion})", "ok")
                self.bell()

            elif not arriba and not self.abajo:
                # Nueva caida -> ALERTA (sin ventana emergente)
                self.abajo = True
                self.caidas += 1
                self.down_since = hora
                self.down_ts = time.time()
                motivo = f" (HTTP {txt})" if codigo != "000" else ""
                motivo += f" - {detalle}" if detalle else ""
                self.consola(f"[{hora}] *** ALERTA: LA PAGINA CAYO{motivo} ***\n", "err")
                self._poner_luz(LUZ_ERROR, f"CAÍDA {txt}" if codigo != "000" else "CAÍDA",
                                f"Caída desde las {hora} | chequeo #{self.checks}")
                if self.caidas == 1:
                    self._limpiar_historial_widget()
                estado_w = f"HTTP {txt}" if codigo != "000" else "SIN RESPUESTA"
                self._widget_historial(
                    f"{hora}  CAÍDA     {estado_w}" +
                    (f"  - {detalle}" if detalle else ""), "err")
                self._avisar_caida()

            else:
                # Estado estable
                if self.abajo:
                    self.consola(f"[{hora}] sigue CAIDA - HTTP {txt} (chequeo #{self.checks})\n", "err")
                    sub = f"Caída desde las {self.down_since} | chequeo #{self.checks}"
                else:
                    sub = f"Arriba - ultimo chequeo {hora} | chequeo #{self.checks}"
                self._poner_luz(color, f"HTTP {txt}" if arriba else "SIN RESPUESTA", sub)

            self.lbl_caidas.config(text=f"Caídas: {self.caidas}")
            self._actualizar_widget(codigo, arriba, hora)

    # ---------- Widget de monitoreo ----------
    def _abrir_widget(self, url, intervalo):
        """Ventana flotante, siempre visible, con estado e historial."""
        if self._widget is not None:
            try:
                self._widget.destroy()
            except Exception:
                pass
        self._widget = None
        self._widget_ui = {}

        win = tk.Toplevel(self)
        self._widget = win
        win.title("Monitor en vivo")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self._cerrar_widget)

        # Cabecera: titulo + URL
        cab = tk.Frame(win, bg=PANEL)
        cab.pack(fill="x")
        tk.Label(cab, text="MONITOREO EN VIVO", bg=PANEL, fg=ACCENT,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=12,
                                                    pady=(8, 0))
        tk.Label(cab, text=url, bg=PANEL, fg=FG, font=("Consolas", 9),
                 wraplength=430, justify="left", anchor="w").pack(
                     fill="x", padx=12, pady=(2, 8))

        # Estado grande con luz
        est = tk.Frame(win, bg=BG)
        est.pack(fill="x", padx=12, pady=(12, 4))
        canvas = tk.Canvas(est, width=54, height=54, bg=BG,
                           highlightthickness=0)
        canvas.pack(side="left")
        luz = canvas.create_oval(6, 6, 48, 48, fill=LUZ_APAGADA,
                                 outline="#000000", width=2)
        col = tk.Frame(est, bg=BG)
        col.pack(side="left", fill="both", expand=True, padx=(10, 0))
        lbl_estado = tk.Label(col, text="ESPERANDO PRIMER CHEQUEO...", bg=BG,
                              fg=FG_DIM, font=("Segoe UI", 12, "bold"),
                              anchor="w")
        lbl_estado.pack(fill="x")
        lbl_detalle = tk.Label(col,
                               text="Esperando primer chequeo · cada %ds" % intervalo,
                               bg=BG, fg=FG_DIM,
                               font=("Consolas", 8), anchor="w")
        lbl_detalle.pack(fill="x")

        # Contadores
        stats = tk.Frame(win, bg=PANEL)
        stats.pack(fill="x", padx=12, pady=6)

        def dato(titulo):
            caja = tk.Frame(stats, bg=PANEL)
            caja.pack(side="left", fill="x", expand=True, padx=6, pady=6)
            tk.Label(caja, text=titulo, bg=PANEL, fg=FG_DIM,
                     font=("Segoe UI", 7, "bold")).pack(anchor="w")
            valor = tk.Label(caja, text="0", bg=PANEL, fg=FG,
                             font=("Consolas", 12, "bold"), anchor="w")
            valor.pack(anchor="w")
            return valor

        lbl_checks = dato("CHEQUEOS")
        lbl_caidas = dato("CAÍDAS")
        lbl_duracion = dato("DURACIÓN")
        lbl_duracion.config(text="—")

        # Ultimos codigos: muestra el ciclo que va pasando
        rec = tk.Frame(win, bg=BG)
        rec.pack(fill="x", padx=12, pady=(2, 0))
        tk.Label(rec, text="Últimos:", bg=BG, fg=FG_DIM,
                 font=("Segoe UI", 8)).pack(side="left")
        chips = tk.Frame(rec, bg=BG)
        chips.pack(side="left", padx=(6, 0))

        # Historial de caidas
        tk.Label(win, text="Historial de caídas", bg=BG, fg=FG,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=12,
                                                    pady=(10, 2))
        hist = scrolledtext.ScrolledText(
            win, height=7, width=1, bg=CONSOLE, fg="#c0c8d8", relief="flat",
            font=("Consolas", 8), wrap="word", state="disabled")
        hist.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        hist.tag_config("err", foreground="#e74c3c")
        hist.tag_config("ok", foreground="#2ecc71")
        hist.tag_config("warn", foreground="#f1c40f")
        hist.tag_config("info", foreground="#8a8fa8")

        pie = tk.Frame(win, bg=BG)
        pie.pack(fill="x", padx=12, pady=(0, 10))
        tk.Label(pie, text="Siempre visible · se actualiza solo", bg=BG,
                 fg=FG_DIM, font=("Segoe UI", 8)).pack(side="left")
        btn_cerrar = tk.Button(pie, text="Detener y cerrar",
                               command=self._cerrar_widget,
                               bg=PANEL, fg=FG, activebackground=ACCENT,
                               activeforeground="#ffffff", relief="flat",
                               padx=12, pady=3, cursor="hand2")
        btn_cerrar.pack(side="right")

        self._widget_ui = {
            "canvas": canvas, "luz": luz, "lbl_estado": lbl_estado,
            "lbl_detalle": lbl_detalle, "lbl_checks": lbl_checks,
            "lbl_caidas": lbl_caidas, "lbl_duracion": lbl_duracion,
            "chips": chips, "hist": hist, "btn_cerrar": btn_cerrar,
        }
        self._widget_historial("Sin caídas todavía.", "info")

        win.update_idletasks()
        ancho = 470
        x = max(0, self.winfo_screenwidth() - ancho - 24)
        win.geometry("%dx%d+%d+%d" % (ancho, 500, x, 60))
        win.update_idletasks()
        win.lift()

    def _widget_historial(self, texto, tag="info"):
        ui = self._widget_ui
        if not ui:
            return
        hist = ui["hist"]
        hist.config(state="normal")
        hist.insert("end", texto + "\n", tag)
        hist.see("end")
        hist.config(state="disabled")

    def _limpiar_historial_widget(self):
        ui = self._widget_ui
        if not ui:
            return
        hist = ui["hist"]
        hist.config(state="normal")
        hist.delete("1.0", "end")
        hist.config(state="disabled")

    def _actualizar_widget(self, codigo, arriba, hora):
        """Refresca el widget con el chequeo recien recibido."""
        ui = self._widget_ui
        if not ui:
            return
        try:
            if not self._widget.winfo_exists():
                return
        except Exception:
            return

        color, txt = clasificar(codigo)
        if arriba:
            estado = f"HTTP {txt} · ARRIBA"
        elif codigo != "000":
            estado = f"HTTP {txt} · CAÍDA"
        else:
            estado = "SIN RESPUESTA · CAÍDA"
        ui["lbl_estado"].config(text=estado, fg=color)
        ui["canvas"].itemconfig(ui["luz"], fill=color)

        if self.abajo and self.down_ts:
            seg = int(time.time() - self.down_ts)
            self.ultima_duracion = self._formato_duracion(seg)
            ui["lbl_detalle"].config(
                text="Caída desde %s · %s · chequeo #%d" %
                     (self.down_since, self.ultima_duracion, self.checks))
        else:
            ui["lbl_detalle"].config(
                text="Chequeo #%d · %s · cada %ds" %
                     (self.checks, hora, self.intervalo_actual))

        ui["lbl_checks"].config(text=str(self.checks))
        ui["lbl_caidas"].config(text=str(self.caidas))
        ui["lbl_duracion"].config(text=self.ultima_duracion)

        # Chips con los ultimos estados (el ciclo que va pasando)
        self.ultimos.append(codigo)
        self.ultimos = self.ultimos[-12:]
        for hijo in ui["chips"].winfo_children():
            hijo.destroy()
        for c in self.ultimos:
            col, t = clasificar(c)
            tk.Label(ui["chips"], text=t, bg=BG, fg=col,
                     font=("Consolas", 9, "bold")).pack(side="left", padx=2)

    def _widget_parado(self):
        ui = self._widget_ui
        if not ui:
            return
        try:
            if not self._widget.winfo_exists():
                return
        except Exception:
            return
        ui["lbl_estado"].config(text="MONITOREO DETENIDO", fg=FG_DIM)
        ui["canvas"].itemconfig(ui["luz"], fill=LUZ_APAGADA)
        ui["lbl_detalle"].config(text="El historial queda visible")
        ui["lbl_duracion"].config(text=self.ultima_duracion)
        ui["btn_cerrar"].config(text="Cerrar")

    def _tick_widget(self):
        """Actualiza la duracion de la caida cada segundo."""
        if (self.monitoreando and self.abajo and self.down_ts
                and self._widget_ui):
            seg = int(time.time() - self.down_ts)
            self.ultima_duracion = self._formato_duracion(seg)
            self._widget_ui["lbl_duracion"].config(text=self.ultima_duracion)
            self._widget_ui["lbl_detalle"].config(
                text="Caída desde %s · %s · chequeo #%d" %
                     (self.down_since, self.ultima_duracion, self.checks))
        self.after(1000, self._tick_widget)

    @staticmethod
    def _formato_duracion(seg):
        seg = max(0, int(seg))
        if seg < 60:
            return "%ds" % seg
        return "%dm %02ds" % (seg // 60, seg % 60)

    def _cerrar_widget(self):
        """Cerrar el widget detiene el monitoreo (no queda invisible)."""
        if self.monitoreando:
            self.toggle_monitoreo()
        try:
            if self._widget is not None:
                self._widget.destroy()
        except Exception:
            pass
        self._widget = None
        self._widget_ui = {}

    def _avisar_caida(self):
        """Pitido y traer el widget al frente, sin abrir otra ventana."""
        def sonar():
            try:
                import winsound
                for f in (880, 660, 880, 660):
                    winsound.Beep(f, 250)
            except Exception:
                pass
        threading.Thread(target=sonar, daemon=True).start()
        try:
            if self._widget is not None and self._widget.winfo_exists():
                self._widget.attributes("-topmost", True)
                self._widget.deiconify()
                self._widget.lift()
        except Exception:
            pass

    # ---------- Parpadeo de la luz de alerta ----------
    def _parpadear(self):
        if self.abajo and self.monitoreando:
            self.blink_on = not self.blink_on
            color = LUZ_ERROR if self.blink_on else LUZ_ERROR_OFF
            self.canvas.itemconfig(self.luz, fill=color)
            ui = self._widget_ui
            if ui:
                try:
                    if self._widget.winfo_exists():
                        ui["canvas"].itemconfig(ui["luz"], fill=color)
                except Exception:
                    pass
        self.after(500, self._parpadear)

    # ---------- Cierre ----------
    def _cerrar(self):
        self.stop_event.set()
        self.destroy()


if __name__ == "__main__":
    app = App()
    app.protocol("WM_DELETE_WINDOW", app._cerrar)
    app.mainloop()
