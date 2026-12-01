"""
Dónde guarda la app sus datos.

- Como .exe (PyInstaller): %LOCALAPPDATA%\\G733Battery. Un .exe normal no sufre la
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

if not FROZEN and (REPO_ROOT / "pyproject.toml").exists():
    DATA_DIR = REPO_ROOT / "data"
else:
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME

SETTINGS_FILE = DATA_DIR / "settings.json"
HISTORY_FILE = DATA_DIR / "history.csv"
CALIBRATION_FILE = DATA_DIR / "calibration.json"
