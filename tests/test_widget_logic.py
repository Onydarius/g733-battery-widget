import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from g733battery.core.estimator import ChargeEstimator, plausible_charge_percent  # noqa: E402

H = 3600.0


class ChargeEstimatorTests(unittest.TestCase):
    def test_estimate_grows_with_time_and_caps_at_99(self):
        ce = ChargeEstimator(rate=40)
        self.assertTrue(ce.start(0, 32))
        self.assertFalse(ce.start(60, 32))                 # ya en curso: no reinicia
        self.assertEqual(ce.estimate(0), 32)
        self.assertEqual(ce.estimate(0.5 * H), 52)
        self.assertEqual(ce.estimate(5 * H), 99)

    def test_unknown_start_level_gives_no_estimate(self):
        ce = ChargeEstimator()
        ce.start(0, None)
        self.assertIsNone(ce.estimate(H))

    def test_learns_rate_from_a_real_charge(self):
        learned = []
        ce = ChargeEstimator(rate=40, on_learn=learned.append)
        ce.start(0, 30)
        ce.stop(1 * H)
        self.assertTrue(ce.waiting_to_learn)
        ce.learn(90)                                        # 60 %/h medido
        self.assertEqual(learned, [50.0])                   # media con el anterior
        self.assertFalse(ce.waiting_to_learn)

    def test_short_glitch_or_full_charge_does_not_teach(self):
        ce = ChargeEstimator(rate=40)
        ce.start(0, 32)
        ce.stop(3)                                          # corte de 3 s
        self.assertFalse(ce.waiting_to_learn)
        ce.start(10, 32)
        ce.stop(10 + 3 * H)
        ce.learn(100)                                       # llegó a lleno: no sabemos cuándo
        self.assertEqual(ce.rate, 40)

    def test_resume_after_restart(self):
        ce = ChargeEstimator(rate=40)
        ce.resume(0, 50)
        self.assertEqual(ce.estimate(0.25 * H), 60)
        ce.cancel()
        self.assertIsNone(ce.estimate(H))
from g733battery.ui.winutil import MOD_ALT, MOD_CONTROL, MOD_SHIFT, format_hotkey, parse_hotkey  # noqa: E402


class ChargePercentTests(unittest.TestCase):
    def test_rejects_the_bogus_86_after_plugging_in_at_32(self):
        self.assertFalse(plausible_charge_percent(86, prev=None, before=32))

    def test_accepts_a_plausible_first_value(self):
        self.assertTrue(plausible_charge_percent(35, prev=None, before=32))
        self.assertTrue(plausible_charge_percent(50, prev=None, before=None))

    def test_progress_while_charging(self):
        self.assertTrue(plausible_charge_percent(40, prev=35, before=32))
        self.assertTrue(plausible_charge_percent(34, prev=35, before=32))   # ruido pequeño
        self.assertFalse(plausible_charge_percent(86, prev=40, before=32))  # salto
        self.assertFalse(plausible_charge_percent(30, prev=40, before=32))  # baja cargando

    def test_out_of_range(self):
        self.assertFalse(plausible_charge_percent(120, prev=None, before=None))


class HotkeyTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_hotkey("ctrl+alt+b"), (MOD_CONTROL | MOD_ALT, ord("B")))
        self.assertEqual(parse_hotkey("Ctrl + Shift + F9"), (MOD_CONTROL | MOD_SHIFT, 0x78))
        self.assertEqual(parse_hotkey("alt+1"), (MOD_ALT, ord("1")))

    def test_invalid(self):
        for bad in ("b", "ctrl+", "hyper+b", "ctrl+alt+enter", "ctrl+f25"):
            self.assertIsNone(parse_hotkey(bad), bad)

    def test_format(self):
        self.assertEqual(format_hotkey("ctrl+alt+b"), "Ctrl+Alt+B")


if __name__ == "__main__":
    unittest.main()
