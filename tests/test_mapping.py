import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mapper import Mapping
from profiles import DEVICES, read_profile

UGREEN = read_profile(DEVICES / 'ugreen-lp878' / 'device.json')


def test_recorded_sequences():
    events, feedback = [], []
    m = Mapping(UGREEN, events.append, lambda *args: feedback.append(args))
    m.key(0x0F, 0, 0); m.key(0x0F, 1, .01)
    assert events == ['top']
    events.clear()
    # Full top long press, including repeated complete Tab pairs and orphan ups.
    m.key(0x38, 0, 1)
    for n in range(5):
        m.key(0x0F, 0, 1.1+n); m.key(0x0F, 1, 1.2+n)
        m.key(0x38, 0, 1.3+n)
    m.key(0x38, 1, 7); m.key(0x0F, 1, 7.01)
    assert not events
    assert feedback == [('top', '长按', '无操作')]
    for code in (0x51, 0x51, 0x49):
        m.key(code, 2, 8); m.key(code, 2, 8.01); m.key(code, 3, 8.02)
    assert events == ['down', 'down', 'up']
    events.clear(); feedback.clear()
    # Upper long press: its Alt belongs to the same hold and is not reported as a top long press.
    for code,state in [(0x01,0),(0x01,1),(0x5B,2),(0x38,0),
                       (0x38,1),(0x5B,3),(0x3F,0),(0x3F,1)]:
        m.key(code,state,9)
    assert not events
    assert feedback == [('up', '长按', '无操作')]
    # Lower long press repeats B; one hold is reported once.
    for state in (0, 0, 0, 1):
        m.key(0x30, state, 20)
    assert not events
    assert feedback[1:] == [('down', '长按', '无操作')]
    m.key(0x0F,0,30);m.key(0x0F,1,30.01)
    assert events == ['top']
    print('PASS: Esc short press; long press suppressed; Enter/toggle preserved')


class MappingTests(unittest.TestCase):
    def test_recorded_sequences(self):
        test_recorded_sequences()

    def test_every_stroke_of_a_blocking_device_is_consumed(self):
        m = Mapping(UGREEN, lambda button: None)
        for code, state in [(0x0F, 0), (0x38, 0), (0x38, 1), (0x1E, 0), (0x1E, 1), (0x49, 2), (0x49, 3)]:
            self.assertTrue(m.key(code, state, 0))

if __name__ == "__main__":
    unittest.main()
