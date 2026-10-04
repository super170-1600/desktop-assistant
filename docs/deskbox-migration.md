构建组件已在后续补齐，当前状态见 [功能补齐记录](deskbox-completion.md)。下文包含初次接管时的构建限制。

# DeskBox 实际接管记录

2026-09-28 已切换到 DeskBox 本体，沿用上游原生 UI 和文件操作。旧 Python 程序停止运行，旧自启已移除；旧入口及预览入口默认启动当前 DeskBox。

## 文件与配置

原有 133 个索引项中有 2 个重复路径。131 个独立源项目已真实移动：92 个有效项目进入 `C:\Users\73161\DeskBoxFiles`，39 个重复快捷方式/旧启动入口保存在 `.deskbox-cutover/originals`。只有同名且内容哈希相同的快捷方式才归档去重，普通文件不按内容去重。已逐项确认 131 个源路径消失且目标存在。

分类目录：01 开发、02 游戏、03 项目文件、04 工具、05 社交、06 待恢复、07 学习。7 个分类、1 个分组已接入文件夹映射，默认 managedDropAction=Move。

当前配置：`%LOCALAPPDATA%\DeskBox\data`。旧配置快照、预览数据、迁移计划、持久化移动日志及旧启动配置保存在 `.deskbox-cutover`。旧桌面独立 EXE 也已移入该备份目录。旧撤销历史和历史多屏布局没有转换为 DeskBox 的操作历史。

## 启动

HKCU Run 的 DeskBox 项指向当前源码构建，参数为 `--startup --startup-source=run`。开始菜单提供 DeskBox 快捷方式；根目录 `run-deskbox.bat`、旧 `run-desktop-assistant.bat/.vbs` 均启动相同程序。无需每天手动启动。尚未通过整机重启验收登录自启。

程序仍依赖本项目内的 `vendor/DeskBox/src/DeskBox/bin/Debug/net10.0-windows10.0.22621.0`，不要移动或删除该目录。

## 上游与构建

- 仓库：https://github.com/Tianyu199509/DeskBox
- 版本 v1.5.5，提交 d4b0a7a25ad7e50b135938c60a7041dd03057c73。
- 保留上游名称、作者和 GPL-3.0-only 许可证。尚未发布或创建远程 fork。
- 源码在 vendor/DeskBox 独立 checkout；本地 global.json SDK 调为已安装的 10.0.202，未重写产品 UI。
- 使用自带 Windows App SDK 运行库；未启用可选 Rust 缩略图代理，不能宣称与官方发布包完全一致。

停止当前 DeskBox 后，运行 `build-deskbox-preview.ps1` 可重建当前程序。脚本名保留兼容；需完整 Rebuild 防止旧 PRI 资源残留。已完成构建及原生简体中文设置界面启动验证。

## 验证与恢复

迁移测试覆盖目录真实移动和回滚、目标冲突时不覆盖并回滚、快捷方式去重及普通文件保留。真实数据迁移已逐项核验；鼠标拖拽完整流程尚未通过界面验收。

如需恢复旧版，先停止 DeskBox，再备份当前新数据。`scripts/deskbox_cutover.py rollback --home C:/Users/73161` 仅按 move-journal.json 反向移动当时记录的项目，遇到目标冲突会停止且不覆盖；它不会恢复自启或处理迁移后新加入的文件。恢复旧自启需使用 startup-backup.json，并停用 DeskBox 自启；不能同时运行两个管理器。不要直接运行旧程序假装已恢复。

