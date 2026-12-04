@echo off
title Monitor de URLs
cd /d "%~dp0"

rem --- pythonw evita la ventana de consola; si no esta, usar python ---
set "PYW=pythonw"
where pythonw >nul 2>nul
if errorlevel 1 (
    where python >nul 2>nul
    if errorlevel 1 (
        echo.
        echo   ERROR: no se encontro Python en el PATH.
        echo   Instale Python 3 desde https://www.python.org/downloads/
        echo   y marque "Add python.exe to PATH" durante la instalacion.
        echo.
        pause
        exit /b 1
    )
    set "PYW=python"
)

start "" %PYW% monitor_gui.py
