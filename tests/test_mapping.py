import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lp878_mapper import Mapping

def test_recorded_sequences():
    events = []
    m = Mapping(events.append)
    m.key(0x0F, 0, 0); m.key(0x0F, 1, .01)
    assert events == ['ESC']
    events.clear()
    # Full top long press, including repeated complete Tab pairs and orphan ups.
    m.key(0x38, 0, 1)
    for n in range(5):
        m.key(0x0F, 0, 1.1+n); m.key(0x0F, 1, 1.2+n)
        m.key(0x38, 0, 1.3+n)
    m.key(0x38, 1, 7); m.key(0x0F, 1, 7.01)
    assert not events
    for code in (0x51, 0x51, 0x49):
        m.key(code, 2, 8); m.key(code, 2, 8.01); m.key(code, 3, 8.02)
    assert events == ['TOGGLE', 'TOGGLE', 'ENTER']
    events.clear()
    for code,state in [(0x01,0),(0x01,1),(0x5B,2),(0x38,0),
                       (0x38,1),(0x5B,3),(0x3F,0),(0x3F,1),(0x30,0),(0x30,1)]:
        m.key(code,state,9)
    assert not events
    m.key(0x0F,0,10);m.key(0x0F,1,10.01)
    assert events == ['ESC']
    print('PASS: Esc short press; long press suppressed; Enter/toggle preserved')


class MappingTests(unittest.TestCase):
    def test_recorded_sequences(self):
        test_recorded_sequences()

if __name__ == "__main__":
    unittest.main()
