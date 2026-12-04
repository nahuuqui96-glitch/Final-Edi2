# Monitor de URLs - curl (WSL / Linux + Python)

Interfaz gráfica en **Python (Tkinter)** que levanta un **script de Linux**
(`estado_url.sh`, ejecutado por WSL o bash) para consultar el estado de una
URL con **curl**.

## Archivos

| Archivo              | Descripción                                              |
|----------------------|----------------------------------------------------------|
| `estado_url.sh`      | Script de Linux que hace la consulta con curl            |
| `monitor_gui.py`     | Interfaz gráfica (Tkinter, sin dependencias externas)    |
| `servidor_prueba.py` | Servidor local que **emula estados de URL** para pruebas |
| `presentacion_programa.html` | Presentación del **programa** (15 diapositivas)  |
| `presentacion_programa.pdf`  | La misma, exportada a PDF (15 páginas, 16:9)     |
| `presentacion_servidor.html` | Presentación del **servidor de prueba** (11 diapositivas) |
| `presentacion_servidor.pdf`  | La misma, exportada a PDF (11 páginas, 16:9)     |
| `README.md`          | Este archivo                                             |

## Presentaciones

Hay **dos presentaciones separadas** para poder exponer cada parte por su lado:

- **`presentacion_programa.html`** — la aplicación: modos, vistas, semáforo,
  monitoreo, cómo funciona la interfaz y el script.
- **`presentacion_servidor.html`** — el servidor de prueba: qué es, qué rutas
  tiene, cómo funciona por dentro y qué permite demostrar.

Abrir el `.html` con doble clic en el navegador. Controles:

| Tecla            | Acción                          |
|------------------|---------------------------------|
| `→` / `Espacio`  | Siguiente diapositiva           |
| `←`              | Anterior                        |
| `N`              | Mostrar/ocultar notas del orador|
| `F`              | Pantalla completa               |
| `Inicio` / `Fin` | Primera / última                |

Cada una tiene su PDF equivalente (`presentacion_*.pdf`) para proyectar o
entregar sin depender del navegador.

## Requisitos

- Python 3 (incluye Tkinter)
- WSL (`wsl --install`) **o** Git Bash / MSYS bash con `curl`
  → la interfaz detecta automáticamente WSL y, si no existe, usa bash

## Uso

```bash
python monitor_gui.py
```

### Los 3 modos

1. **CURL crudo** — devuelve la curl *tal cual viene* (cabeceras + cuerpo,
   más el `exit code` de curl). Con el selector **"Vista del CURL crudo"**
   se puede pedir **solo una parte** de la respuesta (ver tabla abajo).
2. **Solo estado** — filtra y devuelve **únicamente el código HTTP**
   (`200`, `404`, `000`...), acompañado de una **luz de color**:
   - 🟢 **verde** → 2xx/3xx (la página responde)
   - 🟡 **amarillo** → 4xx (la página responde con error de cliente)
   - 🔴 **rojo** → 5xx o sin respuesta (página caída)
3. **Monitoreo** — hace *polling* de la página cada N segundos. Al iniciar
   se abre un **widget flotante siempre visible** con el estado en vivo, los
   últimos códigos y el **historial de caídas** (inicio, recuperación y
   duración). Cuando la página **deja de responder** (timeout, DNS, conexión
   rechazada o error HTTP) suena una alerta y la luz parpadea, pero **no hay
   que cerrar ninguna ventana**: el widget se actualiza solo. Al recuperarse
   avisa y vuelve la luz verde.

4. **Limpiar registro** — borra toda la salida de la consola.

## Vistas del CURL crudo (filtros por parte)

El selector que está debajo de los botones decide **qué parte de la
respuesta** se muestra. Cada vista equivale a un uso distinto de curl:

| Vista                  | Qué muestra                                              | Cómo se obtiene                          |
|------------------------|----------------------------------------------------------|------------------------------------------|
| **Todo (cabeceras + cuerpo)** | la respuesta completa, tal como llega            | `curl -i -L`                             |
| **Solo cabeceras**     | cabeceras de respuesta (y de cada salto)                 | `curl -D - -o /dev/null -L`              |
| **Solo cuerpo**        | únicamente el HTML / texto / JSON de la página           | `curl` sin `-i`                          |
| **Solo línea de estado** | los códigos de cada salto (`HTTP/1.1 200 OK`...)       | `grep '^HTTP/'` sobre las cabeceras      |
| **Redirecciones**      | la cadena de saltos: estado + `Location:` de cada uno    | `grep '^HTTP/\|Location:'`               |
| **Traza de conexión**  | DNS, IP, TLS, petición y respuesta paso a paso           | `curl -v` (stderr unido a stdout)        |
| **Tiempos y tamaños**  | DNS, TCP, TLS, primer byte, total y bytes descargados    | `curl -w` con formato propio             |

La vista elegida se ve en la consola (`$ curl (raw / cabeceras) ...`) y en la
barra de estado (`CURL crudo OK (vista: Solo cabeceras)`).

> La luz de color sigue funcionando en **todas** las vistas: el script
> informa siempre el código final (`--- curl: http_code=200 ---` al pie, o
> el campo `http_code` en la vista de tiempos) y la interfaz lo lee aunque
> la vista no muestre la línea de estado.

## Probar la aplicación sin depender de sitios externos

`servidor_prueba.py` es un servidor mínimo con dos rutas:

```bash
python servidor_prueba.py        # http://127.0.0.1:8000
```

| URL de prueba                 | Qué hace                                            |
|-------------------------------|-----------------------------------------------------|
| `http://127.0.0.1:8000/ok`    | 200 siempre → luz 🟢                                |
| `http://127.0.0.1:8000/ciclo` | cambia solo cada 5 s: 200 → 404 → 500 → 200...      |

Cualquier otra ruta responde 404. Para probar el monitoreo completo, ponga
`http://127.0.0.1:8000/ciclo` con intervalo de 5 s y observe la luz, la
alerta y la recuperación automática. Cierre el servidor con **Ctrl+C** para
simular una caída total.

Para probar las **vistas**, use cualquier URL externa (por ejemplo
`https://www.google.com`) y compare "Todo", "Solo cabeceras", "Solo estado",
"Redirecciones" y "Solo cuerpo".

> **Nota sobre WSL:** el curl corre *dentro* de WSL, que tiene su propio
> `127.0.0.1`. Por eso el servidor escucha en `0.0.0.0` y la interfaz
> reescribe automáticamente `127.0.0.1`/`localhost` por la IP del host
> Windows (lo informa en la consola con una línea `[i] ...`).

## El script por separado

```bash
# Crudo completo (la curl como viene)
bash estado_url.sh raw https://www.google.com

# Crudo filtrando por parte (vista como 4o argumento)
bash estado_url.sh raw https://www.google.com 10 cabeceras
bash estado_url.sh raw https://www.google.com 10 cuerpo
bash estado_url.sh raw https://www.google.com 10 estado
bash estado_url.sh raw https://www.google.com 10 redirecciones
bash estado_url.sh raw https://www.google.com 10 traza
bash estado_url.sh raw https://www.google.com 10 tiempos

# Solo el código HTTP
bash estado_url.sh status https://www.google.com

# Para monitoreo: exit 0 = arriba (2xx/3xx), exit 1 = caído
bash estado_url.sh check https://www.google.com

# Timeout configurable (segundos, por defecto 10)
bash estado_url.sh status https://www.google.com 5
```

Desde Windows, corriendo por WSL:

```powershell
wsl -e bash /mnt/c/Users/Nahuu/Desktop/TpEdiII/estado_url.sh status https://www.google.com
wsl -e bash /mnt/c/Users/Nahuu/Desktop/TpEdiII/estado_url.sh raw https://www.google.com 10 redirecciones
```

## Si el servidor de prueba no levanta

1. **"ERROR: el puerto 8000 ya está en uso"** — hay otro programa (o una
   instancia vieja del servidor) escuchando ahí. Ver quién lo ocupa y
   cerrarlo:

   ```powershell
   netstat -ano | findstr :8000
   taskkill /PID <numero_de_pid> /F
   ```

   O levantar el servidor en otro puerto: `python servidor_prueba.py 8001`
   (y usar `http://127.0.0.1:8001/ok` en la interfaz).

2. **Comprobar que está vivo**: abrir `http://127.0.0.1:8000/ok` en el
   navegador (tiene que responder `OK`) o:

   ```powershell
   curl.exe http://127.0.0.1:8000/ok
   ```

3. **El navegador anda pero la interfaz dice "sin respuesta"** — es el salto
   WSL → Windows: el curl corre *dentro* de WSL, que tiene su propio
   `127.0.0.1`. La interfaz reescribe la URL a la IP del host, pero el
   **Firewall de Windows** puede bloquear esa conexión. Permitir `python.exe`
   en redes privadas, o probar a mano con la IP del host Windows (la muestra
   `ipconfig`):

   ```bash
   wsl -e bash -c "curl -sS http://<IP-del-host>:8000/ok"
   ```

4. **Doble clic en `servidor_prueba.py`**: si el `.py` está asociado a
   `pythonw` no se abre consola y no ves el banner ni los errores. Usá
   `iniciar_servidor.bat`, que busca Python y deja la ventana abierta al
   terminar.

5. **Verificar que quedó libre el puerto**: `netstat -ano | findstr :8000`
   no debe mostrar ninguna línea en `LISTENING`.

## Cómo funciona (resumen técnico)

La aplicación tiene **dos capas** bien separadas:

1. **`estado_url.sh` — capa de red (Linux/WSL).**
   Recibe `modo`, `URL`, `timeout` y (para `raw`) `vista`. Normaliza la URL
   (si no trae esquema asume `http://`), arma el comando de `curl` con los
   flags que corresponden a la vista, y escribe el resultado en **stdout**.
   El **exit code** es parte del contrato: `0` = respondió / está arriba,
   `1` = caída o error HTTP, otros = error propio de curl (DNS, timeout...).
   Al final imprime el marcador `--- curl: http_code=NNN ---`.

2. **`monitor_gui.py` — capa de presentación (Python + Tkinter).**
   No hace HTTP por sí misma: construye la lista de argumentos, lanza el
   script con `subprocess.run`, y dibuja lo que vuelve por stdout/stderr.

### Flujo de un clic

```
botón  →  validar URL  →  threading.Thread  →  subprocess.run
       →  wsl -e bash estado_url.sh <modo> <url> <timeout> <vista>
       →  curl  →  stdout / stderr / exit code
       →  queue.Queue  →  hilo de Tk (cada 100 ms)  →  consola + luz
```

### Decisiones de implementación

- **Hilos + cola:** Tkinter no es *thread-safe*, así que cada consulta corre
  en un `Thread` y devuelve el resultado por una `queue.Queue` que el hilo
  principal vacía con `after(100, ...)`. Así la ventana nunca se congela.
- **`preparar_url()`:** dentro de WSL, `127.0.0.1`/`localhost` es el loopback
  de Linux, no el de Windows. La función lo reescribe a la IP del host
  (gateway por defecto de WSL) y avisa en la consola.
- **Timeouts:** el valor del *spinbox* viaja a curl (`--max-time` y
  `--connect-timeout`) y a `subprocess.run` con +20 s de margen por el
  arranque de WSL. Se leen siempre en el hilo principal (Tk no se toca
  desde los hilos de trabajo).
- **`CREATE_NO_WINDOW`:** evita que aparezca una consola negra al lanzar
  `wsl.exe` desde `pythonw` (`abrir_interfaz.bat`).
- **Salida acotada:** se trunca a 60.000 caracteres y se parten las líneas
  de más de 300 caracteres; el registro se recorta a 10.000 líneas. Todo
  para que Tk no tarde segundos en redibujar páginas gigantes.
- **Monitoreo:** un hilo con `while not stop_event.is_set()` consulta cada
  N segundos (`stop_event.wait(intervalo)` permite cortar en el acto).
  Compara el estado nuevo con el anterior para distinguir **caída**,
  **sigue caída** y **recuperación**.
- **Widget de monitoreo:** un `Toplevel` `-topmost` que se abre al iniciar y
  se reutiliza durante toda la sesión; muestra estado, chequeos, caídas,
  duración y el historial. Cerrarlo detiene el monitoreo. El pitido
  (`winsound.Beep`) suena en un hilo aparte y la luz roja parpadea cada 500 ms.
- **Clasificación HTTP:** `clasificar()` traduce el código a color
  (verde 2xx/3xx, amarillo 4xx, rojo 5xx/000) y `extraer_codigo()` lee
  primero el marcador `http_code=` y, si no está, el último `HTTP/x.x NNN`.

## Notas

- Si la URL no tiene esquema, el script asume `http://`.
- En el monitoreo, la interfaz registra en consola los cambios de estado
  (caída / recuperación) con hora, y el widget mantiene el historial de
  caídas de la sesión con su duración.
- Las vistas `traza` y `tiempos` son las más útiles para diagnosticar:
  la primera muestra dónde se traba la conexión, la segunda cuánto tarda
  cada etapa (DNS, TCP, TLS, primer byte).
