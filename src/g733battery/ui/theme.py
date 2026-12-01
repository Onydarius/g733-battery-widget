"""
Identidad visual de la app: nombre, paleta y tipografía. Todo (widget, ventanas, icono de la
bandeja, icono de la app, capturas de la Store y del README) sale de aquí.

- Superficies "pizarra": casi negro con un punto azulado, de más oscuro a más claro.
- Verde = marca y batería bien. Azul = cargando, en todas partes. Ámbar/rojo = batería baja.
"""
from __future__ import annotations

APP_TITLE = "Battery Widget for G733"
DEVICE = "G733"

FONT = "Segoe UI"
FONT_SEMIBOLD = "Segoe UI Semibold"

# superficies
PAGE = "#111318"        # fondo de las ventanas
SURFACE = "#1a1d23"     # tarjetas y widget
RAISED = "#242832"      # campos, botones, cabeceras, tooltips
LINE = "#2e333d"        # bordes y rejilla
AXIS = "#4a505c"        # ejes
INK = "#f2f3f5"         # texto
INK2 = "#a0a6b1"        # texto secundario
INK3 = "#6b7280"        # deshabilitado / apagado

# marca y estados
BRAND = "#2eaa50"
BRAND_HOVER = "#3fc163"
WARN = "#e6aa14"
LOW = "#e5484d"
CHARGE = "#3b8ef0"
BOLT = "#ffd43b"
OFF = INK3


def level_color(percent: int | None) -> str:
    """Color de un nivel de batería (None = desconocido)."""
    if percent is None:
        return OFF
    return BRAND if percent > 40 else WARN if percent > 20 else LOW


def rgba(color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    """'#rrggbb' -> (r, g, b, a) para Pillow."""
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha
