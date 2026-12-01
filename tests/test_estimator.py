import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from g733battery.core.estimator import BatteryEstimator, format_remaining  # noqa: E402
from g733battery.device.g733 import Status  # noqa: E402

T0 = 1_800_000_000.0
MIN = 60.0


def reading(t: float, pct: int) -> Status:
    # ghub_percent fija el % crudo directamente, sin depender de la curva de voltaje
    return Status(receiver=True, headset_on=True, voltage_mv=3800, raw_status=0x01,
                  timestamp=t, ghub_percent=pct)


def charging(t: float) -> Status:
    return Status(receiver=True, headset_on=True, voltage_mv=4200, charging=True,
                  raw_status=0x03, timestamp=t)


def feed(est: BatteryEstimator, items) -> list[Status]:
    out = []
    for s in items:
        est.update(s)
        out.append(s)
    return out


class SmoothingTests(unittest.TestCase):
    def test_noise_never_goes_up_while_discharging(self):
        est = BatteryEstimator()
        seq = [36, 37, 36, 35, 36, 35, 34, 35, 34, 33]
        shown = [s.percent for s in feed(est, (reading(T0 + i * MIN, p) for i, p in enumerate(seq)))]
        after_cap = shown[2:]
        self.assertEqual(after_cap, sorted(after_cap, reverse=True), shown)
        self.assertLessEqual(max(shown), 37)

    def test_single_outlier_is_ignored(self):
        est = BatteryEstimator()
        seq = [32, 32, 32, 50, 32, 32]
        shown = [s.percent for s in feed(est, (reading(T0 + i * MIN, p) for i, p in enumerate(seq)))]
        self.assertNotIn(50, shown)
        self.assertEqual(shown[-1], 32)

    def test_real_charge_releases_the_cap(self):
        est = BatteryEstimator()
        feed(est, (reading(T0 + i * MIN, 30) for i in range(5)))
        feed(est, (charging(T0 + (5 + i) * MIN) for i in range(10)))   # 10 min cargando
        after = feed(est, (reading(T0 + (15 + i) * MIN, 60) for i in range(5)))
        self.assertEqual(after[-1].percent, 60)

    def test_short_charge_glitch_keeps_the_cap(self):
        est = BatteryEstimator()
        feed(est, (reading(T0 + i * MIN, 32) for i in range(5)))
        feed(est, [charging(T0 + 5 * MIN), charging(T0 + 5 * MIN + 3)])  # 3 s
        after = feed(est, [reading(T0 + 6 * MIN, 35), reading(T0 + 7 * MIN, 34)])
        self.assertEqual([s.percent for s in after], [32, 32])

    def test_level_jump_without_seeing_the_charge_is_released(self):
        # p. ej. se cargó en otra PC mientras estaba "apagado" para nosotros
        est = BatteryEstimator()
        feed(est, (reading(T0 + i * MIN, 20) for i in range(5)))
        after = feed(est, (reading(T0 + (60 + i) * MIN, 80) for i in range(4)))
        self.assertEqual(after[-1].percent, 80)

    def test_charging_shows_no_percent(self):
        est = BatteryEstimator()
        s = charging(T0)
        est.update(s)
        self.assertIsNone(s.percent)
        self.assertIsNone(s.remaining_s)


class RemainingTimeTests(unittest.TestCase):
    def test_linear_discharge_with_noise(self):
        rnd = random.Random(1)
        est = BatteryEstimator()
        # 60% -> 40% en 2 h (10 %/h), una lectura por minuto con ruido de ±1
        out = feed(est, (reading(T0 + i * MIN, round(60 - i / 6 + rnd.choice((-1, 0, 1))))
                         for i in range(121)))
        self.assertAlmostEqual(est.rate(), 10, delta=1.5)
        last = out[-1]
        self.assertAlmostEqual(last.remaining_s / 3600, last.percent / 10, delta=0.8)

    def test_default_rate_before_enough_data(self):
        est = BatteryEstimator()
        out = feed(est, (reading(T0 + i * MIN, 50) for i in range(10)))
        self.assertEqual(est.rate(), BatteryEstimator.DEFAULT_RATE)
        self.assertAlmostEqual(out[-1].remaining_s, 50 / BatteryEstimator.DEFAULT_RATE * 3600)

    def test_learned_rate_is_used_immediately_and_saved(self):
        saved = []
        est = BatteryEstimator(on_learn=saved.append)
        feed(est, (reading(T0 + i * MIN, round(80 - i / 12)) for i in range(61)))   # 5 %/h, 1 h
        est.update(charging(T0 + 62 * MIN))       # cierra el tramo -> aprende
        self.assertEqual(len(saved), 1)
        self.assertAlmostEqual(saved[0], 5, delta=1)

        est2 = BatteryEstimator(learned_rate=saved[0])
        s = reading(T0, 50)
        est2.update(s)
        self.assertAlmostEqual(s.remaining_s / 3600, 10, delta=2)

    def test_gap_splits_the_segment(self):
        est = BatteryEstimator()
        feed(est, (reading(T0 + i * MIN, 50) for i in range(30)))
        # 2 h sin lecturas (PC suspendida) y luego 10 puntos menos: no es 5 %/h reales
        feed(est, (reading(T0 + (150 + i) * MIN, 40) for i in range(5)))
        self.assertEqual(est.rate(), BatteryEstimator.DEFAULT_RATE)   # el salto no cuenta como ritmo

    def test_flat_or_rising_falls_back_to_default_rate(self):
        est = BatteryEstimator()
        feed(est, (reading(T0 + i * MIN, 50) for i in range(40)))
        self.assertEqual(est.rate(), BatteryEstimator.DEFAULT_RATE)

    def test_measured_rate_takes_over_from_default(self):
        est = BatteryEstimator()
        # 10 %/h durante 2 h: pasados 90 min manda lo medido
        feed(est, (reading(T0 + i * MIN, round(80 - i / 6)) for i in range(121)))
        self.assertAlmostEqual(est.rate(), 10, delta=1)


class FormatTests(unittest.TestCase):
    def test_format(self):
        self.assertEqual(format_remaining(None), "")
        self.assertEqual(format_remaining(44 * 60), "~45 min")
        self.assertEqual(format_remaining(3 * 3600 + 18 * 60), "~3 h 20 min")
        self.assertEqual(format_remaining(2 * 3600 + 2 * 60), "~2 h")
        self.assertEqual(format_remaining(14.4 * 3600), "~14 h")


if __name__ == "__main__":
    unittest.main()
