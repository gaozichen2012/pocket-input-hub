import logging
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import mapper

# Engine attaches the runtime/mapper.log handler only when none exists; keep test events out of it.
logging.getLogger('pocket-input-hub').addHandler(logging.NullHandler())


class EngineTests(unittest.TestCase):
    def test_test_mode_and_pause_never_send(self):
        events = []
        engine = mapper.Engine(events.append, live=False)
        engine.sender = Mock()
        engine.action('ESC')
        engine.testing.clear()
        engine.paused.set()
        engine.action('ENTER')
        engine.sender.send.assert_not_called()
        self.assertEqual([e['action'] for e in events], ['ESC', 'ENTER'])
        engine.paused.clear()
        engine.sender.send.return_value = '快捷键已发送'
        engine.action('TOGGLE')
        engine.sender.send.assert_called_once_with('TOGGLE')

    def test_reset_discards_half_press(self):
        events = []
        mapping = mapper.Mapping(events.append)
        mapping.key(0x49, 2, 0)
        mapping.reset('unplug')
        mapping.key(0x49, 3, 1)
        self.assertEqual(events, ['RESET unplug'])

    def test_disconnect_reconnect_rediscovers_interfaces_and_cleans_up(self):
        events = []
        engine = mapper.Engine(events.append, live=False)
        first, second = Mock(), Mock()
        first.discover.return_value = {8: mapper.TARGET}
        second.discover.return_value = {4: mapper.TARGET}
        first.read.return_value = second.read.return_value = None
        clock = iter(range(100))
        def notify(event):
            events.append(event)
            if len([e for e in events if e.get('state') == 'testing']) == 2:
                engine.stop.set()
        engine.notify = notify
        with patch.object(mapper, 'receiver_present', side_effect=[True, False, True]), \
             patch.object(mapper, 'Driver', side_effect=[first, second]), \
             patch.object(mapper, 'Sender') as sender, \
             patch.object(mapper.time, 'monotonic', side_effect=lambda: next(clock)), \
             patch.object(mapper.C, 'get_last_error', return_value=0):
            engine.run()
        first.filter.assert_called_once_with({8: mapper.TARGET})
        second.filter.assert_called_once_with({4: mapper.TARGET})
        first.close.assert_called_once()
        second.close.assert_called_once()
        sender.return_value.release.assert_called_once()
        self.assertEqual(events[-1]['kind'], 'stopped')

    def test_reused_device_slot_is_forwarded_not_mapped(self):
        events = []
        engine = mapper.Engine(events.append, live=False)
        driver = Mock()
        driver.discover.return_value = {8: mapper.TARGET}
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


if __name__ == '__main__':
    unittest.main()
