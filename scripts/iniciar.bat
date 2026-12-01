@echo off
rem Abre la app de bandeja sin consola.
cd /d "%~dp0..\src"
start "" pythonw -m g733battery
