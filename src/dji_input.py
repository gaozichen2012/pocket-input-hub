"""Mic Mini Raw Input and the explicitly authorized global volume-up block."""
import ctypes as C
from ctypes import wintypes as W

from PySide6.QtCore import QAbstractNativeEventFilter

TARGET = 'VID_2CA3&PID_4011&MI_00&COL01'


class KeyboardEvent(C.Structure):
    _fields_ = [('vk', W.DWORD), ('scan', W.DWORD), ('flags', W.DWORD),
                ('time', W.DWORD), ('extra', C.c_size_t)]


class VolumeUpBlocker:
    """Block VK_VOLUME_UP only, including the HID service's injected events.

    Lives on the desktop GUI message thread. The callback performs no I/O or
    waiting, and does not interfere with the separate Raw Input recording path.
    While a shortcut field is recording, ``listener`` sees physical keys only;
    the hook still lets them through, and nothing is stored here.
    """
    def __init__(self):
        self.user = C.WinDLL('user32', use_last_error=True)
        kernel = C.WinDLL('kernel32', use_last_error=True)
        callback_type = C.WINFUNCTYPE(C.c_ssize_t, C.c_int, W.WPARAM, W.LPARAM)
        self.user.SetWindowsHookExW.argtypes = [C.c_int, callback_type, W.HINSTANCE, W.DWORD]
        self.user.SetWindowsHookExW.restype = W.HANDLE
        self.user.CallNextHookEx.argtypes = [W.HANDLE, C.c_int, W.WPARAM, W.LPARAM]
        self.user.CallNextHookEx.restype = C.c_ssize_t
        self.user.UnhookWindowsHookEx.argtypes = [W.HANDLE]
        self.user.UnhookWindowsHookEx.restype = W.BOOL
        kernel.GetModuleHandleW.argtypes = [W.LPCWSTR]
        kernel.GetModuleHandleW.restype = W.HMODULE
        self.module = kernel.GetModuleHandleW(None)
        self.callback = callback_type(self.handle)
        self.listener = None
        self.hook = self._install()

    def _install(self):
        hook = self.user.SetWindowsHookExW(13, self.callback, self.module, 0)
        if not hook:
            raise C.WinError(C.get_last_error())
        return hook

    def promote(self):
        """Reinstall so this hook runs before hooks that were installed earlier."""
        if not self.hook:
            return
        if not self.user.UnhookWindowsHookEx(self.hook):
            raise C.WinError(C.get_last_error())
        self.hook = None
        self.hook = self._install()

    def handle(self, code, message, data):
        if code >= 0 and message in (0x100, 0x101, 0x104, 0x105):
            key = KeyboardEvent.from_address(data)
            if key.vk == 0xaf:
                return 1
            # 0x10 injected, 0x02 injected from a lower integrity process. Skip both.
            listener = getattr(self, 'listener', None)
            if listener is not None and not key.flags & 0x12:
                listener(key.vk, key.scan, bool(key.flags & 1), message in (0x100, 0x104))
        return self.user.CallNextHookEx(None, code, message, data)

    def close(self):
        if self.hook:
            if not self.user.UnhookWindowsHookEx(self.hook):
                raise C.WinError(C.get_last_error())
            self.hook = None


class RawDevice(C.Structure):
    _fields_ = [('handle', W.HANDLE), ('type', W.DWORD)]


class Registration(C.Structure):
    _fields_ = [('page', W.USHORT), ('usage', W.USHORT),
                ('flags', W.DWORD), ('target', W.HWND)]


class Header(C.Structure):
    _fields_ = [('type', W.DWORD), ('size', W.DWORD),
                ('device', W.HANDLE), ('param', W.WPARAM)]


class DjiReports:
    def __init__(self, click):
        self.click = click
        self.down = set()

    def report(self, device, data):
        # Verified report ID 6, one press followed by one release per click.
        if data == b'\x06\x01\x00':
            if device not in self.down:
                self.down.add(device)
                self.click()
        elif data == b'\x06\x00\x00':
            self.down.discard(device)


class DjiInput(QAbstractNativeEventFilter):
    def __init__(self, app, hwnd, click):
        super().__init__()
        self.app = app
        self.hwnd = hwnd
        self.reports = DjiReports(click)
        self.user = C.WinDLL('user32', use_last_error=True)
        self.user.RegisterRawInputDevices.argtypes = [C.POINTER(Registration), W.UINT, W.UINT]
        self.user.RegisterRawInputDevices.restype = W.BOOL
        self.user.GetRawInputData.argtypes = [W.HANDLE, W.UINT, C.c_void_p, C.POINTER(W.UINT), W.UINT]
        self.user.GetRawInputData.restype = W.UINT
        self.user.GetRawInputDeviceInfoW.argtypes = [W.HANDLE, W.UINT, C.c_void_p, C.POINTER(W.UINT)]
        self.user.GetRawInputDeviceInfoW.restype = W.UINT
        self.user.GetRawInputDeviceList.argtypes = [C.POINTER(RawDevice), C.POINTER(W.UINT), W.UINT]
        self.user.GetRawInputDeviceList.restype = W.UINT
        registration = Registration(0x0c, 1, 0x100, hwnd)
        if not self.user.RegisterRawInputDevices(C.byref(registration), 1, C.sizeof(registration)):
            raise C.WinError(C.get_last_error())
        app.installNativeEventFilter(self)

    def name(self, handle):
        size = W.UINT(1024)
        name = C.create_unicode_buffer(size.value)
        if self.user.GetRawInputDeviceInfoW(handle, 0x20000007, name, C.byref(size)) == 0xffffffff:
            return ''
        return name.value.upper()

    def present(self):
        count = W.UINT()
        if self.user.GetRawInputDeviceList(None, C.byref(count), C.sizeof(RawDevice)) == 0xffffffff:
            raise C.WinError(C.get_last_error())
        devices = (RawDevice * count.value)()
        n = self.user.GetRawInputDeviceList(devices, C.byref(count), C.sizeof(RawDevice))
        if n == 0xffffffff:
            raise C.WinError(C.get_last_error())
        handles = {d.handle for d in devices[:n] if d.type == 2 and TARGET in self.name(d.handle)}
        self.reports.down.intersection_update(handles)
        return bool(handles)

    def nativeEventFilter(self, event_type, message):
        msg = W.MSG.from_address(int(message))
        if msg.message != 0xff or msg.hWnd != self.hwnd:
            return False, 0
        size = W.UINT()
        header_size = C.sizeof(Header)
        self.user.GetRawInputData(msg.lParam, 0x10000003, None, C.byref(size), header_size)
        if size.value < header_size + 8:
            return False, 0
        buf = C.create_string_buffer(size.value)
        if self.user.GetRawInputData(msg.lParam, 0x10000003, buf, C.byref(size), header_size) == 0xffffffff:
            return False, 0
        header = Header.from_buffer(buf)
        if header.type == 2 and TARGET in self.name(header.device):
            raw = buf.raw[header_size:]
            length = int.from_bytes(raw[:4], 'little')
            count = int.from_bytes(raw[4:8], 'little')
            if length == 3 and count <= (len(raw) - 8) // length:
                for i in range(count):
                    self.reports.report(header.device, raw[8+i*length:8+(i+1)*length])
        return False, 0

    def close(self):
        self.app.removeNativeEventFilter(self)
        registration = Registration(0x0c, 1, 1, None)
        self.user.RegisterRawInputDevices(C.byref(registration), 1, C.sizeof(registration))
