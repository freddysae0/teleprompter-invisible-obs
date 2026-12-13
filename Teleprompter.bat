@echo off
rem Abre el teleprompter invisible para OBS (sin ventana de consola).
start "" pyw "%~dp0teleprompter.pyw" %*
