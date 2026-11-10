"""LP878-only Interception mapper. No firmware writes. Python 3 x64 / Windows."""
import argparse
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import time

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
TARGET = 'VID_2B89&PID_0043'


class Mapping:
    def __init__(self, emit):
        self.emit = emit
        self.alt = False
        self.down = set()

    def reset(self, reason):
        self.alt = False
        self.down.clear()
        self.emit('RESET ' + reason)

    def key(self, code, state, now):
        up, ext = bool(state & 1), bool(state & 2)
        if code == 0x38 and not ext:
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




def run(args):
    if C.sizeof(C.c_void_p) != 8:
        raise RuntimeError('64-bit Python required')
    user = C.WinDLL('user32', use_last_error=True)
    kernel = C.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [C.c_void_p, W.BOOL, W.LPCWSTR]
    kernel.CreateMutexW.restype = W.HANDLE
    kernel.CloseHandle.argtypes = [W.HANDLE]
    mutex = kernel.CreateMutexW(None, False, 'Local\\LP878Mapper')
    if not mutex or C.get_last_error() == 183:
        raise RuntimeError('Mapper already running, or mutex unavailable')
    user.SendInput.argtypes = [W.UINT, C.POINTER(Input), C.c_int]
    user.SendInput.restype = W.UINT
    user.GetAsyncKeyState.argtypes = [C.c_int]
    user.GetAsyncKeyState.restype = C.c_short
    lib = C.CDLL(str(ROOT / 'deps/interception/library/x64/interception.dll'))
    lib.interception_create_context.restype = C.c_void_p
    lib.interception_destroy_context.argtypes = [C.c_void_p]
    predtype = C.CFUNCTYPE(C.c_int, C.c_int)
    lib.interception_set_filter.argtypes = [C.c_void_p, predtype, C.c_ushort]
    lib.interception_get_hardware_id.argtypes = [C.c_void_p, C.c_int, C.c_void_p, C.c_uint]
    lib.interception_wait_with_timeout.argtypes = [C.c_void_p, C.c_uint]
    lib.interception_receive.argtypes = [C.c_void_p, C.c_int, C.POINTER(Stroke), C.c_uint]
    lib.interception_send.argtypes = [C.c_void_p, C.c_int, C.POINTER(Stroke), C.c_uint]
    ctx = lib.interception_create_context()
    if not ctx:
        raise RuntimeError('Interception not available. No keys intercepted.')
    RUNTIME.mkdir(exist_ok=True)
    log = (RUNTIME / 'mapper.log').open('a', encoding='utf-8', buffering=1)
    owned = set()
    def report(s):
        line = time.strftime('%Y-%m-%d %H:%M:%S') + ' ' + s
        print(line, flush=True)
        log.write(line + '\n')
    def identity(dev):
        b = C.create_unicode_buffer(1024)
        n = lib.interception_get_hardware_id(ctx, dev, b, C.sizeof(b))
        return b.value.upper() if n else ''
    def key(vk, up=False):
        if not up:
            owned.add(vk)
        item = Input(type=1)
        item.u.ki = KeyboardInput(vk, 0, 2 if up else 0, 0, 0)
        if user.SendInput(1, C.byref(item), C.sizeof(item)) != 1:
            raise RuntimeError('SendInput failed; stopping and releasing keys')
        if up:
            owned.discard(vk)
    def release():
        for vk in (0x10, 0x5B, 0x11, 0x0D, 0x1B):
            if vk in owned:
                try:
                    key(vk, True)
                except Exception as e:
                    report(str(e))
    def emit(action):
        report(('LIVE ' if args.live else 'DRY ') + action)
        if not args.live:
            return True
        if action.startswith('RESET'):
            return True
        if any(user.GetAsyncKeyState(v) & 0x8000 for v in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
            report('SKIPPED: modifier already held; release keyboard modifiers first')
            return False
        if action == 'ENTER':
            key(0x0D); key(0x0D, True)
        elif action == 'ESC':
            key(0x1B); key(0x1B, True)
        elif action == 'TOGGLE':
            # Shift first avoids transient Ctrl+Win hold-mode activation on entry.
            key(0x10); key(0x11); key(0x5B)
            time.sleep(.04)
            key(0x5B, True); key(0x11, True); key(0x10, True)
        return True
    targets = {i: identity(i) for i in range(1, 11) if TARGET in identity(i)}
    mapping = Mapping(emit)
    predicate = predtype(lambda dev: int(dev in targets))
    try:
        if not targets:
            raise RuntimeError('LP878 not found; no filters enabled')
        for dev, hw in targets.items():
            report('TARGET %d %s' % (dev, hw))
        lib.interception_set_filter(ctx, predicate, 0xFFFF)
        report('READY ' + ('LIVE' if args.live else 'DRY') + '; stop file: STOP; automatic stop %ds' % args.seconds)
        start = check = time.monotonic()
        while time.monotonic() - start < args.seconds:
            if (RUNTIME / 'STOP').exists():
                report('STOP requested')
                break
            now = time.monotonic()
            if now - check >= .5:
                check = now
                if any(identity(i) != hw for i, hw in targets.items()):
                    report('Device changed/disconnected; stopping')
                    break
            dev = lib.interception_wait_with_timeout(ctx, 20)
            if not dev:
                continue
            stroke = Stroke()
            if lib.interception_receive(ctx, dev, C.byref(stroke), 1) != 1:
                raise RuntimeError('Failed to receive stroke')
            if dev not in targets or identity(dev) != targets[dev]:
                lib.interception_send(ctx, dev, C.byref(stroke), 1)
                report('Non-target/device changed; stopping without mapping')
                break
            mapping.key(stroke.code, stroke.state, time.monotonic())
    finally:
        mapping.reset('exit')
        release()
        lib.interception_set_filter(ctx, predicate, 0)
        lib.interception_destroy_context(ctx)
        kernel.CloseHandle(mutex)
        report('STOPPED; presenter filters removed')
        log.close()


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--live', action='store_true', help='send actual shortcuts; default dry-run')
    p.add_argument('--seconds', type=int, default=300)
    args = p.parse_args()
    run(args)
