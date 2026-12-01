"""
Widget flotante de batería: ventana pequeña, sin bordes, siempre encima.
Pensado para dejarlo en un segundo monitor mientras juegas a pantalla completa.

- Arrastrar con clic izquierdo para moverlo (recuerda la posición)
- Clic derecho: modo compacto, solo al jugar, siempre encima, opacidad, tamaño, ocultar
- "Siempre encima" se reafirma cada segundo con SetWindowPos: muchos juegos también
  se ponen encima y Tk solo lo aplica una vez.
"""
from __future__ import annotations

import ctypes
import time
import tkinter as tk
from datetime import datetime
from typing import Callable, Optional

from g733battery.ui import theme, winutil
from g733battery.core.estimator import format_remaining
from g733battery.device.audio import AudioState
from g733battery.device.g733 import Status

DEVICE_NAME = theme.DEVICE
HIDE_AFTER_S = 3        # en "solo al jugar": segundos sin pantalla completa antes de ocultar
FLASH_S = 10            # duración del parpadeo rojo de una alerta

BG, FG, MUTED = theme.SURFACE, theme.INK, theme.INK2
RED, BLUE, GREY = theme.LOW, theme.CHARGE, theme.OFF


def level_color(s: Optional[Status]) -> str:
    if s is None or not s.headset_on:
        return GREY
    if s.charging and not s.full:
        return BLUE
    return theme.level_color(s.percent or 0)


def _point_on_a_monitor(x: int, y: int) -> bool:
    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
    try:
        return bool(ctypes.windll.user32.MonitorFromPoint(POINT(x, y), 0))  # MONITOR_DEFAULTTONULL
    except Exception:
        return True


def _draw_speaker(c: tk.Canvas, x: float, y: float, k: float, color: str, muted: bool) -> None:
    """Altavoz de ~10 px (× escala) centrado en (x, y); con aspa si está silenciado."""
    c.create_polygon(x - 5 * k, y - 2 * k, x - 2.5 * k, y - 2 * k, x + 1 * k, y - 5 * k,
                     x + 1 * k, y + 5 * k, x - 2.5 * k, y + 2 * k, x - 5 * k, y + 2 * k, fill=color, outline="")
    w = max(1, round(1.2 * k))
    if muted:
        c.create_line(x + 2.5 * k, y - 2.5 * k, x + 7 * k, y + 2.5 * k, fill=color, width=w)
        c.create_line(x + 2.5 * k, y + 2.5 * k, x + 7 * k, y - 2.5 * k, fill=color, width=w)
    else:
        c.create_arc(x - 2 * k, y - 4 * k, x + 5 * k, y + 4 * k, start=-50, extent=100,
                     style="arc", outline=color, width=w)


def _draw_mic(c: tk.Canvas, x: float, y: float, k: float, color: str, muted: bool) -> None:
    """Micrófono de ~12 px (× escala) centrado en (x, y); tachado si está silenciado."""
    w = max(1, round(1.2 * k))
    c.create_line(x, y - 4.5 * k, x, y - 0.5 * k, fill=color, width=max(2, round(3.5 * k)), capstyle="round")
    c.create_arc(x - 4 * k, y - 5 * k, x + 4 * k, y + 2.5 * k, start=180, extent=180,
                 style="arc", outline=color, width=w)
    c.create_line(x, y + 2.5 * k, x, y + 5 * k, fill=color, width=w)
    c.create_line(x - 2.5 * k, y + 5 * k, x + 2.5 * k, y + 5 * k, fill=color, width=w)
    if muted:
        c.create_line(x - 5 * k, y - 6 * k, x + 5 * k, y + 6 * k, fill=color, width=max(2, round(1.6 * k)))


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
                 last_known: Callable[[], str], on_history: Optional[Callable[[], None]] = None,
                 own_windows: Optional[Callable[[], list[int]]] = None,
                 on_exclusive_end: Optional[Callable[[], None]] = None) -> None:
        self.root = root
        self.settings = settings
        self.save = save
        self.last_known = last_known
        self.on_history = on_history
        self.own_windows = own_windows or (lambda: [])   # HWND propios: no cuentan como "juego"
        # al terminar un juego en pantalla completa exclusiva que tuvo oculto el widget
        # (durante el juego Windows no muestra notificaciones)
        self.on_exclusive_end = on_exclusive_end
        self._shown = False
        self._game = False
        self._game_here = False         # ese juego está en el mismo monitor que el widget
        self._exclusive_here = False    # ...y en pantalla completa exclusiva
        self._no_game_ticks = 0
        self._ticks = 0
        self._low = False               # batería bajo el umbral más bajo: borde rojo fijo
        self._flash_on = False
        self._flash_steps = 0
        self._force_until = 0.0
        self.status: Optional[Status] = None
        self.audio: Optional[AudioState] = None
        w = settings.setdefault("widget", {})
        w.setdefault("visible", True)
        w.setdefault("topmost", True)
        w.setdefault("alpha", 0.92)
        w.setdefault("size", "Normal")
        w.setdefault("compact", False)
        w.setdefault("auto", False)                  # mostrar solo con una app a pantalla completa
        w.setdefault("audio", True)                  # indicadores de volumen y micrófono
        self.cfg = w

        root.title(theme.APP_TITLE)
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
        self.hwnd = winutil.toplevel_hwnd(root.winfo_id())
        _round_corners(self.hwnd)
        root.withdraw()
        self._apply_visibility()
        self._tick()

    # --- geometría
    @property
    def scale(self) -> float:
        return self.SCALES.get(self.cfg["size"], 1.0)

    def _apply_size(self) -> None:
        if self.cfg["compact"]:
            # con indicadores de audio hace falta sitio entre el % y el estado
            self.w, self.h = int((255 if self._has_audio else 200) * self.scale), int(34 * self.scale)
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
        self._auto_var = tk.BooleanVar(value=self.cfg["auto"])
        m.add_checkbutton(label="Mostrar solo al jugar (pantalla completa)", variable=self._auto_var,
                          command=self._toggle_auto)
        self._topmost_var = tk.BooleanVar(value=self.cfg["topmost"])
        m.add_checkbutton(label="Siempre encima", variable=self._topmost_var, command=self._toggle_topmost)
        self._audio_var = tk.BooleanVar(value=self.cfg["audio"])
        m.add_checkbutton(label="Mostrar volumen y micrófono", variable=self._audio_var, command=self._toggle_audio)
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

    def set_auto(self, v: bool) -> None:
        self._auto_var.set(v)
        self._toggle_auto()

    def _toggle_auto(self) -> None:
        self.cfg["auto"] = self._auto_var.get()
        self.save()
        self._apply_visibility()

    def _toggle_topmost(self) -> None:
        self.cfg["topmost"] = self._topmost_var.get()
        self.root.attributes("-topmost", self.cfg["topmost"])
        self.save()

    def _toggle_audio(self) -> None:
        self.cfg["audio"] = self._audio_var.get()
        self._apply_size()          # el modo compacto cambia de ancho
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
        """Lo que quiere el usuario (menú / atajo). En "solo al jugar" además hace falta un juego."""
        return self.cfg["visible"]

    @property
    def auto(self) -> bool:
        return self.cfg["auto"]

    def set_visible(self, v: bool) -> None:
        self.cfg["visible"] = v
        self.save()
        self._apply_visibility()

    def toggle_visible(self) -> None:
        self.set_visible(not self.cfg["visible"])

    def _apply_visibility(self) -> None:
        forced = time.monotonic() < self._force_until          # una alerta lo está mostrando
        want = self.cfg["visible"] and (not self.cfg["auto"] or self._game or forced)
        # juego en pantalla completa exclusiva en este monitor: no se vería y ponerse encima
        # lo minimiza. Ni siquiera una alerta lo muestra (el sonido sí suena).
        want = want and not self._exclusive_here
        if want and not self._shown:
            self.root.deiconify()
            self.root.attributes("-topmost", self.cfg["topmost"])
            self.root.lift()
            if self.cfg["topmost"] and not self._game_here:
                winutil.force_topmost(self.hwnd)
        elif not want and self._shown:
            self.root.withdraw()
        self._shown = want

    def update(self, s: Status) -> None:
        self.status = s
        self.redraw()

    @property
    def _has_audio(self) -> bool:
        """¿Se dibujan los indicadores de audio? (activados y con algún dato)."""
        a = self.audio
        return self.cfg["audio"] and a is not None and (a.volume is not None or a.mic_muted is not None)

    def set_audio(self, a: AudioState) -> None:
        had = self._has_audio
        self.audio = a
        if had != self._has_audio:
            self._apply_size()          # cambia el ancho del modo compacto (y redibuja)
        else:
            self.redraw()

    def _tick(self) -> None:
        """Cada segundo: detectar juego a pantalla completa y reafirmar "siempre encima"."""
        try:
            was_hidden_by_game = self._exclusive_here and self.cfg["visible"]
            fs = winutil.foreground_is_fullscreen([self.hwnd, *self.own_windows()])
            if fs is True:
                self._game, self._no_game_ticks = True, 0
                self._game_here = winutil.same_monitor(winutil.user32.GetForegroundWindow(), self.hwnd)
                self._exclusive_here = self._game_here and winutil.exclusive_fullscreen_running()
            elif fs is False:
                self._no_game_ticks += 1
                if self._no_game_ticks >= HIDE_AFTER_S:     # evita parpadeos al hacer Alt+Tab
                    self._game = self._game_here = self._exclusive_here = False
            if was_hidden_by_game and not self._exclusive_here and self.on_exclusive_end:
                self.on_exclusive_end()
            self._apply_visibility()
            # reafirmar "siempre encima" solo si el juego no está en este monitor: encima de
            # un juego en su monitor se pelea con él por estar arriba
            if (self._shown and self.cfg["topmost"] and not self._game_here
                    and not winutil.popup_menu_open()):
                winutil.force_topmost(self.hwnd)
            self._ticks += 1
            if self._ticks % 15 == 0:                       # "hace X min"
                self.redraw()
        finally:
            self.root.after(1000, self._tick)

    # --- dibujo
    def _short_state(self) -> tuple[str, str]:
        """(texto grande, estado corto) para el modo compacto."""
        s = self.status
        if s is None:
            return "…", "Buscando"
        if not s.receiver:
            return "×", "Sin receptor"
        if not s.headset_on:
            return "--", f"{DEVICE_NAME} · Apagado"
        if s.full:
            return "100%", f"{DEVICE_NAME} · Completa"
        if s.charging:
            if s.charge_percent is not None:
                big = f"{'~' if s.charge_estimated else ''}{s.charge_percent}%"
            else:
                big = self.last_known()
            left = format_remaining(s.full_in_s)
            return big, f"{DEVICE_NAME} · lleno en {left}" if left else f"{DEVICE_NAME} · Cargando"
        left = format_remaining(s.remaining_s)
        return f"{s.percent}%", f"{DEVICE_NAME} · {left or 'calculando'}"

    def _draw_compact(self) -> None:
        c, k, s = self.canvas, self.scale, self.status
        color = level_color(s)
        big, state = self._short_state()
        cy = self.h / 2
        x = 12 * k
        if s is not None and s.headset_on and s.charging and not s.full:
            u = 0.62 * k
            bolt = [(2, -14), (-9, 2), (-1, 2), (-3, 14), (9, -3), (1, -3), (4, -14)]
            c.create_polygon([v for bx, by in bolt for v in (x + bx * u, cy + by * u)], fill=theme.BOLT, outline="")
        else:
            r = 5 * k
            c.create_oval(x - r, cy - r, x + r, cy + r, fill=color, outline=color)
        big_id = c.create_text(x + 12 * k, cy, text=big, anchor="w", fill=FG,
                               font=(theme.FONT_SEMIBOLD, int(15 * k)))
        used = c.bbox(big_id)[2]                     # hasta dónde llega lo dibujado a la izquierda
        if self._has_audio:
            used = self._draw_audio(max(80 * k, used + 8 * k), cy, k, font_px=8)
        state_id = c.create_text(self.w - 10 * k, cy, text=state, anchor="e",
                                 fill=MUTED, font=(theme.FONT, int(9 * k)))
        # si no cabe, recortar: primero el nombre del headset y luego "lleno en " (el rayo ya dice
        # que es el tiempo hasta lleno)
        short = state.removeprefix(f"{DEVICE_NAME} · ")
        for text in (short, short.removeprefix("lleno en ")):
            if c.bbox(state_id)[0] >= used + 6 * k:
                break
            c.itemconfig(state_id, text=text)

    def _draw_audio(self, x: float, cy: float, k: float, font_px: float) -> float:
        """Altavoz + volumen de Windows y micrófono (rojo y tachado si está silenciado), desde x.
        Devuelve la x donde termina."""
        a, c = self.audio, self.canvas
        if a.volume is not None:
            col = RED if a.speaker_muted else MUTED
            _draw_speaker(c, x + 5 * k, cy, k, col, a.speaker_muted)
            if a.speaker_muted:
                x += 16 * k
            else:
                t = c.create_text(x + 12 * k, cy, text=f"{a.volume}%", anchor="w", fill=MUTED,
                                  font=(theme.FONT, int(font_px * k)))
                x = c.bbox(t)[2] + 6 * k
        if a.mic_muted is not None:
            _draw_mic(c, x + 5 * k, cy, k, RED if a.mic_muted else MUTED, a.mic_muted)
            x += 11 * k
        return x

    def redraw(self) -> None:
        self.canvas.delete("all")
        if self.cfg["compact"]:
            self._draw_compact()
        else:
            self._draw_full()
        if self._low or self._flash_on:
            # borde rojo: fijo mientras la batería está bajo el umbral, más grueso al parpadear
            wd = max(2, round((4 if self._flash_on else 2) * self.scale))
            self.canvas.create_rectangle(wd / 2, wd / 2, self.w - wd / 2, self.h - wd / 2,
                                         outline=RED, width=wd)

    # --- alertas
    def set_low(self, low: bool) -> None:
        if low != self._low:
            self._low = low
            self.redraw()

    def flash(self, seconds: float = FLASH_S) -> None:
        """Parpadeo en rojo. Si "solo al jugar" lo tiene oculto, lo muestra mientras parpadea."""
        self._force_until = time.monotonic() + seconds
        self._apply_visibility()
        if self._flash_steps <= 0:
            self._flash_steps = int(seconds / 0.4)
            self._flash_step()
        else:
            self._flash_steps = int(seconds / 0.4)

    def _flash_step(self) -> None:
        self._flash_steps -= 1
        self._flash_on = self._flash_steps > 0 and not self._flash_on
        self.redraw()
        if self._flash_steps > 0:
            self.root.after(400, self._flash_step)

    def _draw_full(self) -> None:
        c, k, s = self.canvas, self.scale, self.status
        color = level_color(s)
        pad = 14 * k

        # batería
        bx, by, bw, bh = pad, self.h / 2 - 17 * k, 62 * k, 34 * k
        c.create_rectangle(bx, by, bx + bw, by + bh, outline=MUTED, width=max(2, int(2 * k)))
        c.create_rectangle(bx + bw, by + bh * 0.3, bx + bw + 5 * k, by + bh * 0.7, fill=MUTED, outline=MUTED)
        pct = s.percent if s else None
        inner = 4 * k
        if s is not None and s.headset_on and s.charging and not s.full:
            fill_frac = (s.charge_percent / 100) if s.charge_percent is not None else 1.0
        else:
            fill_frac = (pct or 0) / 100
        if fill_frac > 0:
            c.create_rectangle(bx + inner, by + inner, bx + inner + (bw - 2 * inner) * fill_frac,
                               by + bh - inner, fill=color, outline=color)
        if s is not None and s.headset_on and s.charging and not s.full:
            cx, cy, u = bx + bw / 2, by + bh / 2, 0.9 * k
            bolt = [(2, -14), (-9, 2), (-1, 2), (-3, 14), (9, -3), (1, -3), (4, -14)]
            c.create_polygon([v for x, y in bolt for v in (cx + x * u, cy + y * u)], fill=theme.BOLT, outline="")

        # textos
        tx = bx + bw + 20 * k
        if s is None:
            big, small = "…", "Buscando headset"
        elif not s.receiver:
            big, small = "×", "Receptor desconectado"
        elif not s.headset_on:
            big, small = "--", f"Apagado · último {self.last_known()}"
        elif pct is None and s.charge_percent is not None:
            big = f"{'~' if s.charge_estimated else ''}{s.charge_percent}%"
            left = format_remaining(s.full_in_s)
            if left:
                small = f"lleno en {left}"
            else:
                small = "Cargando · estimado" if s.charge_estimated else "Cargando · G HUB"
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
                      font=(theme.FONT_SEMIBOLD, big_size))
        when = ""
        if s is not None:
            mins = int((datetime.now().timestamp() - s.timestamp) // 60)
            when = "ahora" if mins < 1 else f"hace {mins} min"
        c.create_text(tx, self.h / 2 + 18 * k, text=small, anchor="w", fill=MUTED,
                      font=(theme.FONT, int(9 * k)))
        c.create_text(self.w - 8 * k, 7 * k, text=f"{DEVICE_NAME} · {when}" if when else DEVICE_NAME, anchor="ne",
                      fill=MUTED, font=(theme.FONT, int(7.5 * k)))
        if self._has_audio:
            self._draw_audio(pad - 2 * k, 13 * k, k, font_px=7.5)      # arriba a la izquierda
