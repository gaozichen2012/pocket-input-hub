import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from identify import describe
from mapper import Engine, Mapping, Sender
from profiles import (is_enabled, load_profiles, load_settings, parse_combo, parse_key, save_settings, shortcut)

# Engine attaches the runtime/mapper.log handler only when none exists; keep test events out of it.
logging.getLogger('pocket-input-hub').addHandler(logging.NullHandler())

PROFILES = load_profiles()
DELI, DJI, UGREEN = PROFILES
REMOTE = {'name': '遥控器', 'match': ['vid_1234&pid_abcd'], 'others': 'pass',
          'buttons': [{'id': 'ok', 'title': '确定', 'key': 'e0 1c', 'send': '右 Alt'},
                      {'id': 'play', 'title': '播放', 'key': '39', 'send': ['Ctrl+A', 'Delete']}]}


def write(folder, name, data):
    path = Path(folder) / name / 'device.json'
    path.parent.mkdir()
    path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding='utf-8')


class ProfileTests(unittest.TestCase):
    def test_parse_keeps_modifier_order_and_rejects_bad_combos(self):
        self.assertEqual(parse_combo('f9 + 右shift+左 CTRL'), (('右 Shift', '左 Ctrl', 'F9'), (0xA1, 0xA2, 0x78)))
        self.assertEqual(parse_combo('Shift+Ctrl+Win'), (('Shift', 'Ctrl', 'Win'), (0x10, 0x11, 0x5B)))
        self.assertEqual(parse_combo('右 Alt'), (('右 Alt',), (0xA5,)))
        self.assertEqual(parse_combo('esc'), (('Esc',), (0x1B,)))
        self.assertEqual(parse_combo('右 Ctrl+;'), (('右 Ctrl', ';'), (0xA3, 0xBA)))
        self.assertEqual(parse_combo('Num0'), (('Num0',), (0x60,)))
        self.assertEqual(parse_combo('NumEnter'), (('NumEnter',), (0x10D,)))
        # A code is stored under its real name; a code without one keeps the VKxx form.
        self.assertEqual(parse_combo('VK41'), (('A',), (0x41,)))
        self.assertEqual(parse_combo('vk07'), (('VK07',), (0x07,)))
        for text in ('', '左 Ctrl+', '左 Ctrl+Foo', 'Ctrl+Ctrl', 'A+B', 'Tab, Enter', 'VKE5', 'VK00', None, 5):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_combo(text)
        self.assertEqual((parse_key('E0 49'), parse_key(' e0  5b '), parse_key('f'), parse_key('1C')),
                         ((0x49, True), (0x5B, True), (0x0F, False), (0x1C, False)))
        for text in ('', 'E1 1D', '149', 'PageUp', 73, None):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_key(text)

    def test_built_in_devices_and_their_defaults(self):
        self.assertEqual([(p.id, p.name, p.source, p.enabled) for p in PROFILES],
                         [('deli-ns100', '得力 NS100', 'keyboard', True), ('dji-mic-mini', '大疆 Mic Mini', 'dji', True),
                          ('ugreen-lp878', '绿联 LP878', 'keyboard', False)])
        self.assertEqual({b.id: (b.key, b.text, b.via) for b in DELI.buttons.values()},
                         {'up': ((0x49, True), 'Esc', 'input'), 'down': ((0x51, True), '左 Ctrl + 左 Shift + 左 Win', 'driver'),
                          'tab': ((0x0F, False), 'Tab → Enter', 'input'), 'enter': ((0x1C, False), 'Enter', 'input')})
        self.assertEqual({b.id: (b.key, b.steps) for b in UGREEN.buttons.values()},
                         {'top': ((0x0F, False), ((0x1B,),)), 'up': ((0x49, True), ((0x0D,),)),
                          'down': ((0x51, True), ((0x10, 0x11, 0x5B),))})
        self.assertEqual(DJI.buttons['link'].steps, ((0x10, 0x11, 0x5B),))
        self.assertTrue(DELI.block and UGREEN.block)

    def test_a_user_device_is_loaded_and_invalid_ones_are_reported_and_skipped(self):
        with tempfile.TemporaryDirectory() as folder:
            write(folder, 'my-remote', REMOTE)
            write(folder, 'broken-json', '{not json')
            bad = {'no-name': {'name': ''},
                   'no-vid': {'match': ['HID']},
                   'no-buttons': {'buttons': []},
                   'bad-key': {'buttons': [{'id': 'a', 'title': 'A', 'key': 'PageUp', 'send': 'Esc'}]},
                   'bad-send': {'buttons': [{'id': 'a', 'title': 'A', 'key': '49', 'send': 'Foo'}]},
                   'same-key': {'buttons': [{'id': 'a', 'title': 'A', 'key': '49', 'send': 'Esc'},
                                            {'id': 'b', 'title': 'B', 'key': '49', 'send': 'Enter'}]},
                   'alt-key': {'buttons': [{'id': 'a', 'title': 'A', 'key': '38', 'send': 'Esc'}]},
                   'bad-via': {'buttons': [{'id': 'a', 'title': 'A', 'key': '49', 'send': ['Tab', 'Enter'], 'via': 'driver'}]},
                   'bad-others': {'others': 'drop'}}
            for name, change in bad.items():
                write(folder, name, {**REMOTE, **change})
            (Path(folder) / 'no-file').mkdir()
            reports = []
            profiles = load_profiles(Path(folder), reports.append)
            self.assertEqual([p.id for p in profiles], ['my-remote'])
            self.assertEqual(len(reports), len(bad) + 1)
            for name in (*bad, 'broken-json'):
                self.assertTrue(any(name in report for report in reports), name)
        remote = profiles[0]
        self.assertEqual((remote.name, remote.match, remote.enabled, remote.block),
                         ('遥控器', ('VID_1234&PID_ABCD',), True, False))
        self.assertEqual({b.id: (b.key, b.text, b.steps, b.icon) for b in remote.buttons.values()},
                         {'ok': ((0x1C, True), '右 Alt', ((0xA5,),), ''),
                          'play': ((0x39, False), 'Ctrl + A → Delete', ((0x11, 0x41), (0x2E,)), '')})
        # "others": "pass": only the listed keys are taken; the rest of the device keeps working.
        events = []
        mapping = Mapping(remote, events.append)
        self.assertEqual([mapping.key(0x1C, 2, 0), mapping.key(0x1C, 3, 0), mapping.key(0x1C, 0, 0),
                          mapping.key(0x1E, 0, 0), mapping.key(0x38, 0, 0)], [True, True, False, False, False])
        self.assertEqual(events, ['ok'])

    def test_settings_round_trip_keeps_unknown_devices_and_reports_invalid_entries(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'runtime' / 'settings.json'
            reports = []
            settings = load_settings(PROFILES, path, reports.append)
            self.assertEqual((settings, reports), ({}, []))
            self.assertEqual([is_enabled(settings, p) for p in PROFILES], [True, True, False])
            self.assertIsNone(shortcut(settings, DELI, 'down'))
            settings['ugreen-lp878'] = {'enabled': True}
            settings['deli-ns100'] = {'enabled': False, 'keys': {'down': '右 Alt'}}
            settings['unplugged-remote'] = {'enabled': True, 'keys': {'ok': 'F13'}}
            save_settings(settings, path)
            self.assertEqual([p.name for p in path.parent.iterdir()], ['settings.json'])
            loaded = load_settings(PROFILES, path, reports.append)
            self.assertEqual((loaded, reports), (settings, []))
            self.assertEqual([is_enabled(loaded, p) for p in PROFILES], [False, True, True])
            self.assertEqual(shortcut(loaded, DELI, 'down'), '右 Alt')
            path.write_text(json.dumps({'devices': {
                'deli-ns100': {'enabled': 'yes', 'keys': {'up': 'f9+左ctrl', 'down': 'A+B', 'gone': 'Esc', 'tab': 5}},
                'dji-mic-mini': {'keys': ['Esc']}}}), encoding='utf-8')
            loaded = load_settings(PROFILES, path, reports.append)
            self.assertEqual(loaded, {'deli-ns100': {'keys': {'up': '左 Ctrl+F9'}}, 'dji-mic-mini': {'keys': {}}})
            self.assertEqual(len(reports), 5)
            # An unreadable file is set aside, so the next save cannot overwrite what was in it.
            for broken in ('{not json', '["Esc"]', '{"devices": {"deli-ns100": 1}}'):
                path.write_text(broken, encoding='utf-8')
                reports.clear()
                self.assertEqual(load_settings(PROFILES, path, reports.append), {})
                self.assertEqual(len(reports), 1)
                self.assertFalse(path.exists())
                self.assertEqual(path.with_name('settings.broken.json').read_text(encoding='utf-8'), broken)

    def test_combo_press_order_extended_flag_and_cleanup(self):
        sender = Sender.__new__(Sender)
        sender.user = Mock()
        sender.user.GetAsyncKeyState.return_value = 0
        sender.owned = []
        sent = []
        sender.user.SendInput.side_effect = lambda count, ref, size: sent.append(
            (ref._obj.u.ki.vk, ref._obj.u.ki.flags)) or 1
        with patch('mapper.time.sleep') as sleep:
            self.assertEqual(sender.send(((0xA2, 0xA5, 0x26),)), '快捷键已发送')
            sleep.assert_called_once_with(.04)
            # Right Alt and the Up arrow are extended keys; left Ctrl is not.
            self.assertEqual(sent, [(0xA2, 0), (0xA5, 1), (0x26, 1), (0x26, 3), (0xA5, 3), (0xA2, 2)])
            self.assertEqual(sender.owned, [])
            sent.clear()
            sender.send(((0x1B,),))
            sleep.assert_called_once()
            self.assertEqual(sent, [(0x1B, 0), (0x1B, 2)])
            # A press that fails midway still releases what went down, latest first.
            sent.clear()
            results = iter([1, 1, 0, 1, 1, 1])
            sender.user.SendInput.side_effect = lambda count, ref, size: sent.append(
                (ref._obj.u.ki.vk, ref._obj.u.ki.flags)) or next(results)
            with self.assertRaises(RuntimeError):
                sender.send(((0x11, 0x10, 0x78),))
            self.assertEqual(sent[3:], [(0x78, 2), (0x10, 2), (0x11, 2)])
            self.assertEqual(sender.owned, [])
        sender.user.GetAsyncKeyState.return_value = 0x8000
        sender.user.SendInput.reset_mock()
        self.assertEqual(sender.send(((0x1B,),)), '未执行：键盘组合键正在使用')
        sender.user.SendInput.assert_not_called()

    def test_engine_sends_the_users_shortcut_only_for_changed_buttons(self):
        events = []
        settings = {'deli-ns100': {'keys': {'down': '左 Ctrl+F9'}}, 'dji-mic-mini': {'keys': {'link': '左 Win+H'}}}
        engine = Engine(events.append, profiles=PROFILES, settings=settings)
        engine.sender, engine.driver = Mock(), Mock()
        engine.sender.send.return_value = '快捷键已发送'
        engine.sender.modifiers_down.return_value = False
        engine.action(DELI, 'down', 7)
        engine.sender.send.assert_called_once_with(((0xA2, 0x78),))
        engine.driver.tap.assert_not_called()
        self.assertEqual((events[-1]['device'], events[-1]['button'], events[-1]['action'], events[-1]['result']),
                         ('deli-ns100', 'down', '左 Ctrl + F9', '快捷键已发送'))
        engine.action(DELI, 'up', 7)
        engine.sender.send.assert_called_with(((0x1B,),))
        self.assertEqual((events[-1]['button'], events[-1]['action']), ('up', 'Esc'))
        engine.action(DELI, 'tab', 7)
        engine.sender.send.assert_called_with(((0x09,), (0x0D,)))
        self.assertEqual(events[-1]['action'], 'Tab → Enter')
        engine.sender.send.reset_mock()
        engine.testing.set()
        engine.action(DELI, 'down', 7)
        engine.testing.clear(); engine.paused.set()
        engine.action(DELI, 'down', 7)
        engine.paused.clear()
        engine.sender.send.assert_not_called()
        self.assertEqual(events[-1]['action'], '左 Ctrl + F9')
        engine.dji_click(); engine.process_dji()
        engine.sender.send.assert_called_once_with(((0x5B, 0x48),))
        self.assertEqual((events[-1]['device'], events[-1]['action']), ('dji-mic-mini', '左 Win + H'))
        # Restored in the panel: the default is back on the next press, sent as strokes of the device itself.
        del settings['deli-ns100']['keys']['down']
        engine.action(DELI, 'down', 7)
        engine.driver.tap.assert_called_once_with(7, (0xA2, 0xA0, 0x5B))
        self.assertEqual((events[-1]['action'], events[-1]['result']), ('左 Ctrl + 左 Shift + 左 Win', '快捷键已发送'))
        engine.sender.send.assert_called_once()
        engine.sender.modifiers_down.return_value = True
        engine.action(DELI, 'down', 7)
        engine.driver.tap.assert_called_once()
        self.assertEqual(events[-1]['result'], '未执行：键盘组合键正在使用')

    def test_identify_prints_what_device_json_needs(self):
        name = '\\\\?\\HID#VID_45A8&PID_1701&MI_00#7&2A3B4C5D&0&0000#{884B96C3-56EF-11D1-BC8C-00A0C91405DD}'
        self.assertEqual(describe(name, 0x49, 2, 0x21).split(), ['E0', '49', 'PageUp', 'VID_45A8&PID_1701&MI_00'])
        self.assertEqual(describe('\\\\?\\HID#VID_2B89&PID_0043#8&1&0', 0x0F, 0, 0x09).split(),
                         ['0F', 'Tab', 'VID_2B89&PID_0043'])
        self.assertIn('不能添加', describe('\\\\?\\ACPI#PNP0303#4&1', 0x1E, 0, 0xBA))


if __name__ == '__main__':
    unittest.main()
