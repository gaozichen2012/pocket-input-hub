# 第三方依赖

Interception v1.0.1：

- 官方仓库：https://github.com/oblitum/Interception
- 发布包：https://github.com/oblitum/Interception/releases/download/v1.0.1/Interception.zip
- SHA-256：`AD038963D6413055765128B0B931F6E765147C9916DBA79E65D872B261F9AF10`
- 使用 x64 `library/x64/interception.dll`。
- 下载脚本只下载、校验和解压，不安装驱动。
- DLL、安装器和驱动不提交仓库；新克隆通过脚本获取。包内保留原许可文件。

上游采用双重许可，非商业和商业用途条款不同。使用或分发前查阅上游 README 与 `licenses/`，不把第三方软件当成本仓库原创代码。本仓库原创部分以 MIT 许可发布，见根目录 LICENSE。

桌面使用 `PySide6-Essentials==6.12.0` 及其 shiboken6 依赖，通过 requirements.txt 安装到本地 .venv，不提交二进制。许可见安装包原始许可文件；当前未做独立可执行文件打包或第三方二进制分发。
