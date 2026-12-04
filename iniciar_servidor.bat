@echo off
title Servidor de prueba - estados de URL
cd /d "%~dp0"

rem --- Buscar Python (python o el lanzador py) ---
set "PY=python"
python --version >nul 2>nul
if errorlevel 1 (
    py -3 --version >nul 2>nul
    if errorlevel 1 (
        echo.
        echo   ERROR: no se encontro Python en el PATH.
        echo   Instale Python 3 desde https://www.python.org/downloads/
        echo   y marque "Add python.exe to PATH" durante la instalacion.
        echo.
        pause
        exit /b 1
    )
    set "PY=py -3"
)

echo.
echo   Iniciando servidor de prueba en http://127.0.0.1:8000
echo   Cierre esta ventana para simular la CAIDA de la pagina.
echo   (si el puerto esta ocupado, el servidor lo avisa y se detiene)
echo.
%PY% servidor_prueba.py

echo.
echo   El servidor termino. Si arriba hay un ERROR, revise el mensaje.
pause
