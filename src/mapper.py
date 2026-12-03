"""LP878 and Deli Interception mapper. No firmware writes. Python 3 x64 / Windows."""
import argparse
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
import time
import logging
from logging.handlers import RotatingFileHandler
import threading
import queue

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
KEYMAP = RUNTIME / 'keymap.json'
TARGET = 'VID_2B89&PID_0043'
DELI_TARGET = 'VID_45A8&PID_1701'

BUTTONS = ('top', 'up', 'down', 'deli_up', 'deli_down', 'deli_tab', 'deli_enter', 'dji_link')
MODIFIERS = {'左 Ctrl': 0xA2, '右 Ctrl': 0xA3, '左 Shift': 0xA0, '右 Shift': 0xA1,
             '左 Alt': 0xA4, '右 Alt': 0xA5, '左 Win': 0x5B, '右 Win': 0x5C}
KEYS = {'Esc': 0x1B, 'Enter': 0x0D, 'Tab': 0x09, 'Space': 0x20, 'Backspace': 0x08,
        'Delete': 0x2E, 'Insert': 0x2D, 'Home': 0x24, 'End': 0x23, 'PageUp': 0x21, 'PageDown': 0x22,
        'Left': 0x25, 'Up': 0x26, 'Right': 0x27, 'Down': 0x28,
        **{'F%d' % n: 0x6F + n for n in range(1, 25)},
        **{chr(c): c for c in range(0x41, 0x5B)}, **{chr(c): c for c in range(0x30, 0x3A)}}
# Navigation keys share scan codes with the numeric keypad, right Ctrl / Alt with the left ones:
# these need the extended flag.
EXTENDED = frozenset(range(0x21, 0x29)) | {0x2D, 0x2E, 0xA3, 0xA5}


def parse_combo(text):
    """'f9 + 右alt+左 Ctrl' -> (('左 Ctrl', '右 Alt', 'F9'), (0xA2, 0xA5, 0x78)): modifiers first, at most one other key."""
    known = {name.replace(' ', '').upper(): name for name in (*MODIFIERS, *KEYS)}
    tokens = {token.replace(' ', '').upper() for token in text.split('+')}
    if not tokens <= known.keys():
        raise ValueError('无法识别的按键：' + text)
    names = tuple(name for token, name in known.items() if token in tokens)
    if sum(name in KEYS for name in names) > 1:
        raise ValueError('除 Ctrl / Shift / Alt / Win 外只能有一个按键：' + text)
    return names, tuple({**MODIFIERS, **KEYS}[name] for name in names)


def load_keymap(path=KEYMAP, report=lambda message: None):
    """Custom short-press combos by button name. Buttons without a valid entry keep the built-in mapping."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            raise ValueError
    except (OSError, ValueError):
        report('按键设置文件无法读取，已使用默认按键：' + str(path))
        return {}
    keymap = {}
    for button, text in data.items():
        try:
            if button not in BUTTONS:
                raise ValueError
            keymap[button] = '+'.join(parse_combo(text)[0])
        except (ValueError, AttributeError):
            report('按键设置中的 %s 无效，已忽略' % button)
    return keymap


def save_keymap(keymap, path=KEYMAP):
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(keymap, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)


def device_family(identity):
    if TARGET in identity:
        return 'ugreen'
    if DELI_TARGET in identity and 'MI_00' in identity:
        return 'deli'
    return None


class Mapping:
    def __init__(self, emit, feedback=None, family="ugreen"):
        self.emit = emit
        self.family = family
        self.feedback = feedback or (lambda *args: None)
        self.alt = False
        self.down = set()
        self.upper_until = 0

    def reset(self, reason):
        self.alt = False
        self.down.clear()
        self.upper_until = 0
        self.emit('RESET ' + reason)

    def deli_key(self, code, state):
        up, ext = bool(state & 1), bool(state & 2)
        if code == 0x38 and not ext:
            self.alt = not up
            self.down.clear()
            return
        action = {(0x49, True): 'ESC', (0x51, True): 'LEFT_CTRL_SHIFT_WIN',
                  (0x0F, False): 'TAB_ENTER', (0x1C, False): 'ENTER'}.get((code, ext))
        if action:
            if not up and not self.alt:
                self.down.add((code, ext))
            elif up:
                pressed = (code, ext) in self.down
                self.down.discard((code, ext))
                if pressed and not self.alt:
                    self.emit(action)
        # Device-generated Esc, B and Alt macros are consumed without output.

    def key(self, code, state, now):
        if self.family == 'deli':
            self.deli_key(code, state)
            return
        up, ext = bool(state & 1), bool(state & 2)
        if code == 0x38 and not ext:
            if not up and not self.alt and now >= self.upper_until:
                self.feedback('top', '长按', '无操作')
            self.alt = not up
            # Top-button long press emits Alt plus repeated Tab. Never map these.
            self.down.discard(0x0F)
            return
        action = ('ESC' if code == 0x0F and not ext else
                  'ENTER' if code == 0x49 and ext else
                  'TOGGLE' if code == 0x51 and ext else None)
        if action:
            if not up and not self.alt:
                self.down.add(code)
            elif up:
                pressed = code in self.down
                self.down.discard(code)
                if pressed and not self.alt:
                    self.emit(action)
        if not up and code in (0x01, 0x5B, 0x5C, 0x3F):
            if now >= self.upper_until:
                self.feedback('up', '长按', '无操作')
            self.upper_until = now + .5
        if not up and code == 0x30:
            self.feedback('down', '长按', '无操作')
        # Consume all other presenter strokes, including its long-press macros.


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

    def discover(self):
        result = {}
        for i in range(1, 11):
            hw = self.identity(i)
            if device_family(hw):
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

    def tap_left_ctrl_shift_win(self, device):
        strokes = (Stroke * 6)(Stroke(0x1D, 0, 0), Stroke(0x2A, 0, 0),
                               Stroke(0x5B, 2, 0), Stroke(0x5B, 3, 0),
                               Stroke(0x2A, 1, 0), Stroke(0x1D, 1, 0))
        sent = self.lib.interception_send(self.ctx, device, strokes, len(strokes))
        if sent == len(strokes):
            return
        # Release only modifiers whose down event reached the keyboard stack.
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
        raise RuntimeError('左 Ctrl + 左 Shift + 左 Win 未完整发送')

    def close(self):
        if self.ctx:
            try:
                self.filter({})
            finally:
                self.lib.interception_destroy_context(self.ctx)
                self.ctx = None


def receiver_present():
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
        if device_family(name.value.upper()):
            return True
    return False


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
        event = Input(type=1)
        event.u.ki = KeyboardInput(vk, 0, (2 if up else 0) | (1 if vk in EXTENDED else 0), 0, 0)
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

    def send_combo(self, keys):
        """Custom combination: press in order, release in reverse."""
        if self.modifiers_down():
            return '未执行：键盘组合键正在使用'
        try:
            for vk in keys:
                self.key(vk)
            if len(keys) > 1:
                time.sleep(.04)
            for vk in keys[::-1]:
                self.key(vk, True)
            return '快捷键已发送'
        finally:
            self.release()

    def send(self, action):
        if self.modifiers_down():
            return '未执行：键盘组合键正在使用'
        try:
            if action in ('ESC', 'ENTER'):
                vk = 0x1B if action == 'ESC' else 0x0D
                self.key(vk); self.key(vk, True)
            elif action == 'TAB_ENTER':
                self.key(0x09); self.key(0x09, True)
                time.sleep(.05)
                self.key(0x0D); self.key(0x0D, True)
            elif action == 'TOGGLE':
                self.key(0x10); self.key(0x11); self.key(0x5B)
                time.sleep(.04)
                self.key(0x5B, True); self.key(0x11, True); self.key(0x10, True)
            else:
                raise ValueError('未知动作')
            return '快捷键已发送'
        finally:
            self.release()


class Engine:
    """One worker thread, independent state per keyboard interface. GUI receives bounded structured events."""
    def __init__(self, notify, live=True, keymap=None):
        self.notify = notify
        # Button name -> custom combo text; the GUI replaces this dict when settings change.
        self.keymap = keymap or {}
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.testing = threading.Event()
        if not live:
            self.testing.set()
        self.last_status = None
        self.active_family = "ugreen"
        self.families = ()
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

    def publish(self, event):
        self.logger.info('%s', event)
        self.notify(event)

    def status(self, connection, state, detail=''):
        families = tuple(sorted(set(self.families) | ({'dji'} if self.dji_connected else set())))
        if self.dji_connected:
            connection = True
            if state == 'waiting':
                state = 'paused' if self.paused.is_set() else 'testing' if self.testing.is_set() else 'running'
                detail = ''
        value = (connection, state, detail, families)
        if value != self.last_status:
            self.last_status = value
            self.publish(dict(kind='status', connected=connection, state=state, detail=detail, families=families))

    def dji_click(self):
        if not self.stop.is_set() and not self.paused.is_set():
            try:
                self.dji_presses.put_nowait((time.monotonic(), self.testing.is_set()))
            except queue.Full:
                pass

    def process_dji(self):
        while not self.dji_presses.empty():
            stamp, testing = self.dji_presses.get_nowait()
            # Never replay old input after a stall or a mode change.
            if time.monotonic() - stamp < .5 and testing == self.testing.is_set():
                self.active_family = 'dji'
                self.action('TOGGLE')

    def feedback(self, button, gesture, result):
        self.publish(dict(kind='action', button=button, gesture=gesture, result=result, action='NONE'))

    def action(self, action, device=None):
        if action.startswith('RESET'):
            return
        button = ({'TOGGLE': 'dji_link'} if self.active_family == 'dji' else
                  {'ESC': 'deli_up', 'ENTER': 'deli_enter', 'LEFT_CTRL_SHIFT_WIN': 'deli_down',
                   'TAB_ENTER': 'deli_tab'} if self.active_family == 'deli' else
                  {'ESC': 'top', 'ENTER': 'up', 'TOGGLE': 'down'})[action]
        combo = self.keymap.get(button)
        if combo:
            action = combo.replace('+', ' + ')
        if self.paused.is_set() or self.stop.is_set():
            result = '未执行：映射已暂停'
        elif self.testing.is_set():
            result = '测试模式 · 未发送快捷键'
        else:
            try:
                if combo:
                    result = self.sender.send_combo(parse_combo(combo)[1])
                elif action == 'LEFT_CTRL_SHIFT_WIN':
                    if self.sender.modifiers_down():
                        result = '未执行：键盘组合键正在使用'
                    else:
                        self.driver.tap_left_ctrl_shift_win(device)
                        result = '左 Ctrl + 左 Shift + 左 Win 已发送'
                else:
                    result = self.sender.send(action)
            except Exception as exc:
                self.publish(dict(kind='action', button=button, gesture='短按', action=action, result=str(exc)))
                raise
        self.publish(dict(kind='action', button=button, gesture='短按', action=action, result=result))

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
                        mapping.reset('mode changed')
                    mode = desired_mode
                    check_at = 0
                if now >= check_at:
                    check_at = now + 1
                    connected = receiver_present()
                    if not connected:
                        if self.driver:
                            self.driver.close(); self.driver = None
                        targets, applied = {}, {}
                        mappings.clear()
                        self.families = ()
                        self.status(connected, 'waiting', '等待接收器接入' if connected is False else '设备枚举暂不可用')
                    else:
                        if not self.driver:
                            try:
                                self.driver = Driver()
                            except (OSError, RuntimeError) as exc:
                                self.status(True, 'error', str(exc))
                                self.stop.wait(1)
                                continue
                        current = self.driver.discover()
                        if current != targets:
                            mappings = {i: Mapping(lambda action, device=i: self.action(action, device),
                                                   self.feedback, device_family(hw))
                                        for i, hw in current.items()}
                            targets = current
                            self.families = tuple(sorted({device_family(hw) for hw in current.values()}))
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
                        self.families = ()
                        check_at = 0
                        continue
                    self.active_family = device_family(targets[device])
                    mappings[device].key(stroke.code, stroke.state, time.monotonic())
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
    engine = Engine(print, live=args.live, keymap=load_keymap(report=print))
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
