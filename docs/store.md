# Publicar en Microsoft Store

La Store firma el paquete, así que Smart App Control y SmartScreen no lo bloquean. Además se encarga de las actualizaciones.

## Una sola vez
1. **Cuenta de desarrollador individual** en [Partner Center](https://partner.microsoft.com/dashboard) (gratis para cuentas individuales).
2. **Reservar el nombre** de la app (*Apps y juegos → Nueva aplicación*). Ojo: G733 y Logitech son marcas de Logitech, y la Store
   puede rechazar nombres que empiecen por una marca ajena. Un nombre como "Battery Widget for G733" (nombre propio + "for G733") es más seguro.
3. En *Administración de productos → Identidad del producto*, copiar a [packaging/store.json](../packaging/store.json):
   - `Package/Identity/Name` → `name`
   - `Package/Identity/Publisher` → `publisher` (empieza por `CN=`)
   - `Package/Properties/PublisherDisplayName` → `publisher_display_name`
   - Si el nombre reservado es otro, cambiar también `display_name`.

## Cada versión
1. Subir `__version__` en `src/g733battery/__init__.py`. La Store no acepta versiones repetidas ni menores.
2. `git tag vX.Y.Z` + `git push origin vX.Y.Z`. El workflow *Release* deja el `.msix` como artefacto `msix-store` en la ejecución.
   Para generarlo en local: `python scripts/build.py --msix` (necesita el Windows SDK para `makeappx.exe`).
3. En Partner Center: *Nuevo envío → Paquetes* → subir el `.msix`.

## Datos del envío (la primera vez)
- **Capacidad `runFullTrust`** (restringida): la Store pide justificarla. Texto sugerido:
  *"Aplicación de escritorio Win32 empaquetada. Lee el nivel de batería del headset por HID (receptor USB de Logitech) y muestra un icono en la bandeja del sistema y una ventana flotante."*
- **Política de privacidad**: enlazar [privacidad.md](privacidad.md) en GitHub.
- **Capturas**: al menos una de 1366×768 o mayor (el widget y el menú de la bandeja).
- **Categoría**: Utilidades y herramientas.
- **Precio**: gratis.

## Qué cambia en la versión de Store
- **Datos** en `%LOCALAPPDATA%\Packages\<familia del paquete>\LocalState` ([paths.py](../src/g733battery/paths.py)). Se borran al desinstalar.
- **Iniciar con Windows**: es una `StartupTask` del manifiesto. Queda activa después de abrir la app una vez, y se apaga en
  *Configuración → Aplicaciones → Inicio*. La opción del menú abre esa página.
- La app es una carpeta (PyInstaller `--onedir`), no un único archivo, para no descomprimirse en `%TEMP%` en cada arranque.

## Probar el paquete sin la Store
Con el **modo desarrollador** activado (*Configuración → Sistema → Para programadores*):
```powershell
Add-AppxPackage -Register build\msix\layout\AppxManifest.xml
```
La app aparece en el menú Inicio. Para quitarla: `Get-AppxPackage *G733Battery* | Remove-AppxPackage`.
