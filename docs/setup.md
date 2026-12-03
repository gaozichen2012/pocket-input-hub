# 安装、运行与回退

Windows + Python 3 x64。先执行 `scripts/fetch-interception.ps1`，校验通过才使用依赖。

驱动安装会修改系统键盘、鼠标过滤链，不能当成普通脚本安装。先记录原 UpperFilters，保留已有组件，例如 VMware `vmkbd3`。不要覆盖整个过滤链。

明确确认安装后，在管理员 PowerShell、仓库根目录执行：

```powershell
& '.\deps\Interception\command line installer\install-interception.exe' /install
```

可能需要重新插拔接收器或重启。不得自动重启、关闭安全功能或重置普通键盘链。以 API 能创建上下文并枚举正确硬件 ID 为可用证据，不只看安装器退出码。

运行方式见根目录 README；原始依赖已在本机安装，无需为本次仓库整理重复安装。

桌面版先从托盘“退出”，CLI 可运行 `scripts/stop.ps1`。确认映射退出后再执行驱动卸载：

```powershell
& '.\deps\Interception\command line installer\install-interception.exe' /uninstall
```

卸载后按实际状态重启确认，核对原过滤项仍保留。
不要强杀映射进程；正常停止会释放未释放的模拟键、取消目标接口过滤。

桌面依赖：`scripts/setup-desktop.ps1`；桌面入口：`scripts/create-shortcut.ps1`；登录启动：`scripts/configure-startup.ps1`。后两项仅作用于当前用户。移除前运行 `scripts/configure-startup.ps1 -Disable` 并删除桌面 `Pocket Input Hub.lnk`。更新 Python 代码无需重新安装驱动。
