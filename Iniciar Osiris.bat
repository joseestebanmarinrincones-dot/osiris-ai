@echo off
REM Lanza Osiris sin ventana de consola en Windows.
cd /d "%~dp0"
start "" pythonw.exe "Osiris.pyw" %*
