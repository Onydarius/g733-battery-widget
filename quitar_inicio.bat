@echo off
powershell -NoProfile -Command "Remove-Item -ErrorAction SilentlyContinue ([Environment]::GetFolderPath('Startup')+'\G733 Battery.lnk')"
echo Listo: ya no se abrira al iniciar Windows.
pause
