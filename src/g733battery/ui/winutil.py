"""
Utilidades de Win32 para el widget: forzar "siempre encima", detectar una app en
pantalla completa (juego) y un atajo de teclado global.
"""
from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes
from typing import Callable, Iterable, Optional

user32 = ctypes.windll.user32

HWND_TOPMOST = -1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
MONITOR_DEFAULTTONEAREST = 2
GA_ROOT = 2
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000

# ventanas del escritorio/shell que ocupan toda la pantalla pero no son un juego
_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}

user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, ctypes.c_uint]
user32.GetAncestor.restype = wintypes.HWND
user32.GetForegroundWindow.restype = wintypes.HWND
user32.MonitorFromWindow.restype = wintypes.HANDLE


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


def toplevel_hwnd(tk_window_id: int) -> int:
    """HWND de la ventana de nivel superior que contiene un widget Tk."""
    return user32.GetAncestor(tk_window_id, GA_ROOT) or tk_window_id


def force_topmost(hwnd: int) -> None:
    """Vuelve a poner la ventana encima de todo sin robar el foco.
    Tk solo lo hace al cambiar el atributo; un juego que también se pone "encima"
    nos tapa hasta que lo reafirmamos."""
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)


def popup_menu_open() -> bool:
    """True si hay un menú emergente abierto (clase "#32768"), p. ej. el del clic derecho del widget.
    Mientras tanto no hay que reafirmar topmost: el widget taparía su propio menú."""
    hwnd = user32.FindWindowW("#32768", None)
    return bool(hwnd) and bool(user32.IsWindowVisible(hwnd))


QUNS_RUNNING_D3D_FULL_SCREEN = 3


def exclusive_fullscreen_running() -> bool:
    """True si hay una app Direct3D en pantalla completa *exclusiva* (no "sin bordes").
    En ese modo nada se puede dibujar encima en su monitor, y una ventana que se pone
    encima la saca del modo exclusivo: muchos juegos se minimizan."""
    state = ctypes.c_int(0)
    try:
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
            return False
    except (AttributeError, OSError):
        return False
    return state.value == QUNS_RUNNING_D3D_FULL_SCREEN


def work_area(hwnd: int) -> tuple[int, int, int, int]:
    """(izq., arriba, der., abajo) del área de trabajo del monitor de una ventana (sin la barra de tareas)."""
    mi = _MONITORINFO()
    mi.cbSize = ctypes.sizeof(_MONITORINFO)
    user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), ctypes.byref(mi))
    r = mi.rcWork
    return r.left, r.top, r.right, r.bottom


GWL_EXSTYLE = -20
WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x00000020, 0x00000080, 0x08000000


def make_overlay(hwnd: int) -> None:
    """Ventana que no se activa, deja pasar los clics y no sale en la barra de tareas ni en Alt+Tab."""
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)


def same_monitor(hwnd_a: int, hwnd_b: int) -> bool:
    return (user32.MonitorFromWindow(hwnd_a, MONITOR_DEFAULTTONEAREST)
            == user32.MonitorFromWindow(hwnd_b, MONITOR_DEFAULTTONEAREST))


def foreground_is_fullscreen(exclude: Iterable[int] = ()) -> Optional[bool]:
    """True si la ventana activa cubre por completo su monitor (juego, vídeo a pantalla completa...).
    None si la ventana activa es una de `exclude` (p. ej. el propio widget): "no cambies nada"."""
    hwnd = user32.GetForegroundWindow()
    if hwnd and hwnd in set(exclude):
        return None
    if not hwnd:
        return False
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, cls, 64)
    if cls.value in _SHELL_CLASSES:
        return False
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    mi = _MONITORINFO()
    mi.cbSize = ctypes.sizeof(_MONITORINFO)
    if not user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), ctypes.byref(mi)):
        return False
    m = mi.rcMonitor
    return rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom


# ------------------------------------------------------------------ atajo --
_MODS = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN}


def parse_hotkey(text: str) -> Optional[tuple[int, int]]:
    """'ctrl+alt+b' -> (modificadores, código de tecla virtual). None si no es válido."""
    parts = [p.strip().lower() for p in text.split("+") if p.strip()]
    if len(parts) < 2:
        return None
    mods = 0
    for p in parts[:-1]:
        if p not in _MODS:
            return None
        mods |= _MODS[p]
    key = parts[-1]
    if len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    else:
        return None
    return mods, vk


_TK_MODS = {"Control_L": "ctrl", "Control_R": "ctrl", "Alt_L": "alt", "Alt_R": "alt",
            "Shift_L": "shift", "Shift_R": "shift", "Win_L": "win", "Win_R": "win"}


def tk_modifier(keysym: str) -> Optional[str]:
    """'Control_L' -> 'ctrl', etc.; None si la tecla no es un modificador."""
    return _TK_MODS.get(keysym)


def combo_from_keys(mods: Iterable[str], keysym: str) -> Optional[str]:
    """Modificadores pulsados + tecla (keysym de Tk) -> 'ctrl+alt+b', o None si no sirve
    como atajo (sin modificador, o tecla no admitida: solo letras, números y F1-F24)."""
    order = [m for m in ("ctrl", "alt", "shift", "win") if m in set(mods)]
    key = keysym.lower()
    if not order or tk_modifier(keysym):
        return None
    text = "+".join([*order, key])
    return text if parse_hotkey(text) else None


def format_hotkey(text: str) -> str:
    return "+".join(p.strip().capitalize() if len(p.strip()) > 1 else p.strip().upper() for p in text.split("+"))


class GlobalHotkey(threading.Thread):
    """Registra un atajo global en su propio hilo (RegisterHotKey necesita un bucle de mensajes)."""

    def __init__(self, text: str, callback: Callable[[], None]) -> None:
        super().__init__(daemon=True)
        self.text = text
        self.callback = callback
        self.ok: Optional[bool] = None          # None = aún registrando
        self._ready = threading.Event()
        self._tid = 0

    def run(self) -> None:
        self._tid = ctypes.windll.kernel32.GetCurrentThreadId()
        parsed = parse_hotkey(self.text)
        if parsed is None or not user32.RegisterHotKey(None, 1, parsed[0] | MOD_NOREPEAT, parsed[1]):
            self.ok = False                       # formato inválido o atajo ya usado por otra app
            self._ready.set()
            return
        self.ok = True
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                self.callback()
        user32.UnregisterHotKey(None, 1)

    def stop(self) -> None:
        """Suelta el atajo y termina el hilo (para registrar otro)."""
        if self.is_alive() and self._tid:
            user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            self.join(2)

    def wait_ready(self, timeout: float = 2.0) -> Optional[bool]:
        self._ready.wait(timeout)
        return self.ok
