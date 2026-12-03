import logging
import sys
import ctypes as C
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from dji_input import DjiReports, KeyboardEvent, VolumeUpBlocker
from mapper import Engine
from profiles import load_profiles

# Engine attaches the runtime/mapper.log handler only when none exists; keep test events out of it.
logging.getLogger('pocket-input-hub').addHandler(logging.NullHandler())

PROFILES = load_profiles()


class DjiTests(unittest.TestCase):
    def test_volume_up_block_including_injected_events_and_other_keys_pass(self):
        blocker = VolumeUpBlocker.__new__(VolumeUpBlocker)
        blocker.user = Mock()
        blocker.user.CallNextHookEx.return_value = 42
        for flags in (0, 0x11, 0x91):
            key = KeyboardEvent(vk=0xaf, flags=flags)
            for message in (0x100, 0x101, 0x104, 0x105):
                self.assertEqual(blocker.handle(0, message, C.addressof(key)), 1)
        blocker.user.CallNextHookEx.assert_not_called()
        for vk in (0xad, 0xae, 0x41, 0x10, 0x11, 0x5b):
            key = KeyboardEvent(vk=vk)
            self.assertEqual(blocker.handle(0, 0x100, C.addressof(key)), 42)
        # Negative hook codes must pass through without dereferencing lParam.
        self.assertEqual(blocker.handle(-1, 0x100, 0), 42)

    def test_recording_listener_sees_physical_keys_and_skips_injected_ones(self):
        blocker = VolumeUpBlocker.__new__(VolumeUpBlocker)
        blocker.user = Mock()
        blocker.user.CallNextHookEx.return_value = 0
        seen = []
        blocker.listener = lambda *args: seen.append(args)
        real = KeyboardEvent(vk=0x5B, scan=0x5B, flags=1)
        injected = KeyboardEvent(vk=0xFC, scan=0, flags=0x10)
        self.assertEqual(blocker.handle(0, 0x100, C.addressof(real)), 0)
        self.assertEqual(blocker.handle(0, 0x101, C.addressof(real)), 0)
        self.assertEqual(blocker.handle(0, 0x100, C.addressof(injected)), 0)
        self.assertEqual(seen, [(0x5B, 0x5B, True, True), (0x5B, 0x5B, True, False)])
        volume = KeyboardEvent(vk=0xAF, flags=0x10)
        self.assertEqual(blocker.handle(0, 0x100, C.addressof(volume)), 1)
        self.assertEqual(len(seen), 2)

    def test_volume_hook_cleanup_is_idempotent(self):
        blocker = VolumeUpBlocker.__new__(VolumeUpBlocker)
        blocker.user = Mock()
        blocker.hook = 123
        blocker.close(); blocker.close()
        blocker.user.UnhookWindowsHookEx.assert_called_once_with(123)

    def test_recorded_clicks_ignore_release_repeat_and_unrelated_reports(self):
        click = Mock()
        reports = DjiReports(click)
        for _ in range(3):
            reports.report(1, b'\x06\x01\x00')
            reports.report(1, b'\x06\x01\x00')
            reports.report(1, b'\x06\x00\x00')
        reports.report(1, b'\x07\x01\x00')
        reports.report(1, b'\x06\x00\x00')
        self.assertEqual(click.call_count, 3)

    def test_toggle_only_and_pause_test_stale_guards(self):
        events = []
        settings = {}
        engine = Engine(events.append, profiles=PROFILES, settings=settings)
        engine.sender = Mock()
        engine.dji_click(); engine.process_dji()
        engine.dji_click(); engine.process_dji()
        # The verified WeChat toggle: generic Shift, Ctrl, Win, pressed in this order.
        self.assertEqual([call.args for call in engine.sender.send.call_args_list],
                         [(((0x10, 0x11, 0x5B),),)] * 2)
        self.assertTrue(all((e['device'], e['button']) == ('dji-mic-mini', 'link') for e in events))
        engine.sender.reset_mock()
        # Switched off in the panel: clicks are dropped, also ones already queued.
        settings['dji-mic-mini'] = {'enabled': False}
        engine.dji_click(); engine.process_dji()
        settings['dji-mic-mini']['enabled'] = True
        engine.dji_click()
        settings['dji-mic-mini']['enabled'] = False
        engine.process_dji()
        settings.clear()
        engine.paused.set(); engine.dji_click(); engine.process_dji()
        engine.paused.clear(); engine.testing.set()
        engine.dji_click(); engine.process_dji()
        engine.dji_click(); engine.testing.clear(); engine.process_dji()
        with patch('mapper.time.monotonic', return_value=1):
            engine.dji_click()
        with patch('mapper.time.monotonic', return_value=2):
            engine.process_dji()
        engine.sender.send.assert_not_called()

    def test_dji_only_connected_status(self):
        events = []
        settings = {}
        engine = Engine(events.append, profiles=PROFILES, settings=settings)
        engine.dji_connected = True
        engine.status(False, 'waiting', '等待接收器接入')
        self.assertEqual(events[-1]['devices'], ('dji-mic-mini',))
        self.assertEqual(events[-1]['state'], 'running')
        self.assertTrue(events[-1]['connected'])
        # A receiver that is plugged in but switched off does not count as a connected device.
        settings['dji-mic-mini'] = {'enabled': False}
        engine.status(False, 'waiting', '等待接收器接入')
        self.assertEqual((events[-1]['devices'], events[-1]['state'], events[-1]['connected']), ((), 'waiting', False))
