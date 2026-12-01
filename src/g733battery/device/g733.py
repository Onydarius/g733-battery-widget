"""
Comunicación con el Logitech G733 vía HID++ 2.0 a través del receptor LIGHTSPEED.

Dos modos:
  * Monitor (pasivo): escucha las respuestas de batería que G HUB ya pide cada ~60 s.
    Solo pregunta por su cuenta si no ha visto ninguna lectura en ACTIVE_AFTER segundos
    (p. ej. G HUB cerrado), así no interfiere con G HUB.
  * read_once(): una consulta activa (para la CLI).

Uso como CLI:
    python -m g733battery estado          -> imprime el estado una vez
    python -m g733battery estado --json   -> imprime el estado en JSON
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import threading
import time
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import hid

VENDOR_ID = 0x046D
PRODUCT_IDS = (0x0AB5, 0x0AFE)       # receptores G733 conocidos
HIDPP_USAGE_PAGE = 0xFF43
HIDPP_LONG = 0x11
HIDPP_LONG_LEN = 20
DEVICE_INDEX = 0xFF                  # el headset responde en 0xFF
SW_ID = 0x0A                         # G HUB usa 0x0F; usamos otro para no confundirnos

FEATURE_BATTERY_VOLTAGE = 0x1F20
DEFAULT_BATTERY_INDEX = 0x08         # índice de 0x1F20 en la tabla de features del G733

# flags de getBatteryInfo (0x1F20)
FLAG_CHARGING = 0x02
FLAG_FULL = 0x04

# Curva voltaje -> porcentaje, válida solo SIN cargar (estimación, ajustable).
VOLTAGE_CURVE = [
    (4175, 100),
    (4100, 90),
    (4000, 78),
    (3920, 68),
    (3870, 60),
    (3817, 50),
    (3766, 30),
    (3730, 20),
    (3664, 5),
    (3485, 0),
]


# Puntos (mV -> %) aprendidos de G HUB; tienen prioridad sobre VOLTAGE_CURVE.
LEARNED_POINTS: dict[int, int] = {}
_LEARN_RADIUS_MV = 30   # un punto aprendido reemplaza a los de la curva base a menos de esto


_MAX_LEARNED_DEVIATION = 15  # puntos; más que esto respecto a la curva base = dato basura


def _interpolate(curve: list[tuple[int, int]], mv: int) -> int:
    if mv >= curve[0][0]:
        return curve[0][1]
    if mv <= curve[-1][0]:
        return curve[-1][1]
    for (v_hi, p_hi), (v_lo, p_lo) in zip(curve, curve[1:]):
        if v_lo <= mv <= v_hi:
            return round(p_lo + (mv - v_lo) * (p_hi - p_lo) / (v_hi - v_lo))
    return 0


def _active_curve() -> list[tuple[int, int]]:
    # descartar puntos aprendidos poco creíbles (p. ej. el 86% fijo que G HUB guarda al conectar el cable)
    learned = {mv: p for mv, p in LEARNED_POINTS.items()
               if abs(p - _interpolate(VOLTAGE_CURVE, mv)) <= _MAX_LEARNED_DEVIATION}
    pts = dict(learned)
    for mv, p in VOLTAGE_CURVE:
        if all(abs(mv - l) > _LEARN_RADIUS_MV for l in learned):
            pts.setdefault(mv, p)
    curve = sorted(pts.items(), reverse=True)
    # forzar monotonía: a menor voltaje, nunca mayor %
    out, cap = [], 100
    for mv, p in curve:
        cap = min(cap, p)
        out.append((mv, cap))
    return out


def voltage_to_percent(mv: int, use_learned: bool = True) -> int:
    if not use_learned:
        return _interpolate(VOLTAGE_CURVE, mv)
    return _interpolate(_active_curve(), mv)


# ------------------------------------------------------------------ G HUB --
GHUB_DB = Path(os.environ.get("LOCALAPPDATA", "")) / "LGHUB" / "settings.db"


def read_ghub_battery() -> Optional[tuple[int, int, datetime]]:
    """Última lectura que G HUB guardó: (mV, %, fecha UTC) o None."""
    if not GHUB_DB.exists():
        return None
    try:
        con = sqlite3.connect(f"file:{GHUB_DB.as_posix()}?mode=ro", uri=True, timeout=1)
        try:
            row = con.execute("select file from data order by _id desc limit 1").fetchone()
        finally:
            con.close()
        entry = json.loads(row[0])["battery/g733/percentage"]
        t = datetime.fromisoformat(entry["time"].replace("Z", "+00:00"))
        return int(entry["millivolts"]), int(entry["percentage"]), t
    except Exception:
        return None


@dataclass
class Status:
    receiver: bool          # receptor USB conectado
    headset_on: bool        # headset encendido y enlazado
    voltage_mv: int = 0
    charging: bool = False
    full: bool = False
    raw_status: int = 0
    timestamp: float = 0.0
    ghub_percent: Optional[int] = None   # % exacto de G HUB para este voltaje, si se conoce
    smoothed_percent: Optional[int] = None   # lo pone estimator.BatteryEstimator
    remaining_s: Optional[float] = None      # tiempo restante estimado (s), idem
    charge_percent: Optional[int] = None     # % mientras carga: de G HUB (validado) o estimado
    charge_estimated: bool = False           # True si charge_percent es la estimación por tiempo
    full_in_s: Optional[float] = None        # mientras carga: tiempo estimado hasta lleno (s)

    @property
    def raw_percent(self) -> Optional[int]:
        """% de esta lectura sola (G HUB o curva). None mientras carga."""
        if not self.headset_on:
            return None
        if self.full:
            return 100
        if self.charging:
            return None
        if self.ghub_percent is not None:
            return self.ghub_percent
        return voltage_to_percent(self.voltage_mv)

    @property
    def percent(self) -> Optional[int]:
        """% a mostrar: suavizado si está disponible. None mientras carga."""
        raw = self.raw_percent
        if raw is None or self.full:
            return raw
        return self.smoothed_percent if self.smoothed_percent is not None else raw

    @property
    def source(self) -> str:
        return "G HUB" if self.ghub_percent is not None else "estimado"

    @property
    def state_text(self) -> str:
        if not self.receiver:
            return "Receptor desconectado"
        if not self.headset_on:
            return "Headset apagado"
        if self.full:
            return "Carga completa"
        if self.charging:
            return "Cargando"
        return "En uso (batería)"


def _find_path() -> Optional[bytes]:
    for pid in PRODUCT_IDS:
        for d in hid.enumerate(VENDOR_ID, pid):
            if d["usage_page"] == HIDPP_USAGE_PAGE:
                return d["path"]
    return None


def _msg(feat_idx: int, func: int, params: bytes = b"") -> bytes:
    m = bytes([HIDPP_LONG, DEVICE_INDEX, feat_idx, ((func & 0x0F) << 4) | SW_ID]) + params
    return m + bytes(HIDPP_LONG_LEN - len(m))


def _parse_battery(r: bytes) -> Status:
    mv = (r[4] << 8) | r[5]
    flags = r[6]
    if mv == 0:
        return Status(receiver=True, headset_on=False, timestamp=time.time())
    return Status(receiver=True, headset_on=True, voltage_mv=mv,
                  charging=bool(flags & FLAG_CHARGING), full=bool(flags & FLAG_FULL),
                  raw_status=flags, timestamp=time.time())


class Monitor:
    ACTIVE_AFTER = 90.0     # s sin ver lecturas antes de preguntar nosotros
    QUERY_TIMEOUT = 3.0     # s sin respuesta a una consulta
    RETRY_AFTER = 5.0       # s hasta reintentar tras una consulta sin respuesta
    OFFLINE_POLL = 30.0     # s entre consultas mientras está apagado

    def __init__(self, on_status: Callable[[Status], None]) -> None:
        self.on_status = on_status
        self.refresh = threading.Event()
        self._dev: Optional[hid.device] = None
        self._idx = DEFAULT_BATTERY_INDEX
        self._last_seen = float("-inf")   # última respuesta de batería (de quien sea)
        self._last_query = float("-inf")
        self._pending: Optional[float] = None
        self._fails = 0                   # consultas seguidas sin respuesta
        # última consulta de batería hecha por G HUB (swId 0x0F). Al arrancar se supone abierto
        # (lo habitual) hasta que pase GHUB_ACTIVE_S sin verlo.
        self._ghub_seen = time.monotonic()

    GHUB_SW_ID = 0x0F
    GHUB_ACTIVE_S = 150.0   # G HUB pregunta cada ~60 s: sin verlo en este rato, no está abierto

    @property
    def ghub_active(self) -> bool:
        """¿Está G HUB abierto? (lo vemos consultar la batería). Sin G HUB el botón de mute
        silencia el micro dentro del headset y Windows no se entera (verificado 2026-12-01)."""
        return time.monotonic() - self._ghub_seen < self.GHUB_ACTIVE_S

    def _open(self) -> bool:
        if self._dev is not None:
            return True
        path = _find_path()
        if not path:
            return False
        dev = hid.device()
        dev.open_path(path)
        self._dev = dev
        return True

    def _close(self) -> None:
        if self._dev is not None:
            try:
                self._dev.close()
            except Exception:
                pass
        self._dev = None
        self._pending = None

    def _send_query(self) -> None:
        now = time.monotonic()
        self._last_query = now
        self._pending = now
        # Solo la misma consulta de batería que hace G HUB (índice fijo, verificado en
        # la tabla de features del G733). Nada de consultas a la feature raíz: G HUB
        # está atento a esas y no queremos confundirlo.
        self._dev.write(_msg(self._idx, 0))

    def _handle(self, r: bytes) -> None:
        if len(r) < 7 or r[0] != HIDPP_LONG or r[1] != DEVICE_INDEX:
            return
        func_sw = r[3]
        # getBatteryInfo (respuesta a G HUB, a nosotros, o evento): función 0, cualquier swId
        if r[2] == self._idx and (func_sw >> 4) == 0:
            self._last_seen = time.monotonic()
            if (func_sw & 0x0F) == self.GHUB_SW_ID:
                self._ghub_seen = self._last_seen
            self._pending = None
            self._fails = 0
            self.on_status(_parse_battery(r))
            return
        # error HID++ sobre la feature de batería o la raíz -> headset no disponible
        if r[2] == 0xFF and r[3] == self._idx and (r[4] >> 4) == 0:
            self._last_seen = time.monotonic()
            self._pending = None
            self._fails = 2
            self.on_status(Status(receiver=True, headset_on=False, timestamp=time.time()))

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                if not self._open():
                    self.on_status(Status(receiver=False, headset_on=False, timestamp=time.time()))
                    stop.wait(5)
                    continue
                r = self._dev.read(HIDPP_LONG_LEN, 500)
                if r:
                    self._handle(bytes(r))

                now = time.monotonic()
                if self._pending is not None and now - self._pending > self.QUERY_TIMEOUT:
                    # una consulta sin respuesta puede ser solo el receptor ocupado:
                    # reintentar pronto y declarar "apagado" solo tras fallar dos seguidas
                    self._pending = None
                    self._fails += 1
                    if self._fails >= 2:
                        self.on_status(Status(receiver=True, headset_on=False, timestamp=time.time()))
                    else:
                        self._last_query = now - self.ACTIVE_AFTER + self.RETRY_AFTER

                interval = self.OFFLINE_POLL if self._fails >= 2 else self.ACTIVE_AFTER
                idle = now - self._last_seen > interval and now - self._last_query > interval
                if self._pending is None and (self.refresh.is_set() or idle):
                    self.refresh.clear()
                    self._send_query()
            except (OSError, ValueError, IOError):
                self._close()
                stop.wait(2)
        self._close()


def read_once(timeout: float = 12.0) -> Status:
    """Una consulta activa; para la CLI."""
    result: list[Status] = []
    stop = threading.Event()

    def cb(s: Status) -> None:
        result.append(s)
        stop.set()

    t = threading.Thread(target=Monitor(cb).run, args=(stop,), daemon=True)
    t.start()
    t.join(timeout)
    stop.set()
    return result[0] if result else Status(receiver=_find_path() is not None, headset_on=False, timestamp=time.time())


def main() -> None:
    try:   # calibración aprendida de G HUB por la app de bandeja
        from g733battery.paths import CALIBRATION_FILE
        cal = json.loads(CALIBRATION_FILE.read_text("utf-8-sig"))
        LEARNED_POINTS.update({int(k): int(v) for k, v in cal.items()})
    except Exception:
        pass
    s = read_once()
    try:    # volumen y micrófono de Windows (device/audio.py)
        from g733battery.device import audio
        a = audio.read_once()
    except OSError:
        a = None
    if "--json" in sys.argv:
        extra = {"percent": s.percent, "state": s.state_text}
        if a is not None:
            extra |= {"volume": a.volume, "speaker_muted": a.speaker_muted, "mic_muted": a.mic_muted}
        print(json.dumps(asdict(s) | extra, ensure_ascii=False))
    else:
        print(f"Estado:   {s.state_text}")
        if s.headset_on:
            pct = f"{s.percent}% (estimado)" if s.percent is not None else "? (cargando, el voltaje no es fiable)"
            print(f"Batería:  {pct}  ({s.voltage_mv / 1000:.3f} V, flags=0x{s.raw_status:02x})")
        g = read_ghub_battery()
        if g:
            print(f"G HUB:    {g[1]}% a {g[0] / 1000:.3f} V  ({g[2].astimezone():%H:%M:%S})")
        if a is not None and (a.volume is not None or a.mic_muted is not None):
            vol = "—" if a.volume is None else ("silenciado" if a.speaker_muted else f"{a.volume} %")
            mic = "—" if a.mic_muted is None else ("silenciado" if a.mic_muted else "abierto")
            print(f"Audio:    volumen {vol} (Windows), micrófono {mic}")


if __name__ == "__main__":
    main()
