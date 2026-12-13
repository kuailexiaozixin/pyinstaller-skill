# 上游同步日志（SYNCLOG）

> 追加式日志：每次快照替换/补全记一行（时间、源 id、tag/SHA 变化、文件数、裁剪量、通道）。由 `scripts/sync_upstream.py` 自动维护，请勿手工编排历史。

初始化：台账建立，尚未执行首次快照同步。

## 2026-12-13 09:37:35
- pyinstaller: v6.22.3 → v6.22.3；head ecd7993d65c43b254f4e3f718e36d5b4a70a3ed5 → ecd7993d65c4；快照 5047019a5185；通道 sparse/ghfast(仅1258文件)

## 2026-12-13 09:38:56
- pyinstaller: v6.22.3 → v6.22.3；head ecd7993d65c43b254f4e3f718e36d5b4a70a3ed5 → ecd7993d65c4；快照 5047019a5185；通道 sparse/ghfast(仅1258文件)

## 2026-12-13 09:47:21
- pyinstaller: 裁剪本地 .git（75.5MB），纳入裁剪、本地不留

## 2026-12-13 09:51:01
- pyinstaller: 纯本地裁剪 4 项（含残留 .git/无用目录），零下载

## 2026-12-13 09:51:15
- pyinstaller: v6.22.3 → v6.22.3；head ecd7993d65c4 → ecd7993d65c4；快照 5047019a5185；通道 gh-api-blobs；下载 0/跳过 1258/裁剪 0

## 2026-12-13 09:53:56
- pyinstaller: v6.22.3 → v6.22.3；head ecd7993d65c4 → ecd7993d65c4；快照 5047019a5185；通道 gh-api-blobs；下载 2/跳过 1256/裁剪 0

## 2026-12-13 10:44:18
- pyinstaller: v6.22.3 → v6.22.3；head ecd7993d65c4 → ecd7993d65c4；快照 4718c8cd44e8；通道 gh-api-blobs；下载 0/跳过 1232/裁剪 26
