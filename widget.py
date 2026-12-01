"""
Widget flotante de batería: ventana pequeña, sin bordes, siempre encima.
Pensado para dejarlo en un segundo monitor mientras juegas a pantalla completa.

- Arrastrar con clic izquierdo para moverlo (recuerda la posición)
- Clic derecho: siempre encima, opacidad, tamaño, ocultar
"""
from __future__ import annotations

import ctypes
import tkinter as tk
from datetime import datetime
from typing import Callable, Optional

from estimator import format_remaining
from g733 import Status

BG = "#1e1f22"
FG = "#f2f3f5"
MUTED = "#a0a4ab"
GREEN, YELLOW, RED, BLUE, GREY = "#2eaa50", "#e6aa14", "#dc322f", "#1e88e5", "#6e6e6e"


def level_color(s: Optional[Status]) -> str:
    if s is None or not s.headset_on:
        return GREY
    if s.charging and not s.full:
        return BLUE
    p = s.percent or 0
    return GREEN if p > 40 else YELLOW if p > 20 else RED


def _point_on_a_monitor(x: int, y: int) -> bool:
    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
    try:
        return bool(ctypes.windll.user32.MonitorFromPoint(POINT(x, y), 0))  # MONITOR_DEFAULTTONULL
    except Exception:
        return True


def _round_corners(hwnd: int) -> None:
    # Windows 11: esquinas redondeadas (DWMWA_WINDOW_CORNER_PREFERENCE = 33, ROUND = 2)
    try:
        pref = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
    except Exception:
        pass


class BatteryWidget:
    SCALES = {"Pequeño": 0.8, "Normal": 1.0, "Grande": 1.4}

    def __init__(self, root: tk.Tk, settings: dict, save: Callable[[], None],
                 last_known: Callable[[], str], on_history: Optional[Callable[[], None]] = None) -> None:
        self.root = root
        self.settings = settings
        self.save = save
        self.last_known = last_known
        self.on_history = on_history
        self.status: Optional[Status] = None
        w = settings.setdefault("widget", {})
        w.setdefault("visible", True)
        w.setdefault("topmost", True)
        w.setdefault("alpha", 0.92)
        w.setdefault("size", "Normal")
        w.setdefault("compact", False)
        self.cfg = w

        root.title("G733 Battery")
        root.overrideredirect(True)          # sin bordes ni botón en la barra de tareas
        root.configure(bg=BG)
        root.attributes("-topmost", w["topmost"])
        root.attributes("-alpha", w["alpha"])

        self.canvas = tk.Canvas(root, bg=BG, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self._build_menu()
        self._apply_size()
        self._place()

        for widget in (root, self.canvas):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<ButtonRelease-1>", self._drag_end)
            widget.bind("<Button-3>", self._popup)
            widget.bind("<Double-Button-1>", lambda _e: self._toggle_compact(flip=True))

        root.update_idletasks()
        _round_corners(ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id())
        self._tick()
        if not w["visible"]:
            root.withdraw()

    # --- geometría
    @property
    def scale(self) -> float:
        return self.SCALES.get(self.cfg["size"], 1.0)

    def _apply_size(self) -> None:
        if self.cfg["compact"]:
            self.w, self.h = int(185 * self.scale), int(34 * self.scale)
        else:
            self.w, self.h = int(250 * self.scale), int(84 * self.scale)
        self.canvas.config(width=self.w, height=self.h)
        x, y = self.root.winfo_x(), self.root.winfo_y()
        self.root.geometry(f"{self.w}x{self.h}+{x}+{y}")
        self.redraw()

    def _place(self) -> None:
        x, y = self.cfg.get("x"), self.cfg.get("y")
        if x is None or not _point_on_a_monitor(x + 10, y + 10):
            # posición por defecto: esquina inferior derecha del monitor principal
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            x, y = sw - self.w - 24, sh - self.h - 72
        self.root.geometry(f"{self.w}x{self.h}+{x}+{y}")

    def _drag_start(self, e: tk.Event) -> None:
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _drag_move(self, e: tk.Event) -> None:
        self.root.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def _drag_end(self, _e: tk.Event) -> None:
        self.cfg["x"], self.cfg["y"] = self.root.winfo_x(), self.root.winfo_y()
        self.save()

    # --- menú contextual
    def _build_menu(self) -> None:
        m = tk.Menu(self.root, tearoff=0)
        self._compact_var = tk.BooleanVar(value=self.cfg["compact"])
        m.add_checkbutton(label="Modo compacto  (doble clic)", variable=self._compact_var,
                          command=self._toggle_compact)
        self._topmost_var = tk.BooleanVar(value=self.cfg["topmost"])
        m.add_checkbutton(label="Siempre encima", variable=self._topmost_var, command=self._toggle_topmost)
        op = tk.Menu(m, tearoff=0)
        self._alpha_var = tk.DoubleVar(value=self.cfg["alpha"])
        for a in (1.0, 0.92, 0.75, 0.5):
            op.add_radiobutton(label=f"{int(a * 100)} %", value=a, variable=self._alpha_var, command=self._set_alpha)
        m.add_cascade(label="Opacidad", menu=op)
        sz = tk.Menu(m, tearoff=0)
        self._size_var = tk.StringVar(value=self.cfg["size"])
        for name in self.SCALES:
            sz.add_radiobutton(label=name, value=name, variable=self._size_var, command=self._set_size)
        m.add_cascade(label="Tamaño", menu=sz)
        m.add_separator()
        if self.on_history:
            m.add_command(label="Ver historial", command=self.on_history)
        m.add_command(label="Ocultar widget", command=lambda: self.set_visible(False))
        self.menu = m

    def _popup(self, e: tk.Event) -> None:
        self.menu.tk_popup(e.x_root, e.y_root)

    def _toggle_compact(self, flip: bool = False) -> None:
        if flip:
            self._compact_var.set(not self._compact_var.get())
        self.cfg["compact"] = self._compact_var.get()
        self._apply_size()
        self.save()

    def _toggle_topmost(self) -> None:
        self.cfg["topmost"] = self._topmost_var.get()
        self.root.attributes("-topmost", self.cfg["topmost"])
        self.save()

    def _set_alpha(self) -> None:
        self.cfg["alpha"] = self._alpha_var.get()
        self.root.attributes("-alpha", self.cfg["alpha"])
        self.save()

    def _set_size(self) -> None:
        self.cfg["size"] = self._size_var.get()
        self._apply_size()
        self.save()

    # --- API
    @property
    def visible(self) -> bool:
        return self.cfg["visible"]

    def set_visible(self, v: bool) -> None:
        self.cfg["visible"] = v
        self.save()
        if v:
            self.root.deiconify()
            self.root.attributes("-topmost", self.cfg["topmost"])
            self.root.lift()
        else:
            self.root.withdraw()

    def update(self, s: Status) -> None:
        self.status = s
        self.redraw()

    def _tick(self) -> None:
        # refresca "hace X min" y reafirma "siempre encima" (algunos juegos lo pisan)
        self.redraw()
        if self.cfg["visible"] and self.cfg["topmost"]:
            self.root.attributes("-topmost", True)
        self.root.after(15000, self._tick)

    # --- dibujo
    def _short_state(self) -> tuple[str, str]:
        """(texto grande, estado corto) para el modo compacto."""
        s = self.status
        if s is None:
            return "…", "Buscando"
        if not s.receiver:
            return "×", "Sin receptor"
        if not s.headset_on:
            return "--", "Apagado"
        if s.full:
            return "100%", "Completa"
        if s.charging:
            return self.last_known(), "Cargando"
        left = format_remaining(s.remaining_s)
        return f"{s.percent}%", f"Batería {left}" if left else "Batería"

    def _draw_compact(self) -> None:
        c, k, s = self.canvas, self.scale, self.status
        color = level_color(s)
        big, state = self._short_state()
        cy = self.h / 2
        x = 12 * k
        if s is not None and s.headset_on and s.charging and not s.full:
            u = 0.62 * k
            bolt = [(2, -14), (-9, 2), (-1, 2), (-3, 14), (9, -3), (1, -3), (4, -14)]
            c.create_polygon([v for bx, by in bolt for v in (x + bx * u, cy + by * u)], fill="#ffeb3b", outline="")
        else:
            r = 5 * k
            c.create_oval(x - r, cy - r, x + r, cy + r, fill=color, outline=color)
        c.create_text(x + 12 * k, cy, text=big, anchor="w", fill=FG, font=("Segoe UI Semibold", int(15 * k)))
        c.create_text(self.w - 10 * k, cy, text=state, anchor="e",
                      fill=BLUE if state == "Cargando" else MUTED, font=("Segoe UI", int(9 * k)))

    def redraw(self) -> None:
        c, k, s = self.canvas, self.scale, self.status
        c.delete("all")
        if self.cfg["compact"]:
            self._draw_compact()
            return
        color = level_color(s)
        pad = 14 * k

        # batería
        bx, by, bw, bh = pad, self.h / 2 - 17 * k, 62 * k, 34 * k
        c.create_rectangle(bx, by, bx + bw, by + bh, outline=MUTED, width=max(2, int(2 * k)))
        c.create_rectangle(bx + bw, by + bh * 0.3, bx + bw + 5 * k, by + bh * 0.7, fill=MUTED, outline=MUTED)
        pct = s.percent if s else None
        inner = 4 * k
        if s is not None and s.headset_on and s.charging and not s.full:
            fill_frac = 1.0
        else:
            fill_frac = (pct or 0) / 100
        if fill_frac > 0:
            c.create_rectangle(bx + inner, by + inner, bx + inner + (bw - 2 * inner) * fill_frac,
                               by + bh - inner, fill=color, outline=color)
        if s is not None and s.headset_on and s.charging and not s.full:
            cx, cy, u = bx + bw / 2, by + bh / 2, 0.9 * k
            bolt = [(2, -14), (-9, 2), (-1, 2), (-3, 14), (9, -3), (1, -3), (4, -14)]
            c.create_polygon([v for x, y in bolt for v in (cx + x * u, cy + y * u)], fill="#ffeb3b", outline="")

        # textos
        tx = bx + bw + 20 * k
        if s is None:
            big, small = "…", "Buscando headset"
        elif not s.receiver:
            big, small = "×", "Receptor desconectado"
        elif not s.headset_on:
            big, small = "--", f"Apagado · último {self.last_known()}"
        elif pct is None:
            big, small = "Cargando", f"antes de conectar: {self.last_known()}"
        else:
            big = f"{pct}%"
            left = format_remaining(s.remaining_s)
            small = f"quedan {left}" if left else f"{s.voltage_mv / 1000:.2f} V · {s.source}"
            if s.full:
                small = "Carga completa"

        big_size = int((30 if len(big) <= 4 else 18) * k)
        c.create_text(tx, self.h / 2 - 9 * k, text=big, anchor="w", fill=FG,
                      font=("Segoe UI Semibold", big_size))
        when = ""
        if s is not None:
            mins = int((datetime.now().timestamp() - s.timestamp) // 60)
            when = "ahora" if mins < 1 else f"hace {mins} min"
        c.create_text(tx, self.h / 2 + 18 * k, text=small, anchor="w", fill=MUTED,
                      font=("Segoe UI", int(9 * k)))
        c.create_text(self.w - 8 * k, 7 * k, text=f"G733 · {when}" if when else "G733", anchor="ne",
                      fill=MUTED, font=("Segoe UI", int(7.5 * k)))
