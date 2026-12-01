"""
Imágenes del proyecto, todas con la identidad de ui/theme.py:
- build/store/: capturas (1920x1080) y logotipos para la ficha de Microsoft Store.
- docs/img/:    banner y capturas del README (se versionan).

    python scripts/capturas.py

Abre las ventanas reales de la app (widget, historial, alertas) con datos de demostración,
las captura de la pantalla y las compone sobre un fondo con titular. No toca data/ ni el
headset. No muevas el ratón ni tapes las ventanas mientras se ejecuta (unos 10 s).
"""
from __future__ import annotations

import ctypes
import random
import sys
import tempfile
import time
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageGrab

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from build import draw_app_icon                          # noqa: E402
from g733battery.core.alerts import AlertConfig          # noqa: E402
from g733battery.device.audio import AudioState          # noqa: E402
from g733battery.device.g733 import Status               # noqa: E402
from g733battery.ui import theme                         # noqa: E402
from g733battery.ui import widget as widget_mod          # noqa: E402
from g733battery.ui.alerts_window import AlertsWindow    # noqa: E402
from g733battery.ui.history_window import HistoryWindow  # noqa: E402
from g733battery.ui.osd import MicOsd                    # noqa: E402

OUT = ROOT / "build" / "store"
README_IMG = ROOT / "docs" / "img"
W, H = 1920, 1080
FONTS = Path(r"C:\Windows\Fonts")
GREEN = theme.rgba(theme.BRAND)[:3]
INK = theme.rgba(theme.INK)[:3]
MUTED = theme.rgba(theme.INK2)[:3]
CHIP, CHIP_LINE = theme.rgba(theme.RAISED)[:3], theme.rgba(theme.LINE)[:3]


# --- datos de demostración ---------------------------------------------------------------
def demo_history(path: Path, days: int = 7, seed: int = 733) -> None:
    """Una semana verosímil: trabajo por la mañana, juego por la noche, carga cuando baja."""
    rnd = random.Random(seed)
    now = datetime.now().replace(second=0, microsecond=0)
    start = (now - timedelta(days=days)).replace(hour=0, minute=0)
    rows: list[tuple[datetime, str, str, int | str, str]] = []
    pct = 92.0
    last: tuple[str, int | None] | None = None

    def log(t: datetime, state: str, p: int | None) -> None:
        nonlocal last
        if (state, p) == last:
            return
        last = (state, p)
        if state == "Cargando":
            rows.append((t, state, "", 4210, "0x03"))
        elif state == "Headset apagado":
            rows.append((t, state, "", "", ""))
        else:
            rows.append((t, state, str(p), int(3540 + p * 6.6), "0x01"))

    def session(t0: datetime, t1: datetime) -> None:
        nonlocal pct
        rate = rnd.uniform(3.6, 5.4)                         # %/h según luces y volumen
        t = t0
        if pct < 25:                                          # cargar al empezar (se usa mientras carga)
            end = t + timedelta(hours=(100 - pct) / 38)
            while t < min(end, t1):
                log(t, "Cargando", None)
                t += timedelta(minutes=5)
            pct = 100.0
        while t < t1 and t < now:
            log(t, "En uso (batería)", round(pct))
            pct = max(3.0, pct - rate / 12)
            t += timedelta(minutes=5)
        if t < now:
            log(t, "Headset apagado", None)

    d = start
    while d < now:
        weekend = d.weekday() >= 5
        blocks = [(11, 15), (17, 24.5)] if weekend else [(9, 13.5), (19, 23.5)]
        for a, b in blocks:
            j = rnd.uniform(-0.4, 0.4)
            session(d + timedelta(hours=a + j), d + timedelta(hours=b + j))
        d += timedelta(days=1)

    with path.open("w", encoding="utf-8", newline="") as f:
        f.write("fecha,estado,porcentaje,voltaje_mv,flags\n")
        for t, state, p, mv, fl in rows:
            if t <= now:
                f.write(f"{t.isoformat(timespec='seconds')},{state},{p},{mv},{fl}\n")


def status(pct: int | None = None, charging: bool = False, charge: int | None = None,
           remaining_h: float | None = None, on: bool = True) -> Status:
    s = Status(receiver=True, headset_on=on, voltage_mv=4210 if charging else int(3540 + (pct or 0) * 6.6),
               charging=charging, timestamp=time.time())
    s.ghub_percent = pct
    s.smoothed_percent = pct
    s.remaining_s = remaining_h * 3600 if remaining_h else None
    s.charge_percent = charge
    s.charge_estimated = charge is not None
    s.full_in_s = 55 * 60 if charging else None
    return s


# --- captura -----------------------------------------------------------------------------
def settle(root: tk.Tk, wait: float = 0.5) -> None:
    end = time.monotonic() + wait
    while time.monotonic() < end:
        root.update()
        time.sleep(0.02)


def grab(win: tk.Misc, trim: int = 0) -> Image.Image:
    """Área cliente de la ventana; trim quita el borde de 1-2 px que dibuja DWM."""
    x, y = win.winfo_rootx() + trim, win.winfo_rooty() + trim
    w, h = win.winfo_width() - 2 * trim, win.winfo_height() - 2 * trim
    return ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)


def capture_all() -> dict[str, Image.Image]:
    shots: dict[str, Image.Image] = {}
    widget_mod.BatteryWidget.SCALES["Store"] = 3.0       # se dibuja grande y nítido, sin reescalar
    root = tk.Tk()
    cfg = {"widget": {"visible": True, "topmost": True, "alpha": 1.0, "size": "Store",
                      "compact": False, "auto": False, "x": 60, "y": 60}}
    wdg = widget_mod.BatteryWidget(root, cfg, save=lambda: None, last_known=lambda: "64%")
    demo_audio = AudioState(volume=68, speaker_muted=False, mic_muted=False)     # volumen y micro de demo
    wdg.set_audio(demo_audio)
    settle(root)

    states = {
        "full_ok": status(87, remaining_h=17.5),
        "full_charging": status(None, charging=True, charge=62),
        "full_low": status(14, remaining_h=2.8),
        "full_off": status(on=False),
    }
    for name, s in states.items():
        wdg.set_low(name == "full_low")
        wdg.set_audio(demo_audio if s.headset_on else AudioState())     # apagado: sin audio
        wdg.update(s)
        settle(root, 0.3)
        shots[name] = grab(root, trim=2)
    wdg.set_low(False)

    wdg.set_audio(demo_audio)
    wdg._compact_var.set(True)
    wdg._toggle_compact()
    for name, s in {"compact_ok": status(87, remaining_h=17.5),
                    "compact_charging": status(None, charging=True, charge=62)}.items():
        wdg.update(s)
        settle(root, 0.3)
        shots[name] = grab(root, trim=2)
    root.withdraw()

    osd = MicOsd(root, scale=3.0)
    for name, muted in (("osd_muted", True), ("osd_open", False)):
        osd.show(muted, wdg.hwnd)
        osd.win.attributes("-alpha", 1.0)      # opaco: si no, la captura incluye lo que haya detrás
        settle(root, 0.3)
        shots[name] = grab(osd.win, trim=2)
    osd.win.withdraw()

    csv = Path(tempfile.mkdtemp()) / "history.csv"
    demo_history(csv)
    hist = HistoryWindow(root, csv, {"history_range": 1})
    hist.win.geometry("1130x800+40+40")
    hist.win.attributes("-topmost", True)
    settle(root, 1.5)
    shots["history"] = grab(hist.win)
    hist.win.destroy()

    alerts = AlertsWindow(root, AlertConfig(), on_save=lambda _c: None, on_test=lambda _c: None)
    alerts.win.geometry("+60+60")
    alerts.win.attributes("-topmost", True)
    settle(root, 0.8)
    shots["alerts"] = grab(alerts.win)
    root.destroy()
    return shots


# --- composición -------------------------------------------------------------------------
def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def background(w: int = W, h: int = H, glow_box: tuple[float, float, float, float] = (0.45, 0.05, 1.15, 1.05)
               ) -> Image.Image:
    """Degradado oscuro con un resplandor verde; glow_box en fracciones del tamaño."""
    top, bottom = theme.rgba(theme.PAGE)[:3], (26, 32, 44)
    column = Image.new("RGB", (1, h))
    for y in range(h):
        f = y / (h - 1)
        column.putpixel((0, y), tuple(round(a + (b - a) * f) for a, b in zip(top, bottom)))
    img = column.resize((w, h))
    glow = Image.new("L", (w, h), 0)
    x0, y0, x1, y1 = glow_box
    ImageDraw.Draw(glow).ellipse((w * x0, h * y0, w * x1, h * y1), fill=70)
    glow = glow.filter(ImageFilter.GaussianBlur(min(w, h) * 0.15))
    img.paste(Image.new("RGB", (w, h), GREEN), (0, 0), glow)
    return img


def card(shot: Image.Image, radius: int) -> Image.Image:
    """Esquinas redondeadas (tapan también las de DWM) para pegar con sombra."""
    mask = Image.new("L", shot.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, shot.width - 1, shot.height - 1), radius=radius, fill=255)
    out = shot.convert("RGBA")
    out.putalpha(mask)
    return out


def paste(img: Image.Image, shot: Image.Image, xy: tuple[int, int], radius: int = 22,
          max_w: int | None = None) -> tuple[int, int, int, int]:
    if max_w and shot.width > max_w:
        shot = shot.resize((max_w, round(shot.height * max_w / shot.width)), Image.LANCZOS)
    c = card(shot, radius)
    shadow = Image.new("RGBA", (c.width + 120, c.height + 120), (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 150), (60, 75), c.getchannel("A"))
    shadow = shadow.filter(ImageFilter.GaussianBlur(28))
    img.paste(shadow, (xy[0] - 60, xy[1] - 60), shadow)
    img.paste(c, xy, c)
    return xy[0], xy[1], xy[0] + c.width, xy[1] + c.height


def headline(img: Image.Image, title: str, sub: str, x: int = 110, y: int = 120, width: int = 700) -> None:
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((x, y, x + 64, y + 8), radius=4, fill=GREEN)
    f1, f2 = font("seguisb.ttf", 66), font("segoeui.ttf", 30)
    y += 40
    for line in wrap(d, title, f1, width):
        d.text((x, y), line, font=f1, fill=INK)
        y += 80
    y += 34
    for line in wrap(d, sub, f2, width):
        d.text((x, y), line, font=f2, fill=MUTED)
        y += 44


def bullets(img: Image.Image, items: list[str], x: int, y: int, width: int = 640) -> None:
    d = ImageDraw.Draw(img)
    f = font("segoeui.ttf", 28)
    for it in items:
        d.ellipse((x, y + 13, x + 14, y + 27), fill=GREEN)
        for i, line in enumerate(wrap(d, it, f, width - 36)):
            d.text((x + 36, y), line, font=f, fill=INK)
            y += 40
        y += 18


def chips(img: Image.Image, items: list[str], x: int, y: int) -> None:
    d = ImageDraw.Draw(img)
    f = font("segoeui.ttf", 24)
    for it in items:
        w = d.textlength(it, font=f) + 44
        d.rounded_rectangle((x, y, x + w, y + 52), radius=26, fill=CHIP, outline=CHIP_LINE, width=2)
        d.ellipse((x + 20, y + 21, x + 30, y + 31), fill=GREEN)
        d.text((x + 38, y + 11), it, font=f, fill=INK)
        x += w + 16


def label(img: Image.Image, text: str, x: int, y: int) -> None:
    ImageDraw.Draw(img).text((x, y), text, font=font("segoeui.ttf", 24), fill=MUTED)


def wrap(d: ImageDraw.ImageDraw, text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split(" "):          # " " y no split(): el espacio duro no parte
        test = f"{cur} {word}".strip()
        if d.textlength(test, font=f) <= width:
            cur = test
        else:
            lines.append(cur)
            cur = word
    return lines + [cur]


def compose(shots: dict[str, Image.Image]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    # 1. portada
    img = background()
    headline(img, "La batería de tu G733, siempre a la vista",
             "Un widget flotante y un icono en la bandeja con el porcentaje real y el tiempo que te queda.")
    box = paste(img, shots["full_ok"], (980, 300), radius=26)
    paste(img, shots["compact_ok"], (box[0] + (box[2] - box[0] - shots["compact_ok"].width) // 2, box[3] + 90),
          radius=20)
    chips(img, ["Con o sin G HUB", "Sin conexión a Internet", "Gratis y de código abierto"], 110, 900)
    img.save(OUT / "1-portada.png")

    # 2. estados
    img = background()
    headline(img, "Cada estado, de un vistazo",
             "En uso, cargando, batería baja o apagado: colores claros y el tiempo restante estimado.",
             width=620)
    names = [("full_ok", "En uso · tiempo restante"), ("full_charging", "Cargando · % estimado"),
             ("full_low", "Batería baja · aviso en rojo"), ("full_off", "Apagado · último nivel")]
    for i, (name, text) in enumerate(names):
        col, row = i % 2, i // 2
        x, y = 820 + col * 540, 230 + row * 380
        b = paste(img, shots[name], (x, y), radius=22, max_w=480)
        label(img, text, x, b[3] + 22)
    img.save(OUT / "2-estados.png")

    # 3. historial
    img = background()
    headline(img, "Historial y ritmo de descarga",
             "Gráficas de nivel y de consumo por sesión para saber cuánto te dura realmente.", width=520)
    paste(img, shots["history"], (700, 110), radius=18, max_w=1130)
    img.save(OUT / "3-historial.png")

    # 4. alertas
    img = background()
    headline(img, "Alertas que no te pierdes jugando",
             "Windows oculta las notificaciones en pantalla completa; la app además suena y hace parpadear el widget.",
             width=680)
    bullets(img, ["Umbrales configurables (por ejemplo 20 % y 10 %)",
                  "Repetición mientras siga baja",
                  "Widget en rojo con batería baja"], 110, 640)
    b = paste(img, shots["alerts"], (960, 170), radius=18)
    paste(img, shots["full_low"], (b[0] + (b[2] - b[0] - 480) // 2, b[3] + 70), radius=22, max_w=480)
    img.save(OUT / "4-alertas.png")

    # 5. modo juego
    img = background()
    headline(img, "Pensado para jugar",
             "Modo compacto para un segundo monitor, «solo al jugar» y un atajo global para mostrarlo u ocultarlo.",
             width=680)
    bullets(img, ["Volumen y micrófono a la vista, con aviso en pantalla al silenciarlo",
                  "Se muestra solo con un juego a pantalla completa",
                  "Atajo global configurable (Ctrl+Alt+B por defecto)",
                  "Doble clic: modo normal / compacto"], 110, 600)
    b = paste(img, shots["compact_ok"], (1060, 250), radius=20)
    paste(img, shots["compact_charging"], (1060, 460), radius=20)
    paste(img, shots["osd_muted"], (1060, 700), radius=20, max_w=b[2] - b[0])
    img.save(OUT / "5-modo-juego.png")


def icon_with_shadow(img: Image.Image, size: int, center: tuple[int, int]) -> None:
    icon = draw_app_icon(size)
    shadow = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 170), (size // 2, size // 2 + size // 16), icon.getchannel("A"))
    shadow = shadow.filter(ImageFilter.GaussianBlur(size // 12))
    img.paste(shadow, (center[0] - size, center[1] - size), shadow)
    img.paste(icon, (center[0] - size // 2, center[1] - size // 2), icon)


def centered(img: Image.Image, text: str, y: int, f: ImageFont.FreeTypeFont, fill: tuple) -> None:
    d = ImageDraw.Draw(img)
    d.text(((img.width - d.textlength(text, font=f)) / 2, y), text, font=f, fill=fill)


def logos(shots: dict[str, Image.Image]) -> None:
    """Logotipos de la ficha (Partner Center > Lista de la Store > Logotipos de la Store)."""
    OUT.mkdir(parents=True, exist_ok=True)

    # logotipo 1:1 de 300x300: solo el icono, sin texto (se ve muy pequeño)
    draw_app_icon(300).save(OUT / "logo-300x300.png")

    # cuadro 1:1 (2160x2160)
    s = 2160
    img = background(s, s, (0.1, 0.0, 0.9, 0.75))
    icon_with_shadow(img, 1000, (s // 2, 900))
    centered(img, "Battery Widget", 1520, font("seguisb.ttf", 190), INK)
    centered(img, "for G733", 1740, font("segoeui.ttf", 150), MUTED)
    img.save(OUT / "cuadro-2160x2160.png")

    # póster 2:3 (1440x2160)
    w, h = 1440, 2160
    img = background(w, h, (0.0, 0.05, 1.0, 0.6))
    icon_with_shadow(img, 820, (w // 2, 720))
    centered(img, "Battery Widget", 1240, font("seguisb.ttf", 150), INK)
    centered(img, "for G733", 1420, font("segoeui.ttf", 120), MUTED)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((w // 2 - 60, 1640, w // 2 + 60, 1652), radius=6, fill=GREEN)
    centered(img, "La batería de tu headset,", 1730, font("segoeui.ttf", 64), INK)
    centered(img, "siempre a la vista", 1820, font("segoeui.ttf", 64), INK)
    img.save(OUT / "poster-1440x2160.png")

    # imagen principal 16:9 (3840x2160), opcional: sin texto, la Store pone el título encima
    w, h = 3840, 2160
    img = background(w, h)
    icon_with_shadow(img, 900, (1250, 1000))
    shot = shots["full_ok"]
    shot = shot.resize((1500, round(shot.height * 1500 / shot.width)), Image.LANCZOS)
    paste(img, shot, (2050, 1000 - shot.height // 2), radius=50)
    img.save(OUT / "principal-3840x2160.png")


def readme_images(shots: dict[str, Image.Image]) -> None:
    """Banner (1280x640, sirve también de vista previa social de GitHub) y capturas a 1280x720."""
    README_IMG.mkdir(parents=True, exist_ok=True)
    w, h = 1280, 640
    img = background(w, h, (0.5, -0.1, 1.2, 1.1))
    icon_with_shadow(img, 150, (150, 250))
    d = ImageDraw.Draw(img)
    d.text((260, 182), "Battery Widget", font=font("seguisb.ttf", 64), fill=INK)
    d.text((262, 262), "for Logitech G733", font=font("segoeui.ttf", 36), fill=MUTED)
    y = 400
    for line in ("La batería de tu headset, siempre a la vista.", "Bandeja, widget flotante, alertas e historial."):
        d.text((80, y), line, font=font("segoeui.ttf", 30), fill=INK if y == 400 else MUTED)
        y += 46
    shot = shots["compact_ok"]
    shot = shot.resize((420, round(shot.height * 420 / shot.width)), Image.LANCZOS)
    paste(img, shot, (800, 300 - shot.height // 2), radius=16)
    shot = shots["compact_charging"]
    shot = shot.resize((420, round(shot.height * 420 / shot.width)), Image.LANCZOS)
    paste(img, shot, (800, 420 - shot.height // 2), radius=16)
    img.save(README_IMG / "banner.png", optimize=True)

    for src in sorted(OUT.glob("[0-9]-*.png")):
        Image.open(src).resize((1280, 720), Image.LANCZOS).save(README_IMG / src.name, optimize=True)


def main() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)    # coordenadas de Tk = píxeles reales
    except Exception:
        pass
    shots = capture_all()
    compose(shots)
    logos(shots)
    readme_images(shots)
    for p in sorted([*OUT.glob("*.png"), *README_IMG.glob("*.png")]):
        print(p)


if __name__ == "__main__":
    main()
