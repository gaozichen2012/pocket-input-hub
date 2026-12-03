"""Device profiles (devices/*/device.json) and the user's settings (runtime/settings.json)."""
import ctypes as C
import json
import re
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'runtime'
DEVICES = ROOT / 'devices'
SETTINGS = RUNTIME / 'settings.json'

# A plain name sends the generic key; 左 / 右 name one side. The panel always records a side.
MODIFIERS = {'Ctrl': 0x11, 'Shift': 0x10, 'Alt': 0x12, 'Win': 0x5B,
             '左 Ctrl': 0xA2, '右 Ctrl': 0xA3, '左 Shift': 0xA0, '右 Shift': 0xA1,
             '左 Alt': 0xA4, '右 Alt': 0xA5, '左 Win': 0x5B, '右 Win': 0x5C}
# Every virtual key Windows can report. NumEnter shares Enter's code; 0x100 marks the extended (numpad) one.
KEYS = {'Esc': 0x1B, 'Enter': 0x0D, 'NumEnter': 0x10D, 'Tab': 0x09, 'Space': 0x20, 'Backspace': 0x08,
        'Delete': 0x2E, 'Insert': 0x2D, 'Home': 0x24, 'End': 0x23, 'PageUp': 0x21, 'PageDown': 0x22,
        'Left': 0x25, 'Up': 0x26, 'Right': 0x27, 'Down': 0x28, 'Pause': 0x13, 'CapsLock': 0x14,
        'PrintScreen': 0x2C, 'Menu': 0x5D, 'NumLock': 0x90, 'ScrollLock': 0x91,
        ';': 0xBA, '=': 0xBB, ',': 0xBC, '-': 0xBD, '.': 0xBE, '/': 0xBF, '`': 0xC0,
        '[': 0xDB, '\\': 0xDC, ']': 0xDD, "'": 0xDE,
        **{'Num%d' % n: 0x60 + n for n in range(10)},
        'NumMul': 0x6A, 'NumAdd': 0x6B, 'NumSub': 0x6D, 'NumDot': 0x6E, 'NumDiv': 0x6F,
        'VolumeMute': 0xAD, 'VolumeDown': 0xAE, 'VolumeUp': 0xAF,
        'MediaNext': 0xB0, 'MediaPrev': 0xB1, 'MediaStop': 0xB2, 'MediaPlay': 0xB3,
        **{'F%d' % n: 0x6F + n for n in range(1, 25)},
        **{chr(c): c for c in range(0x41, 0x5B)}, **{chr(c): c for c in range(0x30, 0x3A)}}
# Left/right names come last, so a code that has both shows the specific one.
BY_VK = {vk: name for name, vk in {**MODIFIERS, **KEYS}.items()}


def key_text(vk):
    """Stable name for a virtual key Windows reported. None only when it is not a key (for example an IME placeholder)."""
    if vk in BY_VK:
        return BY_VK[vk]
    if isinstance(vk, int) and 1 <= vk <= 0xFE and vk not in (0xE5, 0xE7):
        return 'VK%02X' % vk
    return None


def key_code(name):
    if name in MODIFIERS:
        return MODIFIERS[name]
    if name in KEYS:
        return KEYS[name]
    found = re.fullmatch(r'VK([0-9A-F]{2})', name)
    if found and key_text(int(found[1], 16)) == name:
        return int(found[1], 16)
    raise KeyError(name)


def parse_combo(text):
    """'f9+右alt+左 Ctrl' -> (('右 Alt', '左 Ctrl', 'F9'), (0xA5, 0xA2, 0x78)).

    Modifiers keep the written order, which is the order they are pressed in; at most one other key, pressed last.
    'VK41' is accepted and stored as its real name, 'A'.
    """
    if not isinstance(text, str):
        raise ValueError('快捷键应为文字：%r' % (text,))
    known = {name.replace(' ', '').upper(): name for name in (*MODIFIERS, *KEYS)}
    names = []
    for token in text.split('+'):
        token = token.replace(' ', '').upper()
        name = known.get(token)
        if name is None and re.fullmatch(r'VK[0-9A-F]{2}', token):
            name = key_text(int(token[2:], 16))
        names.append(name)
    if None in names or len(set(names)) != len(names):
        raise ValueError('无法识别的按键：' + text)
    modifiers = [name for name in names if name in MODIFIERS]
    others = [name for name in names if name not in MODIFIERS]
    if len(others) > 1:
        raise ValueError('除 Ctrl / Shift / Alt / Win 外只能有一个按键：' + text)
    names = tuple(modifiers + others)
    return names, tuple(key_code(name) for name in names)


def parse_key(text):
    """'E0 49' -> (0x49, True): a scan code and whether it has the E0 prefix, as scripts/identify.ps1 prints it."""
    found = re.fullmatch(r'(E0 +)?([0-9A-F]{1,2})', text.strip().upper()) if isinstance(text, str) else None
    if not found:
        raise ValueError('按键应写成 49 或 E0 49 这样的扫描码：%r' % (text,))
    return int(found[2], 16), bool(found[1])


def scan_code(vk):
    """Virtual key -> (scan code, Interception E0 flag), for sending a key as a device-level stroke."""
    code = C.windll.user32.MapVirtualKeyW(vk, 4)
    if not code:
        raise ValueError('这个按键没有扫描码，不能经驱动发送')
    return code & 0xFF, 2 if code > 0xFF else 0


def need(condition, message):
    if not condition:
        raise ValueError(message)


def read_profile(path):
    """One device.json -> profile. docs/adding-devices.md describes the fields."""
    data = json.loads(path.read_text(encoding='utf-8'))
    need(isinstance(data, dict), '文件内容应为一个对象')
    name, source = data.get('name'), data.get('source', 'keyboard')
    match, others = data.get('match', []), data.get('others', 'block')
    need(isinstance(name, str) and name.strip(), '缺少 name')
    need(source in ('keyboard', 'dji'), 'source 只能是 keyboard 或 dji')
    need(others in ('block', 'pass'), 'others 只能是 block 或 pass')
    need(isinstance(data.get('enabled', True), bool), 'enabled 只能是 true 或 false')
    need(isinstance(match, list) and all(isinstance(token, str) and token.strip() for token in match),
         'match 应为文字列表')
    match = tuple(token.strip().upper() for token in match)
    if source == 'keyboard':
        # Without a concrete receiver id a profile could swallow every keyboard on the machine.
        need(any(re.search(r'VID_[0-9A-F]{4}&PID_[0-9A-F]{4}', token) for token in match),
             'match 里必须有 VID_xxxx&PID_xxxx 形式的硬件 ID')
    buttons = {}
    entries = data.get('buttons')
    need(isinstance(entries, list) and entries and all(isinstance(entry, dict) for entry in entries),
         'buttons 应为非空的按键列表')
    need(source != 'dji' or len(entries) == 1, '大疆只有一个按键')
    for entry in entries:
        ident = entry.get('id')
        need(isinstance(ident, str) and re.fullmatch(r'[a-z0-9_-]+', ident), '按键 id 只能用小写字母、数字、- 和 _')
        need(ident not in buttons, '按键 id 重复：' + ident)
        text = {field: entry.get(field, '') for field in ('title', 'does', 'long', 'icon')}
        need(all(isinstance(value, str) for value in text.values()) and text['title'].strip(),
             '按键 %s 的 title、does、long、icon 应为文字，且 title 不能为空' % ident)
        send = entry.get('send')
        steps = [parse_combo(combo) for combo in (send if isinstance(send, list) else [send])]
        need(steps, '按键 %s 缺少 send' % ident)
        button = SimpleNamespace(
            id=ident, **text, key=None, hold=(), via=entry.get('via', 'input'),
            text=' → '.join(' + '.join(names) for names, _ in steps), steps=tuple(keys for _, keys in steps))
        need(button.via in ('input', 'driver'), '按键 %s 的 via 只能是 driver' % ident)
        if source == 'keyboard':
            button.key = parse_key(entry.get('key'))
            hold = entry.get('hold', [])
            need(isinstance(hold, list), '按键 %s 的 hold 应为扫描码列表' % ident)
            button.hold = tuple(parse_key(key) for key in hold)
            need(button.key != (0x38, False), '按键 %s：左 Alt（38）用于识别长按宏，不能映射' % ident)
            need(button.key not in [other.key for other in buttons.values()], '按键 %s 的 key 与其他按键重复' % ident)
        if button.via == 'driver':
            need(source == 'keyboard' and len(button.steps) == 1, '按键 %s：via driver 只支持键盘类设备的单个组合' % ident)
            for vk in button.steps[0]:
                scan_code(vk)
        buttons[ident] = button
    return SimpleNamespace(id=path.parent.name, name=name.strip(), source=source, match=match,
                           enabled=data.get('enabled', True), block=others == 'block',
                           note=data.get('note', '') if isinstance(data.get('note', ''), str) else '',
                           buttons=buttons)


def load_profiles(folder=DEVICES, report=lambda message: None):
    """Every valid devices/*/device.json, by folder name. An invalid one is reported and left out."""
    profiles = []
    for path in sorted(folder.glob('*/device.json')):
        try:
            profiles.append(read_profile(path))
        except (OSError, ValueError) as exc:
            report('设备配置 %s 无效，已跳过：%s' % (path.parent.name, exc))
    return profiles


def load_settings(profiles, path=SETTINGS, report=lambda message: None):
    """{device id: {'enabled': bool, 'keys': {button id: shortcut}}}, holding only what the user changed.

    Entries of devices that have no profile right now are kept as they are, so they survive a save.
    """
    if not path.exists():
        return {}
    try:
        settings = json.loads(path.read_text(encoding='utf-8'))['devices']
        if not isinstance(settings, dict) or not all(isinstance(entry, dict) for entry in settings.values()):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        # Set the unreadable file aside: the next save must not overwrite what the user had.
        aside = path.with_name('settings.broken.json')
        try:
            path.replace(aside)
            report('设置文件无法读取，已另存为 %s，本次使用默认设置' % aside.name)
        except OSError:
            report('设置文件无法读取，本次使用默认设置：' + str(path))
        return {}
    for profile in profiles:
        entry = settings.get(profile.id, {})
        if not isinstance(entry.get('enabled', True), bool):
            report('设置中 %s 的启用状态无效，已忽略' % profile.name)
            del entry['enabled']
        keys = entry.get('keys', {})
        if not isinstance(keys, dict):
            report('设置中 %s 的按键无效，已忽略' % profile.name)
            keys = entry['keys'] = {}
        for button, text in list(keys.items()):
            try:
                need(button in profile.buttons, '')
                keys[button] = '+'.join(parse_combo(text)[0])
            except ValueError:
                report('设置中 %s 的按键 %s 无效，已忽略' % (profile.name, button))
                del keys[button]
    return settings


def save_settings(settings, path=SETTINGS):
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps({'devices': settings}, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)


def is_enabled(settings, profile):
    return settings.get(profile.id, {}).get('enabled', profile.enabled)


def shortcut(settings, profile, button):
    """The user's own shortcut for a button, or None for the profile's default."""
    return settings.get(profile.id, {}).get('keys', {}).get(button)
