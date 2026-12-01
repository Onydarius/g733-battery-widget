"""
Compila la app con PyInstaller.

    python scripts/build.py           -> dist/G733Battery.exe (un solo archivo, sin consola)
    python scripts/build.py --msix    -> dist/G733Battery-X.Y.Z.0.msix (paquete para Microsoft Store)

Requiere: pip install -r requirements.txt pyinstaller
--msix necesita además makeappx.exe (Windows SDK). Sin él deja la carpeta del paquete en
build/msix/layout, que se puede probar con Add-AppxPackage -Register (modo desarrollador).
La identidad del paquete (nombre, editor) va en packaging/store.json.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]   # raíz del repo
sys.path.insert(0, str(ROOT / "src"))
from g733battery.ui import theme  # noqa: E402
BUILD = ROOT / "build"
DIST = ROOT / "dist"
ICON = BUILD / "G733Battery.ico"
PACKAGING = ROOT / "packaging"
MSIX_BUILD = BUILD / "msix"

# logos que pide el manifiesto: nombre -> (ancho, alto)
MSIX_LOGOS = {
    "StoreLogo.png": (50, 50),
    "Square44x44Logo.png": (44, 44),
    "Square150x150Logo.png": (150, 150),
    "Wide310x150Logo.png": (310, 150),
}


def draw_app_icon(size: int = 256) -> Image.Image:
    """Icono de la app: batería verde sobre cuadro oscuro redondeado."""
    s = size / 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def box(x0, y0, x1, y1):
        return (x0 * s, y0 * s, x1 * s, y1 * s)

    ink, brand = theme.rgba(theme.INK), theme.rgba(theme.BRAND)
    d.rounded_rectangle(box(8, 8, 248, 248), radius=56 * s, fill=theme.rgba(theme.SURFACE),
                        outline=theme.rgba(theme.LINE), width=max(1, round(3 * s)))
    # cuerpo y borne de la batería, centrados
    d.rounded_rectangle(box(40, 86, 200, 170), radius=16 * s, outline=ink, width=round(12 * s))
    d.rounded_rectangle(box(200, 110, 218, 146), radius=6 * s, fill=ink)
    d.rounded_rectangle(box(58, 104, 150, 152), radius=7 * s, fill=brand)
    return img


def make_app_icon(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    draw_app_icon().save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


def make_logo(width: int, height: int) -> Image.Image:
    """Icono centrado en un lienzo transparente (para los logos no cuadrados)."""
    side = min(width, height)
    icon = draw_app_icon(512).resize((side, side), Image.LANCZOS)
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    img.paste(icon, ((width - side) // 2, (height - side) // 2), icon)
    return img


def app_version() -> str:
    text = (ROOT / "src" / "g733battery" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def msix_version(version: str) -> str:
    """'0.1.0' -> '0.1.0.0'. La Store exige 4 números y el último a 0."""
    parts = [int(p) for p in re.findall(r"\d+", version)[:3]]
    return ".".join(map(str, parts + [0] * (3 - len(parts)) + [0]))


def pyinstaller(onefile: bool, distpath: Path) -> None:
    import PyInstaller.__main__

    make_app_icon(ICON)
    PyInstaller.__main__.run([
        str(ROOT / "src" / "g733battery" / "__main__.py"),
        "--paths", str(ROOT / "src"),
        "--name", "G733Battery",
        # el .msix usa una carpeta: un onefile se descomprimiría en %TEMP% en cada arranque
        "--onefile" if onefile else "--onedir",
        "--windowed",                     # sin ventana de consola
        "--icon", str(ICON),
        "--hidden-import", "pystray._win32",
        "--distpath", str(distpath),
        "--workpath", str(BUILD / "pyinstaller"),
        "--specpath", str(BUILD),
        "--noconfirm",
        "--clean",
    ])


def find_makeappx() -> Path | None:
    found = shutil.which("makeappx")
    if found:
        return Path(found)
    kits = Path(r"C:\Program Files (x86)\Windows Kits\10\bin")
    candidates = sorted(kits.glob("10.*/x64/makeappx.exe"), key=lambda p: [int(n) for n in p.parts[-3].split(".")])
    return candidates[-1] if candidates else None


def build_msix() -> None:
    store = json.loads((PACKAGING / "store.json").read_text(encoding="utf-8"))
    version = msix_version(app_version())

    pyinstaller(onefile=False, distpath=MSIX_BUILD / "pyinstaller")
    layout = MSIX_BUILD / "layout"
    shutil.rmtree(layout, ignore_errors=True)
    shutil.copytree(MSIX_BUILD / "pyinstaller" / "G733Battery", layout / "G733Battery")

    (layout / "Assets").mkdir(parents=True)
    for name, (w, h) in MSIX_LOGOS.items():
        make_logo(w, h).save(layout / "Assets" / name)

    fields = {k: escape(str(v), {'"': "&quot;"}) for k, v in store.items() if not k.startswith("_")}
    fields["version"] = version
    manifest = (PACKAGING / "AppxManifest.xml").read_text(encoding="utf-8")
    manifest = re.sub(r"\{(" + "|".join(fields) + r")\}", lambda m: fields[m.group(1)], manifest)
    (layout / "AppxManifest.xml").write_text(manifest, encoding="utf-8")

    if "PENDIENTE" in store["name"] + store["publisher"]:
        print("\nAviso: packaging/store.json aún tiene la identidad PENDIENTE (vale para probar, no para la Store).")

    makeappx = find_makeappx()
    if makeappx is None:
        print(f"\nNo se encontró makeappx.exe (Windows SDK). Carpeta del paquete: {layout}")
        return
    out = DIST / f"G733Battery-{version}.msix"
    DIST.mkdir(exist_ok=True)
    subprocess.run([str(makeappx), "pack", "/d", str(layout), "/p", str(out), "/o"], check=True)
    print(f"\nListo: {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--msix", action="store_true", help="paquete MSIX para Microsoft Store")
    args = parser.parse_args()
    if args.msix:
        build_msix()
    else:
        pyinstaller(onefile=True, distpath=DIST)
        print(f"\nListo: {DIST / 'G733Battery.exe'}")


if __name__ == "__main__":
    sys.exit(main())
