import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from app import BindingDialog, Window, STYLE, icon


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

    def test_key_settings_update_rows_engine_and_dialog(self):
        with patch.object(Window, 'refresh_startup'):
            window = Window(self.app, icon(), preview=True)
        window.engine = Mock()
        default = window.keys['deli_down'].text()
        window.set_binding('deli_down', 'Ctrl+F9')
        self.assertEqual(window.keys['deli_down'].text(), 'Ctrl + F9')
        self.assertEqual(window.descriptions['deli_down'].text(), '短按：自定义快捷键     长按：无功能')
        self.assertEqual(window.engine.keymap, {'deli_down': 'Ctrl+F9'})
        self.assertEqual(window.keys['deli_up'].text(), 'Esc')
        window.on_event(dict(kind='action', button='deli_down', gesture='短按',
                             action='Ctrl + F9', result='快捷键已发送'))
        self.assertIn('Ctrl + F9', window.results['deli_down'].text())
        dialog = BindingDialog(window, '得力下键', 'Ctrl+F9', default)
        self.assertTrue(dialog.modifiers['Ctrl'].isChecked())
        self.assertEqual((dialog.key.currentText(), dialog.combo), ('F9', 'Ctrl+F9'))
        dialog.modifiers['Ctrl'].setChecked(False); dialog.key.setCurrentText('无')
        self.assertFalse(dialog.save.isEnabled())
        dialog.modifiers['Win'].setChecked(True); dialog.modifiers['Shift'].setChecked(True)
        self.assertEqual(dialog.combo, 'Shift+Win')
        self.assertTrue(dialog.save.isEnabled())
        dialog.restore()
        self.assertIsNone(dialog.combo)
        dialog.deleteLater()
        window.set_binding('deli_down', None)
        self.assertEqual(window.keys['deli_down'].text(), default)
        self.assertEqual(window.descriptions['deli_down'].text(), window.defaults['deli_down'][0])
        self.assertEqual(window.engine.keymap, {})
        # Preview never touches the saved settings; the real panel saves every change.
        window.preview = False
        with patch('app.save_keymap') as save:
            window.set_binding('dji_link', 'Win+H')
            save.assert_called_once_with({'dji_link': 'Win+H'})
            save.side_effect = OSError('disk full')
            window.set_binding('dji_link', 'F13')
        self.assertIn('保存失败', window.events.item(0).text())
        self.assertEqual(window.engine.keymap, {'dji_link': 'F13'})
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
