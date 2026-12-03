"""Show which device a key press comes from and its scan code, for writing a devices/*/device.json.

Passive: Windows Raw Input only. Nothing is intercepted, changed, saved or sent. It lists presses from
every keyboard while it runs, so close it when you are done.
"""
import argparse
import ctypes as C
from ctypes import wintypes as W
import re
import signal
import sys

from PySide6.QtCore import QAbstractNativeEventFilter, QTimer
from PySide6.QtWidgets import QApplication, QWidget

from dji_input import Header, Registration
from profiles import KEYS


class Keyboard(C.Structure):
    _fields_ = [('code', W.USHORT), ('flags', W.USHORT), ('reserved', W.USHORT),
                ('vk', W.USHORT), ('message', W.UINT), ('extra', W.ULONG)]


def describe(name, code, flags, vk):
    """One line for a key press: the scan code as device.json wants it, the key, and the device's hardware id."""
    key = ('E0 ' if flags & 2 else '') + '%02X' % code
    ident = re.search(r'VID_[0-9A-F]{4}&PID_[0-9A-F]{4}(&MI_[0-9A-F]{2})?', name)
    label = next((text for text, value in KEYS.items() if value == vk), 'VK %02X' % vk)
    return '%-6s  %-10s  %s' % (key, label, ident[0] if ident else '没有 VID/PID，不能添加：' + name)


class Listener(QAbstractNativeEventFilter):
    def __init__(self, hwnd):
        super().__init__()
        self.hwnd = hwnd
        self.down = set()
        self.user = C.WinDLL('user32', use_last_error=True)
        self.user.RegisterRawInputDevices.argtypes = [C.POINTER(Registration), W.UINT, W.UINT]
        self.user.RegisterRawInputDevices.restype = W.BOOL
        self.user.GetRawInputData.argtypes = [W.HANDLE, W.UINT, C.c_void_p, C.POINTER(W.UINT), W.UINT]
        self.user.GetRawInputData.restype = W.UINT
        self.user.GetRawInputDeviceInfoW.argtypes = [W.HANDLE, W.UINT, C.c_void_p, C.POINTER(W.UINT)]
        self.user.GetRawInputDeviceInfoW.restype = W.UINT
        # Keyboards (usage page 1, usage 6), also while another window has the focus.
        registration = Registration(1, 6, 0x100, hwnd)
        if not self.user.RegisterRawInputDevices(C.byref(registration), 1, C.sizeof(registration)):
            raise C.WinError(C.get_last_error())

    def nativeEventFilter(self, event_type, message):
        msg = W.MSG.from_address(int(message))
        if msg.message != 0xff or msg.hWnd != self.hwnd:
            return False, 0
        size = W.UINT()
        header_size = C.sizeof(Header)
        self.user.GetRawInputData(msg.lParam, 0x10000003, None, C.byref(size), header_size)
        if size.value < header_size + C.sizeof(Keyboard):
            return False, 0
        buf = C.create_string_buffer(size.value)
        if self.user.GetRawInputData(msg.lParam, 0x10000003, buf, C.byref(size), header_size) == 0xffffffff:
            return False, 0
        header = Header.from_buffer(buf)
        if header.type != 1:
            return False, 0
        key = Keyboard.from_buffer(buf, header_size)
        held = (header.device, key.code, key.flags & 2)
        if key.flags & 1:
            self.down.discard(held)
        elif held not in self.down:
            # A held key repeats; print each press once.
            self.down.add(held)
            length = W.UINT(1024)
            name = C.create_unicode_buffer(length.value)
            self.user.GetRawInputDeviceInfoW(header.device, 0x20000007, name, C.byref(length))
            print(describe(name.value.upper(), key.code, key.flags, key.vk), flush=True)
        return False, 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--seconds', type=int, default=60, help='0 = until Ctrl+C')
    args = parser.parse_args()
    # Let Ctrl+C end the Qt event loop.
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication(sys.argv)
    window = QWidget()
    listener = Listener(int(window.winId()))
    app.installNativeEventFilter(listener)
    print('按一下新设备上的每个按键（%s）。面板正在运行且该设备已启用时，按键会被拦截，这里看不到；先关掉它或退出面板。'
          % ('%d 秒后自动结束' % args.seconds if args.seconds else 'Ctrl+C 结束'))
    print('%-6s  %-10s  %s' % ('key', '按键', 'match'), flush=True)
    if args.seconds:
        QTimer.singleShot(args.seconds * 1000, app.quit)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
