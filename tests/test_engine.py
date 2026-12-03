import logging
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import mapper
from profiles import load_profiles

# Engine attaches the runtime/mapper.log handler only when none exists; keep test events out of it.
logging.getLogger('pocket-input-hub').addHandler(logging.NullHandler())

PROFILES = load_profiles()
DELI, DJI, UGREEN = PROFILES
DELI_ID = 'HID\\VID_45A8&PID_1701&MI_00'


class EngineTests(unittest.TestCase):
    def test_test_mode_and_pause_never_send(self):
        events = []
        engine = mapper.Engine(events.append, live=False, profiles=PROFILES)
        engine.sender = Mock()
        engine.action(UGREEN, 'top')
        engine.testing.clear()
        engine.paused.set()
        engine.action(UGREEN, 'up')
        engine.sender.send.assert_not_called()
        self.assertEqual([(e['device'], e['button'], e['action']) for e in events],
                         [('ugreen-lp878', 'top', 'Esc'), ('ugreen-lp878', 'up', 'Enter')])
        engine.paused.clear()
        engine.sender.send.return_value = '快捷键已发送'
        engine.action(UGREEN, 'down')
        # The verified WeChat toggle: generic Shift, Ctrl, Win, pressed in this order.
        engine.sender.send.assert_called_once_with(((0x10, 0x11, 0x5B),))
        self.assertEqual(events[-1]['action'], 'Shift + Ctrl + Win')

    def test_reset_discards_half_press(self):
        events = []
        mapping = mapper.Mapping(UGREEN, events.append)
        mapping.key(0x49, 2, 0)
        mapping.reset()
        mapping.key(0x49, 3, 1)
        self.assertEqual(events, [])

    def test_only_enabled_devices_are_looked_for(self):
        settings = {}
        engine = mapper.Engine(lambda event: None, profiles=PROFILES, settings=settings)
        # Defaults: Deli and Mic Mini on, the LP878 off.
        self.assertEqual(engine.enabled('keyboard'), [DELI])
        self.assertIs(engine.dji(), DJI)
        driver = mapper.Driver.__new__(mapper.Driver)
        ids = {3: DELI_ID, 5: 'HID\\VID_2B89&PID_0043&MI_00', 6: 'ACPI\\PNP0303'}
        with patch.object(driver, 'identity', side_effect=lambda i: ids.get(i, '')):
            self.assertEqual(driver.discover(engine.enabled('keyboard')), {3: DELI_ID})
            # The panel changes the shared settings in place; the engine sees it on its next check.
            settings['ugreen-lp878'] = {'enabled': True}
            settings['deli-ns100'] = {'enabled': False}
            settings['dji-mic-mini'] = {'enabled': False}
            self.assertEqual(driver.discover(engine.enabled('keyboard')), {5: ids[5]})
        self.assertIsNone(engine.dji())

    def test_disconnect_reconnect_rediscovers_interfaces_and_cleans_up(self):
        events = []
        engine = mapper.Engine(events.append, live=False, profiles=PROFILES)
        first, second = Mock(), Mock()
        first.discover.return_value = {8: DELI_ID}
        second.discover.return_value = {4: DELI_ID}
        first.read.return_value = second.read.return_value = None
        clock = iter(range(100))
        def notify(event):
            events.append(event)
            if len([e for e in events if e.get('state') == 'testing']) == 2:
                engine.stop.set()
        engine.notify = notify
        with patch.object(mapper, 'receiver_present', side_effect=[True, False, True]) as present, \
             patch.object(mapper, 'Driver', side_effect=[first, second]), \
             patch.object(mapper, 'Sender') as sender, \
             patch.object(mapper.time, 'monotonic', side_effect=lambda: next(clock)), \
             patch.object(mapper.C, 'get_last_error', return_value=0):
            engine.run()
        present.assert_called_with([DELI])
        first.discover.assert_called_with([DELI])
        first.filter.assert_called_once_with({8: DELI_ID})
        second.filter.assert_called_once_with({4: DELI_ID})
        first.close.assert_called_once()
        second.close.assert_called_once()
        sender.return_value.release.assert_called_once()
        self.assertEqual([e['devices'] for e in events if e.get('state') == 'testing'], [('deli-ns100',)] * 2)
        self.assertEqual(events[-1]['kind'], 'stopped')

    def test_reused_device_slot_is_forwarded_not_mapped(self):
        events = []
        engine = mapper.Engine(events.append, live=False, profiles=PROFILES)
        driver = Mock()
        driver.discover.return_value = {8: DELI_ID}
        driver.read.return_value = (8, mapper.Stroke(0x49, 3, 0))
        driver.identity.return_value = 'ORDINARY_KEYBOARD'
        driver.forward.side_effect = lambda *_: engine.stop.set()
        with patch.object(mapper, 'receiver_present', return_value=True), \
             patch.object(mapper, 'Driver', return_value=driver), \
             patch.object(mapper, 'Sender'), \
             patch.object(mapper.C, 'get_last_error', return_value=0):
            engine.run()
        driver.forward.assert_called_once()
        driver.close.assert_called_once()
        self.assertFalse(any(e['kind'] == 'action' for e in events))

    def test_strokes_reach_the_owning_device_and_blocked_ones_go_nowhere(self):
        events = []
        engine = mapper.Engine(events.append, live=False, profiles=PROFILES)
        driver = Mock()
        driver.discover.return_value = {8: DELI_ID}
        driver.identity.return_value = DELI_ID
        # Deli's own Esc macro (blocked), then a short press of its upper button.
        strokes = iter([(8, mapper.Stroke(0x01, 0, 0)), (8, mapper.Stroke(0x01, 1, 0)),
                        (8, mapper.Stroke(0x49, 2, 0)), (8, mapper.Stroke(0x49, 3, 0))])
        def read():
            item = next(strokes, None)
            if item is None:
                engine.stop.set()
            return item
        driver.read.side_effect = read
        with patch.object(mapper, 'receiver_present', return_value=True), \
             patch.object(mapper, 'Driver', return_value=driver), \
             patch.object(mapper, 'Sender'), \
             patch.object(mapper.C, 'get_last_error', return_value=0):
            engine.run()
        driver.forward.assert_not_called()
        self.assertEqual([(e['device'], e['button'], e['result']) for e in events if e['kind'] == 'action'],
                         [('deli-ns100', 'up', '测试模式 · 未发送快捷键')])


if __name__ == '__main__':
    unittest.main()
