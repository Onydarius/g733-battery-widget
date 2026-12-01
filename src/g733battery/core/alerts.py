"""
Alertas de batería baja configurables (lógica pura, sin UI).

Configuración en settings.json, clave "alerts":
    low_enabled      avisos de batería baja
    thresholds       umbrales en %, p. ej. [20, 10]
    repeat           repetir el aviso por debajo de repeat_below
    repeat_below     % a partir del cual se repite
    repeat_minutes   cada cuántos minutos
    sound            sonido del sistema con cada aviso de batería baja
    highlight        resaltar el widget en rojo
    events           avisos de encendido/apagado, cargador, carga completa/cortada
    mic_osd          aviso grande en pantalla al silenciar / activar el micrófono
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional

HYSTERESIS = 3          # puntos por encima de un umbral para "rearmarlo" sin pasar por el cargador


@dataclass
class AlertConfig:
    low_enabled: bool = True
    thresholds: list[int] = field(default_factory=lambda: [20, 10])
    repeat: bool = True
    repeat_below: int = 10
    repeat_minutes: int = 10
    sound: bool = True
    highlight: bool = True
    events: bool = True
    mic_osd: bool = True

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> "AlertConfig":
        cfg = cls()
        for k, v in (d or {}).items():
            if hasattr(cfg, k):
                setattr(cfg, k, v)
        cfg.thresholds = normalize_thresholds(cfg.thresholds) or [20, 10]
        cfg.repeat_below = min(max(int(cfg.repeat_below), 1), 99)
        cfg.repeat_minutes = min(max(int(cfg.repeat_minutes), 1), 240)
        return cfg

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_thresholds(values) -> list[int]:
    """Enteros 1..99, sin repetir, de mayor a menor."""
    out = set()
    for v in values or []:
        try:
            n = int(v)
        except (TypeError, ValueError):
            continue
        if 1 <= n <= 99:
            out.add(n)
    return sorted(out, reverse=True)


def parse_thresholds(text: str) -> Optional[list[int]]:
    """'20, 10 5' -> [20, 10, 5]. None si hay algo que no es un número válido."""
    parts = [p for p in text.replace(";", ",").replace(" ", ",").split(",") if p.strip()]
    if not parts:
        return []
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    if any(not 1 <= n <= 99 for n in nums):
        return None
    return normalize_thresholds(nums)


class LowBatteryAlerts:
    """Decide cuándo avisar de batería baja. Llamar a check() con cada lectura."""

    def __init__(self, cfg: AlertConfig) -> None:
        self.cfg = cfg
        self._fired: set[int] = set()
        self._last_alert_t: Optional[float] = None

    def reset(self) -> None:
        self._fired.clear()
        self._last_alert_t = None

    def low(self, percent: Optional[int]) -> bool:
        """¿Está por debajo del umbral más bajo? (para el borde rojo del widget)"""
        return (self.cfg.low_enabled and percent is not None and bool(self.cfg.thresholds)
                and percent <= min(self.cfg.thresholds))

    def check(self, percent: Optional[int], charging: bool, t: float) -> Optional[str]:
        """Mensaje a mostrar ahora, o None."""
        if charging:
            self.reset()
            return None
        if percent is None or not self.cfg.low_enabled:
            return None
        # rearmar umbrales si el nivel subió claramente (p. ej. cargado en otra PC)
        self._fired = {th for th in self._fired if percent <= th + HYSTERESIS}

        crossed = [th for th in self.cfg.thresholds if percent <= th and th not in self._fired]
        if crossed:
            self._fired.update(th for th in self.cfg.thresholds if percent <= th)
            self._last_alert_t = t
            return f"Batería baja: {percent}%"

        if (self.cfg.repeat and percent <= self.cfg.repeat_below and self._last_alert_t is not None
                and t - self._last_alert_t >= self.cfg.repeat_minutes * 60):
            self._last_alert_t = t
            return f"Batería baja: {percent}% — conecta el cable"
        return None
