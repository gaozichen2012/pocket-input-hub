"""Interception mapper for the keyboard-type devices in devices/*/device.json. No firmware writes. Python 3 x64 / Windows."""
import argparse
import ctypes as C
from ctypes import wintypes as W
import time
import logging
from logging.handlers import RotatingFileHandler
import threading
import queue

from profiles import ROOT, RUNTIME, load_profiles, load_settings, is_enabled, shortcut, parse_combo, scan_code


def owner(profiles, identity):
    """The keyboard profile that claims this hardware id, if any."""
    for profile in profiles:
        if profile.source == 'keyboard' and all(token in identity for token in profile.match):
            return profile
    return None


class Mapping:
    """Short-press detection for one keyboard interface of one device."""
    def __init__(self, profile, emit, feedback=None):
        self.emit = emit
        self.feedback = feedback or (lambda *args: None)
        self.block = profile.block
        self.triggers = {button.key: button.id for button in profile.buttons.values()}
        self.hints = {key: button.id for button in profile.buttons.values() for key in button.hold}
        self.alt = False
        self.down = set()
        self.held = set()
        self.quiet_until = 0

    def reset(self):
        self.alt = False
        self.down.clear()
        self.held.clear()
        self.quiet_until = 0

    def key(self, code, state, now):
        """Handle one stroke. False: the stroke is not ours and must go on to Windows."""
        up, key = bool(state & 1), (code, bool(state & 2))
        if key in self.hints:
            # A key the device sends while one of its buttons is held: feedback only, once per hold.
            if up:
                self.held.discard(key)
            else:
                if key not in self.held and now >= self.quiet_until:
                    self.feedback(self.hints[key], '长按', '无操作')
                self.held.add(key)
                self.quiet_until = now + .5
        if key == (0x38, False):
            # Presenters hold their own Alt during long-press macros (Alt+Tab, Alt+F4). Never map inside it.
            self.alt = not up
            self.down.clear()
        elif key in self.triggers:
            if not up and not self.alt:
                self.down.add(key)
            elif up:
                pressed = key in self.down
                self.down.discard(key)
                if pressed and not self.alt:
                    self.emit(self.triggers[key])
            return True
        # With "others": "block" the rest is consumed, including the device's long-press macros.
        return self.block


class Stroke(C.Structure):
    _fields_ = [('code', C.c_ushort), ('state', C.c_ushort), ('information', C.c_uint)]


class KeyboardInput(C.Structure):
    _fields_ = [('vk', W.WORD), ('scan', W.WORD), ('flags', W.DWORD),
                ('time', W.DWORD), ('extra', C.c_size_t)]


class InputUnion(C.Union):
    _fields_ = [('ki', KeyboardInput), ('padding', C.c_byte * 32)]


class Input(C.Structure):
    _fields_ = [('type', W.DWORD), ('u', InputUnion)]


class Driver:
    """Thin binding to the existing Interception API; never installs a driver."""
    def __init__(self):
        self.lib = C.CDLL(str(ROOT / 'deps/interception/library/x64/interception.dll'))
        self.predicate_type = C.CFUNCTYPE(C.c_int, C.c_int)
        signatures = {
            'create_context': ([], C.c_void_p),
            'destroy_context': ([C.c_void_p], None),
            'get_hardware_id': ([C.c_void_p, C.c_int, C.c_void_p, C.c_uint], C.c_uint),
            'set_filter': ([C.c_void_p, self.predicate_type, C.c_ushort], None),
            'get_filter': ([C.c_void_p, C.c_int], C.c_ushort),
            'wait_with_timeout': ([C.c_void_p, C.c_uint], C.c_int),
            'receive': ([C.c_void_p, C.c_int, C.POINTER(Stroke), C.c_uint], C.c_int),
            'send': ([C.c_void_p, C.c_int, C.POINTER(Stroke), C.c_uint], C.c_int),
        }
        for name, (args, result) in signatures.items():
            fn = getattr(self.lib, 'interception_' + name)
            fn.argtypes, fn.restype = args, result
        self.ctx = self.lib.interception_create_context()
        if not self.ctx:
            raise RuntimeError('驱动尚不可用，请检查安装状态或重新插拔接收器')
        self.targets = {}
        self.predicate = self.predicate_type(lambda i: int(i in self.targets))

    def identity(self, device):
        buf = C.create_unicode_buffer(1024)
        n = self.lib.interception_get_hardware_id(self.ctx, device, buf, C.sizeof(buf))
        return buf.value.upper() if n else ''

    def discover(self, profiles):
        result = {}
        for i in range(1, 11):
            hw = self.identity(i)
            if owner(profiles, hw):
                result[i] = hw
        return result

    def filter(self, targets):
        # Clear only the interfaces previously owned by this context.
        self.lib.interception_set_filter(self.ctx, self.predicate, 0)
        self.targets = dict(targets)
        self.lib.interception_set_filter(self.ctx, self.predicate, 0xFFFF)

    def read(self):
        device = self.lib.interception_wait_with_timeout(self.ctx, 25)
        if not device:
            return None
        stroke = Stroke()
        if self.lib.interception_receive(self.ctx, device, C.byref(stroke), 1) != 1:
            raise RuntimeError('读取设备输入失败')
        return device, stroke

    def forward(self, device, stroke):
        if self.lib.interception_send(self.ctx, device, C.byref(stroke), 1) != 1:
            raise RuntimeError('键盘事件发送失败')

    def tap(self, device, keys):
        """Press the virtual keys in order and release them in reverse, as strokes of this device."""
        downs = [Stroke(*scan_code(vk), 0) for vk in keys]
        strokes = (Stroke * (2 * len(downs)))(*downs, *(Stroke(s.code, s.state | 1, 0) for s in reversed(downs)))
        sent = self.lib.interception_send(self.ctx, device, strokes, len(strokes))
        if sent == len(strokes):
            return
        # Release only keys whose down event reached the keyboard stack.
        held = []
        for stroke in strokes[:sent]:
            if stroke.state & 1:
                held.pop()
            else:
                held.append(stroke)
        errors = []
        for stroke in reversed(held):
            try:
                self.forward(device, Stroke(stroke.code, stroke.state | 1, 0))
            except RuntimeError as exc:
                errors.append(str(exc))
        if errors:
            raise RuntimeError('组合键释放失败：' + '，'.join(errors))
        raise RuntimeError('组合键未完整发送')

    def close(self):
        if self.ctx:
            try:
                self.filter({})
            finally:
                self.lib.interception_destroy_context(self.ctx)
                self.ctx = None


def receiver_present(profiles):
    """Read Windows Raw Input enumeration; no keyboard hooks or interception."""
    class Device(C.Structure):
        _fields_ = [('handle', W.HANDLE), ('type', W.DWORD)]
    user = C.WinDLL('user32', use_last_error=True)
    user.GetRawInputDeviceList.argtypes = [C.POINTER(Device), C.POINTER(W.UINT), W.UINT]
    user.GetRawInputDeviceList.restype = W.UINT
    user.GetRawInputDeviceInfoW.argtypes = [W.HANDLE, W.UINT, C.c_void_p, C.POINTER(W.UINT)]
    user.GetRawInputDeviceInfoW.restype = W.UINT
    count = W.UINT()
    if user.GetRawInputDeviceList(None, C.byref(count), C.sizeof(Device)) == 0xFFFFFFFF:
        return None
    devices = (Device * count.value)()
    n = user.GetRawInputDeviceList(devices, C.byref(count), C.sizeof(Device))
    if n == 0xFFFFFFFF:
        return None
    for d in devices[:n]:
        size = W.UINT(1024)
        name = C.create_unicode_buffer(size.value)
        user.GetRawInputDeviceInfoW(d.handle, 0x20000007, name, C.byref(size))
        if owner(profiles, name.value.upper()):
            return True
    return False


# These share scan codes with the numpad. This Windows build's MapVirtualKey does not mark them extended,
# but sending them without the flag makes an arrow come out as a numpad key.
EXTENDED = frozenset(range(0x21, 0x29)) | {0x2C, 0x2D, 0x2E, 0x90}


class Sender:
    def __init__(self):
        self.user = C.WinDLL('user32', use_last_error=True)
        self.user.SendInput.argtypes = [W.UINT, C.POINTER(Input), C.c_int]
        self.user.SendInput.restype = W.UINT
        self.user.GetAsyncKeyState.argtypes = [C.c_int]
        self.user.GetAsyncKeyState.restype = C.c_short
        self.owned = []

    def key(self, vk, up=False):
        if not up and vk not in self.owned:
            self.owned.append(vk)
        # Values above 0xFF are the extended form of the low byte (numpad Enter).
        code = vk & 0xFF
        extended = vk > 0xFF or code in EXTENDED or C.windll.user32.MapVirtualKeyW(code, 4) > 0xFF
        event = Input(type=1)
        event.u.ki = KeyboardInput(code, 0, (2 if up else 0) | (1 if extended else 0), 0, 0)
        if self.user.SendInput(1, C.byref(event), C.sizeof(event)) != 1:
            raise RuntimeError('快捷键发送失败，请检查前台应用权限')
        if up and vk in self.owned:
            self.owned.remove(vk)

    def release(self):
        failures = []
        # Whatever is still held, latest press first.
        for vk in self.owned[::-1]:
            try:
                self.key(vk, True)
            except Exception as exc:
                failures.append(str(exc))
        if failures:
            raise RuntimeError('; '.join(failures))

    def modifiers_down(self):
        return any(self.user.GetAsyncKeyState(k) & 0x8000 for k in (0x10, 0x11, 0x12, 0x5B, 0x5C))

    def send(self, steps):
        """Each step is one combination: pressed in order, released in reverse. 50 ms between steps."""
        if self.modifiers_down():
            return '未执行：键盘组合键正在使用'
        try:
            for index, keys in enumerate(steps):
                if index:
                    time.sleep(.05)
                for vk in keys:
                    self.key(vk)
                if len(keys) > 1:
                    time.sleep(.04)
                for vk in keys[::-1]:
                    self.key(vk, True)
            return '快捷键已发送'
        finally:
            self.release()


class Engine:
    """One worker thread, independent state per keyboard interface. GUI receives bounded structured events."""
    def __init__(self, notify, live=True, profiles=(), settings=None):
        self.notify = notify
        self.profiles = tuple(profiles)
        # Shared with the GUI, which changes it in place: a device switched on or off, a new shortcut.
        self.settings = {} if settings is None else settings
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.testing = threading.Event()
        if not live:
            self.testing.set()
        self.last_status = None
        self.connected = ()
        self.driver = None
        self.sender = None
        self.dji_connected = False
        self.dji_presses = queue.Queue(maxsize=16)
        RUNTIME.mkdir(exist_ok=True)
        self.logger = logging.getLogger('pocket-input-hub')
        self.logger.setLevel(logging.INFO)
        if not self.logger.handlers:
            handler = RotatingFileHandler(RUNTIME / 'mapper.log', maxBytes=512000, backupCount=2, encoding='utf-8')
            handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
            self.logger.addHandler(handler)

    def enabled(self, source):
        return [p for p in self.profiles if p.source == source and is_enabled(self.settings, p)]

    def dji(self):
        """The Mic Mini profile while it is switched on."""
        return next(iter(self.enabled('dji')), None)

    def publish(self, event):
        self.logger.info('%s', event)
        self.notify(event)

    def status(self, connection, state, detail=''):
        dji = self.dji() if self.dji_connected else None
        devices = tuple(sorted(set(self.connected) | ({dji.id} if dji else set())))
        if dji:
            connection = True
            if state == 'waiting':
                state = 'paused' if self.paused.is_set() else 'testing' if self.testing.is_set() else 'running'
                detail = ''
        value = (connection, state, detail, devices)
        if value != self.last_status:
            self.last_status = value
            self.publish(dict(kind='status', connected=connection, state=state, detail=detail, devices=devices))

    def dji_click(self):
        if not self.stop.is_set() and not self.paused.is_set() and self.dji():
            try:
                self.dji_presses.put_nowait((time.monotonic(), self.testing.is_set()))
            except queue.Full:
                pass

    def process_dji(self):
        while not self.dji_presses.empty():
            stamp, testing = self.dji_presses.get_nowait()
            profile = self.dji()
            # Never replay old input after a stall or a mode change.
            if profile and time.monotonic() - stamp < .5 and testing == self.testing.is_set():
                self.action(profile, next(iter(profile.buttons)))

    def feedback(self, profile, button, gesture, result):
        self.publish(dict(kind='action', device=profile.id, button=button, gesture=gesture, result=result, action='NONE'))

    def action(self, profile, name, device=None):
        """A short press of one button: send its default, or the user's own shortcut."""
        button = profile.buttons[name]
        custom = shortcut(self.settings, profile, name)
        if custom:
            names, keys = parse_combo(custom)
            text, steps = ' + '.join(names), (keys,)
        else:
            text, steps = button.text, button.steps
        event = dict(kind='action', device=profile.id, button=name, gesture='短按', action=text)
        if self.paused.is_set() or self.stop.is_set():
            result = '未执行：映射已暂停'
        elif self.testing.is_set():
            result = '测试模式 · 未发送快捷键'
        else:
            try:
                # Only a profile's default can ask for device-level strokes; the user's own shortcuts use SendInput.
                if button.via == 'driver' and not custom:
                    if self.sender.modifiers_down():
                        result = '未执行：键盘组合键正在使用'
                    else:
                        self.driver.tap(device, steps[0])
                        result = '快捷键已发送'
                else:
                    result = self.sender.send(steps)
            except Exception as exc:
                self.publish(dict(event, result=str(exc)))
                raise
        self.publish(dict(event, result=result))

    def run(self):
        kernel = C.WinDLL('kernel32', use_last_error=True)
        kernel.CreateMutexW.argtypes = [C.c_void_p, W.BOOL, W.LPCWSTR]
        kernel.CreateMutexW.restype = W.HANDLE
        kernel.CloseHandle.argtypes = [W.HANDLE]
        mutex = kernel.CreateMutexW(None, False, 'Local\\PocketInputHubMapper')
        if not mutex or C.get_last_error() == 183:
            if mutex:
                kernel.CloseHandle(mutex)
            self.status(None, 'error', '已有映射进程运行，请先停止后重试')
            self.publish(dict(kind='stopped'))
            return
        mappings = {}
        targets, applied, mode = {}, {}, None
        check_at = 0
        connected = None
        try:
            self.sender = Sender()
            while not self.stop.is_set() and not (RUNTIME / 'STOP').exists():
                self.process_dji()
                now = time.monotonic()
                desired_mode = (self.paused.is_set(), self.testing.is_set())
                if desired_mode != mode:
                    for mapping in mappings.values():
                        mapping.reset()
                    mode = desired_mode
                    check_at = 0
                if now >= check_at:
                    check_at = now + 1
                    # Devices switched off in the panel are neither looked for nor filtered.
                    keyboards = self.enabled('keyboard')
                    connected = receiver_present(keyboards)
                    if not connected:
                        if self.driver:
                            self.driver.close(); self.driver = None
                        targets, applied = {}, {}
                        mappings.clear()
                        self.connected = ()
                        self.status(connected, 'waiting', '设备枚举暂不可用' if connected is None else
                                    '等待接收器接入' if keyboards else '没有启用需要拦截的设备')
                    else:
                        if not self.driver:
                            try:
                                self.driver = Driver()
                            except (OSError, RuntimeError) as exc:
                                self.status(True, 'error', str(exc))
                                self.stop.wait(1)
                                continue
                        current = self.driver.discover(keyboards)
                        if current != targets:
                            owners = {i: owner(keyboards, hw) for i, hw in current.items()}
                            mappings = {i: Mapping(profile,
                                                   lambda button, profile=profile, device=i: self.action(profile, button, device),
                                                   lambda *args, profile=profile: self.feedback(profile, *args))
                                        for i, profile in owners.items()}
                            targets = current
                            self.connected = tuple(sorted({profile.id for profile in owners.values()}))
                        if not targets:
                            self.driver.close(); self.driver = None
                            applied = {}
                            self.status(True, 'preparing', '正在等待驱动识别键盘接口')
                        else:
                            wanted = {} if self.paused.is_set() else targets
                            if wanted != applied:
                                self.driver.filter(wanted)
                                applied = dict(wanted)
                            state = 'paused' if mode[0] else 'testing' if mode[1] else 'running'
                            self.status(True, state)
                if not self.driver or not applied:
                    self.stop.wait(.1)
                    continue
                item = self.driver.read()
                if item:
                    device, stroke = item
                    if device not in targets or self.driver.identity(device) != targets[device]:
                        self.driver.forward(device, stroke)
                        self.driver.close(); self.driver = None
                        targets, applied = {}, {}
                        mappings.clear()
                        self.connected = ()
                        check_at = 0
                        continue
                    if not mappings[device].key(stroke.code, stroke.state, time.monotonic()):
                        self.driver.forward(device, stroke)
        except Exception as exc:
            self.paused.set()
            self.status(connected, 'error', str(exc))
        finally:
            try:
                if self.sender:
                    self.sender.release()
            except Exception as exc:
                self.status(connected, 'error', str(exc))
            finally:
                try:
                    if self.driver:
                        self.driver.close()
                finally:
                    kernel.CloseHandle(mutex)
                    self.publish(dict(kind='stopped'))


def run(args):
    profiles = load_profiles(report=print)
    engine = Engine(print, live=args.live, profiles=profiles, settings=load_settings(profiles, report=print))
    timer = threading.Timer(args.seconds, engine.stop.set) if args.seconds > 0 else None
    if timer:
        timer.start()
    try:
        engine.run()
    except KeyboardInterrupt:
        engine.stop.set()
    finally:
        if timer:
            timer.cancel()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--seconds', type=int, default=300, help='0 = until stopped')
    run(parser.parse_args())
