# pocket-input-hub

个人输入设备映射工具。Python + PySide6 桌面面板，支持 Windows 上的绿联 LP878、得力 NS100 和大疆 Mic Mini。Interception 是第三方驱动，本仓库管理其来源和使用方式，不包含自研内核驱动。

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

仅匹配绿联 VID_2B89/PID_0043 和得力 VID_45A8/PID_1701/MI_00 键盘接口，不过滤普通键盘和鼠标。两种设备分别维护按键状态；暂停和测试模式对两种设备同时生效。得力长按采集有一段来源未明的独立 Enter，尚不能保证所有长按序列均不触发动作，详见 devices/deli-ns100/README.md。Enter 的效果取决于前台应用。微信输入法需要运行并启用对应快捷键；面板只确认发送结果，不推断录音状态。

## 大疆 Mic Mini

设备列表新增大疆 Mic Mini，连接键短按发送 Ctrl+Win+Shift，开始 / 结束微信输入法语音输入，不自动发送 Enter。通过 Windows Raw Input 监听已验证的 VID_2CA3/PID_4011 接口，无需新增驱动；暂停和测试模式同样生效。用户已授权：桌面软件运行期间全局屏蔽音量增加键（包括其他设备），音量减小、静音及音量滑块不受此按键规则影响；暂停映射仍保持此屏蔽，托盘退出后恢复。使用 Windows 键盘钩子，不安装新驱动。仅桌面版支持大疆，详见 devices/dji-mic-mini/README.md。

## 桌面使用

要求 Windows、Python 3 x64、可用的 Interception v1.0.1 驱动。本机已安装，无需重复安装。

```powershell
# 新环境：下载依赖（不安装驱动），安装桌面依赖
.\scripts\fetch-interception.ps1
.\scripts\setup-desktop.ps1
# 创建桌面入口与当前用户登录启动
.\scripts\create-shortcut.ps1
.\scripts\configure-startup.ps1
# 或双击桌面 Pocket Input Hub
.\scripts\desktop.ps1
# 相关自动化检查
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

- 面板只读显示映射、接收器状态、按键反馈和最近操作。选择设备仅切换查看对象。
- 默认真实模式，面板前台也发送真实动作；测试模式拦截原键但不发替代键；暂停映射恢复设备原键。
- 关闭窗口驻留托盘，托盘“退出”才停止映射。没有接收器时后台等待，插回自动重新识别。
- 登录后静默运行，无固定退出时限。设置页可关闭登录启动；测试/暂停状态不跨进程保存。
- 激光键未观察到电脑事件，保持设备自身功能，面板不显示虚假反馈。
- 日志仅记录设备操作和状态，自动轮转。runtime/、deps/、.venv/ 不提交 Git。

诊断 CLI：`scripts/start.ps1 -DryRun -Seconds 180`；真实模式省略 DryRun；Seconds 0 表示不限时。CLI 与桌面版不能同时占用驱动。`scripts/stop.ps1` 停止映射但不关闭面板，可点“重新连接”恢复。

## 结构与边界

src/ 包含桌面界面及映射引擎；devices/ugreen-lp878/ 记录键码；scripts/ 管理依赖、启动和停止；tests/ 保存必要回归；docs/ 保存安装、验证、启动与第三方信息。两种设备共用驱动与发送器，分别应用按键规则。

接收器在线不代表笔电量或无线链路在线。普通键盘修饰键按住时跳过映射动作，避免污染组合键；并发按键竞态、管理员应用、实际微信语音与跨登录行为仍需实测。具体证据见 docs/validation.md。

移动仓库后须重新生成快捷方式和登录任务。完整回退见 docs/setup.md。
