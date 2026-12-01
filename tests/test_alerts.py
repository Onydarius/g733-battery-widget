import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from g733battery.core.alerts import AlertConfig, LowBatteryAlerts, normalize_thresholds, parse_thresholds  # noqa: E402

MIN = 60.0


def run(alerts, seq, start=0.0, step=MIN):
    """seq: lista de % (o 'C' = cargando). Devuelve los mensajes emitidos con su índice."""
    out = []
    for i, p in enumerate(seq):
        msg = alerts.check(None if p == "C" else p, p == "C", start + i * step)
        if msg:
            out.append((i, msg))
    return out


class LowBatteryTests(unittest.TestCase):
    def test_each_threshold_fires_once(self):
        a = LowBatteryAlerts(AlertConfig(thresholds=[20, 10], repeat=False))
        msgs = run(a, [25, 21, 20, 20, 19, 15, 11, 10, 9, 8])
        self.assertEqual([i for i, _ in msgs], [2, 7])
        self.assertIn("20%", msgs[0][1])

    def test_starting_below_several_thresholds_fires_once(self):
        a = LowBatteryAlerts(AlertConfig(thresholds=[30, 20, 10], repeat=False))
        self.assertEqual(len(run(a, [8, 8, 7])), 1)

    def test_repeat_below(self):
        a = LowBatteryAlerts(AlertConfig(thresholds=[20, 10], repeat=True, repeat_below=10, repeat_minutes=10))
        msgs = run(a, [10] * 31)                          # 30 min a 10 %
        self.assertEqual([i for i, _ in msgs], [0, 10, 20, 30])
        self.assertIn("conecta el cable", msgs[1][1])

    def test_no_repeat_above_repeat_below(self):
        a = LowBatteryAlerts(AlertConfig(thresholds=[20], repeat=True, repeat_below=10, repeat_minutes=1))
        self.assertEqual(len(run(a, [18] * 20)), 1)

    def test_charging_rearms(self):
        a = LowBatteryAlerts(AlertConfig(thresholds=[20], repeat=False))
        msgs = run(a, [20, 19, "C", "C", 19, 18])
        self.assertEqual([i for i, _ in msgs], [0, 4])

    def test_rises_without_charge_rearm_with_hysteresis(self):
        a = LowBatteryAlerts(AlertConfig(thresholds=[20], repeat=False))
        msgs = run(a, [20, 22, 20, 30, 20])               # +2 no rearma, +10 sí
        self.assertEqual([i for i, _ in msgs], [0, 4])

    def test_disabled(self):
        a = LowBatteryAlerts(AlertConfig(low_enabled=False))
        self.assertEqual(run(a, [5, 4, 3]), [])
        self.assertFalse(a.low(5))

    def test_low_flag_for_widget(self):
        a = LowBatteryAlerts(AlertConfig(thresholds=[20, 10]))
        self.assertTrue(a.low(10))
        self.assertFalse(a.low(11))
        self.assertFalse(a.low(None))


class ConfigTests(unittest.TestCase):
    def test_parse_thresholds(self):
        self.assertEqual(parse_thresholds("20, 10"), [20, 10])
        self.assertEqual(parse_thresholds("5 30;15"), [30, 15, 5])
        self.assertEqual(parse_thresholds("10,10"), [10])
        self.assertEqual(parse_thresholds(""), [])
        self.assertIsNone(parse_thresholds("20, diez"))
        self.assertIsNone(parse_thresholds("0"))
        self.assertIsNone(parse_thresholds("100"))

    def test_from_dict_sanitizes(self):
        cfg = AlertConfig.from_dict({"thresholds": [10, "x", 150, 20], "repeat_minutes": 0,
                                     "repeat_below": 500, "desconocida": 1})
        self.assertEqual(cfg.thresholds, [20, 10])
        self.assertEqual(cfg.repeat_minutes, 1)
        self.assertEqual(cfg.repeat_below, 99)
        self.assertEqual(AlertConfig.from_dict(None).thresholds, [20, 10])
        self.assertEqual(AlertConfig.from_dict(cfg.to_dict()), cfg)

    def test_normalize(self):
        self.assertEqual(normalize_thresholds([5, 50, 5, 0]), [50, 5])


if __name__ == "__main__":
    unittest.main()
