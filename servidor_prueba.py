#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
servidor_prueba.py - Servidor minimo para probar monitor_gui.py.

Rutas:
    /ok     -> 200 siempre (la pagina esta arriba)
    /ciclo  -> cambia de estado solo, cada 5 segundos: 200, 404, 500

Cualquier otra ruta responde 404 con las rutas validas.

Uso:
    python servidor_prueba.py          # puerto 8000
    python servidor_prueba.py 9001     # otro puerto

Para simular una caida total: Ctrl+C (el servidor deja de responder).
"""

import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PUERTO = 8000

# El ciclo recorre estos estados, uno cada SEGUNDOS_POR_ESTADO.
ESTADOS = [
    (200, "OK - la pagina esta arriba"),
    (404, "404 - pagina no encontrada"),
    (500, "500 - error del servidor"),
]
SEGUNDOS_POR_ESTADO = 5


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        ruta = self.path.split("?")[0]

        if ruta in ("/", "/ok"):
            self._responder(200, "OK - 200 - la pagina esta arriba\n")

        elif ruta == "/ciclo":
            # El estado sale del reloj: no hay variables compartidas entre
            # hilos y todos los clientes ven lo mismo al mismo tiempo.
            i = int(time.time() // SEGUNDOS_POR_ESTADO) % len(ESTADOS)
            codigo, texto = ESTADOS[i]
            self._responder(codigo, "CICLO - %s\n" % texto)

        else:
            self._responder(404, "404 - ruta desconocida (use /ok o /ciclo)\n")

    def _responder(self, codigo, texto):
        cuerpo = texto.encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, fmt, *args):
        try:
            print("[%s] %s" % (time.strftime("%H:%M:%S"), fmt % args), flush=True)
        except Exception:
            pass  # sin consola (pythonw) no se rompe


class Servidor(ThreadingHTTPServer):
    # En Windows, SO_REUSEADDR deja que dos procesos escuchen el mismo puerto.
    # Solo se usa en Linux/macOS, donde sirve para reiniciar rapido.
    allow_reuse_address = (os.name != "nt")
    daemon_threads = True


def aviso(texto=""):
    """print que no explota si no hay consola (pythonw)."""
    try:
        print(texto, flush=True)
    except Exception:
        pass


def main():
    puerto = PUERTO
    if len(sys.argv) > 1:
        try:
            puerto = int(sys.argv[1])
            if not 1 <= puerto <= 65535:
                raise ValueError
        except ValueError:
            aviso("Puerto invalido: %r (use 1-65535)" % sys.argv[1])
            return 2

    try:
        srv = Servidor(("0.0.0.0", puerto), Handler)
    except OSError as e:
        if getattr(e, "winerror", None) == 10048 or e.errno in (98, 10048):
            aviso("ERROR: el puerto %d ya esta en uso." % puerto)
            aviso("Cierre el otro programa o use otro puerto:")
            aviso("  python servidor_prueba.py %d" % (puerto + 1))
        else:
            aviso("ERROR al abrir el puerto %d: %s" % (puerto, e))
        return 1

    aviso("=" * 58)
    aviso("  Servidor de prueba en http://127.0.0.1:%d" % puerto)
    aviso("    /ok     -> 200 siempre")
    aviso("    /ciclo  -> 200 / 404 / 500 cada %d s" % SEGUNDOS_POR_ESTADO)
    aviso("  Ctrl+C para detenerlo (simula una caida total)")
    aviso("=" * 58)

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        aviso("\n*** Servidor detenido (Ctrl+C) = pagina caida ***")
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
