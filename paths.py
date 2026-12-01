"""
Dónde guarda la app sus datos.

- Como .exe (PyInstaller): %LOCALAPPDATA%\\G733Battery. Un .exe normal no sufre la
  redirección del Python de Microsoft Store, y __file__ apunta a una carpeta temporal.
- Como script: data/ junto al código (el Python de Store redirige en secreto AppData).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "G733Battery"
FROZEN = bool(getattr(sys, "frozen", False))

if FROZEN:
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME
else:
    DATA_DIR = Path(__file__).resolve().parent / "data"

SETTINGS_FILE = DATA_DIR / "settings.json"
HISTORY_FILE = DATA_DIR / "history.csv"
CALIBRATION_FILE = DATA_DIR / "calibration.json"
