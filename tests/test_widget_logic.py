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

    def test_slows_down_above_the_knee(self):
        ce = ChargeEstimator(rate=40, tail_rate=10)
        ce.start(0, 60)
        self.assertEqual(ce.estimate(0.5 * H), 80)          # 20 puntos a 40 %/h
        self.assertEqual(ce.estimate(1.5 * H), 90)          # y luego 10 %/h
        ce.cancel()
        ce.start(0, 85)                                     # ya conectado por encima
        self.assertEqual(ce.estimate(1 * H), 95)

    def test_time_to_full(self):
        ce = ChargeEstimator(rate=40, tail_rate=10)
        self.assertIsNone(ce.time_to_full(0))                # no está cargando
        ce.start(0, 60)
        self.assertAlmostEqual(ce.time_to_full(0), 2.5 * H)  # 0.5 h hasta 80 + 2 h hasta 100
        self.assertAlmostEqual(ce.time_to_full(1.5 * H), 1 * H)
        self.assertAlmostEqual(ce.time_to_full(0, level=90), 1 * H)   # con el % de G HUB
        self.assertIsNone(ce.time_to_full(3 * H))            # ya debería estar lleno

    def test_learns_rate_from_a_real_charge(self):
        learned = []
        ce = ChargeEstimator(rate=40, tail_rate=10, on_learn=lambda r, t: learned.append((r, t)))
        ce.start(0, 30)
        ce.stop(1 * H)
        self.assertTrue(ce.waiting_to_learn)
        ce.learn(80)                                        # 50 %/h medido
        self.assertEqual(learned, [(45.0, 10)])             # media con el anterior
        self.assertFalse(ce.waiting_to_learn)

    def test_learns_tail_rate_when_headset_reports_full(self):
        learned = []
        ce = ChargeEstimator(rate=40, tail_rate=20, on_learn=lambda r, t: learned.append((r, t)))
        ce.start(0, 82)
        ce.full(100 * 60)                                   # 82 -> lleno en 100 min ≈ 10.8 %/h
        self.assertFalse(ce.charging)
        self.assertEqual(ce.rate, 40)
        self.assertAlmostEqual(ce.tail_rate, (20 + 18 / (100 / 60)) / 2)
        self.assertEqual(len(learned), 1)

    def test_full_charge_crossing_the_knee_learns_the_tail(self):
        ce = ChargeEstimator(rate=40, tail_rate=20)
        ce.start(0, 40)                                     # 1 h hasta 80 % y 2 h más hasta lleno
        ce.full(3 * H)
        self.assertEqual(ce.rate, 40)
        self.assertEqual(ce.tail_rate, 15)                  # medido 10 %/h, media con 20

    def test_short_glitch_or_unknown_full_does_not_teach(self):
        ce = ChargeEstimator(rate=40, tail_rate=10)
        ce.start(0, 32)
        ce.stop(3)                                          # corte de 3 s
        self.assertFalse(ce.waiting_to_learn)
        ce.start(10, 32)
        ce.stop(10 + 3 * H)
        ce.learn(100)                                       # llegó a lleno sin aviso: no sabemos cuándo
        self.assertEqual((ce.rate, ce.tail_rate), (40, 10))
        ce.start(0, 70)
        ce.full(5 * 60)                                     # "lleno" a los 5 min: no es creíble
        self.assertEqual((ce.rate, ce.tail_rate), (40, 10))

    def test_resume_after_restart(self):
        ce = ChargeEstimator(rate=40)
        ce.resume(0, 50)
        self.assertEqual(ce.estimate(0.25 * H), 60)
        ce.cancel()
        self.assertIsNone(ce.estimate(H))
from g733battery.ui.winutil import (MOD_ALT, MOD_CONTROL, MOD_SHIFT, GlobalHotkey,  # noqa: E402
                                    combo_from_keys, format_hotkey, parse_hotkey)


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
    def test_combo_from_tk_keys(self):
        self.assertEqual(combo_from_keys({"alt", "ctrl"}, "b"), "ctrl+alt+b")      # orden fijo
        self.assertEqual(combo_from_keys({"shift", "ctrl"}, "F9"), "ctrl+shift+f9")
        self.assertEqual(combo_from_keys({"win"}, "7"), "win+7")
        self.assertIsNone(combo_from_keys(set(), "b"))                             # sin modificador
        self.assertIsNone(combo_from_keys({"ctrl"}, "Control_L"))                  # solo modificadores
        self.assertIsNone(combo_from_keys({"ctrl"}, "space"))                      # tecla no admitida

    def test_release_and_register_again(self):
        # combinación rara para no chocar con nada; registrar, soltar y volver a registrar
        text = "ctrl+alt+shift+f23"
        first = GlobalHotkey(text, lambda: None)
        first.start()
        self.assertTrue(first.wait_ready())
        first.stop()
        self.assertFalse(first.is_alive())
        second = GlobalHotkey(text, lambda: None)
        second.start()
        self.assertTrue(second.wait_ready())
        second.stop()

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
