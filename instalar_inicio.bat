@echo off
rem Crea un acceso directo en la carpeta Inicio de Windows para abrir la app al iniciar sesion.
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\G733 Battery.lnk'); $s.TargetPath=(Get-Command pythonw).Source; $s.Arguments='\"%~dp0g733_tray.py\"'; $s.WorkingDirectory='%~dp0'; $s.Save()"
echo Listo: G733 Battery se abrira al iniciar Windows.
pause
