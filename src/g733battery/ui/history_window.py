"""
Ventana "Historial": nivel de batería en el tiempo, ritmo de descarga por sesión y
tendencia (desgaste). Todo sale de history.csv (ver history.py).

Diseño: tema oscuro como el widget; paleta validada (series #338ced, carga #e76624
sobre #191919). Un filtro de rango arriba que afecta a todo; tooltip con cruz en la
línea y por columna en las barras; pestaña "Tabla" con los mismos datos.
"""
from __future__ import annotations

import os
import time
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import ttk
from typing import Callable, Optional

from g733battery.core import history
from g733battery.core.estimator import format_remaining

# --- paleta (oscuro) -------------------------------------------------------
SURFACE = "#191919"
PAGE = "#0b0b0b"
INK = "#efefef"
INK2 = "#9c9c9c"
GRID = "#303030"
AXIS = "#474747"
SERIES = "#338ced"          # nivel / ritmo
SERIES_HOVER = "#519ced"
CHARGE = "#e76624"          # periodos de carga (como franja suave)
FONT = "Segoe UI"

RANGES = [("24 h", 24 * 3600), ("7 días", 7 * 86400), ("30 días", 30 * 86400), ("Todo", None)]


def blend(fg: str, bg: str, alpha: float) -> str:
    """Color fg con opacidad alpha sobre bg (Tk no tiene transparencia en el canvas)."""
    f = [int(fg[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(bg[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(b[i] + (f[i] - b[i]) * alpha):02x}" for i in range(3))


CHARGE_WASH = blend(CHARGE, SURFACE, 0.16)
SERIES_WASH = blend(SERIES, SURFACE, 0.10)


def fmt_hours(h: Optional[float]) -> str:
    return format_remaining(h * 3600) if h is not None else "—"


def time_ticks(t0: float, t1: float, max_ticks: int = 8) -> tuple[list[float], str]:
    """Marcas de tiempo "redondas" en hora local y su formato strftime."""
    span = t1 - t0
    steps = [3600, 2 * 3600, 3 * 3600, 6 * 3600, 12 * 3600, 86400, 2 * 86400, 5 * 86400, 7 * 86400, 14 * 86400]
    step = next((s for s in steps if span / s <= max_ticks), steps[-1])
    start = datetime.fromtimestamp(t0).replace(hour=0, minute=0, second=0, microsecond=0)
    ticks, t = [], start
    while t.timestamp() <= t1:
        if t.timestamp() >= t0:
            ticks.append(t.timestamp())
        t += timedelta(seconds=step)
    return ticks, ("%H:%M" if step < 86400 else "%d/%m")


class Chart:
    """Utilidades comunes a las dos gráficas: márgenes, escalas, ejes y tooltip."""
    LEFT, RIGHT, TOP, BOTTOM = 44, 56, 12, 26

    def __init__(self, parent: tk.Widget, height: int) -> None:
        self.c = tk.Canvas(parent, bg=SURFACE, height=height, highlightthickness=0, bd=0)
        self.t0 = self.t1 = 0.0
        self.y_max = 100.0

    @property
    def w(self) -> int:
        return max(self.c.winfo_width(), 200)

    @property
    def h(self) -> int:
        return max(self.c.winfo_height(), 80)

    def x(self, t: float) -> float:
        return self.LEFT + (t - self.t0) / max(self.t1 - self.t0, 1) * (self.w - self.LEFT - self.RIGHT)

    def y(self, v: float) -> float:
        return self.h - self.BOTTOM - v / self.y_max * (self.h - self.TOP - self.BOTTOM)

    def axes(self, y_ticks: list[float], y_fmt: Callable[[float], str]) -> None:
        c = self.c
        for v in y_ticks:
            yy = self.y(v)
            c.create_line(self.LEFT, yy, self.w - self.RIGHT, yy, fill=GRID if v else AXIS)
            c.create_text(self.LEFT - 8, yy, text=y_fmt(v), anchor="e", fill=INK2, font=(FONT, 8))
        ticks, fmt = time_ticks(self.t0, self.t1)
        for t in ticks:
            c.create_text(self.x(t), self.h - self.BOTTOM + 6, text=datetime.fromtimestamp(t).strftime(fmt),
                          anchor="n", fill=INK2, font=(FONT, 8))

    def empty(self, msg: str) -> None:
        self.c.create_text(self.w / 2, self.h / 2, text=msg, fill=INK2, font=(FONT, 10))

    def tooltip(self, x: float, y: float, value: str, lines: list[str]) -> None:
        c = self.c
        c.delete("tip")
        items = [c.create_text(0, 0, text=value, anchor="nw", fill=INK, font=(FONT + " Semibold", 10), tags="tip")]
        for ln in lines:
            items.append(c.create_text(0, 0, text=ln, anchor="nw", fill=INK2, font=(FONT, 8), tags="tip"))
        pad, gap, yy, wmax = 8, 2, 0.0, 0.0
        for it in items:          # apilar y medir
            c.coords(it, 0, yy)
            x0, y0, x1, y1 = c.bbox(it)
            yy += (y1 - y0) + gap
            wmax = max(wmax, x1 - x0)
        tw, th = wmax + 2 * pad, yy - gap + 2 * pad
        tx = x + 12 if x + 12 + tw < self.w else x - 12 - tw
        ty = min(max(y - th / 2, 2), self.h - th - 2)
        for it in items:
            cx, cy = c.coords(it)
            c.coords(it, tx + pad + cx, ty + pad + cy)
        bg = c.create_rectangle(tx, ty, tx + tw, ty + th, fill="#242424", outline=AXIS, tags="tip")
        c.tag_lower(bg, items[0])


class LevelChart(Chart):
    """Nivel de batería (%) en el tiempo, con los periodos de carga sombreados."""

    def __init__(self, parent: tk.Widget) -> None:
        super().__init__(parent, 230)
        self.points: list[history.Row] = []
        self.spans: list[tuple[float, float]] = []
        self.c.bind("<Motion>", self._hover)
        self.c.bind("<Leave>", lambda _e: self.c.delete("hover", "tip"))

    def draw(self, rows: list[history.Row], t0: float, t1: float, now: float) -> None:
        c = self.c
        c.delete("all")
        self.t0, self.t1, self.y_max = t0, t1, 100
        self.spans = [(max(a, t0), min(b, t1)) for a, b in history.charging_spans(rows, now) if b > t0 and a < t1]
        for a, b in self.spans:
            c.create_rectangle(self.x(a), self.TOP, self.x(b), self.y(0), fill=CHARGE_WASH, outline="")
        self.axes([0, 25, 50, 75, 100], lambda v: f"{v:.0f} %")

        runs = [[r for r in run if t0 <= r.t <= t1] for run in history.discharge_runs(rows)]
        runs = [r for r in runs if r]
        self.points = [p for run in runs for p in run]
        if not self.points:
            self.empty("Sin lecturas de batería en este periodo")
            return
        for run in runs:
            xy = [v for p in run for v in (self.x(p.t), self.y(p.percent))]
            if len(run) == 1:
                xx, yy = xy
                c.create_oval(xx - 2, yy - 2, xx + 2, yy + 2, fill=SERIES, outline="")
            else:
                c.create_line(*xy, fill=SERIES, width=2, capstyle="round", joinstyle="round")
        last = self.points[-1]
        lx, ly = self.x(last.t), self.y(last.percent)
        c.create_oval(lx - 6, ly - 6, lx + 6, ly + 6, fill=SURFACE, outline="")      # anillo de superficie
        c.create_oval(lx - 4, ly - 4, lx + 4, ly + 4, fill=SERIES, outline="")
        c.create_text(lx + 9, ly, text=f"{last.percent} %", anchor="w", fill=INK, font=(FONT + " Semibold", 9))

    def _hover(self, e: tk.Event) -> None:
        c = self.c
        c.delete("hover", "tip")
        if not self.points or not (self.LEFT <= e.x <= self.w - self.RIGHT):
            return
        p = min(self.points, key=lambda r: abs(self.x(r.t) - e.x))
        t = self.t0 + (e.x - self.LEFT) / (self.w - self.LEFT - self.RIGHT) * (self.t1 - self.t0)
        in_charge = next(((a, b) for a, b in self.spans if a <= t <= b), None)
        if in_charge and abs(self.x(p.t) - e.x) > 12:
            a, b = in_charge
            c.create_line(e.x, self.TOP, e.x, self.y(0), fill=AXIS, tags="hover")
            self.tooltip(e.x, e.y, "Cargando", [
                f"{datetime.fromtimestamp(a):%d/%m %H:%M} – {datetime.fromtimestamp(b):%H:%M}",
                f"duración {fmt_hours((b - a) / 3600).lstrip('~')}"])
            return
        px, py = self.x(p.t), self.y(p.percent)
        c.create_line(px, self.TOP, px, self.y(0), fill=AXIS, tags="hover")
        c.create_oval(px - 6, py - 6, px + 6, py + 6, fill=SURFACE, outline="", tags="hover")
        c.create_oval(px - 4, py - 4, px + 4, py + 4, fill=SERIES, outline="", tags="hover")
        volts = f" · {p.voltage_mv / 1000:.2f} V" if p.voltage_mv else ""
        self.tooltip(px, py, f"{p.percent} %", [f"{datetime.fromtimestamp(p.t):%d/%m %H:%M}{volts}"])


class RateChart(Chart):
    """Ritmo de descarga (%/h) de cada sesión, como columnas en la misma escala de tiempo."""
    MAX_W = 24
    TOP = 24        # sitio para la unidad "%/h" encima del eje

    def __init__(self, parent: tk.Widget) -> None:
        super().__init__(parent, 150)
        self.bars: list[tuple[tuple[float, float, float, float], history.Session]] = []
        self.c.bind("<Motion>", self._hover)
        self.c.bind("<Leave>", lambda _e: (self.c.delete("tip"), self._paint_bars()))
        self._hovered: Optional[int] = None

    def draw(self, ss: list[history.Session], t0: float, t1: float) -> None:
        c = self.c
        c.delete("all")
        self.t0, self.t1 = t0, t1
        ss = [s for s in ss if t0 <= (s.start + s.end) / 2 <= t1]
        top = max([s.rate for s in ss] + [4])
        step = next(v for v in (1, 2, 5, 10, 20, 50) if top / v <= 4)
        self.y_max = step * -(-top // step)
        self.axes([i * step for i in range(int(self.y_max // step) + 1)], lambda v: f"{v:.0f}")
        c.create_text(self.LEFT - 8, self.TOP - 10, text="%/h", anchor="se", fill=INK2, font=(FONT, 8))
        self.bars = []
        if not ss:
            self.empty("Aún no hay sesiones de descarga completas (≥ 30 min) en este periodo")
            return
        mids = sorted(self.x((s.start + s.end) / 2) for s in ss)
        min_gap = min([b - a for a, b in zip(mids, mids[1:])] + [self.MAX_W + 2])
        bw = max(3.0, min(self.MAX_W, min_gap - 2))          # 2 px de superficie entre columnas
        for s in ss:
            mx = self.x((s.start + s.end) / 2)
            self.bars.append(((mx - bw / 2, self.y(s.rate), mx + bw / 2, self.y(0)), s))
        self._paint_bars()

    def _paint_bars(self, hovered: Optional[int] = None) -> None:
        c = self.c
        c.delete("bar")
        for i, ((x0, y0, x1, y1), _s) in enumerate(self.bars):
            color = SERIES_HOVER if i == hovered else SERIES
            r = min(4, (x1 - x0) / 2, max(y1 - y0, 0))
            # 4 px redondeado en el extremo de datos, cuadrado en la base
            c.create_rectangle(x0, y0 + r, x1, y1, fill=color, outline="", tags="bar")
            c.create_rectangle(x0 + r, y0, x1 - r, y0 + r, fill=color, outline="", tags="bar")
            if r > 0:
                c.create_oval(x0, y0, x0 + 2 * r, y0 + 2 * r, fill=color, outline="", tags="bar")
                c.create_oval(x1 - 2 * r, y0, x1, y0 + 2 * r, fill=color, outline="", tags="bar")
        c.tag_raise("tip")

    def _hover(self, e: tk.Event) -> None:
        c = self.c
        c.delete("tip")
        hit = None
        for i, ((x0, _y0, x1, _y1), s) in enumerate(self.bars):
            pad = max(0.0, (24 - (x1 - x0)) / 2)               # área de acierto >= 24 px
            if x0 - pad <= e.x <= x1 + pad and self.TOP <= e.y <= self.h - self.BOTTOM:
                hit = i
                break
        self._paint_bars(hit)
        if hit is None:
            return
        (x0, y0, x1, _), s = self.bars[hit]
        self.tooltip((x0 + x1) / 2, y0, f"{s.rate:.1f} %/h", [
            f"{datetime.fromtimestamp(s.start):%d/%m %H:%M} · {fmt_hours(s.hours).lstrip('~')}",
            f"{s.start_pct} % → {s.end_pct} %"])


class HistoryWindow:
    def __init__(self, root: tk.Tk, history_file: Path, settings: dict) -> None:
        self.file = history_file
        self.settings = settings
        self.range_idx = settings.get("history_range", 1)
        self.view = "charts"
        self.win = tk.Toplevel(root, bg=PAGE)
        self.win.title("G733 — Historial de batería")
        self.win.geometry("880x660")
        self.win.minsize(640, 520)
        self._style()
        self._build()
        self.win.after(50, self.refresh)
        self._job = self.win.after(60_000, self._auto)

    # --- construcción
    def _style(self) -> None:
        st = ttk.Style(self.win)
        st.theme_use("clam")
        st.configure("H.Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=INK,
                     rowheight=22, borderwidth=0, font=(FONT, 9))
        st.configure("H.Treeview.Heading", background="#242424", foreground=INK2, relief="flat", font=(FONT, 9))
        st.map("H.Treeview", background=[("selected", "#2a3a50")])
        st.map("H.Treeview.Heading", background=[("active", "#2a2a2a")])

    def _button(self, parent: tk.Widget, text: str, cmd: Callable[[], None]) -> tk.Label:
        b = tk.Label(parent, text=text, bg=PAGE, fg=INK2, font=(FONT, 9), padx=10, pady=4, cursor="hand2")
        b.bind("<Button-1>", lambda _e: cmd())
        return b

    def _build(self) -> None:
        w = self.win
        bar = tk.Frame(w, bg=PAGE)
        bar.pack(fill="x", padx=16, pady=(14, 6))
        self.range_btns = []
        for i, (label, _) in enumerate(RANGES):          # filtro de rango: una fila, arriba, afecta a todo
            b = self._button(bar, label, lambda i=i: self._set_range(i))
            b.pack(side="left", padx=(0, 4))
            self.range_btns.append(b)
        self._button(bar, "Abrir CSV", self._open_csv).pack(side="right")
        self.view_btns = {}
        for key, label in (("table", "Tabla"), ("charts", "Gráficas")):
            b = self._button(bar, label, lambda k=key: self._set_view(k))
            b.pack(side="right", padx=(0, 4))
            self.view_btns[key] = b

        tiles = tk.Frame(w, bg=PAGE)
        tiles.pack(fill="x", padx=16, pady=6)
        self.tiles = []
        for col in range(3):
            f = tk.Frame(tiles, bg=SURFACE, padx=14, pady=10)
            f.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 8, 0))
            tiles.columnconfigure(col, weight=1, uniform="t")
            lab = tk.Label(f, bg=SURFACE, fg=INK2, font=(FONT, 9), anchor="w")
            val = tk.Label(f, bg=SURFACE, fg=INK, font=(FONT + " Semibold", 20), anchor="w")
            sub = tk.Label(f, bg=SURFACE, fg=INK2, font=(FONT, 8), anchor="w", justify="left", wraplength=240)
            for x in (lab, val, sub):
                x.pack(fill="x")
            self.tiles.append((lab, val, sub))

        self.body = tk.Frame(w, bg=PAGE)
        self.body.pack(fill="both", expand=True, padx=16, pady=(6, 16))

        # gráficas
        # grid: si falta espacio encoge la gráfica de nivel (peso 1), nunca el eje x de la de ritmo
        self.charts = tk.Frame(self.body, bg=PAGE)
        self.charts.columnconfigure(0, weight=1)
        self._card_title(self.charts, "Nivel de batería", legend=True).grid(row=0, column=0, sticky="ew")
        self.level = LevelChart(self.charts)
        self.level.c.grid(row=1, column=0, sticky="nsew")
        self.charts.rowconfigure(1, weight=1, minsize=140)
        self._card_title(self.charts, "Ritmo de descarga por sesión", legend=False).grid(
            row=2, column=0, sticky="ew", pady=(12, 0))
        self.rate = RateChart(self.charts)
        self.rate.c.grid(row=3, column=0, sticky="ew")
        self.charts.rowconfigure(3, minsize=150)
        # redibujar cuando cambia el tamaño real de cada canvas (no el del contenedor)
        self.level.c.bind("<Configure>", lambda _e: self._redraw_charts())
        self.rate.c.bind("<Configure>", lambda _e: self._redraw_charts())

        # tabla (la misma información sin depender del hover)
        self.table = tk.Frame(self.body, bg=PAGE)
        tk.Label(self.table, text="Sesiones de descarga", bg=PAGE, fg=INK, font=(FONT + " Semibold", 10),
                 anchor="w").pack(fill="x", pady=(0, 4))
        self.t_sessions = self._tree(self.table, [("inicio", "Inicio", 130), ("dur", "Duración", 90),
                                                  ("de", "De", 60), ("a", "A", 60), ("ritmo", "Ritmo (%/h)", 90)], 7)
        tk.Label(self.table, text="Lecturas (cambios registrados)", bg=PAGE, fg=INK,
                 font=(FONT + " Semibold", 10), anchor="w").pack(fill="x", pady=(12, 4))
        self.t_rows = self._tree(self.table, [("fecha", "Fecha", 130), ("estado", "Estado", 140),
                                              ("pct", "Batería", 70), ("mv", "Voltaje", 80)], 10)
        self._set_view(self.view, redraw=False)
        self._mark_range()

    def _card_title(self, parent: tk.Widget, text: str, legend: bool) -> tk.Frame:
        f = tk.Frame(parent, bg=SURFACE, padx=12, pady=8)
        tk.Label(f, text=text, bg=SURFACE, fg=INK, font=(FONT + " Semibold", 10)).pack(side="left")
        if legend:   # 2 elementos (línea + franja): leyenda siempre visible
            for color, label, kind in ((CHARGE_WASH, "Cargando", "rect"), (SERIES, "Nivel", "line")):
                tk.Label(f, text=label, bg=SURFACE, fg=INK2, font=(FONT, 8)).pack(side="right", padx=(4, 12))
                k = tk.Canvas(f, width=16, height=10, bg=SURFACE, highlightthickness=0)
                if kind == "line":
                    k.create_line(1, 5, 15, 5, fill=color, width=2, capstyle="round")
                else:
                    k.create_rectangle(1, 0, 15, 10, fill=color, outline="")
                k.pack(side="right")
        return f

    def _tree(self, parent: tk.Widget, cols: list[tuple[str, str, int]], height: int) -> ttk.Treeview:
        frame = tk.Frame(parent, bg=PAGE)
        frame.pack(fill="both", expand=True)
        t = ttk.Treeview(frame, columns=[c[0] for c in cols], show="headings", height=height, style="H.Treeview")
        for key, title, width in cols:
            t.heading(key, text=title, anchor="w")
            t.column(key, width=width, anchor="w")
        sb = ttk.Scrollbar(frame, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        return t

    # --- acciones
    def _set_range(self, i: int) -> None:
        self.range_idx = i
        self.settings["history_range"] = i
        self._mark_range()
        self.refresh()

    def _mark_range(self) -> None:
        for i, b in enumerate(self.range_btns):
            sel = i == self.range_idx
            b.config(fg=INK if sel else INK2, bg=SURFACE if sel else PAGE,
                     font=(FONT + (" Semibold" if sel else ""), 9))

    def _set_view(self, key: str, redraw: bool = True) -> None:
        self.view = key
        for k, b in self.view_btns.items():
            b.config(fg=INK if k == key else INK2, bg=SURFACE if k == key else PAGE)
        (self.table if key == "charts" else self.charts).pack_forget()
        (self.charts if key == "charts" else self.table).pack(fill="both", expand=True)
        if redraw:
            self.refresh()

    def _open_csv(self) -> None:
        if self.file.exists():
            os.startfile(self.file)

    def _auto(self) -> None:
        self.refresh()
        self._job = self.win.after(60_000, self._auto)

    def show(self) -> None:
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()
        self.refresh()

    def alive(self) -> bool:
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    # --- datos
    def refresh(self) -> None:
        now = time.time()
        self.rows = history.load(self.file)
        span = RANGES[self.range_idx][1]
        if span is None:
            t0 = self.rows[0].t if self.rows else now - 86400
        else:
            t0 = now - span
        self.t0, self.t1, self.now = t0, now, now
        all_sessions = history.sessions(self.rows)
        self.sessions = [s for s in all_sessions if s.end >= t0]
        self._fill_tiles(history.summarize(self.sessions))
        if self.view == "charts":
            self._redraw_charts()
        else:
            self._fill_tables()

    def _redraw_charts(self) -> None:
        if not hasattr(self, "rows") or self.view != "charts":
            return
        self.level.draw(self.rows, self.t0, self.t1, self.now)
        self.rate.draw(self.sessions, self.t0, self.t1)

    def _fill_tiles(self, s: history.Summary) -> None:
        (l1, v1, d1), (l2, v2, d2), (l3, v3, d3) = self.tiles
        l1.config(text="Autonomía con carga completa")
        l2.config(text="Ritmo de descarga")
        l3.config(text="Tendencia del ritmo")
        if s.rate is None:
            v1.config(text="—")
            d1.config(text="Hace falta al menos una sesión de 30 min sin cargar")
            v2.config(text="—")
            d2.config(text="Sin sesiones en este periodo")
        else:
            v1.config(text=fmt_hours(s.full_runtime_h))
            d1.config(text="de 100 % a 0 % al ritmo medio del periodo")
            v2.config(text=f"{s.rate:.1f} %/h")
            d2.config(text=f"media de {s.n_sessions} {'sesión' if s.n_sessions == 1 else 'sesiones'}")
        if s.trend_pct is None:
            v3.config(text="—")
            d3.config(text=f"Necesita {history.TREND_MIN_SESSIONS} sesiones en el periodo (hay {s.n_sessions})")
        else:
            arrow = "▲" if s.trend_pct > 0 else "▼"
            v3.config(text=f"{arrow} {abs(s.trend_pct):.0f} %")
            d3.config(text=("se descarga más rápido" if s.trend_pct > 0 else "se descarga más lento")
                      + " que al principio del periodo. Depende también del volumen y las luces.")

    def _fill_tables(self) -> None:
        for t in (self.t_sessions, self.t_rows):
            t.delete(*t.get_children())
        for s in reversed(self.sessions):
            self.t_sessions.insert("", "end", values=(
                f"{datetime.fromtimestamp(s.start):%d/%m/%Y %H:%M}", fmt_hours(s.hours).lstrip("~"),
                f"{s.start_pct} %", f"{s.end_pct} %", f"{s.rate:.1f}"))
        names = {history.DISCHARGING: "En uso (batería)", history.CHARGING: "Cargando", history.OFF: "Apagado / sin receptor"}
        for r in reversed([r for r in self.rows if r.t >= self.t0]):
            self.t_rows.insert("", "end", values=(
                f"{datetime.fromtimestamp(r.t):%d/%m/%Y %H:%M}", names[r.kind],
                "" if r.percent is None else f"{r.percent} %",
                "" if r.voltage_mv is None else f"{r.voltage_mv / 1000:.3f} V"))
