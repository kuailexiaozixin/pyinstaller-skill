# 版本信息、构建元数据与图标


---

# 高级配置：版本信息、图标、构建元数据与排除策略

> 本文档覆盖 Windows 版本信息注入、EXE 图标、构建元数据管理、
> PyInstaller excludes 最佳实践等高级配置。

---

## version_info.txt（Windows 文件属性）

`version_info.txt` 用于在 Windows 文件管理器中显示详细版本信息
（右键 EXE → 属性 → 详细信息）。

### 格式说明

`version_info.txt` 不是 JSON 或 YAML，而是 PyInstaller 专用的 **VSVersionInfo** 格式：

```python
# version_info.txt
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=(1, 0, 0, 0),
    prodvers=(1, 0, 0, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
        StringTable(
          '040904B0',
          [StringStruct('CompanyName', 'My Company'),
          StringStruct('FileDescription', 'My Application'),
          StringStruct('FileVersion', '1.0.0'),
          StringStruct('InternalName', 'MyApp'),
          StringStruct('LegalCopyright', 'Copyright 2025 My Company'),
          StringStruct('OriginalFilename', 'MyApp.exe'),
          StringStruct('ProductName', 'MyApp'),
          StringStruct('ProductVersion', '1.0.0')])
      ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
```

### 必需字段

| 字段 | 说明 | 示例 |
|------|------|------|
| `CompanyName` | 公司名称 | `My Company` |
| `FileDescription` | 文件描述（用户看到的程序名） | `My Application` |
| `FileVersion` | 文件版本号 | `1.0.0` |
| `InternalName` | 内部名称 | `MyApplication` |
| `LegalCopyright` | 版权声明 | `Copyright 2025 My Company` |
| `OriginalFilename` | 原始文件名（含 .exe） | `MyApplication.exe` |
| `ProductName` | 产品名称 | `My Application` |
| `ProductVersion` | 产品版本号 | `1.0.0` |

### 工具路径纠正（重要）

本技能 pin 的 PyInstaller 6.22.3 里，版本信息工具在 **`PyInstaller.utils.cliutils`**（注意是 `cliutils`，**没有** `utils.cli` 这个模块）：

| 工具 | 模块 | 作用 |
|------|------|------|
| `grab_version` | `PyInstaller.utils.cliutils.grab_version` | **从已有 EXE 提取**版本资源，打印/写出 `VSVersionInfo` 文本 |
| `set_version` | `PyInstaller.utils.cliutils.set_version` | 把 `.txt` 版本信息**写进**某个 EXE 的版本资源 |

> ⚠️ 历史文档里的 grab_version 调用（路径 PyInstaller.utils.cli + 无参重定向）是**错的**：`utils.cli` 模块不存在（会 `ModuleNotFoundError`），且 `grab_version` 需要一个 EXE 位置参数、语义是"从 EXE 提取"，不能凭空生成空白模板。

### 生成模板

**没有现成的"生成空白模板"工具。** 模板有两种可靠来源：

```bash
# 方式 A（推荐）：从一个已知好的 EXE 提取并落成模板文件
python -m PyInstaller.utils.cliutils.grab_version existing_app.exe version_info.txt
```

```bash
# 方式 B：手工照上面「格式说明」的 VSVersionInfo 块写 version_info.txt
```

注意 `VarStruct` 的第二个参数是 **列表**（`[1033, 1200]` 是「语言 1033 + 代码页 1200」）：

```python
VarFileInfo([VarStruct('Translation', [1033, 1200])])
```

写成裸的 `VarStruct('Translation', 1033, 1200)` 会在反序列化时报
`TypeError: VarStruct.__init__() takes from 1 to 3 positional arguments but 4 were given`——这是 05 旧版模板里的已知错误，务必用列表形。

然后文本编辑器修改字段值，注入方式不变（见下「注入方式」）。

### 注入方式

```bash
# 命令行方式
python -m PyInstaller --onefile --version-file version_info.txt main.py

# .spec 文件方式
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    name='MyApp',
    version='version_info.txt',  # 指定路径
    ...
)
```

---

## build_info.json（程序内部构建元数据）

`build_info.json` 应在打包前动态生成，并包含在程序的静态资源中。
应用启动时可读取此文件在关于页面显示构建信息。

### 标准字段结构

```json
{
  "version": "1.0.0",
  "build_datetime": "2025-11-13T10:00:00",
  "build_platform": "Windows-10",
  "python_version": "3.11.0"
}
```

### 自动生成脚本

保存为 `scripts/generate_build_info.py`：

```python
import json
import platform
from datetime import datetime
from pathlib import Path

def generate_build_info(version: str = "1.0.0", output_dir: str = "src/config") -> None:
    """生成 build_info.json，打包前运行。"""
    info = {
        "version": version,
        "build_datetime": datetime.now().isoformat(),
        "build_platform": platform.platform(),
        "python_version": platform.python_version(),
    }

    output_path = Path(output_dir) / "build_info.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2, ensure_ascii=False)

    print(f"[OK] build_info.json -> {output_path}")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default="1.0.0")
    parser.add_argument("--output-dir", default="src/config")
    args = parser.parse_args()
    generate_build_info(args.version, args.output_dir)
```

### 集成到 build 脚本

在打包命令前运行（项目内维护自己的生成脚本，模板见上）：

```powershell
python scripts/generate_build_info.py --version 1.0.0 --output-dir src/config

python -m PyInstaller --onefile --console `
  --add-data "src/config/build_info.json;config" `
  ...
```

### 在应用中读取

```python
import json
from pathlib import Path

# 使用路径适配模板获取 build_info.json
if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys._MEIPASS) if hasattr(sys, '_MEIPASS') else Path(sys.executable).parent
else:
    BASE_DIR = Path(__file__).parent

build_info_path = BASE_DIR / "config" / "build_info.json"
if build_info_path.exists():
    with open(build_info_path, encoding="utf-8") as f:
        build_info = json.load(f)
    # build_info["version"], build_info["build_datetime"] 等
```

---

## EXE 图标（--icon）

### 图标文件要求

| 要求 | 说明 |
|------|------|
| 格式 | `.ico` 文件（Windows 图标格式） |
| 推荐尺寸 | 至少包含 256x256 像素（高 DPI 显示） |
| 多尺寸含 | 16x16、32x32、48x48、64x64、256x256 |

### 生成图标

**使用 Python 生成简单图标**（需要 `Pillow`）：

```python
from PIL import Image

def create_icon(png_path: str, ico_path: str):
    img = Image.open(png_path)
    # 生成多分辨率图标
    img.save(ico_path, format='ICO',
             sizes=[(16,16), (32,32), (48,48), (64,64), (128,128), (256,256)])

create_icon("assets/icon.png", "assets/icon.ico")
```

### 图标注入方式

```bash
python -m PyInstaller --onefile --icon assets/icon.ico main.py
```

### 注意事项

- 如果 `assets/icon.ico` 不存在，PyInstaller 使用默认 Python 图标
- 图标路径中使用正斜杠 `assets/icon.ico`，避免 Windows 反斜杠转义问题
- 打包前确认图标文件存在：`if not os.path.exists("assets/icon.ico"): print("[WARN] 图标文件缺失")`

---

