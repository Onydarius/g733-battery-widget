"""
Aviso grande en pantalla (OSD) al silenciar o activar el micrófono.

El G733 solo avisa con un pitido y un parpadeo de luces que no ves con el headset puesto,
y G HUB no muestra nada en pantalla. La ventana no se activa (no le quita el foco al juego),
deja pasar los clics y se desvanece sola.

Dónde se muestra lo decide la app (ver TrayApp._mic_osd): nunca encima de un juego en
pantalla completa exclusiva, porque eso lo minimiza.
"""
from __future__ import annotations

import tkinter as tk
from typing import Optional

from g733battery.ui import theme, winutil
from g733battery.ui.widget import _draw_mic, _round_corners

SHOW_MS = 1500
FADE_STEPS, FADE_MS = 8, 35
ALPHA = 0.94
W, H = 300, 76
BOTTOM_MARGIN = 140         # px sobre el borde inferior del área de trabajo


class MicOsd:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.win: Optional[tk.Toplevel] = None
        self._timer: Optional[str] = None

    def _create(self) -> None:
        win = tk.Toplevel(self.root, bg=theme.SURFACE)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", ALPHA)
        self.canvas = tk.Canvas(win, width=W, height=H, bg=theme.SURFACE, highlightthickness=0, bd=0)
        self.canvas.pack()
        win.withdraw()
        win.update_idletasks()
        self.hwnd = winutil.toplevel_hwnd(win.winfo_id())
        winutil.make_overlay(self.hwnd)
        _round_corners(self.hwnd)
        self.win = win

    def show(self, muted: bool, near_hwnd: int) -> None:
        """Mostrar en el monitor de la ventana `near_hwnd`, abajo y centrado."""
        if self.win is None:
            self._create()
        c = self.canvas
        c.delete("all")
        color = theme.LOW if muted else theme.BRAND
        _draw_mic(c, 40, H / 2, 2.6, color, muted)
        c.create_text(72, H / 2, anchor="w", fill=theme.INK, font=(theme.FONT_SEMIBOLD, 15),
                      text="Micrófono silenciado" if muted else "Micrófono abierto")

        left, _top, right, bottom = winutil.work_area(near_hwnd)
        x, y = (left + right - W) // 2, bottom - H - BOTTOM_MARGIN
        self.win.geometry(f"{W}x{H}+{x}+{y}")
        self.win.attributes("-alpha", ALPHA)
        self.win.deiconify()
        winutil.force_topmost(self.hwnd)
        if self._timer:
            self.root.after_cancel(self._timer)
        self._timer = self.root.after(SHOW_MS, lambda: self._fade(FADE_STEPS))

    def _fade(self, steps_left: int) -> None:
        if steps_left <= 0:
            self.win.withdraw()
            self._timer = None
            return
        self.win.attributes("-alpha", ALPHA * steps_left / FADE_STEPS)
        self._timer = self.root.after(FADE_MS, lambda: self._fade(steps_left - 1))
