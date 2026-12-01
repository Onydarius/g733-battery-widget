"""
Genera dist/G733Battery.exe (un solo archivo, sin consola).

    python scripts/build.py

Requiere: pip install -r requirements.txt pyinstaller
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]   # raíz del repo
BUILD = ROOT / "build"
ICON = BUILD / "G733Battery.ico"


def make_app_icon(path: Path) -> None:
    """Icono de la app: batería verde sobre cuadro oscuro redondeado."""
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, size - 8, size - 8), radius=48, fill=(30, 31, 34, 255))
    # cuerpo y borne de la batería
    d.rounded_rectangle((44, 84, 196, 172), radius=14, outline=(242, 243, 245, 255), width=12)
    d.rounded_rectangle((196, 108, 216, 148), radius=6, fill=(242, 243, 245, 255))
    d.rounded_rectangle((62, 102, 150, 154), radius=6, fill=(46, 170, 80, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


def main() -> None:
    import PyInstaller.__main__

    make_app_icon(ICON)
    PyInstaller.__main__.run([
        str(ROOT / "src" / "g733battery" / "__main__.py"),
        "--paths", str(ROOT / "src"),
        "--name", "G733Battery",
        "--onefile",
        "--windowed",                     # sin ventana de consola
        "--icon", str(ICON),
        "--hidden-import", "pystray._win32",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(BUILD / "pyinstaller"),
        "--specpath", str(BUILD),
        "--noconfirm",
        "--clean",
    ])
    print(f"\nListo: {ROOT / 'dist' / 'G733Battery.exe'}")


if __name__ == "__main__":
    sys.exit(main())
