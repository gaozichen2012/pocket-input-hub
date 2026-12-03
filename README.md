# pocket-input-hub

Pocket Input Hub 是 Windows 上的输入设备按键映射工具：把翻页笔和领夹麦接收器上的按键，映射成 Esc、Enter 和语音输入快捷键。Python + PySide6 桌面面板，常驻托盘。

支持绿联 LP878、得力 NS100 和大疆 Mic Mini，按硬件 ID 匹配；除下文说明的音量增加键外，不影响普通键盘和鼠标。映射固定在代码里，没有配置界面。

## 按键

| LP878 按键 | 短按 | 长按 |
| --- | --- | --- |
| 顶部屏幕键 | Esc | 无功能 |
| 上翻 ▲ | Enter | 无功能 |
| 下翻 ▼ | Ctrl+Win+Shift，微信输入法语音切换 | 无功能 |

| 得力按键 | 短按 | 长按宏 |
| --- | --- | --- |
| 上键 ▲ | Esc | 屏蔽 |
| 下键 ▼ | 左 Ctrl + 左 Shift + 左 Win，触发 Chatterfly 语音输入 | 屏蔽 |
| 侧上 Tab | 先 Tab 松开，间隔 50 ms，再 Enter | 屏蔽 Alt/Tab |
| 侧下 Enter | Enter | 屏蔽 Alt+F4 |

| 大疆 Mic Mini 按键 | 短按 |
| --- | --- |
| 连接键 | Ctrl+Win+Shift，开始 / 结束微信输入法语音输入，不自动发送 Enter |

## 使用前须知

- **语音输入快捷键要对上。** 本工具只负责发送快捷键。微信输入法需要运行并启用语音输入快捷键 Ctrl+Win+Shift；Chatterfly 的语音输入快捷键需为左 Ctrl + 左 Shift + 左 Win。使用其他语音输入工具时，把它的快捷键设成同样的组合即可。面板只确认发送结果，不推断录音状态。
- **软件运行期间，音量增加键全局失效。** 大疆连接键本身会发出“音量增加”信号，为避免每次按键都调高音量，桌面版运行时屏蔽所有键盘和设备的音量增加键。没有连接大疆、或暂停映射时同样屏蔽，目前没有开关；音量减小、静音和音量滑块不受影响，托盘退出后恢复。
- **绿联和得力依赖第三方驱动 Interception。** 安装它会修改系统键盘、鼠标过滤链，需要管理员权限，请先阅读 docs/setup.md。本仓库只管理其来源和使用方式，不包含自研内核驱动。大疆 Mic Mini 走 Windows Raw Input 和键盘钩子，不需要这个驱动；按源码逻辑，只使用大疆时不会加载 Interception，这一点未单独实测。

## 安装

要求 Windows x64、Python 3.10–3.15 x64（PySide6 6.12.0 的要求），`python` 已加入 PATH。在仓库根目录打开 PowerShell：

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

只使用大疆 Mic Mini 时可跳过第 1、2 步。驱动安装的注意事项、可用性判断和卸载见 docs/setup.md。

## 使用

双击桌面 Pocket Input Hub，或运行 `.\scripts\desktop.ps1`。

- 面板只读显示映射、接收器状态、按键反馈和最近操作。选择设备仅切换查看对象。
- 默认真实模式，面板前台也发送真实动作；测试模式拦截原键但不发替代键；暂停映射恢复设备原键。暂停和测试模式对所有设备同时生效。
- 关闭窗口驻留托盘，托盘“退出”才停止映射。没有接收器时后台等待，插回自动重新识别。
- 登录后静默运行，无固定退出时限。设置页可关闭登录启动；测试/暂停状态不跨进程保存。
- LP878 激光键未观察到电脑事件，保持设备自身功能，面板不显示虚假反馈。
- 日志仅记录设备操作和状态，自动轮转。runtime/、deps/、.venv/ 不提交 Git。

诊断 CLI：`scripts/start.ps1 -DryRun -Seconds 180`；真实模式省略 DryRun；Seconds 0 表示不限时。CLI 只处理绿联和得力，与桌面版不能同时占用驱动。`scripts/stop.ps1` 停止映射但不关闭面板，可点“重新连接”恢复。

自动化检查：`.\.venv\Scripts\python.exe -m unittest discover -s tests -v`。

## 卸载

先从托盘“退出”，再运行 `.\scripts\configure-startup.ps1 -Disable`，删除桌面 `Pocket Input Hub.lnk`。驱动卸载见 docs/setup.md。移动仓库后须重新生成快捷方式和登录任务。

## 结构与边界

src/ 包含桌面界面、映射引擎和大疆输入；devices/ 记录各设备的键码与实测；scripts/ 管理依赖、启动和停止；tests/ 保存必要回归；docs/ 保存安装、验证、启动与第三方信息。绿联和得力共用驱动与发送器，分别应用按键规则、分别维护按键状态。

- 仅匹配绿联 VID_2B89/PID_0043、得力 VID_45A8/PID_1701/MI_00 键盘接口和大疆 VID_2CA3/PID_4011 接口。
- 得力长按采集有一段来源未明的独立 Enter，尚不能保证所有长按序列均不触发动作，详见 devices/deli-ns100/README.md。
- Enter 的效果取决于前台应用。普通键盘修饰键按住时跳过映射动作，避免污染组合键。
- 接收器在线不代表笔电量或无线链路在线。
- 并发按键竞态、管理员应用、实际微信语音与跨登录行为仍需实测。具体证据见 docs/validation.md，大疆见 devices/dji-mic-mini/README.md。
