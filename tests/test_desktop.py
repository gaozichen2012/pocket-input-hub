import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QFocusEvent, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel
from app import ShortcutField, Window, STYLE, icon

DELI, DJI, UGREEN = 'deli-ns100', 'dji-mic-mini', 'ugreen-lp878'


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setStyleSheet(STYLE)

    def window(self):
        with patch.object(Window, 'refresh_startup'):
            return Window(self.app, icon(), preview=True)

    def close(self, window):
        window.tray.hide(); self.app.removeEventFilter(window); window.deleteLater()
        self.app.processEvents()

    def test_devices_come_from_profiles_with_their_own_switch(self):
        window = self.window()
        self.assertEqual([window.devices.item(i).text().split('\n')[0] for i in range(3)],
                         ['得力 NS100', '大疆 Mic Mini', '绿联 LP878'])
        # Preview reports no device seen, so the two enabled ones read as not recognised.
        self.assertEqual([window.devices.item(i).text().split('\n')[1] for i in range(3)],
                         ['接口未识别', '接口未识别', '未启用'])
        self.assertTrue(window.enable.isChecked())
        self.assertEqual(window.device_title.text(), '得力 NS100')
        self.assertFalse(window.rows[(DELI, 'tab')].isHidden())
        self.assertTrue(window.rows[(UGREEN, 'top')].isHidden())
        window.devices.setCurrentRow(2)
        self.assertEqual(window.device_title.text(), '绿联 LP878')
        self.assertFalse(window.enable.isChecked())
        self.assertFalse(window.rows[(UGREEN, 'top')].isHidden())
        self.assertTrue(window.rows[(DELI, 'down')].isHidden())
        window.engine = Mock()
        window.enable.setChecked(True)
        self.assertEqual(window.settings[UGREEN]['enabled'], True)
        self.assertIn('已启用', window.events.item(0).text())
        self.assertEqual(window.devices.item(2).text().split('\n')[1], '接口未识别')
        window.enable.setChecked(False)
        self.assertEqual(window.devices.item(2).text().split('\n')[1], '未启用')
        self.close(window)

    def test_status_and_feedback_name_the_device(self):
        window = self.window()
        window.devices.setCurrentRow(1)
        window.on_event(dict(kind='action', device=DJI, button='link', gesture='短按',
                             action='Shift + Ctrl + Win', result='测试模式'))
        self.assertIn('Shift + Ctrl + Win', window.results[(DJI, 'link')].text())
        window.on_event(dict(kind='status', connected=True, state='running', devices=(DJI, DELI)))
        self.assertIn('接口已识别', window.devices.item(0).text())
        self.assertIn('接口已识别', window.devices.item(1).text())
        # Switched off, so a plugged-in receiver is still shown as unused.
        self.assertIn('未启用', window.devices.item(2).text())
        self.assertIn('#e7f8f1', window.badge.styleSheet())
        window.devices.setCurrentRow(0)
        window.on_event(dict(kind='action', device=DELI, button='tab', gesture='短按',
                             action='Tab → Enter', result='测试模式'))
        self.assertIn('Tab → Enter', window.results[(DELI, 'tab')].text())
        window.on_event(dict(kind='status', connected=True, state='testing', devices=(DELI,)))
        self.assertIn('接口未识别', window.devices.item(1).text())
        self.assertIn('#fff3df', window.badge.styleSheet())
        window.on_event(dict(kind='status', connected=False, state='error', devices=()))
        self.assertIn('#fdeceb', window.badge.styleSheet())
        window.on_event(dict(kind='stopped'))
        self.assertEqual(window.badge.text(), '映射已停止')
        self.assertIn('#edf0ee', window.badge.styleSheet())
        self.close(window)

    def test_key_settings_update_rows_and_shared_settings(self):
        window = self.window()
        window.engine = Mock()
        name = (DELI, 'down')
        field, reset = window.fields[name], window.resets[name]
        default = ('左 Ctrl', '左 Shift', '左 Win')
        self.assertEqual(field.keys, default)
        self.assertEqual(window.fields[(DELI, 'tab')].keys, ('Tab → Enter',))
        self.assertTrue(reset.isHidden())
        window.set_binding(name, '右 Alt+F9')
        self.assertEqual(field.keys, ('右 Alt', 'F9'))
        self.assertFalse(reset.isHidden())
        self.assertEqual(window.descriptions[name].text(), '短按：自定义快捷键     长按：无功能')
        self.assertEqual(window.settings[DELI]['keys'], {'down': '右 Alt+F9'})
        self.assertEqual(window.fields[(DELI, 'up')].keys, ('Esc',))
        window.on_event(dict(kind='action', device=DELI, button='down', gesture='短按',
                             action='右 Alt + F9', result='快捷键已发送'))
        self.assertIn('右 Alt + F9', window.results[name].text())
        reset.click()
        self.assertEqual(field.keys, default)
        self.assertTrue(reset.isHidden())
        self.assertEqual(window.descriptions[name].text(), '短按：Chatterfly 语音输入     长按：无功能')
        self.assertEqual(window.settings[DELI]['keys'], {})
        # The same keys as the default keep the profile's mapping, which may be sent in its own way.
        window.set_binding(name, '左 Ctrl+左 Shift+左 Win')
        self.assertEqual(window.settings[DELI]['keys'], {})
        self.assertTrue(reset.isHidden())
        # Preview never touches the saved settings; the real panel saves every change.
        window.preview = False
        with patch('app.save_settings') as save:
            window.set_binding((DJI, 'link'), '左 Win+H')
            save.assert_called_once_with(window.settings)
            self.assertEqual(window.settings[DJI]['keys'], {'link': '左 Win+H'})
            save.side_effect = OSError('disk full')
            window.set_binding((DJI, 'link'), 'F13')
        self.assertIn('保存失败', window.events.item(0).text())
        self.assertEqual(window.settings[DJI]['keys'], {'link': 'F13'})
        self.close(window)

    def test_shortcut_is_recorded_from_the_keyboard(self):
        window = self.window()
        window.engine = Mock()
        window.show(); self.app.processEvents()
        name = (DELI, 'up')
        field = window.fields[name]

        def key(kind, qt_key, vk, scan, repeat=False):
            self.app.sendEvent(field, QKeyEvent(kind, qt_key, Qt.KeyboardModifier.NoModifier, scan, vk, 0, '', repeat))

        def shown():
            self.app.processEvents()
            return [chip.text() for chip in field.findChildren(QLabel) if not chip.isHidden()]

        def saved():
            return window.settings.get(DELI, {}).get('keys', {}).get('up')

        press, release = QEvent.Type.KeyPress, QEvent.Type.KeyRelease
        # Not recording: keys are not captured.
        key(press, Qt.Key.Key_F9, 0x78, 0x43)
        self.assertIsNone(saved())
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        self.assertEqual((field.held, shown()), ([], ['键盘按下快捷键']))
        # Right Alt alone: recorded when it is released.
        key(press, Qt.Key.Key_Alt, 0x12, 0xE038)
        key(press, Qt.Key.Key_Alt, 0x12, 0xE038, repeat=True)
        self.assertEqual((saved(), shown()), (None, ['右 Alt']))
        key(release, Qt.Key.Key_Alt, 0x12, 0xE038)
        self.assertEqual(saved(), '右 Alt')
        self.assertEqual((field.held, shown()), (None, ['右 Alt']))
        # Modifiers plus a key: recorded on the key press, in canonical order.
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        key(press, Qt.Key.Key_Shift, 0x10, 0x36)
        key(press, Qt.Key.Key_Control, 0x11, 0x1D)
        self.assertEqual(shown(), ['左 Ctrl', '右 Shift'])
        key(press, Qt.Key.Key_Tab, 0x09, 0x0F)
        self.assertEqual(saved(), '左 Ctrl+右 Shift+Tab')
        key(release, Qt.Key.Key_Control, 0x11, 0x1D)
        self.assertEqual(saved(), '左 Ctrl+右 Shift+Tab')
        # Punctuation, numpad and a key outside the named set are recorded like any other key.
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        key(press, Qt.Key.Key_Control, 0x11, 0xE01D)
        key(press, Qt.Key.Key_Semicolon, 0xBA, 0x27)
        self.assertEqual(saved(), '右 Ctrl+;')
        key(release, Qt.Key.Key_Control, 0x11, 0xE01D)
        self.assertEqual(saved(), '右 Ctrl+;')
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        key(press, Qt.Key.Key_0, 0x60, 0x52)
        self.assertEqual(saved(), 'Num0')
        # An IME reports a placeholder code; the scan code still identifies the physical key.
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        key(press, Qt.Key.Key_unknown, 0xE5, 0x1E)
        self.assertEqual(saved(), 'A')
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        key(press, Qt.Key.Key_unknown, 0x07, 0)
        self.assertEqual(saved(), 'VK07')
        # Esc is a key like any other while recording; here it equals the default again.
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        key(press, Qt.Key.Key_Escape, 0x1B, 0x01)
        self.assertEqual((saved(), field.keys), (None, ('Esc',)))
        # A second click or losing focus cancels.
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        self.assertEqual((field.held, shown()), (None, ['Esc']))
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        self.app.sendEvent(field, QFocusEvent(QEvent.Type.FocusOut))
        self.assertEqual((field.held, shown(), saved()), (None, ['Esc'], None))
        self.close(window)

    def test_win_chord_is_taken_from_the_hook_before_an_injected_key(self):
        field = ShortcutField()
        seen = []
        field.recorded.connect(seen.append)
        blocker = Mock()
        field.blocker = blocker
        field.mousePressEvent(None)
        blocker.promote.assert_called_once()
        self.assertTrue(field.using_hook)
        self.assertIsNotNone(blocker.listener)
        # The window message for Ctrl is ignored while the hook is the source.
        self.app.sendEvent(field, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Control,
                                             Qt.KeyboardModifier.NoModifier, 0x1D, 0xA2, 0, '', False))
        self.assertEqual(field.held, [])
        field.feed(0xA2, 0x1D, False, True)
        field.feed(0xA0, 0x2A, False, True)
        field.feed(0x5B, 0x5B, True, True)
        self.assertFalse(field.using_hook)
        self.assertIsNone(blocker.listener)
        # A key injected afterwards is not part of the shortcut.
        field.feed(0xFC, 0, False, True)
        self.app.processEvents()
        self.assertEqual(seen, ['左 Ctrl+左 Shift+左 Win'])

    def test_feedback_frontmost_keys_close_and_bounded_history(self):
        window = self.window()
        window.show()
        self.app.processEvents()
        window.test.setChecked(True)
        name = (DELI, 'down')
        window.on_event(dict(kind='action', device=DELI, button='down', gesture='短按',
            action='左 Ctrl + 左 Shift + 左 Win', result='测试模式 · 未发送快捷键'))
        self.assertIn('未发送', window.results[name].text())
        self.assertIn('#e5f8ef', window.rows[name].styleSheet())
        window.pause.setFocus()
        QTest.keyClick(window.pause, Qt.Key.Key_Return)
        QTest.keyClick(window.pause, Qt.Key.Key_Escape)
        self.assertTrue(window.isVisible())
        for n in range(70):
            window.add_log(str(n))
        self.assertEqual(window.events.count(), 50)
        for row in window.rows.values():
            self.assertGreaterEqual(row.minimumHeight(), 80)
        with patch('app.QSystemTrayIcon.isSystemTrayAvailable', return_value=True):
            window.close()
        self.assertFalse(window.isVisible())
        self.assertFalse(window.exiting)
        window.show_panel()
        self.assertTrue(window.isVisible())
        self.close(window)


if __name__ == '__main__':
    unittest.main()
