# DeskBox 桌面收纳

当前实际运行 DeskBox v1.5.5 的原生界面和文件管理。旧 Python 实现仅保留备份，日常启动入口已切换。

- 已迁移 7 个分类、1 个分组、92 个有效项目。
- 真实文件位于 `C:\Users\73161\DeskBoxFiles`，按分类存放；不是给普通文件再创建一层快捷方式。
- 默认收纳操作为“移动”。已启用登录 Windows 后自动启动，无需每天点击快捷方式。
- 手动启动：开始菜单搜索 DeskBox，或运行 `run-deskbox.bat`。旧启动脚本也已指向新版。
- 当前程序已独立部署到 `%LOCALAPPDATA%\Programs\DeskBox`，日常运行不再依赖项目目录。

具体迁移记录、构建与恢复说明见 [迁移说明](docs/deskbox-migration.md)。旧版文档保存在 [legacy-python.md](docs/legacy-python.md)，不代表当前程序行为。

最新功能补齐与验证：见 [功能补齐记录](docs/deskbox-completion.md)。原生缩略图/系统菜单组件已纳入构建，Everything 和 QuickLook 已安装并接入。

独立部署与运行验证见 [部署记录](docs/deskbox-deployment.md)。

