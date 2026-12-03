# Pocket Input Hub

> 把翻页笔、领夹麦上的按键，变成 Esc、Enter 和语音输入快捷键的 Windows 小工具。
>
> A small Windows tool that turns presenter-remote and wireless-mic buttons into Esc, Enter and voice-typing hotkeys. The UI and docs are in Chinese.

![Platform](https://img.shields.io/badge/platform-Windows%20x64-0078D6)
![Python](https://img.shields.io/badge/python-3.10--3.15-3776AB)
![License](https://img.shields.io/badge/license-MIT-green)

![Pocket Input Hub 桌面面板](docs/images/panel.png)

## 这是什么

用语音输入写东西时，手不必一直停在键盘上。Pocket Input Hub 让你拿着翻页笔或夹着领夹麦，就能开始 / 结束语音输入、回车发送、Esc 取消。

它只接管指定的设备：按硬件 ID 匹配翻页笔和领夹麦的接收器，把它们的按键换成预设或你自己设定的快捷键，同时屏蔽翻页笔自带的长按宏（Alt+Tab、Alt+F4 这类）。你的普通键盘和鼠标照常工作。

## 特点

- **只作用于指定设备**：按接收器硬件 ID 过滤，普通键盘和鼠标的输入不被拦截（唯一例外是音量增加键，见[使用前须知](#使用前须知)）。
- **屏蔽翻页笔的长按宏**：长按产生的 Alt+Tab、Alt+F4、Esc 等序列被拦下，不再触发意外操作（边界见[已知限制](#已知限制)）。
- **每台设备可单独开关**：默认启用得力和大疆，绿联默认关闭。关闭后软件不再处理它的按键。
- **可以自行添加设备**：键盘类设备（翻页笔、遥控器、小键盘）按 [docs/adding-devices.md](docs/adding-devices.md) 写一份配置即可，不必改代码。
- **按键可自定义**：每个按键短按发送的快捷键都能在面板里修改，默认是下表的组合。
- **桌面面板实时反馈**：显示每个按键的映射、接收器状态和最近操作，按下即高亮。
- **常驻托盘，可登录自启动**：关闭窗口不退出；接收器拔掉后等待，插回自动恢复。
- **测试模式与暂停**：测试模式只显示按键、不发快捷键；暂停后设备恢复原本功能。
- **本地运行**：不联网，不记录普通键盘的输入，日志只包含目标设备的按键动作和状态。

## 支持的设备与默认按键

| 设备 | 接收器硬件 ID | 接入方式 | 默认 | 需要 Interception 驱动 |
| --- | --- | --- | --- | --- |
| 得力 NS100 翻页笔 | VID_45A8 / PID_1701 / MI_00 | Interception | 启用 | 是 |
| 大疆 Mic Mini | VID_2CA3 / PID_4011 | Windows Raw Input | 启用 | 否 |
| 绿联 LP878 翻页笔 | VID_2B89 / PID_0043 | Interception | 关闭 | 是 |

设备页右上角的“启用”可以随时切换，立即生效。三台内置设备和你自己添加的设备用同一种配置，见 [devices/](devices/) 下各自的 `device.json`。

| 绿联 LP878 | 短按 | 长按 |
| --- | --- | --- |
| 顶部屏幕键 | Esc | 无功能 |
| 上翻 ▲ | Enter | 无功能 |
| 下翻 ▼ | Ctrl+Win+Shift，微信输入法语音切换 | 无功能 |

| 得力 NS100 | 短按 | 长按宏 |
| --- | --- | --- |
| 上键 ▲ | Esc | 屏蔽 |
| 下键 ▼ | 左 Ctrl + 左 Shift + 左 Win，触发 Chatterfly 语音输入 | 屏蔽 |
| 侧上 Tab | 先 Tab 松开，间隔 50 ms，再 Enter | 屏蔽 Alt/Tab |
| 侧下 Enter | Enter | 屏蔽 Alt+F4 |

| 大疆 Mic Mini | 短按 |
| --- | --- |
| 连接键 | Ctrl+Win+Shift，开始 / 结束微信输入法语音输入，不自动发送 Enter |

以上是默认值，短按的快捷键可以在面板里改，见[修改按键](#修改按键)。各设备的原始键码、采集过程和边界见 [devices/](devices/) 里的说明；实际生效的是同目录的 `device.json`。

## 开始使用

### 使用前须知

- **语音输入快捷键要对上。** 本工具只负责发送快捷键。微信输入法需要运行并启用语音输入快捷键 Ctrl+Win+Shift；Chatterfly 的语音输入快捷键需为左 Ctrl + 左 Shift + 左 Win。使用其他语音输入工具时，把它的快捷键设成同样的组合，或者在面板里把按键改成它的快捷键。面板只确认发送结果，不推断录音状态。
- **软件运行期间，音量增加键全局失效。** 大疆连接键本身会发出“音量增加”信号，为避免每次按键都调高音量，桌面版运行时屏蔽所有键盘和设备的音量增加键。没有连接大疆、或暂停映射时同样屏蔽，目前没有开关；音量减小、静音和音量滑块不受影响，托盘退出后恢复。
- **绿联和得力依赖第三方驱动 Interception。** 安装它会修改系统键盘、鼠标过滤链，需要管理员权限，请先阅读 [docs/setup.md](docs/setup.md)。本仓库只管理其来源和使用方式，不包含自研内核驱动。大疆 Mic Mini 不需要这个驱动；按源码逻辑，只使用大疆时不会加载 Interception，这一点未单独实测。

### 安装

要求 Windows x64、Python 3.10–3.15 x64（PySide6 6.12.0 的要求），`python` 已加入 PATH。克隆或下载本仓库后，在仓库根目录打开 PowerShell：

```powershell
# 如提示“禁止运行脚本”，先对当前窗口放行
Set-ExecutionPolicy -Scope Process Bypass

# 1. 下载并校验 Interception v1.0.1（只下载，不安装驱动）
.\scripts\fetch-interception.ps1

# 2. 安装驱动：需在管理员 PowerShell 中执行，之后可能需要重新插拔接收器或重启
& '.\deps\Interception\command line installer\install-interception.exe' /install

# 3. 创建 .venv 并安装桌面依赖
.\scripts\setup-desktop.ps1

# 4. 创建桌面快捷方式 Pocket Input Hub
.\scripts\create-shortcut.ps1

# 5. 可选：登录后自动启动（也可在面板设置页开关）
.\scripts\configure-startup.ps1
```

只使用大疆 Mic Mini 时可跳过第 1、2 步。驱动安装的注意事项、可用性判断和卸载见 [docs/setup.md](docs/setup.md)。

### 日常使用

双击桌面 Pocket Input Hub，或运行 `.\scripts\desktop.ps1`。

- 面板显示映射、接收器状态、按键反馈和最近操作。选择设备仅切换查看对象。
- 默认真实模式，面板在前台时也发送真实动作；测试模式拦截原键但不发替代键；暂停映射恢复设备原键。暂停和测试模式对所有设备同时生效，且不跨进程保存。
- 关闭窗口驻留托盘，托盘“退出”才停止映射。没有接收器时后台等待，插回自动重新识别。
- 登录自启动后静默运行在托盘，可在设置页关闭，细节见 [docs/autostart.md](docs/autostart.md)。
- LP878 的激光键没有可观察到的电脑事件，保持设备自身功能，面板不显示反馈。

诊断 CLI：`scripts/start.ps1 -DryRun -Seconds 180`；真实模式省略 DryRun；Seconds 0 表示不限时。CLI 处理所有已启用的键盘类设备，与桌面版不能同时占用驱动。`scripts/stop.ps1` 停止映射但不关闭面板，可点“重新连接”恢复。

### 修改按键

面板里每个按键右侧的框显示它当前发送的快捷键。点一下这个框，出现“键盘按下快捷键”后，直接在键盘上按下想要的组合，立即生效并保存，不需要重启。

- 修饰键加一个按键（如 `左 Ctrl + 左 Alt + F9`）：按下那个按键时记录。
- 只用修饰键（如 `右 Alt`）：按住后松开时记录。Ctrl 或 Shift 已经按住时，再按 Win 会立刻记录，不等松开。
- 取消：再点一次这个框，或点别处。改过的按键标题旁会出现“恢复默认”。
- 区分左右 Ctrl / Shift / Alt / Win。键盘能上报的按键都可以录，包括标点、小键盘、锁定键和多媒体键。输入法占住 Windows 键时，仍按键盘上的物理键记录；输入法另外补进来的键不记入。软件运行期间音量增加键仍会被全局屏蔽，把它设成快捷键也发不出去。

需要知道的边界：

- 只替换短按发送的快捷键；长按宏的屏蔽规则不变。面板录入只记录一个组合。配置文件里可以把一个键写成按顺序发送的几个组合，见[添加设备](docs/adding-devices.md)。
- 录入时系统仍会响应这些按键。单独按 Win 会打开开始菜单；焦点被拿走时这次录入取消。已经按住 Ctrl 或 Shift 再按 Win，会在按下时保存。若有程序在我们的钩子之后安装并直接拦下按键，这次仍然录不到 Windows 键。
- 自定义组合统一用 Windows `SendInput` 发出。两个默认值有自定义做不到的行为：得力侧上键的 Tab → Enter 序列，以及得力下键经 Interception 以设备级按键发出的左 Ctrl + 左 Shift + 左 Win。录入与默认相同的按键等于恢复默认。
- 开关和改过的快捷键保存在 `runtime/settings.json`，诊断 CLI 也会读取。删除这个文件即全部恢复默认。

### 添加设备

键盘类设备不需要改代码。查出它的硬件 ID 和每个键的扫描码，在 `devices` 下新建一个文件夹写 `device.json`，重启后它出现在左侧列表里，可以单独启用或关闭。步骤、字段和“不要匹配到自己的键盘”见 [docs/adding-devices.md](docs/adding-devices.md)。设置页的“打开设备目录”直接打开这个目录。

大疆 Mic Mini 这类只能监听、软件拦截不了的设备，目前不能用这个方式添加。

### 卸载

先从托盘“退出”，再运行 `.\scripts\configure-startup.ps1 -Disable`，删除桌面 `Pocket Input Hub.lnk`。驱动卸载见 [docs/setup.md](docs/setup.md)。移动仓库目录后须重新生成快捷方式和登录任务。

## 工作原理

```mermaid
flowchart LR
    A["绿联 LP878 / 得力 NS100<br/>2.4G 接收器"] -->|"Interception<br/>按硬件 ID 过滤"| C["映射引擎<br/>识别短按 · 屏蔽长按宏"]
    B["大疆 Mic Mini<br/>接收器"] -->|"Raw Input"| C
    C -->|"模拟按键"| D["前台应用<br/>Esc · Enter · 语音输入快捷键"]
    C --> E["桌面面板 / 托盘<br/>状态与按键反馈"]
```

- **键盘类设备**（绿联、得力，以及按文档添加的设备）：通过 Interception 只过滤配置里硬件 ID 匹配、并且已启用的接收器。列出的键在短按松开时触发；配置为屏蔽其余按键时，长按宏不再到达前台。
- **大疆 Mic Mini**：连接键是一个 HID 消费者控制报告，用 Windows Raw Input 被动监听；它自带的“音量增加”动作由一个全局键盘钩子屏蔽。
- **发送**：多数按键（包括所有自定义组合）用 Windows `SendInput` 发出；得力下键的默认组合通过 Interception 以设备级按键发出。普通键盘上有修饰键被按住时跳过发送，避免拼出意外的组合键。

## 隐私与安全

这个工具会安装系统级的输入过滤（第三方驱动）和一个全局键盘钩子，所以这里把它做了什么说清楚：

- **不联网。** 运行时没有任何网络请求。下载只发生在安装阶段，共两处：`scripts/fetch-interception.ps1` 从 Interception 官方发布页获取驱动包并校验 SHA-256；`scripts/setup-desktop.ps1` 用 pip 安装 PySide6。
- **不记录普通键盘的输入。** Interception 的过滤只对匹配硬件 ID 的接收器生效。全局键盘钩子平时只判断“是不是音量增加键”。点了快捷键框之后，它才读取这一次按下的组合，用来保存这个快捷键；这一次之外的按键不保存。
- **日志只在本地。** `runtime/mapper.log` 记录目标设备的按键动作和连接状态，自动轮转，不上传。
- **不采集音频，不读取转写内容，不修改输入法设置。**
- **可完整回退。** 退出后钩子即卸载；驱动的安装和卸载步骤见 [docs/setup.md](docs/setup.md)。

## 已知限制

- 只能修改已适配按键短按时发送的快捷键；不能给长按指定动作。一个按键可以配置成按顺序发送的几个组合（得力侧上键默认就是 Tab 再 Enter），面板录入仍然只记录一个组合。
- 自行添加目前只支持表现为键盘的设备。内置三款只在作者自己的设备上验证过；`match` 写到的硬件 ID 会一并匹配。
- 得力长按采集里有一段来源未明的独立 Enter，尚不能保证所有长按序列都不触发动作，详见 [devices/deli-ns100/README.md](devices/deli-ns100/README.md)。
- Enter 的效果取决于前台应用；以管理员身份运行的前台应用可能收不到模拟按键。
- 接收器在线不代表笔的电量或无线链路在线。
- 并发按键竞态、真实注销 / 登录后的行为等尚未系统验证。已验证和未验证的范围见 [docs/validation.md](docs/validation.md)。

## 常见问题

**面板显示“驱动尚不可用”或“运行异常”。** 确认已执行安装的第 1、2 步，然后重新插拔接收器；仍不行则重启电脑。

**面板显示“快捷键已发送”，但目标软件没反应。** 这只代表按键已发出。检查语音输入软件是否在运行、快捷键是否与上表一致；如果前台应用以管理员身份运行，它可能收不到。

**面板显示“未执行：键盘组合键正在使用”。** 普通键盘上有 Ctrl、Shift、Alt 或 Win 被按住时，会跳过这次映射。松开后再按即可。

**键盘的音量增加键没反应了。** 这是当前的设计，见[使用前须知](#使用前须知)。从托盘退出后恢复。

**提示“已有映射进程运行”。** 诊断 CLI 和桌面版不能同时运行，先停掉其中一个。

**我的设备不在支持列表里。** 见下一节。

## 适配新设备与参与贡献

欢迎提交 issue 和 pull request，尤其是新设备的适配。适配一款设备大致分四步：

1. **采集**：记录接收器的硬件 ID，以及每个按键短按、长按时实际发出的按键序列，整理到 `devices/<品牌-型号>/README.md`。
2. **映射**：在 `src/mapper.py` 的 `device_family()` 里加入硬件 ID 匹配，在 `Mapping` 里加入该设备的按键规则。
3. **界面**：在 `src/app.py` 的设备列表和按键行里加入对应显示。
4. **测试**：用采集到的序列在 `tests/` 里补回归测试。

提交前运行自动化检查：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

自动化测试使用模拟对象，不代表实机验证；涉及真实设备的改动请在说明里写清实测了什么、没测什么。

## 仓库结构

| 路径 | 内容 |
| --- | --- |
| `src/` | 桌面界面（`app.py`）、映射引擎（`mapper.py`）、大疆输入（`dji_input.py`） |
| `devices/` | 各设备的键码、采集记录和边界 |
| `scripts/` | 依赖获取、环境安装、启动、停止、快捷方式和登录启动 |
| `tests/` | 回归测试 |
| `docs/` | 驱动安装与回退、登录自启动、验证记录、第三方依赖 |

`runtime/`（日志和按键设置）、`deps/`（驱动包）、`.venv/` 不提交到 Git。

## 许可与致谢

本仓库的原创代码以 [MIT](LICENSE) 许可发布。

- [Interception](https://github.com/oblitum/Interception) 由 oblitum 开发，非商业用途为 LGPL 3.0，商业用途需另行获得授权。本仓库不分发它的任何文件，由脚本从上游下载。
- 桌面界面使用 [PySide6](https://doc.qt.io/qtforpython-6/)（Qt for Python）。

第三方依赖的来源、版本和校验值见 [docs/third-party.md](docs/third-party.md)。
