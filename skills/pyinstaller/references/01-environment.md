# 打包前置：环境审计与最小虚拟环境


---

打包膨胀与运行崩溃的根因多为环境不纯。打包前先做依赖审计、再用最小 venv 隔离——这是体积与可复现性的第一道关口。

## 前置检查：环境审计

在开始打包前，先对当前环境做一次依赖审计，避免打包后因版本/路径问题崩溃：

```bash
# 1. 确认当前在项目虚拟环境
where python | findstr .venv

# 2. 列出项目实际依赖（排除系统包）
pip list --format=columns

# 3. 检查关键原生依赖可达

# 4. 确认打包工具版本
python -m PyInstaller --version
```

## 依赖审计命令

打包前运行以下命令确认依赖状态：

```bash
# 列出全部已安装包
pip list

# 只列出项目核心依赖（从 requirements.txt 中筛选）
pip list --not-required

# 检查是否存在 torch/scipy 等无关大包
pip list | findstr /i "torch scipy tensorflow pandas numpy pillow matplotlib"
# 如果上述包存在，说明环境不纯，应使用最小 venv 打包
```

---


## 体积控制：最小虚拟环境策略

打包膨胀的根本原因是 PyInstaller 扫描当前环境所有可导入包。如果系统环境装了 torch、scipy，它们会被递归追踪打包。

### 正确做法

```bash
# 1. 创建最小 venv
python -m venv .build-venv

# 2. 仅安装项目实际依赖
pip install <你的应用实际依赖> pyinstaller

# 3. 在该 venv 中打包
.build-venv\Scripts\python -m PyInstaller --clean --noconfirm main.py

# 4. 清理
Remove-Item -Recurse -Force .build-venv
```

### 效果对比

| 方式 | 体积 | 问题 |
|------|------|------|
| 系统环境直接打包 | 膨胀 | 包含 torch/scipy 等无关包 |
| 最小 venv 打包 | 显著更小 | 仅包含实际依赖 |

### 还原构建环境

```bash
# 如果打包后需要调试，记录最小依赖清单
pip freeze > requirements-build.txt
# 之后可以用这个文件重建环境
pip install -r requirements-build.txt
```

---

### 最小 venv 的两种口径（消除文档/脚本不一致）

- **默认口径**："必须最小 venv" = `python -m venv .venv`，只装真实运行时依赖（不混装 pytest/构建工具）。
- **体积优化变体**：用独立 `.build-venv` 只装框架 + PyInstaller，打包完即删，把体积从膨胀态压到最小。这是**可选优化**，非额外硬性要求。
- 二者都满足"最小 venv 打包"——只要环境干净（无无关大包如 torch/scipy）。
