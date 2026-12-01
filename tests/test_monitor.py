import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from g733battery.device.g733 import Monitor  # noqa: E402


def battery_report(sw_id: int, mv: int = 4100, flags: int = 0x01) -> bytes:
    """Respuesta getBatteryInfo (feature 8, función 0) con el swId de quien preguntó."""
    return bytes([0x11, 0xFF, 8, sw_id, mv >> 8, mv & 0xFF, flags]) + bytes(13)


class GHubDetectionTests(unittest.TestCase):
    def setUp(self):
        self.seen = []
        self.m = Monitor(self.seen.append)
        self.m._ghub_seen = float("-inf")          # como si G HUB llevara rato sin aparecer

    def test_ghub_query_marks_it_active(self):
        self.assertFalse(self.m.ghub_active)
        self.m._handle(battery_report(0x0F))
        self.assertTrue(self.m.ghub_active)
        self.assertEqual(self.seen[-1].voltage_mv, 4100)

    def test_our_queries_and_headset_events_do_not(self):
        self.m._handle(battery_report(0x0A))         # nosotros
        self.m._handle(battery_report(0x00))         # evento del headset
        self.assertFalse(self.m.ghub_active)
        self.assertEqual(len(self.seen), 2)          # pero la batería sí se lee

    def test_assumed_active_at_start(self):
        self.assertTrue(Monitor(lambda s: None).ghub_active)


if __name__ == "__main__":
    unittest.main()
