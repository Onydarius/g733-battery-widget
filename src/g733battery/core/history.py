"""
Análisis del historial (history.csv) para la ventana de gráficas.

El CSV solo registra cambios (estado o %), así que:
- un tramo de descarga = filas "En uso" seguidas, cortado por carga, apagado o un
  hueco de más de GAP_S sin filas (PC suspendida / app cerrada);
- el ritmo de cada tramo se calcula con la misma regresión que el estimador.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from g733battery.core.estimator import BatteryEstimator, fit_rate

GAP_S = 60 * 60                     # sin filas durante 1 h: se corta el tramo
MIN_SESSION_S = BatteryEstimator.LEARN_SPAN_S
MIN_SESSION_POINTS = 3
MIN_SESSION_DROP = 2                # puntos de % que tiene que bajar para contar
RATE_MIN, RATE_MAX = BatteryEstimator.RATE_MIN, BatteryEstimator.RATE_MAX

DISCHARGING, CHARGING, OFF = "descarga", "carga", "apagado"


@dataclass
class Row:
    t: float
    kind: str                       # DISCHARGING / CHARGING / OFF
    percent: Optional[int]
    voltage_mv: Optional[int]


@dataclass
class Session:
    start: float
    end: float
    start_pct: int
    end_pct: int
    rate: float                     # %/h

    @property
    def hours(self) -> float:
        return (self.end - self.start) / 3600


def _kind(state: str) -> str:
    s = state.lower()
    if "carg" in s:                 # "Cargando", "Carga completa"
        return CHARGING
    if "uso" in s:                  # "En uso (batería)"
        return DISCHARGING
    return OFF                      # "Headset apagado", "Receptor desconectado"


def load(path: Path) -> list[Row]:
    rows: list[Row] = []
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                try:
                    t = datetime.fromisoformat(r["fecha"]).timestamp()
                except (KeyError, ValueError):
                    continue
                pct = int(r["porcentaje"]) if (r.get("porcentaje") or "").strip().isdigit() else None
                mv = int(r["voltaje_mv"]) if (r.get("voltaje_mv") or "").strip().isdigit() else None
                rows.append(Row(t, _kind(r.get("estado", "")), pct, mv))
    except FileNotFoundError:
        pass
    rows.sort(key=lambda x: x.t)
    return rows


def discharge_runs(rows: list[Row]) -> list[list[Row]]:
    """Tramos de descarga continuos (para dibujar la línea y para las sesiones)."""
    runs: list[list[Row]] = []
    cur: list[Row] = []
    for r in rows:
        breaks = r.kind != DISCHARGING or r.percent is None or (cur and r.t - cur[-1].t > GAP_S)
        if breaks and cur:
            runs.append(cur)
            cur = []
        if r.kind == DISCHARGING and r.percent is not None:
            cur.append(r)
    if cur:
        runs.append(cur)
    return runs


def charging_spans(rows: list[Row], now: float) -> list[tuple[float, float]]:
    """Intervalos [inicio, fin) en que estuvo cargando."""
    # Sin cortes por huecos: mientras carga el % no cambia y no se registran filas
    # durante horas, así que un hueco largo es lo normal.
    spans: list[tuple[float, float]] = []
    start: Optional[float] = None
    for r in rows:
        if r.kind == CHARGING and start is None:
            start = r.t
        elif r.kind != CHARGING and start is not None:
            spans.append((start, r.t))
            start = None
    if start is not None:
        spans.append((start, now))
    return spans


def sessions(rows: list[Row]) -> list[Session]:
    out: list[Session] = []
    for run in discharge_runs(rows):
        if len(run) < MIN_SESSION_POINTS:
            continue
        span = run[-1].t - run[0].t
        drop = run[0].percent - run[-1].percent
        if span < MIN_SESSION_S or drop < MIN_SESSION_DROP:
            continue
        rate = fit_rate([(r.t, float(r.percent)) for r in run])
        if rate is None or not (RATE_MIN <= rate <= RATE_MAX):
            continue
        out.append(Session(run[0].t, run[-1].t, run[0].percent, run[-1].percent, rate))
    return out


@dataclass
class Summary:
    rate: Optional[float]           # %/h medio ponderado por duración
    full_runtime_h: Optional[float]  # autonomía de 100 % a 0 % a ese ritmo
    trend_pct: Optional[float]      # cambio del ritmo: 2.ª mitad vs 1.ª mitad (%)
    n_sessions: int


TREND_MIN_SESSIONS = 6


def summarize(ss: list[Session]) -> Summary:
    if not ss:
        return Summary(None, None, None, 0)
    total_h = sum(s.hours for s in ss)
    rate = sum(s.rate * s.hours for s in ss) / total_h
    trend = None
    if len(ss) >= TREND_MIN_SESSIONS:
        half = len(ss) // 2
        old = sum(s.rate for s in ss[:half]) / half
        new = sum(s.rate for s in ss[-half:]) / half
        trend = (new - old) / old * 100
    return Summary(rate, 100 / rate, trend, len(ss))
