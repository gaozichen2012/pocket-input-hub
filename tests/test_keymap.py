import logging
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from mapper import Engine, Sender, load_keymap, parse_combo, save_keymap

# Engine attaches the runtime/mapper.log handler only when none exists; keep test events out of it.
logging.getLogger('pocket-input-hub').addHandler(logging.NullHandler())


class KeymapTests(unittest.TestCase):
    def test_parse_orders_modifiers_first_and_rejects_bad_combos(self):
        self.assertEqual(parse_combo('f9 + 右shift+左 CTRL'), (('左 Ctrl', '右 Shift', 'F9'), (0xA2, 0xA1, 0x78)))
        self.assertEqual(parse_combo('左 Ctrl+左 Win+左 Shift'), (('左 Ctrl', '左 Shift', '左 Win'), (0xA2, 0xA0, 0x5B)))
        self.assertEqual(parse_combo('右 Alt'), (('右 Alt',), (0xA5,)))
        self.assertEqual(parse_combo('esc'), (('Esc',), (0x1B,)))
        self.assertEqual(parse_combo('右 Win+h'), (('右 Win', 'H'), (0x5C, 0x48)))
        # A modifier always names its side.
        for text in ('', '左 Ctrl+', '左 Ctrl+Foo', 'Ctrl+F9', 'A+B', 'Tab, Enter'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_combo(text)

    def test_save_load_round_trip_and_invalid_entries_are_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'runtime' / 'keymap.json'
            reports = []
            self.assertEqual(load_keymap(path, reports.append), {})
            self.assertEqual(reports, [])
            save_keymap({'top': '左 Ctrl+F9', 'dji_link': '右 Alt'}, path)
            self.assertEqual(load_keymap(path, reports.append), {'top': '左 Ctrl+F9', 'dji_link': '右 Alt'})
            self.assertEqual([p.name for p in path.parent.iterdir()], ['keymap.json'])
            path.write_text('{"top": "f9+左ctrl", "down": "A+B", "unknown": "Esc", "up": 5}', encoding='utf-8')
            self.assertEqual(load_keymap(path, reports.append), {'top': '左 Ctrl+F9'})
            self.assertEqual(len(reports), 3)
            for broken in ('{not json', '["Esc"]'):
                path.write_text(broken, encoding='utf-8')
                reports.clear()
                self.assertEqual(load_keymap(path, reports.append), {})
                self.assertEqual(len(reports), 1)
                # Reading never rewrites the user's file.
                self.assertEqual(path.read_text(encoding='utf-8'), broken)

    def test_combo_press_order_extended_flag_and_cleanup(self):
        sender = Sender.__new__(Sender)
        sender.user = Mock()
        sender.user.GetAsyncKeyState.return_value = 0
        sender.owned = []
        sent = []
        sender.user.SendInput.side_effect = lambda count, ref, size: sent.append(
            (ref._obj.u.ki.vk, ref._obj.u.ki.flags)) or 1
        with patch('mapper.time.sleep') as sleep:
            self.assertEqual(sender.send_combo((0xA2, 0xA5, 0x26)), '快捷键已发送')
            sleep.assert_called_once()
            # Right Alt and the Up arrow are extended keys; left Ctrl is not.
            self.assertEqual(sent, [(0xA2, 0), (0xA5, 1), (0x26, 1), (0x26, 3), (0xA5, 3), (0xA2, 2)])
            self.assertEqual(sender.owned, [])
            sent.clear()
            sender.send_combo((0x1B,))
            sleep.assert_called_once()
            self.assertEqual(sent, [(0x1B, 0), (0x1B, 2)])
            # A press that fails midway still releases what went down, latest first.
            sent.clear()
            results = iter([1, 1, 0, 1, 1, 1])
            sender.user.SendInput.side_effect = lambda count, ref, size: sent.append(
                (ref._obj.u.ki.vk, ref._obj.u.ki.flags)) or next(results)
            with self.assertRaises(RuntimeError):
                sender.send_combo((0x11, 0x10, 0x78))
            self.assertEqual(sent[3:], [(0x78, 2), (0x10, 2), (0x11, 2)])
            self.assertEqual(sender.owned, [])
        sender.user.GetAsyncKeyState.return_value = 0x8000
        sender.user.SendInput.reset_mock()
        self.assertEqual(sender.send_combo((0x1B,)), '未执行：键盘组合键正在使用')
        sender.user.SendInput.assert_not_called()

    def test_engine_uses_custom_combo_only_for_overridden_buttons(self):
        events = []
        engine = Engine(events.append, keymap={'deli_down': '左 Ctrl+F9', 'dji_link': '左 Win+H'})
        engine.sender, engine.driver = Mock(), Mock()
        engine.sender.send_combo.return_value = engine.sender.send.return_value = '快捷键已发送'
        engine.sender.modifiers_down.return_value = False
        engine.active_family = 'deli'
        engine.action('LEFT_CTRL_SHIFT_WIN', 7)
        engine.sender.send_combo.assert_called_once_with((0xA2, 0x78))
        engine.driver.tap_left_ctrl_shift_win.assert_not_called()
        self.assertEqual((events[-1]['button'], events[-1]['action'], events[-1]['result']),
                         ('deli_down', '左 Ctrl + F9', '快捷键已发送'))
        engine.action('ESC', 7)
        engine.sender.send.assert_called_once_with('ESC')
        self.assertEqual((events[-1]['button'], events[-1]['action']), ('deli_up', 'ESC'))
        engine.testing.set()
        engine.action('LEFT_CTRL_SHIFT_WIN', 7)
        engine.testing.clear(); engine.paused.set()
        engine.action('LEFT_CTRL_SHIFT_WIN', 7)
        engine.paused.clear()
        engine.sender.send_combo.assert_called_once()
        self.assertEqual(events[-1]['action'], '左 Ctrl + F9')
        engine.dji_click(); engine.process_dji()
        engine.sender.send_combo.assert_called_with((0x5B, 0x48))
        self.assertEqual((events[-1]['button'], events[-1]['action']), ('dji_link', '左 Win + H'))
        # Settings changed from the panel take effect on the next press.
        engine.keymap = {}
        engine.active_family = 'deli'
        engine.action('LEFT_CTRL_SHIFT_WIN', 7)
        engine.driver.tap_left_ctrl_shift_win.assert_called_once_with(7)
        self.assertEqual(engine.sender.send_combo.call_count, 2)


if __name__ == '__main__':
    unittest.main()
