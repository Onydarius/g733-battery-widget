"""
App de bandeja del sistema para el Logitech G733.

- Icono con el % de batería (verde / amarillo / rojo; azul con rayo si carga; gris si apagado)
- Tooltip y menú con estado, porcentaje y voltaje
- Notificaciones: batería baja (20% / 10%), headset encendido / apagado, carga
- Historial en history.csv (carpeta de datos: ver paths.py)
- Escucha pasivamente las lecturas que hace G HUB; solo pregunta si G HUB no lo hace
- Usa el % exacto de G HUB (lo lee de su base de datos) y calibra con él su propia curva
- Widget flotante para ver la batería en otro monitor (ui/widget.py)

Ejecutar sin consola:  pythonw -m g733battery   (desde src/, o scripts/iniciar.bat)
"""
from __future__ import annotations

import csv
import ctypes
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import winreg
import winsound
from datetime import datetime
from pathlib import Path

import pystray
from PIL import Image, ImageDraw, ImageFont

from g733battery.device import g733
from g733battery.core.estimator import BatteryEstimator, ChargeEstimator, format_remaining, plausible_charge_percent
from g733battery.device.audio import AudioState, AudioWatcher
from g733battery.device.g733 import Monitor, Status, read_ghub_battery
from g733battery.core.alerts import AlertConfig, LowBatteryAlerts
from g733battery.ui.alerts_window import AlertsWindow
from g733battery.ui.history_window import HistoryWindow
from g733battery.ui.hotkey_window import HotkeyWindow
from g733battery.ui.osd import MicOsd
from g733battery.ui.winutil import (GlobalHotkey, exclusive_fullscreen_running, format_hotkey, same_monitor,
                                    toplevel_hwnd, user32)
from g733battery.core.migration import import_data
from g733battery.paths import (APP_NAME, CALIBRATION_FILE, DATA_DIR, FROZEN, HISTORY_FILE, PACKAGED, SETTINGS_FILE,
                               other_data_dirs)
from g733battery.ui import theme
from g733battery.ui.widget import BatteryWidget

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
GHUB_MATCH_MV = 10          # tolerancia para aceptar el % de G HUB como de esta lectura
GHUB_MAX_AGE_S = 300
GHUB_CHARGE_COOLDOWN_S = 120  # s tras un evento de carga en que no se confía en G HUB
GHUB_MAX_DEVIATION = 15       # puntos máx. entre G HUB y la curva base para aceptarlo
CHARGE_GLITCH_S = 60        # una carga más corta que esto se considera interrumpida
GHUB_CHARGE_MATCH_MV = 15          # cargando el voltaje varía más entre lecturas
CHARGE_RESUME_MAX_S = 8 * 3600     # retomar una carga guardada solo si empezó hace menos de esto
DEFAULT_SETTINGS = {"notifications": True, "history": True, "last_percent": None,
                    "discharge_rate": None,   # %/h aprendido para el tiempo restante
                    "hotkey": "ctrl+alt+b"}   # mostrar/ocultar el widget


def load_settings() -> dict:
    try:
        return DEFAULT_SETTINGS | json.loads(SETTINGS_FILE.read_text("utf-8-sig"))
    except Exception:
        return dict(DEFAULT_SETTINGS)


def save_settings(s: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(s, indent=2), "utf-8")


def load_calibration() -> None:
    try:
        data = json.loads(CALIBRATION_FILE.read_text("utf-8-sig"))
        g733.LEARNED_POINTS.update({int(k): int(v) for k, v in data.items()})
    except Exception:
        pass


def save_calibration() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    data = {str(k): v for k, v in sorted(g733.LEARNED_POINTS.items(), reverse=True)}
    CALIBRATION_FILE.write_text(json.dumps(data, indent=2), "utf-8")


# -------------------------------------------------------------------- icon --
def _font(size: int) -> ImageFont.ImageFont:
    for name in ("arialbd.ttf", "segoeuib.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_icon(s: Status | None) -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pct = s.percent if s else None

    charging = s is not None and s.headset_on and s.charging and not s.full
    if charging and s.charge_percent is None:
        # cargando sin dato de G HUB: el voltaje no dice el nivel real -> solo un rayo grande
        d.rounded_rectangle((0, 0, size - 1, size - 1), radius=12, fill=theme.rgba(theme.CHARGE))
        bolt = [(38, 4), (14, 36), (30, 36), (24, 60), (50, 26), (34, 26), (42, 4)]
        d.polygon(bolt, fill=theme.rgba(theme.BOLT))
        return img

    if charging:
        color, text = theme.rgba(theme.CHARGE), str(s.charge_percent)    # azul = cargando
    elif pct is None:
        color, text = theme.rgba(theme.OFF), "--" if (s is None or s.receiver) else "×"
    else:
        color = theme.rgba(theme.level_color(pct))
        text = str(pct)

    d.rounded_rectangle((0, 0, size - 1, size - 1), radius=12, fill=color)
    font = _font(40 if len(text) <= 2 else 29)
    box = d.textbbox((0, 0), text, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    d.text(((size - tw) / 2 - box[0], (size - th) / 2 - box[1]), text, font=font, fill="white")
    return img


# --------------------------------------------------------------------- app --
class TrayApp:
    def __init__(self) -> None:
        # primera vez en esta instalación (.exe o Store): traer los datos de la otra, si los hay.
        # Desde el repo no: data/ es de desarrollo.
        self._imported_from = import_data(DATA_DIR, other_data_dirs()) if FROZEN else None
        self.settings = load_settings()
        load_calibration()
        self.status: Status | None = None
        self.alerts_cfg = AlertConfig.from_dict(self.settings.get("alerts"))
        self.low_alerts = LowBatteryAlerts(self.alerts_cfg)
        self._alerts_win: AlertsWindow | None = None
        self._hotkey_win: HotkeyWindow | None = None
        self._charge_started: float | None = None
        self._last_charging: float | None = None
        self.estimator = BatteryEstimator(self.settings.get("discharge_rate"), on_learn=self._save_rate)
        self._stop = threading.Event()
        self._queue: queue.Queue = queue.Queue()   # todo lo de UI se procesa en el hilo de Tk
        self.monitor = Monitor(lambda s: self._queue.put(s))
        self.audio = AudioState()               # lo que dice Windows
        self._audio_shown = AudioState()        # lo que se muestra (sin micro si no hay G HUB)
        self.audio_watcher = AudioWatcher(lambda a: self._ui(lambda: self._on_audio(a)))
        self.root = tk.Tk()
        self._history_win: HistoryWindow | None = None    # antes del widget: su _tick lo consulta
        self.widget = BatteryWidget(self.root, self.settings, lambda: save_settings(self.settings),
                                    self._last_known, on_history=self._show_history,
                                    own_windows=self._own_windows, on_exclusive_end=self._exclusive_tip)
        self.mic_osd = MicOsd(self.root)
        self._charge_pct: int | None = None
        self.charge_est = ChargeEstimator(self.settings.get("charge_rate"), self.settings.get("charge_tail_rate"),
                                          on_learn=self._save_charge_rate)
        cs = self.settings.get("charge_start")
        if cs and time.time() - cs[0] < CHARGE_RESUME_MAX_S:     # la app se reinició cargando
            self.charge_est.resume(cs[0], cs[1])
        self.hotkey = GlobalHotkey(self.settings["hotkey"], lambda: self._ui(self.widget.toggle_visible))
        self.icon = pystray.Icon(APP_NAME, make_icon(None), f"{theme.APP_TITLE} — iniciando…", menu=self._menu())

    def _ui(self, fn) -> None:
        """Ejecuta fn en el hilo de Tk (los menús de pystray corren en otro hilo)."""
        self._queue.put(fn)

    def _menu(self) -> pystray.Menu:
        item = pystray.MenuItem
        return pystray.Menu(
            item(lambda _: self._line_state(), None, enabled=False),
            item(lambda _: self._line_battery(), None, enabled=False),
            item(lambda _: self._line_remaining(), None, enabled=False),
            item(lambda _: self._line_audio(), None, enabled=False,
                 visible=lambda _: self.audio.volume is not None or self.audio.mic_muted is not None),
            item(lambda _: self._line_updated(), None, enabled=False),
            pystray.Menu.SEPARATOR,
            item(lambda _: self._widget_label(), lambda: self._ui(self.widget.toggle_visible),
                 checked=lambda _: self.widget.visible, default=True),
            item("Widget solo al jugar (pantalla completa)",
                 lambda: self._ui(lambda: self.widget.set_auto(not self.widget.auto)),
                 checked=lambda _: self.widget.auto),
            item("Ver historial", lambda: self._ui(self._show_history)),
            item("Actualizar ahora", lambda: self.monitor.refresh.set()),
            item("Notificaciones", self._toggle("notifications"), checked=lambda _: self.settings["notifications"]),
            item("Alertas…", lambda: self._ui(self._show_alerts)),
            item("Atajo de teclado…", lambda: self._ui(self._show_hotkey)),
            item("Guardar historial", self._toggle("history"), checked=lambda _: self.settings["history"]),
            # solo en el .exe: con el Python de Store el registro se redirige en secreto
            item("Iniciar con Windows", lambda: set_startup(not startup_enabled()),
                 checked=lambda _: startup_enabled(), visible=FROZEN and not PACKAGED),
            # versión de Store: el inicio es una StartupTask del manifiesto; se activa/desactiva
            # en Configuración (no hay API Win32 para cambiarla sin WinRT)
            item("Iniciar con Windows…", lambda: os.startfile("ms-settings:startupapps"),
                 visible=PACKAGED),
            item("Abrir carpeta de datos", self._open_data),
            pystray.Menu.SEPARATOR,
            item("Salir", self._quit),
        )

    # --- texto
    def _last_known(self) -> str:
        lp = self.settings.get("last_percent")
        return f"{lp}%" if lp is not None else "desconocido"

    def _line_state(self) -> str:
        return f"Estado: {self.status.state_text}" if self.status else "Estado: …"

    def _line_battery(self) -> str:
        s = self.status
        if not s or not s.headset_on:
            return f"Último nivel: {self._last_known()}"
        if s.percent is None and s.charge_percent is not None:
            src = f"estimado, {self.charge_est.rate:.0f} %/h" if s.charge_estimated else "G HUB"
            return f"Batería: cargando, {'~' if s.charge_estimated else ''}{s.charge_percent}% ({src})"
        if s.percent is None:
            return f"Batería: cargando (antes de conectar: {self._last_known()})"
        return f"Batería: {s.percent}% ({s.source})  {s.voltage_mv / 1000:.2f} V"

    def _line_remaining(self) -> str:
        s = self.status
        if s and s.headset_on and s.charging and not s.full:
            left = format_remaining(s.full_in_s)
            return f"Lleno en: {left}" if left else "Lleno en: —"
        if not s or not s.headset_on or s.charging:
            return "Tiempo restante: —"
        rate = self.estimator.rate()
        if s.remaining_s is None or rate is None:
            return "Tiempo restante: calculando (≈20 min de uso)"
        note = ", inicial: aún midiendo" if self.estimator.using_default else ""
        return f"Tiempo restante: {format_remaining(s.remaining_s)}  ({rate:.1f} %/h{note})"

    def _line_audio(self) -> str:
        a, parts = self._audio_shown, []
        if a.mic_muted is not None:
            parts.append("Micrófono: " + ("silenciado" if a.mic_muted else "abierto"))
        elif self.audio.mic_muted is not None:
            parts.append("Micrófono: — (sin G HUB no se ve el botón de mute)")
        if a.volume is not None:
            parts.append("Volumen: " + ("silenciado" if a.speaker_muted else f"{a.volume} %"))
        return " · ".join(parts)

    def _line_updated(self) -> str:
        if not self.status:
            return "Actualizado: —"
        return "Actualizado: " + datetime.fromtimestamp(self.status.timestamp).strftime("%H:%M:%S")

    def _tooltip(self, s: Status) -> str:
        tip = f"G733 — {s.state_text}"
        if s.headset_on and s.percent is not None:
            tip += f" · {s.percent}%"
            if s.remaining_s is not None and not s.full:
                tip += f" · {format_remaining(s.remaining_s)}"
        elif s.headset_on and s.charge_percent is not None:
            tip += f" · {'~' if s.charge_estimated else ''}{s.charge_percent}%"
            if s.full_in_s is not None:
                tip += f" · lleno en {format_remaining(s.full_in_s)}"
        elif s.headset_on:
            tip += f" · antes de conectar: {self._last_known()}"
        if s.headset_on and self._audio_shown.mic_muted:
            tip += " · mic silenciado"
        return tip[:127]

    # --- acciones
    def _toggle(self, key: str):
        def f() -> None:
            self.settings[key] = not self.settings[key]
            save_settings(self.settings)
        return f

    def _widget_label(self) -> str:
        if self.hotkey.ok:
            return f"Mostrar widget  ({format_hotkey(self.settings['hotkey'])})"
        return "Mostrar widget"

    def _own_windows(self) -> list[int]:
        """HWND de nuestras ventanas (no cuentan como "juego a pantalla completa")."""
        return [toplevel_hwnd(w.win.winfo_id()) for w in (self._history_win, self._alerts_win, self._hotkey_win)
                if w is not None and w.alive()]

    def _show_alerts(self) -> None:
        if self._alerts_win is not None and self._alerts_win.alive():
            self._alerts_win.show()
            return
        self._alerts_win = AlertsWindow(self.root, self.alerts_cfg, on_save=self._save_alerts,
                                        on_test=lambda cfg: self._alarm("Prueba: así se verá el aviso de "
                                                                        "batería baja", cfg))

    def _show_hotkey(self) -> None:
        if self._hotkey_win is not None and self._hotkey_win.alive():
            self._hotkey_win.show()
            return
        self._hotkey_win = HotkeyWindow(self.root, self.settings["hotkey"], on_save=self._save_hotkey)

    def _save_hotkey(self, text: str) -> str | None:
        """Cambia el atajo global. Si otra app ya lo usa, vuelve al anterior y devuelve el error."""
        old = self.settings["hotkey"]
        if text == old and self.hotkey.ok:
            return None
        self.hotkey.stop()                      # soltar el actual (o volver a registrar el mismo)
        new = GlobalHotkey(text, lambda: self._ui(self.widget.toggle_visible))
        new.start()
        if new.wait_ready() is not True:
            self.hotkey = GlobalHotkey(old, lambda: self._ui(self.widget.toggle_visible))
            self.hotkey.start()
            self.hotkey.wait_ready()
            return f"{format_hotkey(text)} ya lo usa otra aplicación. Prueba con otra combinación."
        self.hotkey = new
        self.settings["hotkey"] = text
        save_settings(self.settings)
        self.icon.update_menu()                 # el menú muestra el atajo junto a "Mostrar widget"
        return None

    def _save_alerts(self, cfg: AlertConfig) -> None:
        self.alerts_cfg = cfg
        self.low_alerts.cfg = cfg
        self.settings["alerts"] = cfg.to_dict()
        save_settings(self.settings)
        if self.status is not None:
            self._refresh_ui(self.status)        # borde rojo según los nuevos umbrales

    def _show_history(self) -> None:
        """Abre (o trae al frente) la ventana de historial. Solo desde el hilo de Tk."""
        if self._history_win is None or not self._history_win.alive():
            self._history_win = HistoryWindow(self.root, HISTORY_FILE, self.settings)
            self._history_win.win.protocol("WM_DELETE_WINDOW", self._close_history)
        else:
            self._history_win.show()

    def _close_history(self) -> None:
        save_settings(self.settings)          # recuerda el rango elegido
        self._history_win.win.destroy()
        self._history_win = None

    def _open_data(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(DATA_DIR)

    def _quit(self) -> None:
        self._stop.set()
        self.icon.stop()
        self._ui(self.root.quit)

    # --- lógica
    def _notify(self, msg: str) -> None:
        if self.settings["notifications"]:
            try:
                self.icon.notify(msg, "Logitech G733")
            except Exception:
                pass

    def _log(self, s: Status) -> None:
        if not self.settings["history"]:
            return
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        new = not HISTORY_FILE.exists()
        with HISTORY_FILE.open("a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["fecha", "estado", "porcentaje", "voltaje_mv", "flags"])
            w.writerow([
                datetime.fromtimestamp(s.timestamp).isoformat(timespec="seconds"),
                s.state_text, "" if s.percent is None else s.percent,
                s.voltage_mv or "", f"0x{s.raw_status:02x}",
            ])

    def _event(self, msg: str) -> None:
        """Avisos de eventos (encendido, cargador...): se pueden desactivar en Alertas."""
        if self.alerts_cfg.events:
            self._notify(msg)

    def _alarm(self, msg: str, cfg: AlertConfig | None = None) -> None:
        """Aviso de batería baja: notificación + sonido + parpadeo del widget, según la configuración.
        Windows oculta las notificaciones durante los juegos a pantalla completa; el sonido y el
        widget sí se ven/oyen."""
        cfg = cfg or self.alerts_cfg
        self._notify(msg)
        if cfg.sound:
            try:
                winsound.PlaySound("SystemExclamation", winsound.SND_ALIAS | winsound.SND_ASYNC)
            except RuntimeError:
                pass
        if cfg.highlight:
            self.widget.flash()

    def _transitions(self, old: Status | None, new: Status) -> None:
        if old is not None:
            if old.headset_on and not new.headset_on:
                self._event("Headset apagado o fuera de alcance")
            elif not old.headset_on and new.headset_on:
                msg = f"{new.percent}%" if new.percent is not None else "cargando"
                self._event(f"Headset conectado — {msg}")
            elif old.headset_on and new.headset_on:
                if not old.charging and new.charging:
                    self._charge_started = new.timestamp
                    self._event("Cargando")
                elif not old.full and new.full:
                    self._event("Carga completa")
                elif old.charging and not new.charging:
                    secs = new.timestamp - self._charge_started if self._charge_started else None
                    self._charge_started = None
                    if secs is not None and secs < CHARGE_GLITCH_S:
                        self._event(f"La carga se detuvo a los {secs:.0f} s. Prueba a reiniciar el headset "
                                    "y el receptor, y borrar la configuración de G HUB (ver README).")
                    else:
                        self._event(f"Desconectado del cargador — {new.percent}%")

        if new.headset_on:
            msg = self.low_alerts.check(new.percent, new.charging or new.full, new.timestamp)
            if msg:
                self._alarm(msg)

    @staticmethod
    def _key(s: Status | None):
        return None if s is None else (s.receiver, s.headset_on, s.charging, s.full, s.percent)

    def _apply_ghub(self, s: Status) -> bool:
        """Si G HUB tiene el % de esta misma lectura, úsalo y apréndelo."""
        if s.headset_on and s.charging and not s.full:
            return self._apply_ghub_charging(s)
        self._charge_pct = None
        if not s.headset_on or s.full:
            return True
        # Al conectar el cable G HUB guarda un 86% fijo junto al voltaje real: no es
        # el nivel. Ignorar G HUB un rato después de cualquier evento de carga.
        if self._last_charging is not None and s.timestamp - self._last_charging < GHUB_CHARGE_COOLDOWN_S:
            return True
        g = read_ghub_battery()
        if g is None:
            return False
        mv, pct, when = g
        age = datetime.now().timestamp() - when.timestamp()
        if abs(mv - s.voltage_mv) > GHUB_MATCH_MV or age > GHUB_MAX_AGE_S:
            return False
        if abs(pct - g733.voltage_to_percent(s.voltage_mv, use_learned=False)) > GHUB_MAX_DEVIATION:
            return True     # valor de G HUB poco creíble: quedarse con la estimación
        s.ghub_percent = pct
        if g733.LEARNED_POINTS.get(mv) != pct:
            g733.LEARNED_POINTS[mv] = pct
            save_calibration()
        return True

    def _apply_ghub_charging(self, s: Status) -> bool:
        """Mientras carga, mostrar el % que calcula G HUB si es creíble.

        Filtros contra el 86 % basura: el voltaje de G HUB tiene que coincidir con el
        medido; el primer valor no puede pasar del nivel antes de conectar + 25; y después
        no puede saltar más de +15 (ni bajar más de 3) entre lecturas.
        """
        s.charge_percent = self._charge_pct          # mantener el último válido entre lecturas
        g = read_ghub_battery()
        if g is None:
            return False
        mv, pct, when = g
        age = datetime.now().timestamp() - when.timestamp()
        if abs(mv - s.voltage_mv) > GHUB_CHARGE_MATCH_MV or age > GHUB_MAX_AGE_S:
            return False
        if plausible_charge_percent(pct, self._charge_pct, self.settings.get("last_percent")):
            self._charge_pct = s.charge_percent = pct
        return True

    def _on_status(self, new: Status, deferred: bool = False) -> None:
        if new.headset_on and new.charging:
            self._last_charging = new.timestamp
        if not self._apply_ghub(new) and not deferred:
            # G HUB guarda su lectura un instante después de recibirla: esperar y reintentar
            self.root.after(2000, lambda: self._on_status(new, deferred=True))
            return
        if self.status is not None and new.timestamp < self.status.timestamp:
            return      # ya se procesó una lectura más nueva mientras esperábamos
        self.estimator.update(new)
        self._charge_estimate(new)
        old, self.status = self.status, new
        self._transitions(old, new)
        if self._key(old) != self._key(new):
            self._log(new)
        self._refresh_ui(new)

    def _charge_estimate(self, s: Status) -> None:
        """% estimado mientras carga (si G HUB no dio uno válido) y aprendizaje al terminar."""
        ce = self.charge_est
        if not s.headset_on:
            if ce.charging:
                ce.cancel()
                self._save_charge_start()
            return
        if s.charging and not s.full:
            if ce.start(s.timestamp, self.settings.get("last_percent")):
                self._save_charge_start()
            ghub_level = s.charge_percent           # % de G HUB validado, si lo hay
            if s.charge_percent is None:
                s.charge_percent = ce.estimate(s.timestamp)
                s.charge_estimated = s.charge_percent is not None
            s.full_in_s = ce.time_to_full(s.timestamp, ghub_level)
            return
        if ce.charging:
            if s.full:
                ce.full(s.timestamp)        # llegó a lleno: aprende cuánto tardó
            else:
                ce.stop(s.timestamp)
            self._save_charge_start()
        # aprender con el primer nivel fiable: ya suavizado y pasado el rato en que el
        # voltaje sigue alto por la carga (el mismo margen que se le da a G HUB)
        if (ce.waiting_to_learn and s.percent is not None and s.smoothed_percent is not None
                and self._last_charging is not None
                and s.timestamp - self._last_charging >= GHUB_CHARGE_COOLDOWN_S):
            ce.learn(s.percent)

    def _save_charge_start(self) -> None:
        self.settings["charge_start"] = self.charge_est.started    # None = no está cargando
        save_settings(self.settings)

    def _save_charge_rate(self, rate: float, tail_rate: float) -> None:
        self.settings["charge_rate"] = round(rate, 2)
        self.settings["charge_tail_rate"] = round(tail_rate, 2)
        save_settings(self.settings)

    def _save_rate(self, rate: float) -> None:
        self.settings["discharge_rate"] = round(rate, 3)
        save_settings(self.settings)

    def _refresh_ui(self, s: Status) -> None:
        if (self._audio_shown.mic_muted is None) == self._mic_reliable and self.audio.mic_muted is not None:
            self._apply_audio()                 # G HUB se abrió o se cerró
        if s.percent is not None and s.percent != self.settings.get("last_percent"):
            self.settings["last_percent"] = s.percent
            save_settings(self.settings)
        self.widget.set_low(self.alerts_cfg.highlight and s.headset_on and not s.charging
                            and self.low_alerts.low(s.percent))
        self.widget.update(s)
        self.icon.icon = make_icon(s)
        self.icon.title = self._tooltip(s)
        self.icon.update_menu()

    def _exclusive_tip(self) -> None:
        """Una sola vez: explicar por qué el widget desapareció durante el juego."""
        if self.settings.get("exclusive_tip_shown") or not self.settings["notifications"]:
            return
        self.settings["exclusive_tip_shown"] = True
        save_settings(self.settings)
        self._notify("El widget se ocultó durante el juego: en pantalla completa exclusiva Windows no deja "
                     "mostrar nada encima en ese monitor. Muévelo a otro monitor para verlo mientras juegas.")

    def _mic_osd(self, muted: bool) -> None:
        """Aviso en pantalla, en el monitor donde estás (el de la ventana activa). Si ahí hay un juego
        en pantalla completa exclusiva no se puede dibujar encima (y ponerse encima lo minimiza):
        entonces se muestra en el monitor del widget, o en ninguno si es el mismo."""
        if not self.alerts_cfg.mic_osd:
            return
        target = user32.GetForegroundWindow() or self.widget.hwnd
        if exclusive_fullscreen_running():
            if same_monitor(target, self.widget.hwnd):
                return
            target = self.widget.hwnd
        self.mic_osd.show(muted, target)

    def _on_audio(self, a: AudioState) -> None:
        old = self.audio.mic_muted
        if old is not None and a.mic_muted is not None and old != a.mic_muted:
            self._mic_osd(a.mic_muted)       # cambio real en Windows (G HUB, Discord, mezclador...)
        self.audio = a
        self._apply_audio()

    @property
    def _mic_reliable(self) -> bool:
        """Sin G HUB el botón de mute silencia dentro del headset y Windows no se entera:
        el mute de Windows no diría la verdad sobre el botón."""
        return self.monitor.ghub_active

    def _apply_audio(self) -> None:
        a = self.audio
        if not self._mic_reliable:
            a = AudioState(a.volume, a.speaker_muted, None)       # ocultar el micrófono
        self._audio_shown = a
        self.widget.set_audio(a)
        if self.status is not None:
            self.icon.title = self._tooltip(self.status)
        self.icon.update_menu()

    def _pump(self) -> None:
        try:
            while True:
                item = self._queue.get_nowait()
                if isinstance(item, Status):
                    self._on_status(item)
                else:
                    item()
        except queue.Empty:
            pass
        self.root.after(150, self._pump)

    def run(self) -> None:
        def setup(icon: pystray.Icon) -> None:
            icon.visible = True
        self.icon.run_detached(setup)
        threading.Thread(target=self.monitor.run, args=(self._stop,), daemon=True).start()
        threading.Thread(target=self.audio_watcher.run, args=(self._stop,), daemon=True).start()
        self.hotkey.start()
        if self.hotkey.wait_ready() is False:
            self.root.after(3000, lambda: self._notify(
                f"No se pudo registrar el atajo {format_hotkey(self.settings['hotkey'])} "
                "(otra app lo usa). Cámbialo en el menú del icono: «Atajo de teclado…»."))
        if self._imported_from is not None:
            self.root.after(3000, lambda: self._notify(
                "Se importaron tu historial, ajustes y calibración de la otra instalación de la app."))
        self.icon.update_menu()
        self._pump()
        self.root.mainloop()
        self._stop.set()
        self.estimator.close()     # guarda el ritmo de descarga del tramo actual
        self.icon.stop()


def startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, APP_NAME)[0] == f'"{sys.executable}"'
    except OSError:
        return False


def set_startup(enabled: bool) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, f'"{sys.executable}"')
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except OSError:
                pass


def single_instance() -> bool:
    ctypes.windll.kernel32.CreateMutexW(None, False, f"Local\\{APP_NAME}Mutex")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def main() -> None:
    if not single_instance():
        sys.exit(0)
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)   # texto nítido en pantallas con escalado
    except Exception:
        pass
    TrayApp().run()


if __name__ == "__main__":
    main()
