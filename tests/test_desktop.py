import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from app import Window, STYLE, icon


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setStyleSheet(STYLE)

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
            self.assertGreaterEqual(row.height(), 94)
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
