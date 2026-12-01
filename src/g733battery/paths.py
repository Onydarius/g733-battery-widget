"""
Dónde guarda la app sus datos.

- Instalada desde Microsoft Store (MSIX): LocalState del paquete. Windows redirigiría ahí
  %LOCALAPPDATA%\\G733Battery de todos modos, pero con la ruta real el Explorador y Excel
  (que corren fuera del paquete) ven los archivos.
- Como .exe suelto (PyInstaller): %LOCALAPPDATA%\\G733Battery. Un .exe normal no sufre la
  redirección del Python de Microsoft Store, y __file__ apunta a una carpeta temporal.
- Desde el repo (script o `pip install -e .`): data/ en la raíz del repo (el Python de Store
  redirige en secreto AppData).
- Instalado como paquete normal (site-packages): igual que el .exe.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "G733Battery"
FROZEN = bool(getattr(sys, "frozen", False))
REPO_ROOT = Path(__file__).resolve().parents[2]   # src/g733battery/ -> ../../


def _package_family_name() -> str | None:
    """Nombre de familia del paquete MSIX del proceso, o None si no está empaquetado."""
    if sys.platform != "win32":
        return None
    import ctypes
    n = ctypes.c_uint32(0)
    get = ctypes.windll.kernel32.GetCurrentPackageFamilyName
    if get(ctypes.byref(n), None) != 122:        # 122 = buffer pequeño; 15700 = sin paquete
        return None
    buf = ctypes.create_unicode_buffer(n.value)
    return buf.value if get(ctypes.byref(n), buf) == 0 else None


# Solo el .exe: el Python de Microsoft Store también es un paquete (el suyo, no el nuestro).
PACKAGE_FAMILY = _package_family_name() if FROZEN else None
PACKAGED = PACKAGE_FAMILY is not None

if PACKAGED:
    DATA_DIR = (Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Packages" / PACKAGE_FAMILY
                / "LocalState")
elif not FROZEN and (REPO_ROOT / "pyproject.toml").exists():
    DATA_DIR = REPO_ROOT / "data"
else:
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME

STORE_PACKAGE_NAME = "Onydarius.BatteryWidgetforG733"    # identidad de packaging/store.json


def other_data_dirs() -> list[Path]:
    """Carpetas de datos de las otras formas de instalar la app (.exe y Microsoft Store).

    data/ del repo no cuenta: es solo para desarrollo."""
    local = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    dirs = [local / APP_NAME, *sorted((local / "Packages").glob(f"{STORE_PACKAGE_NAME}_*/LocalState"))]
    return [d for d in dirs if d != DATA_DIR]


SETTINGS_FILE = DATA_DIR / "settings.json"
HISTORY_FILE = DATA_DIR / "history.csv"
CALIBRATION_FILE = DATA_DIR / "calibration.json"
