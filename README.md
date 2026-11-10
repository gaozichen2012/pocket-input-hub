# tom-input-hub

个人输入设备映射工具。目前只实现 Windows 上的绿联 LP878，不预建多设备框架。Interception 是第三方驱动，本仓库管理其来源及使用方式，不包含自研内核驱动。

## 当前功能

| LP878 按键 | 短按 | 长按 |
| --- | --- | --- |
| 顶部屏幕键 | Esc | 无功能 |
| 上翻 ▲ | Enter | 无功能 |
| 下翻 ▼ | Ctrl+Win+Shift，切换录音 | 无功能 |

按 `VID_2B89 / PID_0043` 识别目标键盘接口，拦截原按键；不设置普通键盘和鼠标过滤。发送 Enter 的实际效果由前台应用决定；录音需语音软件配置上述快捷键。

## 使用

要求 Windows、Python 3 x64、已可用的 Interception v1.0.1 驱动。

```powershell
# 在仓库根目录执行；仅下载依赖，不安装驱动
.\scripts\fetch-interception.ps1
# 检查映射逻辑，不拦截设备、不发送按键
python -m unittest discover -s tests -v
# 设备级模拟：拦截原键，但不发送替代快捷键
.\scripts\start.ps1 -DryRun -Seconds 180
# 实际映射，默认 8 小时后退出
.\scripts\start.ps1
# 在另一窗口停止
.\scripts\stop.ps1
```

日志和停止标记存放在 `runtime/`；依赖存放在 `deps/`，均不提交 Git。
断连时程序退出，重新插入后需重新启动。尚未实现自动重连、长期驻留或登录自启动。

## 结构与记录

- `src/`：现有 LP878 实现。
- `devices/ugreen-lp878/`：设备键码、当前配置与边界。
- `scripts/`：依赖下载、启动和停止。
- `tests/`：已记录按键序列回归。
- `docs/setup.md`：安装和卸载。
- `docs/validation.md`：历史验证与未验证项。
- `docs/autostart-plan.md`：尚未实施的自启动建议。
- `docs/third-party.md`：第三方来源、版本、校验值和许可。

当前 Esc 版通过逻辑检查，尚未设备实测。历史版的设备级拦截由用户确认正常；实际录音/转写业务验收尚未取得用户结论。详见验证记录。

只增加已有设备所需实现。第二个设备加入时再根据实际共用逻辑决定是否抽取代码。
