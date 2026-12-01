"""
Suavizado del porcentaje y estimación del tiempo restante.

El voltaje del G733 varía unos mV según el volumen, las luces, etc., y el % salta
(36 -> 37 -> 36 -> 35). Aquí:

1. Suavizado: mediana de las últimas lecturas (descarta valores sueltos raros) y,
   mientras no carga, el % mostrado nunca sube. Solo se "libera" tras una carga real
   (>= REAL_CHARGE_S) o si todas las lecturas recientes están claramente por encima
   (p. ej. se cargó en otra PC).
2. Tiempo restante: regresión lineal del % frente al tiempo en el tramo de descarga
   actual, mezclada con el ritmo medio aprendido de tramos anteriores (se guarda).

Sin dependencias de hardware: se puede probar con lecturas sintéticas.
"""
from __future__ import annotations

from collections import deque
from statistics import median
from typing import Callable, Optional

from g733battery.device.g733 import Status


class BatteryEstimator:
    MEDIAN_N = 5                  # lecturas para la mediana
    MEDIAN_MAX_AGE_S = 15 * 60    # ...y no más viejas que esto
    MIN_FOR_CAP = 3               # lecturas antes de aplicar "nunca sube"
    RELEASE_MARGIN = 5            # puntos: todas las recientes por encima -> liberar
    REAL_CHARGE_S = 5 * 60        # una carga más corta no cambia el nivel de forma apreciable
    GAP_S = 15 * 60               # hueco entre lecturas que corta el tramo de descarga
    MIN_SPAN_S = 20 * 60          # tramo mínimo para estimar el ritmo
    MIN_POINTS = 5
    FULL_WEIGHT_SPAN_S = 90 * 60  # a partir de aquí manda la regresión del tramo actual
    REG_WINDOW_S = 3 * 3600       # solo las últimas 3 h del tramo
    LEARN_SPAN_S = 30 * 60        # tramo mínimo para actualizar el ritmo aprendido
    RATE_MIN, RATE_MAX = 0.5, 40.0  # %/h plausibles
    DEFAULT_RATE = 5.0            # %/h (~20 h) hasta aprender el real; Logitech: hasta 29 h sin luces

    def __init__(self, learned_rate: Optional[float] = None,
                 on_learn: Optional[Callable[[float], None]] = None) -> None:
        self.learned_rate = learned_rate      # %/h, de sesiones anteriores
        self.on_learn = on_learn
        self._recent: deque[tuple[float, int]] = deque()
        self._segment: list[tuple[float, float]] = []
        self._cap: Optional[int] = None
        self._charge_start: Optional[float] = None

    # ------------------------------------------------------------ API --
    def update(self, s: Status) -> None:
        """Rellena s.smoothed_percent y s.remaining_s (modifica s)."""
        t = s.timestamp
        if not s.headset_on:
            self._end_segment()
            return
        if s.charging or s.full:
            if self._charge_start is None:
                self._charge_start = t
            self._end_segment()
            return

        if self._charge_start is not None:   # acaba de terminar una carga
            if t - self._charge_start >= self.REAL_CHARGE_S:
                self._reset_level()
            self._charge_start = None

        raw = s.raw_percent
        if raw is None:
            return
        if self._segment and t - self._segment[-1][0] > self.GAP_S:
            self._end_segment()

        self._recent.append((t, raw))
        while len(self._recent) > self.MEDIAN_N or t - self._recent[0][0] > self.MEDIAN_MAX_AGE_S:
            self._recent.popleft()
        values = [p for _, p in self._recent]
        med = round(median(values))

        if self._cap is not None and len(values) >= self.MIN_FOR_CAP \
                and min(values) > self._cap + self.RELEASE_MARGIN:
            self._cap = None                  # subió de verdad (cargado en otro sitio)
        if self._cap is None or med < self._cap:
            if self._cap is not None or len(values) >= self.MIN_FOR_CAP:
                self._cap = med
        shown = med if self._cap is None else min(self._cap, med)
        s.smoothed_percent = shown

        self._segment.append((t, float(med)))
        self._segment = [p for p in self._segment if t - p[0] <= self.REG_WINDOW_S]
        rate = self.rate()
        if rate:
            s.remaining_s = shown / rate * 3600

    def rate(self) -> Optional[float]:
        """Ritmo de descarga en %/h (o None si aún no se sabe)."""
        base = self.learned_rate or self.DEFAULT_RATE
        reg, span = self._regression()
        if reg is None:
            return base
        w = min(1.0, span / self.FULL_WEIGHT_SPAN_S)
        return w * reg + (1 - w) * base

    @property
    def using_default(self) -> bool:
        """True si el ritmo es el inicial (nada aprendido ni medido aún)."""
        return self.learned_rate is None and self._regression()[0] is None

    def close(self) -> None:
        """Llamar al salir: guarda el ritmo del tramo actual si es suficiente."""
        self._end_segment()

    # -------------------------------------------------------- interno --
    def _reset_level(self) -> None:
        self._recent.clear()
        self._cap = None
        self._end_segment()

    def _regression(self) -> tuple[Optional[float], float]:
        pts = self._segment
        if len(pts) < self.MIN_POINTS:
            return None, 0.0
        span = pts[-1][0] - pts[0][0]
        if span < self.MIN_SPAN_S:
            return None, span
        rate = fit_rate(pts)
        if rate is None or not (self.RATE_MIN <= rate <= self.RATE_MAX):
            return None, span
        return rate, span

    def _end_segment(self) -> None:
        reg, span = self._regression()
        if reg is not None and span >= self.LEARN_SPAN_S:
            self.learned_rate = reg if self.learned_rate is None else 0.5 * self.learned_rate + 0.5 * reg
            if self.on_learn:
                self.on_learn(self.learned_rate)
        self._segment = []


def fit_rate(points: list[tuple[float, float]]) -> Optional[float]:
    """Ritmo de descarga (%/h, positivo si baja) por mínimos cuadrados sobre (timestamp, %)."""
    if len(points) < 2:
        return None
    t0 = points[0][0]
    xs = [(t - t0) / 3600 for t, _ in points]
    ys = [p for _, p in points]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    return -sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


class ChargeEstimator:
    """% aproximado mientras carga: nivel al conectar + tiempo × ritmo de carga aprendido.

    Ni el headset (da el voltaje del cargador) ni G HUB (guarda un 86 % fijo con 8 V)
    dicen el nivel real durante la carga. Como toda batería de litio, carga rápido hasta
    ~80 % (`KNEE`) y luego va frenando, así que hay dos ritmos: `rate` hasta `KNEE` y
    `tail_rate` por encima. Se aprenden de cada carga: nivel al conectar, duración y
    nivel medido al desconectar (cuando el voltaje ya se asentó) o, si llega a lleno,
    el momento en que el headset avisa (flags 0x07).
    """
    DEFAULT_RATE = 40.0          # %/h; medido el 2026-12-01: 32 % -> ~54 % en ~30 min
    DEFAULT_TAIL_RATE = 11.0     # %/h; medido el 2026-12-01: 82 % -> lleno en 100 min
    KNEE = 80                    # % a partir del cual la carga va más lenta
    MIN_LEARN_S = 10 * 60        # cargas (o tramos) más cortos no enseñan nada fiable
    MAX_SHOWN = 99               # 100 solo cuando el headset lo diga
    RATE_MIN, RATE_MAX = 3.0, 150.0

    def __init__(self, rate: Optional[float] = None, tail_rate: Optional[float] = None,
                 on_learn: Optional[Callable[[float, float], None]] = None) -> None:
        self.rate = rate or self.DEFAULT_RATE
        self.tail_rate = tail_rate or self.DEFAULT_TAIL_RATE
        self.on_learn = on_learn
        self._t0: Optional[float] = None
        self._level0: Optional[int] = None
        self._pending: Optional[tuple[float, int]] = None   # (horas cargando, nivel inicial) por aprender

    @property
    def charging(self) -> bool:
        return self._t0 is not None

    def start(self, t: float, level: Optional[int]) -> bool:
        """Empieza una carga (si no había una en curso). Devuelve True si es nueva."""
        if self._t0 is None:
            self._t0, self._level0 = t, level
            self._pending = None
            return True
        return False

    def resume(self, t0: float, level0: Optional[int]) -> None:
        """Retomar una carga en curso guardada (la app se reinició mientras cargaba)."""
        self._t0, self._level0 = t0, level0

    @property
    def started(self) -> Optional[tuple[float, Optional[int]]]:
        return None if self._t0 is None else (self._t0, self._level0)

    def estimate(self, t: float) -> Optional[int]:
        if self._t0 is None or self._level0 is None:
            return None
        return min(self.MAX_SHOWN, round(self._level_after(self._level0, (t - self._t0) / 3600)))

    def time_to_full(self, t: float, level: Optional[int] = None) -> Optional[float]:
        """Segundos estimados hasta lleno. `level`: % actual si se conoce (G HUB); si no,
        el estimado. None si no se sabe o ya debería estar lleno."""
        if self._t0 is None:
            return None
        if level is None:
            if self._level0 is None:
                return None
            level = self._level_after(self._level0, (t - self._t0) / 3600)
        if level >= 100:
            return None
        hours = 0.0
        if level < self.KNEE:
            hours += (self.KNEE - level) / self.rate
            level = self.KNEE
        return (hours + (100 - level) / self.tail_rate) * 3600

    def _level_after(self, level0: float, hours: float) -> float:
        """Nivel tras `hours` cargando desde `level0`: tramo rápido hasta KNEE y lento después."""
        if level0 < self.KNEE:
            to_knee = (self.KNEE - level0) / self.rate
            if hours <= to_knee:
                return level0 + self.rate * hours
            level0, hours = self.KNEE, hours - to_knee
        return level0 + self.tail_rate * hours

    def stop(self, t: float) -> None:
        if self._t0 is not None and self._level0 is not None and t - self._t0 >= self.MIN_LEARN_S:
            self._pending = ((t - self._t0) / 3600, self._level0)
        self._t0 = self._level0 = None

    def full(self, t: float) -> None:
        """El headset dice que ya está lleno: sabemos exactamente cuánto tardó en llegar a 100."""
        if self._t0 is not None and self._level0 is not None:
            self._learn_from(self._level0, 100, (t - self._t0) / 3600)
        self._t0 = self._level0 = None
        self._pending = None

    def learn(self, level_after: int) -> None:
        """Llamar con el primer nivel fiable tras desconectar (ya suavizado y asentado)."""
        if self._pending is None:
            return
        hours, level0 = self._pending
        self._pending = None
        if level_after >= 98:
            return              # llegó a lleno sin que el headset avisara: no sabemos cuándo
        self._learn_from(level0, level_after, hours)

    def _learn_from(self, level0: int, level1: int, hours: float) -> None:
        """Ajustar el ritmo del tramo que cubre la carga de `level0` a `level1` en `hours`."""
        if level1 <= level0 or hours * 3600 < self.MIN_LEARN_S:
            return              # dato raro o carga demasiado corta
        if level1 <= self.KNEE:                         # todo en el tramo rápido
            self.rate = self._blend(self.rate, (level1 - level0) / hours)
        elif level0 >= self.KNEE:                       # todo en el tramo lento
            self.tail_rate = self._blend(self.tail_rate, (level1 - level0) / hours)
        else:
            # cruza KNEE: el tramo rápido se da por bueno y lo que sobra es el lento
            tail_hours = hours - (self.KNEE - level0) / self.rate
            if tail_hours * 3600 < self.MIN_LEARN_S:
                return
            self.tail_rate = self._blend(self.tail_rate, (level1 - self.KNEE) / tail_hours)
        if self.on_learn:
            self.on_learn(self.rate, self.tail_rate)

    def _blend(self, old: float, measured: float) -> float:
        if self.RATE_MIN <= measured <= self.RATE_MAX:
            return 0.5 * old + 0.5 * measured
        return old

    def cancel(self) -> None:
        """Headset apagado o receptor fuera: esta carga ya no sirve para aprender."""
        self._t0 = self._level0 = None
        self._pending = None

    @property
    def waiting_to_learn(self) -> bool:
        return self._pending is not None


CHARGE_FIRST_MAX_JUMP = 25   # 1.er % de carga: como mucho el nivel antes de conectar + esto
CHARGE_MAX_JUMP = 15         # después, como mucho +15 entre lecturas (G HUB lee cada ~60 s)
CHARGE_MAX_DROP = 3


def plausible_charge_percent(pct: int, prev: Optional[int], before: Optional[int]) -> bool:
    """¿Es creíble el % de G HUB durante la carga?

    prev: último % de carga aceptado (None al empezar la carga).
    before: nivel antes de conectar el cable (None si no se sabe).
    Rechaza el 86 % fijo que G HUB a veces muestra al conectar.
    """
    if not 0 <= pct <= 100:
        return False
    if prev is None:
        return before is None or before - 5 <= pct <= before + CHARGE_FIRST_MAX_JUMP
    return prev - CHARGE_MAX_DROP <= pct <= prev + CHARGE_MAX_JUMP


def format_remaining(seconds: Optional[float]) -> str:
    """'~45 min', '~3 h 20 min', '~14 h' o '' si no se sabe."""
    if seconds is None:
        return ""
    mins = int(seconds // 60)
    if mins < 60:
        return f"~{max(5, round(mins / 5) * 5)} min"
    h, m = divmod(round(mins / 10) * 10, 60)
    if h >= 10 or m == 0:
        return f"~{round(seconds / 3600)} h"
    return f"~{h} h {m} min"
