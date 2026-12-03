import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QFocusEvent, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel
from app import Window, STYLE, icon


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setStyleSheet(STYLE)

    def test_dji_selection_and_feedback(self):
        with patch.object(Window, 'refresh_startup'):
            window = Window(self.app, icon(), preview=True)
        window.devices.setCurrentRow(2)
        self.assertEqual(window.device_title.text(), '大疆 Mic Mini')
        self.assertFalse(window.rows['dji_link'].isHidden())
        self.assertTrue(window.rows['top'].isHidden())
        self.assertTrue(window.rows['deli_down'].isHidden())
        window.on_event(dict(kind='action', button='dji_link', gesture='短按',
                             action='TOGGLE', result='测试模式'))
        self.assertIn('语音切换', window.results['dji_link'].text())
        window.on_event(dict(kind='status', connected=True, state='running', families=('dji',)))
        self.assertIn('接口已识别', window.dji_item.text())
        window.tray.hide(); self.app.removeEventFilter(window); window.deleteLater()
        self.app.processEvents()

    def test_key_settings_update_rows_and_engine(self):
        with patch.object(Window, 'refresh_startup'):
            window = Window(self.app, icon(), preview=True)
        window.engine = Mock()
        field, reset = window.fields['deli_down'], window.resets['deli_down']
        default = ('左 Ctrl', '左 Shift', '左 Win')
        self.assertEqual(field.keys, default)
        self.assertEqual(window.fields['deli_tab'].keys, ('Tab → Enter',))
        self.assertTrue(reset.isHidden())
        window.set_binding('deli_down', '右 Alt+F9')
        self.assertEqual(field.keys, ('右 Alt', 'F9'))
        self.assertFalse(reset.isHidden())
        self.assertEqual(window.descriptions['deli_down'].text(), '短按：自定义快捷键     长按：无功能')
        self.assertEqual(window.engine.keymap, {'deli_down': '右 Alt+F9'})
        self.assertEqual(window.fields['deli_up'].keys, ('Esc',))
        window.on_event(dict(kind='action', button='deli_down', gesture='短按',
                             action='右 Alt + F9', result='快捷键已发送'))
        self.assertIn('右 Alt + F9', window.results['deli_down'].text())
        reset.click()
        self.assertEqual(field.keys, default)
        self.assertTrue(reset.isHidden())
        self.assertEqual(window.descriptions['deli_down'].text(), window.defaults['deli_down'][0])
        self.assertEqual(window.engine.keymap, {})
        # The same keys as the default keep the built-in mapping, which may be sent in its own way.
        window.set_binding('deli_down', '左 Ctrl+左 Shift+左 Win')
        self.assertEqual(window.engine.keymap, {})
        self.assertTrue(reset.isHidden())
        # Preview never touches the saved settings; the real panel saves every change.
        window.preview = False
        with patch('app.save_keymap') as save:
            window.set_binding('dji_link', '左 Win+H')
            save.assert_called_once_with({'dji_link': '左 Win+H'})
            save.side_effect = OSError('disk full')
            window.set_binding('dji_link', 'F13')
        self.assertIn('保存失败', window.events.item(0).text())
        self.assertEqual(window.engine.keymap, {'dji_link': 'F13'})
        window.tray.hide(); self.app.removeEventFilter(window); window.deleteLater()
        self.app.processEvents()

    def test_shortcut_is_recorded_from_the_keyboard(self):
        with patch.object(Window, 'refresh_startup'):
            window = Window(self.app, icon(), preview=True)
        window.engine = Mock()
        window.show(); self.app.processEvents()
        field = window.fields['top']

        def key(kind, qt_key, vk, scan, repeat=False):
            self.app.sendEvent(field, QKeyEvent(kind, qt_key, Qt.KeyboardModifier.NoModifier, scan, vk, 0, '', repeat))

        def shown():
            self.app.processEvents()
            return [chip.text() for chip in field.findChildren(QLabel) if not chip.isHidden()]

        press, release = QEvent.Type.KeyPress, QEvent.Type.KeyRelease
        # Not recording: keys are not captured.
        key(press, Qt.Key.Key_F9, 0x78, 0x43)
        self.assertEqual(window.keymap, {})
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        self.assertEqual((field.held, shown()), ([], ['键盘按下快捷键']))
        # Right Alt alone: recorded when it is released.
        key(press, Qt.Key.Key_Alt, 0x12, 0xE038)
        key(press, Qt.Key.Key_Alt, 0x12, 0xE038, repeat=True)
        self.assertEqual((window.keymap, shown()), ({}, ['右 Alt']))
        key(release, Qt.Key.Key_Alt, 0x12, 0xE038)
        self.assertEqual(window.keymap, {'top': '右 Alt'})
        self.assertEqual((field.held, shown()), (None, ['右 Alt']))
        # Modifiers plus a key: recorded on the key press, in canonical order.
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        key(press, Qt.Key.Key_Shift, 0x10, 0x36)
        key(press, Qt.Key.Key_Control, 0x11, 0x1D)
        self.assertEqual(shown(), ['左 Ctrl', '右 Shift'])
        key(press, Qt.Key.Key_Tab, 0x09, 0x0F)
        self.assertEqual(window.keymap, {'top': '左 Ctrl+右 Shift+Tab'})
        key(release, Qt.Key.Key_Control, 0x11, 0x1D)
        self.assertEqual(window.keymap, {'top': '左 Ctrl+右 Shift+Tab'})
        # An unsupported key keeps recording and drops the modifiers held with it.
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        key(press, Qt.Key.Key_Control, 0x11, 0xE01D)
        key(press, Qt.Key.Key_Semicolon, 0xBA, 0x27)
        self.assertEqual(shown(), ['不支持这个按键，请换一个'])
        key(release, Qt.Key.Key_Control, 0x11, 0xE01D)
        self.assertEqual(window.keymap, {'top': '左 Ctrl+右 Shift+Tab'})
        # Esc is a key like any other while recording; here it equals the default again.
        key(press, Qt.Key.Key_Escape, 0x1B, 0x01)
        self.assertEqual((window.keymap, field.keys), ({}, ('Esc',)))
        # A second click or losing focus cancels.
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        self.assertEqual((field.held, shown()), (None, ['Esc']))
        QTest.mouseClick(field, Qt.MouseButton.LeftButton)
        self.app.sendEvent(field, QFocusEvent(QEvent.Type.FocusOut))
        self.assertEqual((field.held, shown(), window.keymap), (None, ['Esc'], {}))
        window.tray.hide(); self.app.removeEventFilter(window); window.deleteLater()
        self.app.processEvents()

    def test_deli_selection_and_feedback(self):
        with patch.object(Window, 'refresh_startup'):
            window = Window(self.app, icon(), preview=True)
        window.devices.setCurrentRow(1)
        self.assertEqual(window.device_title.text(), '得力 NS100')
        self.assertFalse(window.rows['deli_tab'].isHidden())
        self.assertTrue(window.rows['top'].isHidden())
        window.on_event(dict(kind='action', button='deli_tab', gesture='短按',
                             action='TAB_ENTER', result='测试模式'))
        self.assertIn('Tab → Enter', window.results['deli_tab'].text())
        self.assertFalse(window.results['deli_tab'].isHidden())
        window.on_event(dict(kind='status', connected=True, state='testing', families=('deli',)))
        self.assertIn('接口已识别', window.deli_item.text())
        self.assertIn('接口未识别', window.device_item.text())
        self.assertIn('#fff3df', window.badge.styleSheet())
        window.on_event(dict(kind='status', connected=False, state='error'))
        self.assertIn('#fdeceb', window.badge.styleSheet())
        window.on_event(dict(kind='stopped'))
        self.assertEqual(window.badge.text(), '映射已停止')
        self.assertIn('#edf0ee', window.badge.styleSheet())
        window.tray.hide(); self.app.removeEventFilter(window); window.deleteLater()
        self.app.processEvents()

    def test_feedback_frontmost_keys_close_and_bounded_history(self):
        with patch.object(Window, 'refresh_startup'):
            window = Window(self.app, icon(), preview=True)
        window.show()
        self.app.processEvents()
        window.test.setChecked(True)
        window.on_event(dict(kind='action', button='down', gesture='短按',
            action='TOGGLE', result='测试模式 · 未发送快捷键'))
        self.assertIn('未发送', window.results['down'].text())
        self.assertIn('#e5f8ef', window.rows['down'].styleSheet())
        window.pause.setFocus()
        QTest.keyClick(window.pause, Qt.Key.Key_Return)
        QTest.keyClick(window.pause, Qt.Key.Key_Escape)
        self.assertTrue(window.isVisible())
        for n in range(70):
            window.add_log(str(n))
        self.assertEqual(window.events.count(), 50)
        for row in window.rows.values():
            self.assertGreaterEqual(row.height(), 80)
        with patch('app.QSystemTrayIcon.isSystemTrayAvailable', return_value=True):
            window.close()
        self.assertFalse(window.isVisible())
        self.assertFalse(window.exiting)
        window.show_panel()
        self.assertTrue(window.isVisible())
        window.tray.hide()
        self.app.removeEventFilter(window)
        window.deleteLater()
        self.app.processEvents()


if __name__ == '__main__':
    unittest.main()
