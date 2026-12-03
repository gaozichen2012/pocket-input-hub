import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from mapper import Driver, Mapping, Sender, owner
from profiles import DEVICES, read_profile

DELI = read_profile(DEVICES / 'deli-ns100' / 'device.json')
UGREEN = read_profile(DEVICES / 'ugreen-lp878' / 'device.json')


class DeliTests(unittest.TestCase):
    def test_short_presses_repeat_and_orphan_release(self):
        events = []
        m = Mapping(DELI, events.append)
        for code, flag in [(0x49,2), (0x51,2), (0x0f,0), (0x1c,0)]:
            m.key(code,flag|1,0)
            m.key(code,flag,1); m.key(code,flag,1.1)
            m.key(code,flag|1,1.2); m.key(code,flag|1,1.3)
        self.assertEqual(events, ['up', 'down', 'tab', 'enter'])

    def test_left_ctrl_shift_win_driver_tap(self):
        down = DELI.buttons['down']
        self.assertEqual((down.via, down.text), ('driver', '左 Ctrl + 左 Shift + 左 Win'))
        driver = Driver.__new__(Driver)
        driver.ctx, driver.lib = 1, Mock()
        sequence = [(0x1d, 0), (0x2a, 0), (0x5b, 2), (0x5b, 3), (0x2a, 1), (0x1d, 1)]
        for count, cleanup in enumerate([[], [0x1d], [0x2a, 0x1d], [0x5b, 0x2a, 0x1d], [0x2a, 0x1d], [0x1d], []]):
            with self.subTest(count=count), patch.object(driver, 'forward') as release:
                driver.lib.interception_send.return_value = count
                if count == 6:
                    driver.tap(7, down.steps[0])
                else:
                    with self.assertRaises(RuntimeError):
                        driver.tap(7, down.steps[0])
                ctx, device, strokes, size = driver.lib.interception_send.call_args.args
                self.assertEqual((ctx, device, size), (1, 7, 6))
                self.assertEqual([(s.code, s.state) for s in strokes], sequence)
                self.assertEqual([(dev, s.code, s.state) for dev, s in
                                  (call.args for call in release.call_args_list)],
                                 [(7, code, 3 if code == 0x5b else 1) for code in cleanup])

    def test_long_macros_and_reset(self):
        events=[]; m=Mapping(DELI, events.append)
        for code,state in [(1,0),(1,1),(0x30,0),(0x30,1),
                           (0x38,0),(0x0f,0),(0x0f,1),(0x38,0),
                           (0x1c,0),(0x1c,1),(0x3e,0),(0x38,1),(0x3e,1),(0x0f,1)]:
            self.assertTrue(m.key(code,state,0))
        self.assertEqual(events,[])
        m.key(0x51,2,1); m.reset(); m.key(0x51,3,2)
        self.assertEqual(events,[])

    def test_device_states_are_independent(self):
        a=[]; b=[]
        u=Mapping(UGREEN, a.append); d=Mapping(DELI, b.append)
        d.key(0x38,0,0)
        u.key(0x49,2,1); u.key(0x49,3,2)
        self.assertEqual(a,['up']); self.assertEqual(b,[])
        profiles = [DELI, UGREEN]
        self.assertIs(owner(profiles, 'HID\\VID_45A8&PID_1701&MI_00'), DELI)
        self.assertIs(owner(profiles, 'HID\\VID_2B89&PID_0043&MI_02&COL01'), UGREEN)
        self.assertIsNone(owner(profiles, 'HID\\VID_45A8&PID_1701&MI_01'))
        self.assertIsNone(owner(profiles, 'ORDINARY_KEYBOARD'))

    def test_tab_enter_order_and_failure_cleanup(self):
        tab = DELI.buttons['tab']
        self.assertEqual(tab.text, 'Tab → Enter')
        s=Sender.__new__(Sender); s.user=Mock(); s.user.GetAsyncKeyState.return_value=0
        s.key=Mock(); s.release=Mock()
        with patch('mapper.time.sleep') as sleep:
            s.send(tab.steps)
        sleep.assert_called_once_with(.05)
        self.assertEqual([c.args for c in s.key.call_args_list],[(9,),(9,True),(13,),(13,True)])
        s.release.assert_called_once()
        s.key.side_effect=RuntimeError('send failed')
        with self.assertRaises(RuntimeError): s.send(tab.steps)
        self.assertEqual(s.release.call_count,2)

if __name__=='__main__': unittest.main()
