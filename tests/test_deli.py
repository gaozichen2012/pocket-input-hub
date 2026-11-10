import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from lp878_mapper import Mapping, Sender, device_family

class DeliTests(unittest.TestCase):
    def test_short_presses_repeat_and_orphan_release(self):
        events = []
        m = Mapping(events.append, family='deli')
        for code, flag in [(0x49,2), (0x51,2), (0x0f,0), (0x1c,0)]:
            m.key(code,flag|1,0)
            m.key(code,flag,1); m.key(code,flag,1.1)
            m.key(code,flag|1,1.2); m.key(code,flag|1,1.3)
        self.assertEqual(events, ['ESC','TOGGLE','TAB_ENTER','ENTER'])

    def test_long_macros_and_reset(self):
        events=[]; m=Mapping(events.append,family='deli')
        for code,state in [(1,0),(1,1),(0x30,0),(0x30,1),
                           (0x38,0),(0x0f,0),(0x0f,1),(0x38,0),
                           (0x1c,0),(0x1c,1),(0x3e,0),(0x38,1),(0x3e,1),(0x0f,1)]:
            m.key(code,state,0)
        self.assertEqual(events,[])
        m.key(0x51,2,1); m.reset('disconnect'); m.key(0x51,3,2)
        self.assertEqual(events,['RESET disconnect'])

    def test_device_states_are_independent(self):
        a=[]; b=[]
        u=Mapping(a.append); d=Mapping(b.append,family='deli')
        d.key(0x38,0,0)
        u.key(0x49,2,1); u.key(0x49,3,2)
        self.assertEqual(a,['ENTER']); self.assertEqual(b,[])
        self.assertEqual(device_family('HID\\VID_45A8&PID_1701&MI_00'),'deli')
        self.assertIsNone(device_family('HID\\VID_45A8&PID_1701&MI_01'))
        self.assertIsNone(device_family('ORDINARY_KEYBOARD'))

    def test_tab_enter_order_and_failure_cleanup(self):
        s=Sender.__new__(Sender); s.user=Mock(); s.user.GetAsyncKeyState.return_value=0
        s.key=Mock(); s.release=Mock()
        with patch('lp878_mapper.time.sleep'):
            s.send('TAB_ENTER')
        self.assertEqual([c.args for c in s.key.call_args_list],[(9,),(9,True),(13,),(13,True)])
        s.release.assert_called_once()
        s.key.side_effect=RuntimeError('send failed')
        with self.assertRaises(RuntimeError): s.send('TAB_ENTER')
        self.assertEqual(s.release.call_count,2)

if __name__=='__main__': unittest.main()
