import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from g733battery.core import history  # noqa: E402

T0 = datetime(2026, 12, 1, 8, 0, 0)
USO, CARGA, OFF = "En uso (batería)", "Cargando", "Headset apagado"


def write_csv(rows) -> Path:
    """rows: (minutos desde T0, estado, porcentaje|None)."""
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8-sig", newline="")
    f.write("fecha,estado,porcentaje,voltaje_mv,flags\n")
    for m, state, pct in rows:
        t = (T0 + timedelta(minutes=m)).isoformat(timespec="seconds")
        f.write(f"{t},{state},{'' if pct is None else pct},3800,0x01\n")
    f.close()
    return Path(f.name)


def discharge(start_min, start_pct, rate_per_h, minutes, step_min=20):
    """Filas de una descarga lineal: un cambio cada step_min minutos."""
    return [(start_min + m, USO, round(start_pct - rate_per_h * m / 60))
            for m in range(0, minutes + 1, step_min)]


class HistoryTests(unittest.TestCase):
    def test_parses_states(self):
        rows = history.load(write_csv([(0, USO, 50), (5, CARGA, None), (9, OFF, None),
                                       (10, "Carga completa", None), (11, "Receptor desconectado", None)]))
        kinds = [r.kind for r in rows]
        self.assertEqual(kinds, [history.DISCHARGING, history.CHARGING, history.OFF,
                                 history.CHARGING, history.OFF])
        self.assertEqual(rows[0].percent, 50)
        self.assertIsNone(rows[1].percent)

    def test_missing_file_is_empty(self):
        self.assertEqual(history.load(Path("no-existe.csv")), [])

    def test_session_rate(self):
        rows = history.load(write_csv(discharge(0, 80, 6, 180)))
        ss = history.sessions(rows)
        self.assertEqual(len(ss), 1)
        self.assertAlmostEqual(ss[0].rate, 6, delta=0.5)
        self.assertEqual(ss[0].start_pct, 80)

    def test_charge_and_off_split_sessions(self):
        rows = (discharge(0, 80, 6, 120) + [(130, CARGA, None)]
                + discharge(200, 90, 4, 120) + [(330, OFF, None)]
                + discharge(400, 80, 5, 120))
        ss = history.sessions(history.load(write_csv(rows)))
        self.assertEqual(len(ss), 3)
        self.assertEqual([round(s.rate) for s in ss], [6, 4, 5])

    def test_long_gap_splits_session(self):
        rows = discharge(0, 80, 6, 60) + discharge(60 + 180, 74, 6, 60)
        runs = history.discharge_runs(history.load(write_csv(rows)))
        self.assertEqual(len(runs), 2)

    def test_short_or_flat_runs_are_not_sessions(self):
        rows = discharge(0, 80, 6, 20, step_min=5) + [(30, CARGA, None)] + [(40, USO, 50), (100, USO, 50), (160, USO, 49)]
        self.assertEqual(history.sessions(history.load(write_csv(rows))), [])

    def test_charging_spans(self):
        rows = history.load(write_csv([(0, USO, 30), (10, CARGA, None), (70, USO, 90), (80, CARGA, None)]))
        now = rows[-1].t + 600
        spans = history.charging_spans(rows, now)
        self.assertEqual(len(spans), 2)
        self.assertEqual(spans[0][1] - spans[0][0], 3600)
        self.assertEqual(spans[1][1], now)

    def test_long_charge_without_rows_is_one_span(self):
        # cargando 3 h sin filas intermedias (el % no cambia mientras carga)
        rows = history.load(write_csv([(0, CARGA, None), (180, USO, 95)]))
        spans = history.charging_spans(rows, rows[-1].t)
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0][1] - spans[0][0], 3 * 3600)

    def test_summary_and_trend(self):
        rows = []
        for i, rate in enumerate([4, 4, 4, 6, 6, 6]):          # el ritmo empeora un 50 %
            rows += discharge(i * 600, 90, rate, 240) + [(i * 600 + 300, CARGA, None)]
        s = history.summarize(history.sessions(history.load(write_csv(rows))))
        self.assertEqual(s.n_sessions, 6)
        self.assertAlmostEqual(s.rate, 5, delta=0.3)
        self.assertAlmostEqual(s.full_runtime_h, 20, delta=1.5)
        self.assertAlmostEqual(s.trend_pct, 50, delta=8)

    def test_no_trend_with_few_sessions(self):
        rows = discharge(0, 80, 6, 180)
        s = history.summarize(history.sessions(history.load(write_csv(rows))))
        self.assertIsNone(s.trend_pct)
        self.assertEqual(history.summarize([]).n_sessions, 0)


if __name__ == "__main__":
    unittest.main()
