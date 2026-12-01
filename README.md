<p align="center">
  <img src="docs/img/banner.png" alt="Battery Widget for G733" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Onydarius/g733-battery-widget/actions/workflows/tests.yml"><img src="https://github.com/Onydarius/g733-battery-widget/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="https://github.com/Onydarius/g733-battery-widget/releases/latest"><img src="https://img.shields.io/github/v/release/Onydarius/g733-battery-widget?color=2eaa50" alt="Release"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-1a1d23" alt="Windows 10 | 11">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licencia-MIT-1a1d23" alt="MIT"></a>
</p>

# Battery Widget for G733

Batería y estado de tus audífonos **Logitech G733** en la bandeja de Windows y en un widget flotante,
con tiempo restante, alertas que se notan incluso jugando a pantalla completa, e historial.
Habla directamente con el receptor LIGHTSPEED (HID++ 2.0) y **no interfiere con G HUB**.

<p align="center">
  <img src="docs/img/1-portada.png" alt="Widget normal y compacto" width="49%">
  <img src="docs/img/2-estados.png" alt="Estados del widget" width="49%">
  <img src="docs/img/3-historial.png" alt="Historial" width="49%">
  <img src="docs/img/4-alertas.png" alt="Alertas" width="49%">
</p>

## Características
- **% de batería y tiempo restante** en la bandeja y en un widget siempre encima (normal o compacto).
- **% estimado mientras carga y tiempo hasta lleno**: el G733 no lo informa; la app lo calcula con el tiempo de carga
  (más lenta por encima del 80 %) y avisa cuando el headset dice que está lleno.
- **Volumen y micrófono**: volumen de Windows de los audífonos y si el micrófono está silenciado, con un
  **aviso grande en pantalla** al pulsar el botón de mute (el headset solo pita).
- **Alertas de batería baja** con umbrales, repetición, sonido y widget en rojo: Windows oculta las notificaciones
  en pantalla completa, pero el sonido y el parpadeo se notan.
- **Historial** con gráficas de nivel y ritmo de descarga, autonomía media y tendencia.
- **Modo «solo al jugar»** y **atajo global** configurable (Ctrl+Alt+B por defecto).
- **Funciona con o sin G HUB**: si está abierto solo escucha las lecturas que G HUB ya pide (y usa su % como
  referencia); si no, pregunta ella misma cada 90 s. Sin G HUB lo único que no se ve es el **botón de mute**: el
  headset silencia el micrófono por dentro sin avisar a Windows, así que la app oculta ese indicador.
- Sin conexión a Internet, sin cuentas, gratis y de código abierto.

> **English:** Windows tray app and floating widget that shows the battery level of the **Logitech G733** wireless headset.
> It talks HID++ 2.0 to the LIGHTSPEED receiver and plays nice with G HUB (it only listens to the battery replies G HUB
> already requests, and queries on its own only when G HUB is not running, so it also works without G HUB). Features: smoothed % and time remaining,
> estimated % and time to full while charging, Windows volume and mic-mute indicators with an on-screen mute toast,
> always-on-top widget for gaming (with "show only while gaming" and a configurable global hotkey),
> configurable low-battery alerts with sound, and a history window with discharge-rate trends.
> The UI is in Spanish. Install: `python -m pip install -r requirements.txt`, then `scripts\iniciar.bat` (or `pythonw -m g733battery` from `src/`).

> **Proyecto no oficial**, sin relación con Logitech. Logitech, G733, LIGHTSPEED y G HUB son marcas de Logitech.
> *Unofficial project, not affiliated with or endorsed by Logitech.*

## Instalación
Requisitos: Windows 10 u 11 y los audífonos Logitech G733 con su receptor USB. G HUB es opcional.

### Microsoft Store (próximamente)
Está en revisión. Será la forma más sencilla: sin avisos de seguridad y con actualizaciones automáticas.

### .exe
Descarga `G733Battery.exe` de [Releases](https://github.com/Onydarius/g733-battery-widget/releases/latest) y ábrelo; no necesita Python.
- Windows SmartScreen avisará de que es un programa desconocido: *Más información → Ejecutar de todas formas*.
- Si tienes **Smart App Control** activado (Windows 11), bloquea los .exe sin firma: usa la opción como script.
- *Iniciar con Windows* está en el menú del icono. Datos en `%LOCALAPPDATA%\G733Battery\`.
- Si luego instalas la versión de la Store (o al revés), al primer arranque importa el historial, los ajustes y la calibración.
- Windows esconde los iconos nuevos de la bandeja: arrástralo desde la flecha **^** a la barra si lo quieres siempre visible.

### Como script (Python 3.10+)
```powershell
python -m pip install -r requirements.txt
```
- **App de bandeja:** doble clic en `scripts\iniciar.bat` (o `pythonw -m g733battery` desde `src\`).
- **Iniciar con Windows:** `scripts\instalar_inicio.bat` / `scripts\quitar_inicio.bat`.
- También se puede instalar como paquete: `python -m pip install -e .` → comandos `g733battery` y `g733battery-estado`.
- Datos en `data\` en la raíz del repo (el Python de Microsoft Store redirige en secreto AppData y el registro).

### Compilar
```powershell
python -m pip install -r requirements.txt pyinstaller
python scripts/build.py          # dist\G733Battery.exe (un solo archivo, ~19 MB)
python scripts/build.py --msix   # paquete MSIX (necesita el Windows SDK)
python scripts/capturas.py       # imágenes del README (docs/img) y de la Store
python -m unittest discover -s tests
```
Al subir una etiqueta `vX.Y.Z`, GitHub Actions compila el .exe, crea la release y genera el .msix.

### Consulta rápida (CLI)
Desde `src\`: `python -m g733battery estado` o `python -m g733battery estado --json`.

### Icono
| Color | Significado |
|---|---|
| Verde | > 40 % |
| Ámbar | 21–40 % |
| Rojo | ≤ 20 % |
| Azul + rayo | Cargando (sin %: con el cable puesto el voltaje no indica el nivel real) |
| Gris `--` | Headset apagado / fuera de alcance |
| Gris `×` | Receptor USB desconectado |

### Widget flotante
Ventana pequeña, sin bordes y siempre encima, para dejarla en otro monitor mientras juegas a pantalla completa.
- Arrástrala con clic izquierdo; recuerda su posición (si ese monitor ya no está, vuelve al principal).
- **Modo compacto**: porcentaje, volumen, micrófono y tiempo restante ("● 51%  🔈68% 🎙  ~9 h"): doble clic sobre el widget, o clic derecho > *Modo compacto*.
- **Volumen y micrófono**: el volumen es el de Windows para los audífonos G733 (la rueda del headset no lo cambia: ajusta
  el volumen dentro del headset y no se puede leer). El micrófono se pone rojo y tachado al silenciarlo, y aparece un
  aviso grande en pantalla 1,5 s. El botón de mute solo se ve **con G HUB abierto**; sin él, el indicador se oculta.
- Clic derecho: *Modo compacto*, *Siempre encima*, *Mostrar volumen y micrófono*, *Opacidad*, *Tamaño*, *Ocultar widget*.
- Mostrar/ocultar también desde el menú del icono (o doble clic en el icono).

### Historial
*Ver historial* (menú del icono o clic derecho en el widget) abre una ventana con:
- Filtro de periodo: 24 h, 7 días, 30 días o todo.
- **Autonomía con carga completa**, **ritmo de descarga** (%/h) y **tendencia del ritmo**: compara la segunda mitad de las sesiones del periodo con la primera; si sube con el tiempo, la batería se está desgastando (o usas más volumen/luces). Necesita 6 sesiones.
- Gráfica del nivel con los periodos de carga sombreados, y el ritmo de cada sesión de descarga (≥ 30 min). Pasa el ratón para ver los valores.
- Pestaña *Tabla* con las sesiones y las lecturas, y *Abrir CSV*.
- **Siempre encima** se reafirma cada segundo, así que se mantiene sobre juegos en pantalla completa que también se ponen encima.
  Excepción: un juego en pantalla completa **exclusiva** (DirectX/Vulkan exclusivo) no deja dibujar nada encima *en su monitor*,
  y ponerse encima lo minimizaría: mientras dure, el widget se oculta en ese monitor. Usa *ventana sin bordes* en el juego
  o deja el widget en el otro monitor.
- **Mostrar solo al jugar**: el widget aparece cuando la ventana activa ocupa todo su monitor (juego, vídeo a pantalla completa)
  y se oculta 3 s después de salir. Está en el clic derecho del widget y en el menú del icono.
- **Atajo global** para mostrar/ocultar: **Ctrl+Alt+B**. Se cambia en el menú del icono: *Atajo de teclado…*.
- **Mientras carga** muestra un % aproximado ("~63%") y el tiempo hasta lleno: nivel al conectar + tiempo × ritmo de carga,
  con un ritmo hasta el 80 % y otro más lento por encima. Los dos se aprenden de tus cargas (`charge_rate` y
  `charge_tail_rate` en `settings.json`), sobre todo cuando el headset avisa de que está lleno.
  G HUB no sirve aquí: mientras carga guarda un 86 % fijo con un voltaje imposible (8 V).

### Menú (clic derecho)
Estado, batería, voltaje, tiempo restante (o hasta lleno), volumen y micrófono, hora de la última lectura ·
Actualizar ahora (o doble clic) · Notificaciones · Alertas… · Atajo de teclado… · Guardar historial ·
Abrir carpeta de datos · Salir.


### Alertas
*Alertas…* en el menú del icono:
- **Umbrales** de batería baja (por defecto 20 % y 10 %); cada uno avisa una vez por descarga.
- **Repetir** cada N minutos por debajo de un % (por defecto cada 10 min por debajo del 10 %).
- **Sonido** del sistema con cada aviso de batería baja. Windows oculta las notificaciones mientras juegas a
  pantalla completa (*No molestar*), pero el sonido se oye igual.
- **Resaltar el widget**: borde rojo mientras estés por debajo del umbral más bajo y parpadeo de 10 s con cada aviso
  (si "solo al jugar" lo tiene oculto, el aviso lo muestra mientras parpadea).
- **Otros avisos**: headset encendido/apagado, cargador conectado, carga completa o cortada, y el aviso en pantalla
  al silenciar o activar el micrófono.
- *Probar aviso* para oír/ver cómo queda. La notificación de Windows se activa o desactiva con *Notificaciones* en el menú.

Archivos de datos: `settings.json`, `history.csv`, `calibration.json` (ubicación según la opción de instalación).

## Cómo funciona
1. Busca el receptor (VID `046D`, PID `0AB5`/`0AFE`), interfaz HID con usage page `FF43`.
2. Usa la feature **Battery Voltage `0x1F20`** (índice 8 en este headset). No consulta la feature raíz ni otras, para no interferir con G HUB.
3. Llama `getBatteryInfo`: bytes 4-5 = voltaje en mV, byte 6 = flags (`0x01` descargando, `0x03` cargando, `0x07` lleno).
4. Convierte voltaje → % con una curva aproximada (`VOLTAGE_CURVE` en `device/g733.py`).

## Porcentaje estable y tiempo restante
- **Suavizado:** se muestra la mediana de las últimas 5 lecturas y, mientras no carga, el % nunca sube
  (el voltaje baila unos mV con el volumen y las luces). Se libera tras una carga real (5 min o más)
  o si todas las lecturas recientes están claramente por encima.
- **Tiempo restante:** regresión del % frente al tiempo en el tramo de descarga actual (hacen falta ~20 min de uso),
  mezclada con el ritmo medio aprendido de tramos anteriores (`discharge_rate` en `settings.json`, en %/h).
  Hasta aprender el tuyo parte de 5 %/h (~20 h de batería).
  Se ve en el widget, el tooltip y el menú.
- La lógica está en `core/estimator.py`; pruebas: `python -m unittest discover -s tests`.

## ¿Por qué el % puede diferir de G HUB?
El headset solo da el **voltaje**; cada programa lo convierte a % con su propia curva. G HUB y esta app leen el mismo voltaje,
pero la curva de Logitech es la referencia. Por eso:
- Si G HUB está abierto, la app muestra **el % exacto de G HUB** (lo lee de `%LOCALAPPDATA%\LGHUB\settings.db`, solo lectura). Se ve como “G HUB” en el widget.
- Cada par voltaje→% de G HUB se guarda en `calibration.json`, y la curva propia se ajusta a él para cuando G HUB está cerrado (“estimado”).

## Carga que se corta
Si el headset informa que empieza a cargar y deja de hacerlo en menos de 60 s, la app avisa.

Lo que lo resolvió (no era el cable), según
[este hilo de r/logitech](https://www.reddit.com/r/logitech/comments/172y32x/logitech_g733_wireless_charging_issue/):
1. Reiniciar el headset y el receptor USB (los dos tienen botón de reinicio).
2. Cerrar G HUB.
3. `Win + R` → `%appdata%` → carpeta `LGHUB` → borrar `settings.json` y `settings.backup`.
4. Volver a abrir G HUB.

## Limitaciones
- El headset solo reporta **voltaje**, el % es una estimación. Mientras carga, el % es aproximado (nivel al conectar + tiempo × ritmo de carga).
- Justo después de desconectar el cable el voltaje tarda unos minutos en asentarse: el % puede salir algo alto al principio.
- Si el % no coincide con G HUB, ajusta `VOLTAGE_CURVE`.

## Estructura
```
src/g733battery/
  __main__.py      entrada: app (sin argumentos) o `estado [--json]`
  app.py           app de bandeja: icono, menú, notificaciones, historial, calibración
  paths.py         dónde van los datos (data/ como script, %LOCALAPPDATA%\G733Battery como .exe)
  device/g733.py   protocolo HID++, curva voltaje→%, lectura de la BD de G HUB
  device/audio.py  volumen y mute de Windows (Core Audio, solo lectura)
  core/            lógica sin hardware ni UI (la que cubren los tests)
    estimator.py   suavizado del %, tiempo restante, % estimado al cargar y tiempo hasta lleno
    alerts.py      alertas de batería baja
    migration.py   importar los datos de la otra instalación (.exe / Store)
    history.py     análisis de history.csv
  ui/              Tk y Win32
    theme.py       identidad visual: nombre, paleta y tipografía (todo sale de aquí)
    widget.py  osd.py  alerts_window.py  hotkey_window.py  history_window.py  winutil.py
scripts/           iniciar.bat, instalar_inicio.bat, quitar_inicio.bat, build.py (.exe / --msix),
                   capturas.py (capturas y logotipos de la Store, imágenes del README)
packaging/         AppxManifest.xml y store.json (identidad del paquete) para el .msix
tests/
docs/              política de privacidad e imágenes del README (docs/img)
data/              datos en modo script (ignorado por git)
```

## Licencia
[MIT](LICENSE). Dependencias: `hidapi` (BSD), `pystray` (LGPLv3), `Pillow` (HPND).
