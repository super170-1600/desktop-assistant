# 功能补齐与体验调整（2026-09-28）

已将缩略图/原生系统菜单辅助程序纳入默认构建，不再使用 DeskBoxShellThumbnailProxy=false。安装 Rust 1.96.0，项目内安装 .NET SDK 10.0.303，恢复上游 global.json 的原始版本约束。build-deskbox-preview.ps1 会优先使用项目内 SDK 并检查 Cargo。

已安装 Everything 1.4.1.1032 与 QuickLook 4.5.0；启用 DeskBox 的 Everything 接口并设置明确路径，两者均设置登录自启。手动启动脚本也会在依赖退出后重新启动它们。

保留小缓存预算、隐藏 30 秒清理、可见空闲 5 分钟清理及空闲内存回收，关闭文字跑马灯、唱片旋转、胶囊环境动画，性能模式标记为 Custom；正常点击、拖动和显示/隐藏过渡未修改。原设置备份在 .deskbox-cutover/settings-before-completion.json。这是降低持续动画负担的配置调整，未做旧新版性能 A/B，不宣称性能提升百分比。

直接验证：原生代理自检通过；从真实文件提取图标得到有效位图；通过 DeskBox 同款 EverythingSdk.dll 本地查询找到已知项目文件；QuickLook 命名管道连接成功。脚本分别为 scripts/check_deskbox_proxy.py 与 scripts/check_everything.py。

这些验证不等于鼠标完整操作验收。当前桌面自动化连接仍不可用，物理拖入拖出、多屏、睡眠恢复和整机重启仍未验收。WebDAV 需要用户自己的服务配置，未创建第三方账户或上传数据。天气/音乐依赖网络及当前媒体会话，未伪造测试结果。

运行仍使用上游指定的本地 Debug 入口 vendor/DeskBox/src/DeskBox/bin/Debug/net10.0-windows10.0.22621.0/DeskBox.exe，尚未改成独立发布安装包。

最终自动化测试：上游 4059/4059 通过，0 失败、0 跳过；迁移测试 5/5 通过。首轮的 6 项失败已通过标准测试输出目录和恢复上游 SDK 约束解决，未修改断言或跳过测试。测试报告 vendor/DeskBox/tests/DeskBox.Tests/TestResults/complete-fixed.trx，日志 .deskbox-cutover/complete-tests-fixed.log。原生自检和接口连通测试另外通过。

后续已完成固定目录独立部署，见 [部署记录](deskbox-deployment.md)。上面的项目目录运行限制已解除。
