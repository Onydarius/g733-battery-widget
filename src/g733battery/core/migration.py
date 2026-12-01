"""
Importar los datos de otra instalación de la app.

Cada forma de instalarla guarda en su propia carpeta (ver paths.py): el .exe en
%LOCALAPPDATA%\\G733Battery y la versión de Microsoft Store en el LocalState de su paquete.
Quien pasa de una a otra perdería el historial, los ritmos aprendidos y la calibración;
por eso, al arrancar sin datos, se copian los de la otra carpeta (la más reciente).
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Iterable, Optional

DATA_FILES = ("settings.json", "history.csv", "calibration.json")


def _last_modified(d: Path) -> float:
    return max((f.stat().st_mtime for f in (d / n for n in DATA_FILES) if f.is_file()), default=0.0)


def has_data(d: Path) -> bool:
    return any((d / n).is_file() for n in DATA_FILES)


def import_data(dest: Path, sources: Iterable[Path]) -> Optional[Path]:
    """Si `dest` no tiene datos, copia los de la fuente con datos más recientes.

    Devuelve la carpeta de la que se importó, o None si no hizo nada. Nunca sobrescribe
    ni borra: los originales se quedan donde estaban.
    """
    if has_data(dest):
        return None
    candidates = [s for s in sources if s != dest and has_data(s)]
    if not candidates:
        return None
    src = max(candidates, key=_last_modified)
    dest.mkdir(parents=True, exist_ok=True)
    for name in DATA_FILES:
        if (src / name).is_file():
            shutil.copy2(src / name, dest / name)
    return src
