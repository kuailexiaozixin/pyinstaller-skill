# 签名、跨平台构建与交付


---

## 跨平台构建矩阵（不可交叉编译）

PyInstaller/py2app 不支持交叉编译——每个目标 OS 必须在该 OS 上构建，不能一台机器打全平台。

| 维度 | Windows | macOS | Linux |
|------|---------|-------|-------|
| 打包器 | PyInstaller（onedir + Inno Setup） | py2app（或 PyInstaller） | PyInstaller → AppImage |
| 签名 | `signtool`（可选，误报/分发建议） | `codesign` + `notarytool`（分发必需） | 无强制（可 GPG） |
| 编码 | GBK 控制台限制（UTF-8 中文乱码但不影响逻辑；日志 `encoding='utf-8'`） | UTF-8 | UTF-8 |

macOS 分发（py2app 路线）：`codesign --deep --force --options runtime --sign "Developer ID Application: <name>" dist/MyApp.app`，再 `xcrun notarytool submit <zip> --keychain-profile <profile> --wait` + `xcrun stapler staple`。**Mac App Store 必须 onedir + sandbox 签名**——这条渠道约束倒逼模式选择（见 `02-mode-selection`）。Linux AppImage：PyInstaller → AppDir → `appimagetool`。各平台构建脚本见 `scripts/build_macos_py2app.py` / `build_linux_appimage.py` / `build_cross_platform.py`。

## 交付记录与验证

## 交付记录

复制下表到交付说明中填写：

| 项目 | 内容 |
| --- | --- |
| 应用名与版本 | |
| 构建日期与主机系统 | |
| Python 与 PyInstaller 版本 | |
| 产物路径与大小 | |
| 支持的操作系统与架构 | |
| 可写数据目录 | |
| 日志目录 | |
| 配置文件位置 | |
| 首次运行说明 | |

## 产物检查

- [ ] 产物存在于文档记录的路径，大小与预期一致。
- [ ] 所需原生运行时与平台依赖已写明（如 WebView2 Runtime）。
- [ ] 产物已在目标操作系统上实际启动验证（不是当前构建机代测）。
- [ ] 冒烟测试确认了进程、健康端点与原生窗口（如适用）可达。
- [ ] 关键业务路径与后台服务健康端点已验证（如有后台子进程）。
- [ ] 应用可干净退出，端口与子进程均已释放。
- [ ] 交付 README 已说明安装、启动、使用、退出、数据位置与已知限制。

## 交付验证

- [ ] 首页或主界面可打开。
- [ ] 至少一条主业务流程成功。
- [ ] 非法输入产生明确错误（不崩溃、不静默失败）。
- [ ] 如配置了业务健康端点，全部返回成功。
- [ ] 日志与可写数据路径在预期安装位置可用（不写只读目录）。
- [ ] README 与已知限制与当前产物一致，不留占位符，不声称未做的验证。

## 打包 README 要求

打包交付的 README 服务两类读者：

- **最终用户**：安装、启动、使用、退出方式，简明即可。
- **维护者**：入口文件、运行时依赖、构建命令、hooks、资源路径、冒烟要求。

通用桌面打包蓝图用 [`../templates/generic-desktop/README.md.tmpl`](../templates/generic-desktop/README.md.tmpl)
起步。生成后的项目值必须真实，不留模板占位符，不声称未执行过的验证。

## 代码签名（Windows）

`signtool sign /fd SHA256 /tr <时间戳URL> /td SHA256 /n "<证书名>" MyApp.exe`（时间戳让证书过期后签名仍有效；SHA1+SHA256 双签兼容旧系统；`signtool verify` 验证）。授权与平台依赖（如 WebView2 Runtime）在交付说明写明。

## 诚实边界

macOS py2app、Linux AppImage 的真实 GUI 构建只能在对应 OS 执行；在非目标 OS 上只做命令预演与语法/平台守卫核验，不声称已实跑。签名/公证步骤以官方文档为准，需在有对应环境的机器上验证。
