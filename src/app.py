"""Desktop control panel for the supported input devices: status, feedback and key settings."""
import argparse
import ctypes
import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QObject, Signal, QLockFile, QUrl, QEvent, QSize
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QDesktopServices
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QHBoxLayout,
    QVBoxLayout, QLabel, QPushButton, QListWidget, QListWidgetItem, QFrame,
    QCheckBox, QSystemTrayIcon, QMenu, QStackedWidget, QScrollArea)

from profiles import (ROOT, RUNTIME, DEVICES, MODIFIERS, key_text, load_profiles, load_settings, save_settings,
                      is_enabled, shortcut)
from mapper import Engine
from dji_input import DjiInput, VolumeUpBlocker

TASK = 'PocketInputHub'
SERVER = 'pocket-input-hub-desktop-v1'


def icon():
    p = QPixmap(64, 64)
    p.fill(Qt.GlobalColor.transparent)
    paint = QPainter(p)
    paint.setRenderHint(QPainter.RenderHint.Antialiasing)
    paint.setPen(Qt.PenStyle.NoPen)
    paint.setBrush(QColor('#19be90'))
    paint.drawRoundedRect(2, 2, 60, 60, 16, 16)
    paint.setBrush(QColor('white'))
    for x, y, h in ((16, 25, 14), (27, 15, 34), (38, 21, 22)):
        paint.drawRoundedRect(x, y, 6, h, 3, 3)
    paint.end()
    return QIcon(p)


def ps(command):
    return subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
        '[Console]::OutputEncoding = [Text.UTF8Encoding]::new(); ' + command],
        capture_output=True, encoding='utf-8', errors='replace',
        creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)


class Bridge(QObject):
    event = Signal(dict)
    startup = Signal(bool, str)


STYLE = '''
QWidget {font-family:"Microsoft YaHei UI";font-size:14px;color:#28332f;}
QMainWindow, QWidget#root {background:#f5f6f6;}
QFrame#sidebar {background:white;border:1px solid #ebeeee;border-radius:16px;}
QFrame#card {background:white;border:1px solid #e8ecea;border-radius:15px;}
QLabel#title {font-size:24px;font-weight:600;color:#202a26;}
QLabel#brand {font-size:16px;font-weight:600;}
QLabel#muted {color:#64736b;font-size:13px;}
QLabel#section {font-size:15px;font-weight:600;}
QLabel#badge {color:#07835f;background:#e7f8f1;border-radius:10px;padding:6px 12px;}
QFrame#shortcut {background:#eef1ef;border:1px solid #eef1ef;border-radius:10px;}
QFrame#shortcut:hover {border-color:#b9e8d7;}
QLabel#chip {font-family:"Segoe UI";font-weight:600;background:white;border-radius:6px;padding:4px 8px;color:#28332f;}
QLabel#hint {color:#8b9892;font-size:13px;padding:4px 6px;}
QPushButton {border:1px solid #dde5e0;background:white;border-radius:8px;padding:8px 14px;}
QPushButton:hover {background:#edf8f3;border-color:#b9e8d7;}
QPushButton#link {border:0;background:transparent;color:#07835f;font-size:13px;padding:0 2px;}
QPushButton#link:hover {background:transparent;text-decoration:underline;}
QPushButton#primary {background:#18bf90;border:0;color:white;}
QPushButton#primary:hover {background:#10aa7d;}
QPushButton:disabled {color:#9ca6a1;background:#eef1ef;}
QListWidget#devices {background:transparent;border:0;outline:0;}
QListWidget#devices::item {padding:16px 10px;border-radius:9px;margin:3px;}
QListWidget#devices::item:selected {background:#18bf90;color:white;}
QListWidget#events {background:transparent;border:0;outline:0;font-size:13px;}
QListWidget#events::item {padding:8px 2px;border-bottom:1px solid #f0f3f1;}
QCheckBox {spacing:9px;}
QCheckBox::indicator {width:17px;height:17px;border:1px solid #ccd9d1;border-radius:4px;background:white;}
QCheckBox::indicator:checked {background:#07835f;border:1px solid #07835f;image:url("__CHECK_ICON__");}
QScrollArea {border:0;background:transparent;}
QScrollBar:vertical {background:transparent;width:7px;}
QScrollBar::handle:vertical {background:#d9dfdc;border-radius:3px;min-height:30px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
'''.replace('__CHECK_ICON__', (ROOT / 'assets' / 'icons' / 'check.svg').as_posix())


def label(text, name=None):
    obj = QLabel(text)
    if name:
        obj.setObjectName(name)
    obj.setWordWrap(True)
    return obj


def card():
    frame = QFrame()
    frame.setObjectName('card')
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(12)
    return frame, layout


def key_name_from(vk, scan, extended):
    """Name of one key. Left and right modifiers stay distinct; an IME placeholder is read back from its scan code."""
    # 0 and VK_PROCESSKEY / VK_PACKET are not keys. The physical key is still in the scan code.
    if vk in (0, 0xE5, 0xE7) and scan & 0xFF:
        vk = ctypes.windll.user32.MapVirtualKeyW((scan & 0xFF) | (0xE000 if extended else 0), 3)
    if vk in (0x10, 0x11, 0x12):
        # Generic codes: right Shift has its own scan code; right Ctrl / Alt carry the extended flag.
        right = (scan & 0xFF) == 0x36 if vk == 0x10 else extended
        vk = {0x10: 0xA0, 0x11: 0xA2, 0x12: 0xA4}[vk] + right
    elif vk == 0x0D and extended:
        vk = 0x10D
    return key_text(vk)


def key_name(event):
    scan = event.nativeScanCode()
    return key_name_from(event.nativeVirtualKey(), scan, scan > 0xFF)


class ShortcutField(QFrame):
    """Shows what one button sends. Click it, then press the new shortcut on the keyboard."""
    recorded = Signal(str)

    def __init__(self):
        super().__init__()
        self.keys = ()
        # Modifiers pressed so far while recording; None when not recording.
        # Set before anything else: Qt already calls event() during construction.
        self.held = None
        self.blocker = None
        self.using_hook = False
        self.setObjectName('shortcut')
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip('点击后在键盘上按下新的快捷键')
        self.box = QHBoxLayout(self); self.box.setContentsMargins(6, 5, 6, 5); self.box.setSpacing(4)
        self.box.addStretch()

    def minimumSizeHint(self):
        # Same width for short shortcuts; a long one still gets the room its keys need.
        return super().minimumSizeHint().expandedTo(QSize(190, 0))

    def show_chips(self, keys, hint=''):
        while self.box.count() > 1:
            old = self.box.takeAt(0).widget()
            old.hide(); old.deleteLater()
        for text in keys or (hint,):
            chip = QLabel(text); chip.setObjectName('chip' if keys else 'hint')
            chip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.box.insertWidget(self.box.count() - 1, chip)
        self.setStyleSheet('' if self.held is None else 'QFrame#shortcut {background:white;border-color:#18bf90;}')

    def set_keys(self, keys):
        """Show the current shortcut; this also ends a recording without changing anything."""
        self._detach()
        self.keys, self.held = tuple(keys), None
        self.show_chips(self.keys)

    def mousePressEvent(self, event):
        if self.held is None:
            self.setFocus()
            self.held = []
            self.show_chips((), '键盘按下快捷键')
            self._attach()
        else:
            self.set_keys(self.keys)

    def focusOutEvent(self, event):
        if self.held is not None:
            self.set_keys(self.keys)
        super().focusOutEvent(event)

    def event(self, event):
        # While recording every key belongs to the shortcut, including Tab, Enter and Esc.
        # The low-level hook is the source when it is attached: the window never sees a swallowed Win key.
        if self.held is not None and event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            if self.using_hook:
                return True
            if not event.isAutoRepeat():
                self.record(key_name(event), event.type() == QEvent.Type.KeyPress)
            return True
        return super().event(event)

    def _attach(self):
        if self.blocker is None:
            return
        try:
            self.blocker.promote()
        except OSError:
            return
        self.blocker.listener = self.feed
        self.using_hook = True

    def _detach(self):
        if self.using_hook and self.blocker is not None:
            self.blocker.listener = None
        self.using_hook = False

    def feed(self, vk, scan, extended, pressed):
        """Record one physical key from the low-level hook. Widget updates are deferred."""
        if self.held is None:
            return
        name = key_name_from(vk, scan, extended)
        if pressed and name in MODIFIERS and not self._win_ends(name):
            if name not in self.held:
                self.held.append(name)
            held = list(self.held)
            QTimer.singleShot(0, lambda held=held: self._paint(held))
            return
        if pressed and name:
            names = [*self.held, name]
            self._stop()
            QTimer.singleShot(0, lambda names=names: self.finish(names))
            return
        if pressed:
            self.held = []
            QTimer.singleShot(0, lambda: self._paint(None))
            return
        if name in self.held:
            names = list(self.held)
            self._stop()
            QTimer.singleShot(0, lambda names=names: self.finish(names))

    def _win_ends(self, name):
        # Ctrl/Shift are already down, so this is the chord. Save on the Win press, before another program takes it.
        return name in ('左 Win', '右 Win') and any(item not in ('左 Win', '右 Win') for item in self.held)

    def _stop(self):
        self.held = None
        self._detach()

    def _paint(self, held):
        if self.held is None:
            return
        if held is None:
            self.show_chips((), '无法识别这个按键')
        else:
            self.show_chips(sorted(held, key=list(MODIFIERS).index))

    def record(self, name, pressed):
        if pressed and name in MODIFIERS and not self._win_ends(name):
            if name not in self.held:
                self.held.append(name)
            self.show_chips(sorted(self.held, key=list(MODIFIERS).index))
        elif pressed and name:
            self.finish([*self.held, name])
        elif pressed:
            self.held = []
            self.show_chips((), '无法识别这个按键')
        elif name in self.held:
            # A modifier released before any other key: the modifiers alone are the shortcut.
            self.finish(self.held)

    def finish(self, names):
        self.set_keys(self.keys)
        self.clearFocus()
        modifiers = [name for name in names if name in MODIFIERS]
        others = [name for name in names if name not in MODIFIERS]
        self.recorded.emit('+'.join(sorted(modifiers, key=list(MODIFIERS).index) + others))


class Window(QMainWindow):
    def __init__(self, app, app_icon, preview=False):
        super().__init__()
        self.app = app
        self.preview = preview
        self.exiting = False
        self.thread = None
        self.engine = None
        self.dji_input = None
        self.volume_blocker = None
        self.connected = None
        # Ids of the devices whose interface the engine currently sees; None until its first status.
        self.online = None
        self.last_press = None
        self.highlights = {}
        self.setWindowTitle('Pocket Input Hub')
        self.setWindowIcon(app_icon)
        self.resize(980, 820)
        self.setMinimumSize(820, 640)
        self.bridge = Bridge()
        self.bridge.event.connect(self.on_event)
        self.bridge.startup.connect(self.on_startup)
        problems = []
        self.profiles = load_profiles(report=problems.append)
        # Preview is UI only: it neither reads nor writes the saved settings.
        self.settings = {} if preview else load_settings(self.profiles, report=problems.append)
        self.build_ui()
        for problem in problems:
            self.add_log(problem)
        for name in self.rows:
            self.show_binding(name)
        self.show_device()
        self.tray = QSystemTrayIcon(app_icon, self)
        self.tray.setToolTip('Pocket Input Hub · 正在准备')
        menu = QMenu()
        menu.addAction('打开面板', self.show_panel)
        self.tray_pause = menu.addAction('暂停映射', self.toggle_pause)
        menu.addSeparator()
        menu.addAction('退出', self.exit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.show_panel() if reason in (
            QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        self.tray.show()
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.update_last)
        self.clock.start(1000)
        self.app.installEventFilter(self)
        self.refresh_startup()
        if preview:
            self.on_event(dict(kind='status', connected=False, state='waiting', detail='界面预览 · 未启动设备拦截'))
        else:
            self.start_engine()
            try:
                self.volume_blocker = VolumeUpBlocker()
                for field in self.fields.values():
                    field.blocker = self.volume_blocker
                self.engine.logger.info('全局音量增加键屏蔽已启用；音量减小、静音放行')
            except OSError as exc:
                self.add_log('音量增加键屏蔽失败：' + str(exc))
                self.engine.logger.error('音量增加键屏蔽失败：%s', exc)
            try:
                # Listening is passive; the engine ignores the clicks while the device is switched off.
                self.dji_input = DjiInput(app, int(self.winId()), self.dji_click)
                self.dji_timer = QTimer(self)
                self.dji_timer.timeout.connect(self.check_dji)
                self.dji_timer.start(1000)
                self.check_dji()
            except OSError as exc:
                self.add_log('大疆监听失败：' + str(exc))

    def build_ui(self):
        root = QWidget(); root.setObjectName('root'); self.setCentralWidget(root)
        outer = QHBoxLayout(root); outer.setContentsMargins(12, 12, 20, 12); outer.setSpacing(28)
        sidebar = QFrame(); sidebar.setObjectName('sidebar'); sidebar.setFixedWidth(208)
        nav = QVBoxLayout(sidebar); nav.setContentsMargins(14, 23, 14, 16); nav.setSpacing(18)
        nav.addWidget(label('◈  Pocket Input Hub', 'brand'))
        nav.addWidget(label('我的设备', 'muted'))
        self.devices = QListWidget(); self.devices.setObjectName('devices')
        for profile in self.profiles:
            self.devices.addItem(QListWidgetItem())
        self.devices.setCurrentRow(0)
        self.devices.currentRowChanged.connect(self.select_device)
        self.devices.itemClicked.connect(lambda _: self.pages.setCurrentIndex(0))
        nav.addWidget(self.devices, 1)
        settings = QPushButton('设置'); settings.clicked.connect(lambda: self.pages.setCurrentIndex(1))
        nav.addWidget(settings); nav.addWidget(label('本地运行 · 仅控制已启用设备', 'muted'))
        outer.addWidget(sidebar)
        self.pages = QStackedWidget(); outer.addWidget(self.pages, 1)
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 14, 0, 4); layout.setSpacing(16)
        heading = QHBoxLayout(); heading.setSpacing(14)
        self.device_title = label('没有可用的设备配置', 'title'); heading.addWidget(self.device_title); heading.addStretch()
        self.enable = QCheckBox('启用'); self.enable.setToolTip('关闭后，本软件不再处理这台设备的按键。')
        self.enable.toggled.connect(self.set_enabled); heading.addWidget(self.enable)
        self.badge = label('正在准备', 'badge'); heading.addWidget(self.badge); layout.addLayout(heading)
        self.connection = label('正在检查接收器…', 'muted'); layout.addWidget(self.connection)
        panel, info = card()
        info.addWidget(label('按键映射', 'section'))
        self.rows = {}
        self.results = {}
        self.buttons = {}
        self.descriptions = {}
        self.fields = {}
        self.resets = {}
        # One row per button of every device, named (device id, button id); select_device shows one device's rows.
        for name, profile, button in (((profile.id, button.id), profile, button)
                                      for profile in self.profiles for button in profile.buttons.values()):
            row = QFrame(); row.setMinimumHeight(80); row.setObjectName('row'); row.setStyleSheet('QFrame#row {border-radius:9px;background:#ffffff;}')
            hl = QHBoxLayout(row); hl.setContentsMargins(12, 11, 12, 11)
            glyph = QLabel()
            shape = ROOT / 'assets' / 'icons' / (button.icon + '.svg')
            glyph.setPixmap(QIcon(str(shape if shape.is_file() else shape.with_name('key.svg'))).pixmap(36, 36))
            glyph.setFixedSize(40, 40)
            glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hl.addWidget(glyph)
            vl = QVBoxLayout(); vl.setSpacing(5)
            # Long shortcuts must not squeeze the description into a one-character column.
            detail = label('', 'muted'); detail.setMinimumWidth(100)
            caption = label(button.title, 'section'); caption.setWordWrap(False)
            reset = QPushButton('恢复默认'); reset.setObjectName('link'); reset.setCursor(Qt.CursorShape.PointingHandCursor)
            reset.clicked.connect(lambda _=False, name=name: self.set_binding(name, None))
            head = QHBoxLayout(); head.setSpacing(10)
            head.addWidget(caption); head.addWidget(reset); head.addStretch()
            vl.addLayout(head); vl.addWidget(detail)
            result = label('', 'muted'); result.hide(); vl.addWidget(result)
            hl.addLayout(vl, 1)
            field = ShortcutField(); field.recorded.connect(lambda combo, name=name: self.set_binding(name, combo))
            hl.addWidget(field, 0, Qt.AlignmentFlag.AlignVCenter)
            self.buttons[name] = (profile, button); self.descriptions[name] = detail
            self.fields[name] = field; self.resets[name] = reset
            self.rows[name] = row; self.results[name] = result; info.addWidget(row)
        self.device_note = label('', 'muted')
        info.addWidget(self.device_note)
        layout.addWidget(panel)
        controls = QHBoxLayout()
        self.test = QCheckBox('测试模式'); self.test.setToolTip('拦截原按键，只显示交互，不发送快捷键。'); self.test.toggled.connect(self.set_testing)
        controls.addWidget(self.test); controls.addStretch()
        self.pause = QPushButton('暂停映射'); self.pause.clicked.connect(self.toggle_pause); controls.addWidget(self.pause)
        self.retry = QPushButton('重新连接'); self.retry.clicked.connect(self.restart_engine); self.retry.hide(); controls.addWidget(self.retry)
        layout.addLayout(controls)
        self.note = label('面板在前台也会执行真实快捷键。这里只确认发送结果，不判断微信输入法是否正在录音。', 'muted')
        layout.addWidget(self.note)
        recent, rl = card(); row = QHBoxLayout(); row.addWidget(label('最近操作', 'section')); row.addStretch()
        self.last_label = label('尚未收到按键', 'muted'); row.addWidget(self.last_label); rl.addLayout(row)
        self.events = QListWidget(); self.events.setObjectName('events'); self.events.setMinimumHeight(100)
        rl.addWidget(self.events, 1); layout.addWidget(recent, 1)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(page)
        self.pages.addWidget(scroll)
        settings_page = QWidget(); sl = QVBoxLayout(settings_page); sl.setContentsMargins(0, 14, 0, 4); sl.setSpacing(20)
        sl.addWidget(label('设置', 'title'))
        general, gl = card(); gl.addWidget(label('启动与后台运行', 'section'))
        self.startup = QCheckBox('登录后自动启动并工作'); self.startup.toggled.connect(self.change_startup); gl.addWidget(self.startup)
        self.startup_note = label('正在检查登录启动状态…', 'muted'); gl.addWidget(self.startup_note)
        gl.addWidget(label('关闭窗口后驻留托盘；托盘“退出”才停止映射。下次登录仍按自启动设置执行。', 'muted'))
        gl.addWidget(label('未插接收器时在后台等待，插回后自动重新识别。测试模式不跨进程保存。', 'muted')); sl.addWidget(general)
        voice, vl = card(); vl.addWidget(label('微信输入法 · 语音输入', 'section'))
        vl.addWidget(label('切换快捷键：Ctrl + Win + Shift'))
        vl.addWidget(label('请保持微信输入法运行并启用对应快捷键。Pocket Input Hub 不采集音频、不读取转写内容，也不修改输入法设置。', 'muted')); sl.addWidget(voice)
        more, ml = card(); ml.addWidget(label('添加设备', 'section'))
        ml.addWidget(label('每台设备是 devices 目录下的一个文件夹，里面的 device.json 写明硬件 ID、按键和默认快捷键。'
                           '新建后重启本软件，设备会出现在左侧列表。写法见 docs/adding-devices.md。', 'muted'))
        btn = QPushButton('打开设备目录'); btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(DEVICES)))); ml.addWidget(btn)
        sl.addWidget(more)
        diag, dl = card(); dl.addWidget(label('诊断', 'section'))
        self.diagnostic = label('驱动：检查中', 'muted'); dl.addWidget(self.diagnostic)
        btn = QPushButton('打开日志目录'); btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(RUNTIME)))); dl.addWidget(btn)
        dl.addWidget(label('日志只记录目标设备操作与状态，自动限制大小。', 'muted')); sl.addWidget(diag); sl.addStretch()
        settings_scroll = QScrollArea(); settings_scroll.setWidgetResizable(True); settings_scroll.setWidget(settings_page)
        self.pages.addWidget(settings_scroll)
        # Enter from the presenter must not activate a focused action button.
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
            button.setDefault(False)

    def select_device(self, index):
        self.pages.setCurrentIndex(0)
        self.show_device()

    def show_device(self):
        """Refresh the selected device's page and every device's state in the list."""
        if not self.profiles:
            self.enable.hide()
            return
        current = self.profiles[self.devices.currentRow()]
        enabled = is_enabled(self.settings, current)
        self.device_title.setText(current.name)
        self.enable.blockSignals(True); self.enable.setChecked(enabled); self.enable.blockSignals(False)
        for (device, _), row in self.rows.items():
            row.setVisible(device == current.id)
        self.device_note.setText(current.note if enabled else '未启用：本软件不处理这台设备的按键。勾选右上角的“启用”后生效。')
        for profile, item in zip(self.profiles, map(self.devices.item, range(len(self.profiles)))):
            on = is_enabled(self.settings, profile)
            item.setText(profile.name + '\n' + ('未启用' if not on else '检查连接中' if self.online is None else
                                               '接口已识别' if profile.id in self.online else '接口未识别'))
            # The selected row keeps the style's white text. Only dim a device that is switched off.
            if item is self.devices.currentItem() or on:
                item.setData(Qt.ItemDataRole.ForegroundRole, None)
            else:
                item.setForeground(QColor('#9ca6a1'))

    def save(self, text):
        """Write the settings after a change and log it; the engine reads the same settings object."""
        if not self.preview:
            try:
                save_settings(self.settings)
            except OSError as exc:
                text += ' · 保存失败，仅本次运行有效：' + str(exc)
        self.add_log(text)

    def set_enabled(self, enabled):
        profile = self.profiles[self.devices.currentRow()]
        self.settings.setdefault(profile.id, {})['enabled'] = enabled
        self.show_device()
        self.save(profile.name + (' · 已启用' if enabled else ' · 已关闭'))

    def show_binding(self, name):
        profile, button = self.buttons[name]
        custom = shortcut(self.settings, profile, button.id)
        if custom:
            does = '短按：自定义快捷键'
        elif button.does:
            does = '短按：' + button.does
        else:
            does = ''
        self.descriptions[name].setText('     '.join(filter(None, (does, button.long))))
        # One chip per key; a sequence such as Tab → Enter stays in one chip.
        self.fields[name].set_keys(custom.split('+') if custom else
                                   button.text.split(' + ') if len(button.steps) == 1 else [button.text])
        self.resets[name].setVisible(bool(custom))

    def set_binding(self, name, combo):
        """combo is text such as '左 Ctrl+F9'; None restores the device's default."""
        profile, button = self.buttons[name]
        if combo and combo.replace('+', ' + ') == button.text:
            # Same keys as the default: keep the default and the way it is sent.
            combo = None
        keys = self.settings.setdefault(profile.id, {}).setdefault('keys', {})
        if combo:
            keys[button.id] = combo
        else:
            keys.pop(button.id, None)
        self.show_binding(name)
        self.save(profile.name + ' ' + button.title + ' · ' +
                  ('短按改为 ' + combo.replace('+', ' + ') if combo else '已恢复默认按键'))

    def dji_click(self):
        if self.engine:
            self.engine.dji_click()

    def check_dji(self):
        try:
            self.engine.dji_connected = self.dji_input.present()
        except OSError as exc:
            self.engine.dji_connected = False
            self.add_log('大疆接口检查失败：' + str(exc))

    def start_engine(self):
        self.engine = Engine(self.bridge.event.emit, profiles=self.profiles, settings=self.settings)
        if self.test.isChecked():
            self.engine.testing.set()
        self.thread = threading.Thread(target=self.engine.run, name='device-input', daemon=False)
        self.thread.start()

    def restart_engine(self):
        if self.thread and self.thread.is_alive():
            return
        (RUNTIME / 'STOP').unlink(missing_ok=True)
        self.retry.hide(); self.start_engine()

    def toggle_pause(self):
        if not self.engine or not self.thread.is_alive():
            return
        if self.engine.paused.is_set():
            self.engine.paused.clear()
        else:
            self.engine.paused.set()
        self.pause.setText('恢复映射' if self.engine.paused.is_set() else '暂停映射')
        self.tray_pause.setText(self.pause.text())

    def set_testing(self, enabled):
        if self.engine:
            (self.engine.testing.set if enabled else self.engine.testing.clear)()
        self.note.setText('测试模式：只显示按键交互，不发送快捷键。' if enabled else
            '面板在前台也会执行真实快捷键。这里只确认发送结果，不判断微信输入法是否正在录音。')

    def set_badge(self, text, state):
        background, foreground = {
            'running': ('#e7f8f1', '#07835f'),
            'testing': ('#fff3df', '#8a560b'),
            'paused': ('#fff3df', '#8a560b'),
            'error': ('#fdeceb', '#b3332b'),
        }.get(state, ('#edf0ee', '#59675f'))
        self.badge.setText(text)
        self.badge.setStyleSheet(
            f'background:{background};color:{foreground};border-radius:10px;padding:6px 12px;')

    def on_event(self, event):
        if event['kind'] == 'status':
            self.connected = event['connected']
            connection = '接收器已连接' if self.connected is True else '接收器未连接' if self.connected is False else '连接状态待确认'
            self.online = set(event.get('devices', ()))
            self.connection.setText('映射服务：' + connection + '  ·  暂停 / 测试对所有设备同时生效')
            self.show_device()
            state = dict(waiting='等待设备', preparing='准备中', running='映射运行中', testing='测试模式', paused='已暂停', error='运行异常')[event['state']]
            self.set_badge(state, event['state'])
            seen = '、'.join(profile.name for profile in self.profiles if profile.id in self.online)
            self.diagnostic.setText(event.get('detail') or (state + ' · 已识别：' + (seen or '无')))
            self.tray.setToolTip('Pocket Input Hub · ' + connection + ' · ' + state)
            self.add_log(state + (' · ' + event['detail'] if event.get('detail') else ''))
            self.pause.setEnabled(event['state'] not in ('error', 'preparing'))
            if self.engine:
                self.pause.setText('恢复映射' if self.engine.paused.is_set() else '暂停映射')
                self.tray_pause.setText(self.pause.text())
        elif event['kind'] == 'action':
            self.last_press = time.monotonic()
            name = (event['device'], event['button'])
            profile, button = self.buttons[name]
            title = profile.name + ' ' + button.title
            # The action is the shortcut as shown in the panel, e.g. '左 Ctrl + F9'; NONE is long-press feedback.
            action = '无操作' if event['action'] == 'NONE' else event['action']
            result = event['gesture'] + ' · ' + action + ' · ' + event['result']
            self.results[name].setText(result)
            self.results[name].show()
            stamp = time.monotonic(); self.highlights[name] = stamp
            self.rows[name].setStyleSheet('QFrame#row {border-radius:9px;background:#e5f8ef;}')
            QTimer.singleShot(900, lambda: self.clear_highlight(name, stamp))
            self.add_log(title + ' · ' + result); self.update_last()
        elif event['kind'] == 'stopped':
            if not self.exiting:
                self.set_badge('映射已停止', 'stopped'); self.pause.setEnabled(False); self.retry.show()
                self.tray.setToolTip('Pocket Input Hub · 映射已停止')
                self.add_log('映射已停止，原按键恢复')

    def clear_highlight(self, name, stamp):
        if self.highlights.get(name) == stamp:
            self.rows[name].setStyleSheet('QFrame#row {border-radius:9px;background:#ffffff;}')

    def add_log(self, text):
        self.events.insertItem(0, time.strftime('%H:%M:%S') + '   ' + text)
        while self.events.count() > 50:
            self.events.takeItem(50)

    def update_last(self):
        if self.last_press is not None:
            seconds = int(time.monotonic() - self.last_press)
            self.last_label.setText('最近收到按键：%s前' % (str(seconds)+'秒' if seconds<60 else str(seconds//60)+'分钟'))

    def refresh_startup(self):
        def work():
            try:
                r = ps("$t=Get-ScheduledTask -TaskName '" + TASK + "' -ErrorAction SilentlyContinue; if($t -and $t.State -ne 'Disabled'){ 'enabled' } else { 'disabled' }")
                self.bridge.startup.emit(r.stdout.strip() == 'enabled', '' if r.returncode == 0 else r.stderr.strip())
            except Exception as exc:
                self.bridge.startup.emit(False, str(exc))
        threading.Thread(target=work, daemon=True).start()

    def change_startup(self, checked):
        self.startup.setEnabled(False)
        def work():
            try:
                script = str(ROOT / 'scripts/configure-startup.ps1').replace("'", "''")
                result = ps("& '" + script + "'" + ('' if checked else ' -Disable'))
                self.bridge.startup.emit(checked if result.returncode == 0 else not checked, result.stderr.strip() if result.returncode else '')
            except Exception as exc:
                self.bridge.startup.emit(not checked, str(exc))
        threading.Thread(target=work, daemon=True).start()

    def on_startup(self, enabled, error):
        self.startup.blockSignals(True); self.startup.setChecked(enabled); self.startup.blockSignals(False)
        self.startup.setEnabled(True)
        self.startup_note.setText(('设置失败：' + error[:180]) if error else ('已开启 · 登录后静默启动到托盘' if enabled else '未开启 · 可在此启用'))

    def show_panel(self):
        self.showNormal(); self.raise_(); self.activateWindow()

    def closeEvent(self, event):
        if self.exiting:
            event.accept()
        elif QSystemTrayIcon.isSystemTrayAvailable():
            self.hide(); event.ignore()
        else:
            self.exit_app(); event.ignore()

    def eventFilter(self, obj, event):
        # The panel never treats Enter/Esc as control activation; a recording shortcut field takes them as keys.
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and event.key() in (
            Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape):
            recording = isinstance(obj, ShortcutField) and obj.held is not None
            if isinstance(obj, QWidget) and obj.window() is self and not recording:
                return True
        return super().eventFilter(obj, event)

    def exit_app(self):
        if self.exiting:
            return
        self.exiting = True
        if self.volume_blocker:
            try:
                self.volume_blocker.close()
            except OSError as exc:
                # Windows removes the hook when the process ends; exit must not stall here.
                self.engine.logger.error('音量增加键屏蔽解除失败：%s', exc)
        if self.dji_input:
            self.dji_timer.stop()
            self.dji_input.close()
        if self.engine:
            self.engine.stop.set()
        self.set_badge('正在退出…', 'stopped')
        self.exit_timer = QTimer(self); self.exit_timer.timeout.connect(self.finish_exit); self.exit_timer.start(50)

    def finish_exit(self):
        if not self.thread or not self.thread.is_alive():
            self.tray.hide(); self.app.quit()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--background', action='store_true')
    parser.add_argument('--preview', action='store_true', help='UI only, no interception')
    parser.add_argument('--screenshot', type=Path, help='preview screenshot and exit')
    args = parser.parse_args()
    app = QApplication(sys.argv)
    app.setApplicationName('Pocket Input Hub'); app.setQuitOnLastWindowClosed(False)
    app.setStyle('Fusion'); app.setStyleSheet(STYLE)
    RUNTIME.mkdir(exist_ok=True)
    lock = QLockFile(str(RUNTIME / 'app.lock')); lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        socket = QLocalSocket(); socket.connectToServer(SERVER)
        if socket.waitForConnected(1500):
            socket.write(b'BACKGROUND' if args.background else b'SHOW'); socket.waitForBytesWritten(1000)
        return 0
    QLocalServer.removeServer(SERVER)
    server = QLocalServer(); server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(SERVER):
        raise RuntimeError('无法创建单实例通信端点')
    # The new application explicitly starts mapping; an old stop marker must not block it.
    (RUNTIME / 'STOP').unlink(missing_ok=True)
    app_icon = icon()
    window = Window(app, app_icon, preview=args.preview)
    def receive():
        client = server.nextPendingConnection()
        def read():
            if bytes(client.readAll()) == b'SHOW':
                window.show_panel()
            client.disconnectFromServer(); client.deleteLater()
        client.readyRead.connect(read)
        if client.bytesAvailable():
            read()
    server.newConnection.connect(receive)
    if not args.background or not QSystemTrayIcon.isSystemTrayAvailable():
        window.show()
    if args.screenshot and args.preview:
        def capture():
            window.grab().save(str(args.screenshot))
            window.exit_app()
        QTimer.singleShot(1200, capture)
    app.aboutToQuit.connect(lock.unlock)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
