import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from g733battery.device.audio import RESCAN_S, AudioState, AudioWatcher  # noqa: E402


class FakeEndpoints:
    def __init__(self, states, found=True):
        self.states = list(states)
        self.found = found
        self.closed = False

    def read(self):
        s = self.states.pop(0)
        if isinstance(s, Exception):
            raise s
        return s

    def close(self):
        self.closed = True


class AudioWatcherTests(unittest.TestCase):
    def test_reports_only_changes(self):
        seen = []
        eps = FakeEndpoints([AudioState(74, False, False), AudioState(74, False, False), AudioState(74, False, True)])
        w = AudioWatcher(seen.append, open_endpoints=lambda: eps)
        for t in range(3):
            w.poll(t)
        self.assertEqual(seen, [AudioState(74, False, False), AudioState(74, False, True)])

    def test_device_removed_resets_and_rescans_later(self):
        seen, opened = [], []
        first = FakeEndpoints([AudioState(50, False, False), OSError("quitado")])
        second = FakeEndpoints([AudioState(60, False, True)])

        def open_eps():
            opened.append(1)
            return first if len(opened) == 1 else second

        w = AudioWatcher(seen.append, open_endpoints=open_eps)
        w.poll(0)
        w.poll(1)                                   # falla la lectura: sin datos
        self.assertTrue(first.closed)
        self.assertEqual(seen[-1], AudioState())
        w.poll(2)                                   # aún no toca volver a buscar
        self.assertEqual(len(opened), 1)
        w.poll(1 + RESCAN_S)
        self.assertEqual(seen[-1], AudioState(60, False, True))

    def test_no_g733_endpoints(self):
        seen = []
        w = AudioWatcher(seen.append, open_endpoints=lambda: FakeEndpoints([], found=False))
        w.poll(0)
        self.assertEqual(seen, [AudioState()])


if __name__ == "__main__":
    unittest.main()
