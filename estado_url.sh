#!/usr/bin/env bash
# ============================================================
# estado_url.sh - Consulta el estado de una URL usando curl
# Corre bajo Linux (o WSL en Windows).
#
# Uso:  estado_url.sh <modo> <url> [timeout_seg] [vista]
#
#   modos:
#     raw    - Devuelve la curl "como viene" (cabeceras + cuerpo)
#     status - Devuelve solo el codigo HTTP (200, 404, 000...)
#     check  - Igual que status, pero sale con 0 si la pagina esta
#              arriba (2xx/3xx) y 1 si esta caida  -> monitoreo
#
#   vistas (solo para el modo raw): que PARTE de la respuesta mostrar
#     todo          - cabeceras + cuerpo, tal cual (por defecto)
#     cabeceras     - solo las cabeceras de respuesta
#     cuerpo        - solo el cuerpo (HTML / texto / JSON...)
#     estado        - solo las lineas de estado HTTP de cada salto
#     redirecciones - cadena de saltos: estados + Location
#     traza         - traza verbose de curl (DNS, conexion, TLS...)
#     tiempos       - metricas de tiempo, tamanos e IP remota
#
# Toda salida del modo raw termina con una linea marcador:
#     --- curl: http_code=200 ---
# que la interfaz usa para saber el codigo aunque la vista no lo muestre.
# ============================================================
set -u

MODO="${1:-}"
URL="${2:-}"
TIMEOUT="${3:-10}"
VISTA="${4:-todo}"
UA="Mozilla/5.0 (compatible; EstadoURL-Manager/1.0)"

VISTAS="todo cabeceras cuerpo estado redirecciones traza tiempos"

if [[ -z "$MODO" || -z "$URL" ]]; then
    echo "Uso: $0 <raw|status|check> <url> [timeout] [vista]" >&2
    echo "     vistas (raw): $VISTAS" >&2
    exit 2
fi

# Si la URL no trae esquema, asumir http://
case "$URL" in
    http://*|https://*) ;;
    *) URL="http://$URL" ;;
esac

obtener_codigo() {
    curl -sS -o /dev/null -w '%{http_code}' -L \
         --max-time "$TIMEOUT" --connect-timeout "$TIMEOUT" \
         -A "$UA" "$URL" 2>/dev/null
}

case "$MODO" in

    raw)
        # Opciones comunes a todas las vistas
        comun=(-sS -L --max-time "$TIMEOUT" --connect-timeout "$TIMEOUT" -A "$UA")
        # Marcador final: el codigo HTTP queda visible SIEMPRE, incluso
        # en las vistas que no muestran la linea de estado.
        marca=$'\n--- curl: http_code=%{http_code} ---\n'

        case "$VISTA" in

            todo)
                # -i = incluir cabeceras en la salida (cabeceras + cuerpo)
                curl "${comun[@]}" -i -w "$marca" "$URL"
                rc=$?
                ;;

            cabeceras)
                # -D - = volcar las cabeceras en stdout
                # -o /dev/null = descartar el cuerpo
                curl "${comun[@]}" -D - -o /dev/null -w "$marca" "$URL"
                rc=$?
                ;;

            cuerpo)
                # Sin -i: curl devuelve solo el cuerpo
                curl "${comun[@]}" -w "$marca" "$URL"
                rc=$?
                ;;

            estado)
                # Guardar las cabeceras en un temporal y quedarse solo con
                # las lineas "HTTP/1.1 200 OK", "HTTP/2 301", etc.
                tmp="$(mktemp)"
                cod="$(curl "${comun[@]}" -D "$tmp" -o /dev/null -w '%{http_code}' "$URL")"
                rc=$?
                grep -E '^HTTP/' "$tmp" || echo "(sin linea de estado)"
                rm -f "$tmp"
                echo "--- curl: http_code=${cod:-000} ---"
                ;;

            redirecciones)
                # Solo la cadena de saltos: cada estado + su Location
                tmp="$(mktemp)"
                cod="$(curl "${comun[@]}" -D "$tmp" -o /dev/null -w '%{http_code}' "$URL")"
                rc=$?
                grep -iE '^(HTTP/|Location:)' "$tmp" || echo "(sin redirecciones)"
                rm -f "$tmp"
                echo "--- curl: http_code=${cod:-000} ---"
                ;;

            traza)
                # -v = verbose: DNS, IP, TLS, peticion y respuesta
                # 2>&1 = la traza viene por stderr, la pasamos a stdout
                curl "${comun[@]}" -v -o /dev/null -w "$marca" "$URL" 2>&1
                rc=$?
                ;;

            tiempos)
                # -w = "write out": metricas de la transferencia
                curl "${comun[@]}" -o /dev/null -w 'http_code     : %{http_code}
url_final     : %{url_effective}
ip_remota     : %{remote_ip}
redirecciones : %{num_redirects}
tamano_bytes  : %{size_download}
dns           : %{time_namelookup}s
conexion_tcp  : %{time_connect}s
tls_handshake : %{time_appconnect}s
primer_byte   : %{time_starttransfer}s
tiempo_total  : %{time_total}s
' "$URL"
                rc=$?
                ;;

            *)
                echo "Vista desconocida: $VISTA (use: $VISTAS)" >&2
                exit 2
                ;;
        esac

        echo "--- curl exit code: $rc ---"
        exit $rc
        ;;

    status)
        # Solo el codigo HTTP
        codigo="$(obtener_codigo)"
        echo "${codigo:-000}"
        case "$codigo" in
            [23][0-9][0-9]) exit 0 ;;   # responde
            *)              exit 1 ;;   # no responde / error
        esac
        ;;

    check)
        # Para el monitoreo: codigo + semantica de salida
        codigo="$(obtener_codigo)"
        echo "${codigo:-000}"
        case "$codigo" in
            [23][0-9][0-9]) exit 0 ;;   # arriba
            *)              exit 1 ;;   # caida
        esac
        ;;

    *)
        echo "Modo desconocido: $MODO (use raw, status o check)" >&2
        exit 2
        ;;
esac
