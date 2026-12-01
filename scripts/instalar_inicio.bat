@echo off
rem Crea un acceso directo en la carpeta Inicio de Windows para abrir la app al iniciar sesion.
pushd "%~dp0..\src"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\G733 Battery.lnk'); $s.TargetPath=(Get-Command pythonw).Source; $s.Arguments='-m g733battery'; $s.WorkingDirectory=(Get-Location).Path; $s.Save()"
popd
echo Listo: G733 Battery se abrira al iniciar Windows.
pause
