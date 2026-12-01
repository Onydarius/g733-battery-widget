"""Ventana "Alertas": configurar umbrales, repetición, sonido, resaltado y avisos de eventos."""
from __future__ import annotations

import tkinter as tk
from typing import Callable

from g733battery.core.alerts import AlertConfig, parse_thresholds
from g733battery.ui import theme
from g733battery.ui.theme import FONT, INK, INK2

BG, CARD, ERR, ACCENT = theme.PAGE, theme.SURFACE, theme.LOW, theme.BRAND


class AlertsWindow:
    def __init__(self, root: tk.Tk, cfg: AlertConfig, on_save: Callable[[AlertConfig], None],
                 on_test: Callable[[AlertConfig], None]) -> None:
        self.on_save = on_save
        self.on_test = on_test
        self.win = tk.Toplevel(root, bg=BG)
        self.win.title(f"{theme.APP_TITLE} — Alertas")
        self.win.resizable(False, False)

        self.v_low = tk.BooleanVar(value=cfg.low_enabled)
        self.v_thr = tk.StringVar(value=", ".join(str(t) for t in cfg.thresholds))
        self.v_rep = tk.BooleanVar(value=cfg.repeat)
        self.v_rep_below = tk.StringVar(value=str(cfg.repeat_below))
        self.v_rep_min = tk.StringVar(value=str(cfg.repeat_minutes))
        self.v_sound = tk.BooleanVar(value=cfg.sound)
        self.v_high = tk.BooleanVar(value=cfg.highlight)
        self.v_events = tk.BooleanVar(value=cfg.events)
        self.v_mic_osd = tk.BooleanVar(value=cfg.mic_osd)
        self._build()
        self.win.update_idletasks()
        # centrar en la pantalla principal
        w, h = self.win.winfo_width(), self.win.winfo_height()
        self.win.geometry(f"+{(self.win.winfo_screenwidth() - w) // 2}+{(self.win.winfo_screenheight() - h) // 3}")
        self.win.lift()
        self.win.focus_force()

    # --- construcción
    def _section(self, title: str) -> tk.Frame:
        tk.Label(self.win, text=title, bg=BG, fg=INK, font=(FONT + " Semibold", 10), anchor="w").pack(
            fill="x", padx=18, pady=(14, 4))
        f = tk.Frame(self.win, bg=CARD, padx=14, pady=10)
        f.pack(fill="x", padx=18)
        return f

    def _check(self, parent: tk.Widget, text: str, var: tk.BooleanVar) -> tk.Checkbutton:
        return tk.Checkbutton(parent, text=text, variable=var, bg=CARD, fg=INK, selectcolor=BG,
                              activebackground=CARD, activeforeground=INK, font=(FONT, 9), anchor="w",
                              command=self._validate)

    def _entry(self, parent: tk.Widget, var: tk.StringVar, width: int) -> tk.Entry:
        e = tk.Entry(parent, textvariable=var, width=width, bg=BG, fg=INK, insertbackground=INK,
                     relief="flat", font=(FONT, 9), highlightthickness=1, highlightbackground=theme.LINE,
                     highlightcolor=ACCENT)
        var.trace_add("write", lambda *_: self._validate())
        return e

    def _label(self, parent: tk.Widget, text: str, muted: bool = False) -> tk.Label:
        return tk.Label(parent, text=text, bg=CARD, fg=INK2 if muted else INK, font=(FONT, 9))

    def _build(self) -> None:
        low = self._section("Batería baja")
        self._check(low, "Avisar cuando la batería esté baja", self.v_low).grid(row=0, column=0, columnspan=4, sticky="w")
        self._label(low, "Umbrales (%)").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self._entry(low, self.v_thr, 14).grid(row=1, column=1, sticky="w", padx=8, pady=(8, 0), ipady=2)
        self._label(low, "separados por comas, p. ej. 20, 10", muted=True).grid(
            row=1, column=2, columnspan=2, sticky="w", pady=(8, 0))

        rep = tk.Frame(low, bg=CARD)
        rep.grid(row=2, column=0, columnspan=4, sticky="w", pady=(8, 0))
        self._check(rep, "Repetir cada", self.v_rep).pack(side="left")
        self._entry(rep, self.v_rep_min, 4).pack(side="left", padx=4, ipady=2)
        self._label(rep, "min por debajo del").pack(side="left")
        self._entry(rep, self.v_rep_below, 4).pack(side="left", padx=4, ipady=2)
        self._label(rep, "%").pack(side="left")

        how = self._section("Cómo avisar")
        self._label(how, "Notificación de Windows: se activa o desactiva con «Notificaciones» en el menú del icono",
                    muted=True).pack(anchor="w", pady=(0, 4))
        self._check(how, "Sonido (se oye aunque Windows oculte las notificaciones al jugar)", self.v_sound).pack(anchor="w")
        self._check(how, "Resaltar el widget en rojo", self.v_high).pack(anchor="w")

        ev = self._section("Otros avisos")
        self._check(ev, "Headset encendido / apagado, cargador conectado, carga completa o cortada",
                    self.v_events).pack(anchor="w")
        self._check(ev, "Aviso en pantalla al silenciar o activar el micrófono", self.v_mic_osd).pack(anchor="w")

        self.err = tk.Label(self.win, text="", bg=BG, fg=ERR, font=(FONT, 9), anchor="w")
        self.err.pack(fill="x", padx=18, pady=(10, 0))

        btns = tk.Frame(self.win, bg=BG)
        btns.pack(fill="x", padx=18, pady=(6, 16))
        self.b_save = self._button(btns, "Guardar", self._save, primary=True)
        self.b_save.pack(side="right")
        self._button(btns, "Cancelar", self.win.destroy).pack(side="right", padx=6)
        self.b_test = self._button(btns, "Probar aviso", self._test)
        self.b_test.pack(side="left")
        self._validate()

    def _button(self, parent: tk.Widget, text: str, cmd: Callable[[], None], primary: bool = False) -> tk.Button:
        return tk.Button(parent, text=text, command=cmd, relief="flat", padx=14, pady=4, font=(FONT, 9),
                         bg=ACCENT if primary else theme.RAISED, fg="white" if primary else INK,
                         activebackground=theme.BRAND_HOVER if primary else theme.LINE, activeforeground="white",
                         disabledforeground=theme.INK3, cursor="hand2")

    # --- lógica
    def _read(self) -> tuple[AlertConfig | None, str]:
        thr = parse_thresholds(self.v_thr.get())
        if thr is None:
            return None, "Umbrales: números enteros del 1 al 99, separados por comas."
        if self.v_low.get() and not thr:
            return None, "Pon al menos un umbral, o desactiva los avisos de batería baja."
        try:
            minutes, below = int(self.v_rep_min.get()), int(self.v_rep_below.get())
        except ValueError:
            return None, "Repetición: escribe minutos y porcentaje como números enteros."
        if not 1 <= minutes <= 240:
            return None, "Repetición: entre 1 y 240 minutos."
        if not 1 <= below <= 99:
            return None, "Repetición: el porcentaje va del 1 al 99."
        return AlertConfig(low_enabled=self.v_low.get(), thresholds=thr or [20, 10], repeat=self.v_rep.get(),
                           repeat_below=below, repeat_minutes=minutes, sound=self.v_sound.get(),
                           highlight=self.v_high.get(), events=self.v_events.get(),
                           mic_osd=self.v_mic_osd.get()), ""

    def _validate(self) -> None:
        cfg, err = self._read()
        self.err.config(text=err)
        state = "normal" if cfg else "disabled"
        self.b_save.config(state=state)
        self.b_test.config(state=state)

    def _save(self) -> None:
        cfg, _ = self._read()
        if cfg:
            self.on_save(cfg)
            self.win.destroy()

    def _test(self) -> None:
        cfg, _ = self._read()
        if cfg:
            self.on_test(cfg)

    def show(self) -> None:
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def alive(self) -> bool:
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False
