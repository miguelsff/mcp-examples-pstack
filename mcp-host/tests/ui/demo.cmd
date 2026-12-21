@echo off
echo Iniciando la demo local. Cierra Chromium para detener los cuatro servicios.
"%~dp0..\..\.venv\Scripts\python.exe" "%~dp0verify_ui.py" --preview
if errorlevel 1 pause
