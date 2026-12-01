# G733 Battery Tracker

App de bandeja del sistema (Windows) para ver la batería y el estado del headset **Logitech G733**.
Habla directamente con el receptor LIGHTSPEED vía HID++ 2.0. Si G HUB está abierto, **solo escucha** las lecturas de batería que G HUB ya pide (cada ~60 s) y no envía nada; si G HUB no está, pregunta ella misma cada 90 s.

## Instalación

```powershell
python -m pip install -r requirements.txt
```

## Uso

- **App de bandeja:** doble clic en `iniciar.bat` (o `pythonw g733_tray.py`).
- **Consulta rápida:** `python g733.py` o `python g733.py --json`.

### Icono
| Color | Significado |
|---|---|
| Verde | > 40 % |
| Amarillo | 21–40 % |
| Rojo | ≤ 20 % |
| Azul + rayo | Cargando (sin %: con el cable puesto el voltaje no indica el nivel real) |
| Gris `--` | Headset apagado / fuera de alcance |
| Gris `×` | Receptor USB desconectado |

### Widget flotante
Ventana pequeña, sin bordes y siempre encima, para dejarla en otro monitor mientras juegas a pantalla completa.
- Arrástrala con clic izquierdo; recuerda su posición (si ese monitor ya no está, vuelve al principal).
- **Modo compacto** (porcentaje, estado y tiempo restante): doble clic sobre el widget, o clic derecho > *Modo compacto*.
- Clic derecho: *Modo compacto*, *Siempre encima*, *Opacidad*, *Tamaño*, *Ocultar widget*.
- Mostrar/ocultar también desde el menú del icono (o doble clic en el icono).
- Con juegos en pantalla completa **exclusiva**, si haces clic fuera del juego Windows lo minimiza; en modo *ventana sin bordes* no pasa.

### Menú (clic derecho)
Estado, batería, voltaje y hora de la última lectura · Actualizar ahora (o doble clic) ·
Notificaciones · Guardar historial · Abrir carpeta de datos · Salir.

**Iniciar con Windows:** ejecuta `instalar_inicio.bat` (y `quitar_inicio.bat` para deshacerlo).

Notificaciones: batería baja (20 % y 10 %), headset encendido/apagado, inicio de carga y carga completa.

Datos en la carpeta `data/` del proyecto (`settings.json`, `history.csv`). No se usa AppData porque el Python de Microsoft Store lo redirige a una carpeta oculta.

## Cómo funciona
1. Busca el receptor (VID `046D`, PID `0AB5`/`0AFE`), interfaz HID con usage page `FF43`.
2. Pide a la feature raíz (`0x0000`) el índice de la feature **Battery Voltage `0x1F20`**.
3. Llama `getBatteryInfo`: bytes 4-5 = voltaje en mV, byte 6 = flags (`0x01` descargando, `0x03` cargando).
4. Convierte voltaje → % con una curva aproximada (`VOLTAGE_CURVE` en `g733.py`).

## Porcentaje estable y tiempo restante
- **Suavizado:** se muestra la mediana de las últimas 5 lecturas y, mientras no carga, el % nunca sube
  (el voltaje baila unos mV con el volumen y las luces). Se libera tras una carga real (5 min o más)
  o si todas las lecturas recientes están claramente por encima.
- **Tiempo restante:** regresión del % frente al tiempo en el tramo de descarga actual (hacen falta ~20 min de uso),
  mezclada con el ritmo medio aprendido de tramos anteriores (discharge_rate en data/settings.json, en %/h).
  Se ve en el widget, el tooltip y el menú.
- La lógica está en estimator.py; pruebas: python -m unittest discover -s tests.

## ¿Por qué el % puede diferir de G HUB?
El headset solo da el **voltaje**; cada programa lo convierte a % con su propia curva. G HUB y esta app leen el mismo voltaje,
pero la curva de Logitech es la referencia. Por eso:
- Si G HUB está abierto, la app muestra **el % exacto de G HUB** (lo lee de `%LOCALAPPDATA%\LGHUB\settings.db`, solo lectura). Se ve como “G HUB” en el widget.
- Cada par voltaje→% de G HUB se guarda en `data/calibration.json`, y la curva propia se ajusta a él para cuando G HUB está cerrado (“estimado”).

## Carga que se corta
Si el headset informa que empieza a cargar y deja de hacerlo en menos de 60 s, la app avisa.

Lo que lo resolvió (no era el cable), según
[este hilo de r/logitech](https://www.reddit.com/r/logitech/comments/172y32x/logitech_g733_wireless_charging_issue/):
1. Reiniciar el headset y el receptor USB (los dos tienen botón de reinicio).
2. Cerrar G HUB.
3. `Win + R` → `%appdata%` → carpeta `LGHUB` → borrar `settings.json` y `settings.backup`.
4. Volver a abrir G HUB.

## Limitaciones
- El headset solo reporta **voltaje**, el % es una estimación. Mientras carga se muestra el último nivel conocido antes de conectar.
- Justo después de desconectar el cable el voltaje tarda unos minutos en asentarse: el % puede salir algo alto al principio.
- Si el % no coincide con G HUB, ajusta `VOLTAGE_CURVE`.
