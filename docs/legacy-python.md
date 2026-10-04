# 旧 Python 版（已停用）

旧实现使用 PySide6，入口为 desktop-assistant.py，配置位于 %USERPROFILE%\.desktop_app_boxes.json。当前默认启动入口已切换到 DeskBox；本页仅供维护历史实现时参考。

旧版仓库位于桌面的“桌面助手收纳”和 %USERPROFILE%\.desktop-assistant-shortcuts。已迁移项目的原路径现已失效，请勿直接同时启动旧版来管理同一批文件。回退前请阅读 deskbox-migration.md，并使用 .deskbox-cutover 中的备份和移动日志。

旧版开发命令：python -m pip install -r requirements.txt，然后 python desktop-assistant.py。旧构建脚本为 build-exe.ps1；其产物不是当前运行的 DeskBox。
