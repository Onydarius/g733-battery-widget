"""Ventana "Atajo de teclado": elegir la combinación global que muestra u oculta el widget."""
from __future__ import annotations

import tkinter as tk
from typing import Callable, Optional

from g733battery.ui import theme
from g733battery.ui.theme import FONT, INK, INK2
from g733battery.ui.winutil import combo_from_keys, format_hotkey, tk_modifier

BG, CARD, ERR, ACCENT = theme.PAGE, theme.SURFACE, theme.LOW, theme.BRAND
DEFAULT_HOTKEY = "ctrl+alt+b"


class HotkeyWindow:
    def __init__(self, root: tk.Tk, current: str, on_save: Callable[[str], Optional[str]]) -> None:
        """`on_save(texto)` registra el atajo y devuelve un mensaje de error, o None si fue bien."""
        self.on_save = on_save
        self.combo: Optional[str] = current
        self._mods: set[str] = set()
        self.win = tk.Toplevel(root, bg=BG)
        self.win.title(f"{theme.APP_TITLE} — Atajo de teclado")
        self.win.resizable(False, False)
        self._build(current)
        self.win.bind("<KeyPress>", self._key_down)
        self.win.bind("<KeyRelease>", self._key_up)
        self.win.bind("<FocusOut>", lambda _e: self._mods.clear())
        self.win.update_idletasks()
        w, h = self.win.winfo_width(), self.win.winfo_height()
        self.win.geometry(f"+{(self.win.winfo_screenwidth() - w) // 2}+{(self.win.winfo_screenheight() - h) // 3}")
        self.show()

    def _build(self, current: str) -> None:
        tk.Label(self.win, text="Mostrar u ocultar el widget", bg=BG, fg=INK, font=(FONT + " Semibold", 10),
                 anchor="w").pack(fill="x", padx=18, pady=(14, 4))
        card = tk.Frame(self.win, bg=CARD, padx=14, pady=12)
        card.pack(fill="x", padx=18)
        tk.Label(card, text="Pulsa la combinación que quieras usar (con Ctrl, Alt, Mayús o Win\n"
                            "y una letra, un número o F1-F24).", bg=CARD, fg=INK2, font=(FONT, 9),
                 justify="left").pack(anchor="w")
        self.shown = tk.Label(card, text=format_hotkey(current), bg=BG, fg=INK, font=(FONT + " Semibold", 16),
                              width=18, pady=8, highlightthickness=1, highlightbackground=theme.LINE)
        self.shown.pack(pady=(10, 2))

        self.err = tk.Label(self.win, text="", bg=BG, fg=ERR, font=(FONT, 9), anchor="w", justify="left",
                            wraplength=380)
        self.err.pack(fill="x", padx=18, pady=(10, 0))

        btns = tk.Frame(self.win, bg=BG)
        btns.pack(fill="x", padx=18, pady=(6, 16))
        self.b_save = self._button(btns, "Guardar", self._save, primary=True)
        self.b_save.pack(side="right")
        self._button(btns, "Cancelar", self.win.destroy).pack(side="right", padx=6)
        self._button(btns, f"Restablecer ({format_hotkey(DEFAULT_HOTKEY)})",
                     lambda: self._set(DEFAULT_HOTKEY)).pack(side="left")

    def _button(self, parent: tk.Widget, text: str, cmd: Callable[[], None], primary: bool = False) -> tk.Button:
        # los botones no deben quedarse el foco del teclado: Espacio/Intro los pulsarían
        return tk.Button(parent, text=text, command=cmd, relief="flat", padx=14, pady=4, font=(FONT, 9),
                         bg=ACCENT if primary else theme.RAISED, fg="white" if primary else INK,
                         activebackground=theme.BRAND_HOVER if primary else theme.LINE, activeforeground="white",
                         disabledforeground=theme.INK3, cursor="hand2", takefocus=False)

    # --- teclado
    def _key_down(self, e: tk.Event) -> str:
        mod = tk_modifier(e.keysym)
        if mod:
            self._mods.add(mod)
            self.shown.config(text=format_hotkey("+".join(sorted(self._mods)) + "+…"), fg=INK2)
            return "break"
        combo = combo_from_keys(self._mods, e.keysym)
        if combo:
            self._set(combo)
        else:
            self.err.config(text="Usa al menos un modificador (Ctrl, Alt, Mayús o Win) y una letra, "
                                 "un número o F1-F24.")
        return "break"

    def _key_up(self, e: tk.Event) -> None:
        mod = tk_modifier(e.keysym)
        if mod:
            self._mods.discard(mod)
            if not self._mods and self.combo:
                self.shown.config(text=format_hotkey(self.combo), fg=INK)

    def _set(self, combo: str) -> None:
        self.combo = combo
        self.shown.config(text=format_hotkey(combo), fg=INK)
        self.err.config(text="")

    def _save(self) -> None:
        if not self.combo:
            return
        error = self.on_save(self.combo)
        if error:
            self.err.config(text=error)
        else:
            self.win.destroy()

    # --- ventana
    def show(self) -> None:
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def alive(self) -> bool:
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False
