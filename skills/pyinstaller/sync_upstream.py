#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pyinstaller 上游源码快照同步机制（台账式，本地不留 .git）。

设计范式对齐同类上游快照同步技能（manifest 台账 + 按源 pin 到指定引用）：
  * manifest.json 是唯一台账：多个 git 源，每个源按自身 ref 策略 pin 到 commit SHA。
  * 版本发现（每源 `ref` 字段，缺省 `latest_release_tag`）：
      - latest_release_tag：gh api releases/latest -> commits/<tag> 取精确 SHA。
      - default_branch：    gh api repos/<repo> 取默认分支 -> commits/<branch> 取 SHA。
  * 同步严格三段式，绝不整仓下载后再裁剪（省流量）：
      ① 识别：gh api git/trees 只取文件清单 + blob SHA/size（纯元数据，零文件内容）；
      ② 裁剪：按「源级」include（dirs 子树 + 全部顶层配置文件，叠加 exclude 模式）
         在内存中算出保留集，先打印裁剪量；
      ③ 同步：对每个保留文件按 blob SHA 逐一下载内容（gh api git/blobs，走已登录 gh），
         算 git blob SHA 与 tree 比对，通过才原地写入；本地已一致的文件跳过、零下载。
  * 全程不产生本地 .git、不建临时目录：直接在 local_dir 工作树原地下载与写入。
  * 写入边界严格限定：各 local_dir、manifest.json、SYNCLOG.md、.sync_upstream/。

用法：
    python sync_upstream.py --check                  # 只检测，不写盘；有待处理项退出码 1
    python sync_upstream.py                          # 检测并同步更新（首次即建立快照）
    python sync_upstream.py --ensure                 # 同无参数（首次安装必做）
    python sync_upstream.py --force                  # 强制重拉指定源（默认全部）
    python sync_upstream.py --only <id>              # 仅处理单个源
    python sync_upstream.py --check --report         # 另写 .sync_upstream/status.json 漂移台账
"""
from __future__ import annotations
import base64, fnmatch, hashlib, json, os, re, shutil, stat, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent
MANIFEST = SKILL_ROOT / "manifest.json"
SYNCLOG = SKILL_ROOT / "SYNCLOG.md"
TXN_DIR = SKILL_ROOT / ".sync_upstream"
QUARANTINE = TXN_DIR / "quarantine"
TIMEOUT, RETRIES, RETRY_SLEEP = 600, 3, 3
MAX_DOWNLOAD_BYTES = 64 * 1024 * 1024
HASH_CHUNK = 1024 * 1024
WINDOWS_MAX_PATH = 260
DOWNLOAD_WORKERS = 10
# 事务 marker 超过该时长（秒）未推进即视为陈旧：原同步进程必已终止，--check 不应再因此报
# "conflict"；--ensure 可自动退役并重新同步。正常单次同步远小于该阈值。
STALE_MARKER_AGE = 1800

def _marker_state(marker: Path):
    """读取事务 marker；返回 (exists, stale, data)。stale=True 表示 started_at（或 mtime 兜底）
    已超阈值，即原进程必已终止，marker 仅为残留，不应阻塞读检查或写同步。
    旧版 marker 无 started_at 字段时，以文件 mtime 兜底判断。"""
    if not marker.exists():
        return False, False, None
    try:
        data = json.loads(marker.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        data = None
    started = data.get("started_at") if isinstance(data, dict) else None
    if not isinstance(started, (int, float)):
        try:
            started = marker.stat().st_mtime
        except OSError:
            return True, False, data
    return True, (time.time() - started) > STALE_MARKER_AGE, data

CFG = json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
GLOBAL_INCLUDE = CFG.get("include", {})
EXCLUDE_PATTERNS = ["__pycache__/", "*.pyc", "*.pyo", "*.pyd", ".git/", ".sync_upstream/",
                    "*.egg-info/", ".pytest_cache/", ".mypy_cache/", ".venv/", "node_modules/"]

def _src_include(src):
    return src.get("include") or GLOBAL_INCLUDE

def _src_keep_dirs(src):
    return set(_src_include(src).get("dirs", []))

def _src_exclude_patterns(src):
    return EXCLUDE_PATTERNS + list(_src_include(src).get("exclude", []))

def _ensure_io_path(path: Path) -> Path:
    if os.name != "nt":
        return path
    text = os.fspath(path)
    if text.startswith("\\\\?\\"):
        return path
    absolute = os.path.abspath(text)
    if len(absolute.encode("utf-16-le", "surrogatepass")) // 2 >= WINDOWS_MAX_PATH:
        raise OSError(f"Windows MAX_PATH 路径过长: {path}")
    return path

def find_gh():
    import shutil as _sh
    found = _sh.which("gh") or _sh.which("gh.exe")
    if found:
        return found
    for candidate in (
        os.environ.get("GH", ""),
        os.path.expanduser("~/AppData/Local/Programs/gh/bin/gh.exe"),
        os.path.expanduser("~/.local/bin/gh"),
        "/usr/local/bin/gh",
    ):
        if candidate and Path(candidate).is_file():
            return candidate
    return None

GH = find_gh()
_GH_ENV = None

def gh_env():
    """gh api 需要 GH_TOKEN；本机 gh auth token 可取到但 api 报未登录时注入。"""
    global _GH_ENV
    if _GH_ENV is not None:
        return _GH_ENV
    env = dict(os.environ)
    if not env.get("GH_TOKEN") and GH:
        try:
            result = subprocess.run([GH, "auth", "token"], capture_output=True, text=True, timeout=30)
            token = result.stdout.strip()
            if result.returncode == 0 and token:
                env["GH_TOKEN"] = token
        except (subprocess.SubprocessError, OSError):
            pass
    _GH_ENV = env
    return env

def run(cmd, timeout=60, env=None):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, env=env)

API_BASE = "https://api.github.com"

def _gh_token():
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    return gh_env().get("GH_TOKEN")

def _http_api(path, timeout=60):
    """无 gh 二进制时的兜底传输层：urllib 直连 api.github.com（走 GH_TOKEN/GITHUB_TOKEN）。
    与 gh api 同等能力（public 仓库元数据 + blob 读取），不依赖本机是否安装/登录 gh。"""
    import urllib.request, urllib.error
    url = path if path.startswith("http") else f"{API_BASE}/{path}"
    token = _gh_token()
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "pyinstaller-skill-sync"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(RETRIES):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                if body:
                    return json.loads(body)
                return None
        except (urllib.error.URLError, urllib.error.HTTPError, OSError, json.JSONDecodeError, ValueError):
            pass
        if attempt < RETRIES - 1:
            time.sleep(RETRY_SLEEP)
    return None

def _gh_api(path, timeout=60):
    if not GH:
        return None
    for attempt in range(RETRIES):
        try:
            result = run([GH, "api", path], timeout=timeout, env=gh_env())
            if result.returncode == 0 and result.stdout.strip():
                return json.loads(result.stdout)
        except (subprocess.SubprocessError, OSError, json.JSONDecodeError):
            pass
        if attempt < RETRIES - 1:
            time.sleep(RETRY_SLEEP)
    return None

def api(path, timeout=60):
    """统一 API 入口：优先 gh api；gh 缺失/失败时兜底 urllib + token（不依赖 gh 二进制可用性）。"""
    data = _gh_api(path, timeout=timeout)
    if data is not None:
        return data
    return _http_api(path, timeout=timeout)

def latest_release(repo, timeout=60):
    """返回 (tag, commit_sha)；releases/latest -> commits/<tag> 取精确 SHA。"""
    info = api(f"repos/{repo}/releases/latest", timeout=timeout)
    tag = info.get("tag_name") if isinstance(info, dict) else None
    if not isinstance(tag, str) or not tag or any(c.isspace() or ord(c) < 32 for c in tag):
        return None
    info = api(f"repos/{repo}/commits/{tag}", timeout=timeout)
    sha = info.get("sha") if isinstance(info, dict) else None
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", sha):
        return None
    return tag, sha.lower()

def default_branch_ref(repo, timeout=60):
    """返回 (branch, commit_sha)；repos/<repo> -> default_branch -> commits/<branch>。"""
    info = api(f"repos/{repo}", timeout=timeout)
    branch = info.get("default_branch") if isinstance(info, dict) else None
    if not isinstance(branch, str) or not branch:
        return None
    info = api(f"repos/{repo}/commits/{branch}", timeout=timeout)
    sha = info.get("sha") if isinstance(info, dict) else None
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", sha):
        return None
    return branch, sha.lower()

def resolve_ref(src, timeout=60):
    """按源级 ref 策略解析 (ref_name, commit_sha)；ref_name 用于展示与 pinned_tag 对照。"""
    ref_type = src.get("ref", "latest_release_tag")
    if ref_type == "latest_release_tag":
        return latest_release(src["repo"], timeout=timeout)
    if ref_type == "default_branch":
        return default_branch_ref(src["repo"], timeout=timeout)
    raise ValueError(f"未知 ref 类型: {ref_type!r}")

def _safe_rel(rel):
    if not isinstance(rel, str) or not rel or "\\" in rel or ":" in rel:
        return False
    for part in rel.split("/"):
        if part in ("", ".", "..") or part.endswith((".", " ")):
            return False
        if any(ord(c) < 32 or ord(c) == 127 for c in part):
            return False
    return True

def index_tree(repo, sha, timeout=60):
    data = api(f"repos/{repo}/git/trees/{sha}?recursive=1", timeout=timeout)
    if not isinstance(data, dict) or data.get("truncated") or not isinstance(data.get("tree"), list):
        return None
    tree = {}
    for node in data["tree"]:
        if not isinstance(node, dict) or not _safe_rel(node.get("path")):
            return None
        path, kind = node["path"], node.get("type")
        if kind == "blob":
            blob, size = node.get("sha"), node.get("size", 0)
            if (not isinstance(blob, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", blob)
                    or not isinstance(size, int) or size < 0 or path in tree):
                return None
            tree[path] = {"sha": blob, "size": size}
        elif kind not in ("tree", "commit"):
            return None
    return tree

def _is_excluded(rel, src):
    if rel == ".git" or rel.startswith(".git/"):
        return True
    # 排除清单由 manifest 驱动（台账唯一事实来源）：通用缓存/临时产物规则 + 源级 include.exclude
    for pat in _src_exclude_patterns(src):
        if fnmatch.fnmatch(rel, pat):
            return True
        if pat.endswith("/") and (rel.startswith(pat) or f"/{pat}" in rel):
            return True
        if "*" not in pat and "?" not in pat and (rel == pat or rel.startswith(pat + "/")):
            return True
    return False

def _is_kept(rel, src):
    """白名单保留：全部顶层配置文件 + 源级 include.dirs 子树；其余顶层目录一律裁掉。"""
    parts = rel.split("/")
    if len(parts) == 1:
        return True
    return parts[0] in _src_keep_dirs(src)

def _relevant(rel, src):
    return _is_kept(rel, src) and not _is_excluded(rel, src)

def _tree_blobs(tree, src):
    return {rel: node["sha"] for rel, node in tree.items() if _relevant(rel, src)}

def _git_blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

def _git_file_blob_sha(path):
    _ensure_io_path(path)
    size = path.stat().st_size
    digest = hashlib.sha1(b"blob " + str(size).encode("ascii") + b"\0")
    total = 0
    with path.open("rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise OSError(f"非普通文件: {path}")
        while True:
            chunk = source.read(HASH_CHUNK)
            if not chunk:
                break
            total += len(chunk)
            digest.update(chunk)
    if total != size:
        raise OSError(f"读取期间文件变化: {path}")
    return digest.hexdigest()

def _local_blobs(content, src):
    local = {}
    if content.exists() and not content.is_symlink():
        for p in content.rglob("*"):
            rel = p.relative_to(content).as_posix()
            if not _relevant(rel, src):
                continue
            if p.is_symlink():
                local[rel] = "<invalid-non-regular>"
            elif p.is_file():
                local[rel] = _git_file_blob_sha(p)
            elif not p.is_dir():
                local[rel] = "<invalid-non-regular>"
    return local

def _blobs_match(local, tree, src):
    return local == _tree_blobs(tree, src)

def _fingerprint(blobs):
    d = hashlib.sha256()
    for rel, blob in sorted(blobs.items()):
        d.update(rel.encode("utf-8") + b"\0")
        d.update(blob.encode("ascii") + b"\0")
    return d.hexdigest()

def _snapshot_fingerprint(content, src, blobs=None):
    return _fingerprint(_local_blobs(content, src) if blobs is None else blobs)

def _quarantine(path: Path) -> Path:
    """把过期/残留内容移入可恢复隔离区，绝不做不可逆删除。"""
    try:
        rel = path.relative_to(SKILL_ROOT)
    except ValueError:
        rel = Path(path.name)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dst = QUARANTINE / stamp / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst = dst.with_name(dst.name + "-" + str(int(time.time())))
    shutil.move(str(path), str(dst))
    return dst

def _remove_path(path):
    """可恢复地移出缓存/过期文件（不使用 os.remove / shutil.rmtree）。"""
    if path.is_symlink() or path.exists():
        _quarantine(path)

def _atomic_write_bytes(path, data):
    _ensure_io_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        # 异常时保留临时文件供人工核查，不做不可逆删除
        pass

def _write_manifest():
    _atomic_write_bytes(MANIFEST, (json.dumps(CFG, ensure_ascii=False, indent=2) + "\n").encode("utf-8-sig"))

def _append_synclog(lines):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    body = f"\n## {stamp}\n" + "\n".join("- " + line for line in lines) + "\n"
    with SYNCLOG.open("a", encoding="utf-8") as f:
        f.write(body)

def _validate_source(src):
    local_dir = src.get("local_dir")
    if not _safe_rel(local_dir):
        raise OSError(f"local_dir 非法: {local_dir!r}")
    target = SKILL_ROOT.joinpath(*local_dir.split("/"))
    _ensure_io_path(target)
    root = SKILL_ROOT.resolve()
    resolved = target.resolve()
    if resolved == root or not resolved.is_relative_to(root):
        raise OSError(f"local_dir 越界: {local_dir!r}")
    for protected in ("manifest.json", "SKILL.md", "SYNCLOG.md", "README.md", "sync_upstream.py"):
        p = (SKILL_ROOT / protected).resolve()
        if resolved == p or resolved.is_relative_to(p) or p.is_relative_to(resolved):
            raise OSError(f"local_dir 覆盖自研路径 {protected}: {local_dir!r}")
    return target

def _source_dir(src):
    return _validate_source(src)

def _anchor_status(target, anchors):
    """结构锚点检查：返回缺失锚点列表（硬信号）。"""
    return [a for a in anchors if not target.joinpath(*a.split("/")).exists()]

def _status(src, tree=None, tag=None, head=None):
    """返回 (code, detail)。code: synced / drift / missing / conflict / failed
    三层信号：commit_sha、结构锚点、逐 blob 指纹；detail 中分层呈现。
    陈旧 marker（started_at 超阈值）不阻塞读检查，仅提示。"""
    try:
        target = _source_dir(src)
    except OSError as error:
        return "failed", f"路径无效: {error}"
    marker = TXN_DIR / f".{target.name}.sync-recovery.json"
    marker_exists, marker_stale, _marker_data = _marker_state(marker)
    if tag is None or head is None:
        try:
            rel = resolve_ref(src, timeout=40)
        except ValueError as error:
            return "failed", str(error)
        if rel is None:
            return "failed", f"无法解析上游引用（{src.get('ref', 'latest_release_tag')}）"
        tag, head = rel
    pinned = (src.get("pinned_sha") or "")[:12]
    stale = head[:12] != pinned
    ref_changed = src.get("pinned_tag") != tag
    if not target.exists() or not any(target.iterdir()):
        if marker_exists and not marker_stale:
            return "conflict", "存在未完成事务（快照目录尚未建立）"
        return "missing", f"快照缺失；上游 {tag}/{head[:12]}"
    if tree is None:
        tree = index_tree(src["repo"], head, timeout=60)
    if tree is None:
        return "failed", "无法读取上游 tree"
    expected = src.get("snapshot_sha256")
    local = _local_blobs(target, src)
    fp = _fingerprint(local)
    blob_match = _blobs_match(local, tree, src)
    drift_blob = (not blob_match) or bool(expected and fp != expected)
    if not blob_match:
        drift_blob = True
    if expected and fp != expected:
        drift_blob = True
    anchors = src.get("tracking", {}).get("anchors", [])
    missing_anchors = _anchor_status(target, anchors)
    signal_commit = "ahead" if (stale or ref_changed) else "ok"
    signal_anchor = "missing:" + ",".join(missing_anchors) if missing_anchors else "ok"
    signal_blob = "match" if not drift_blob else "diff"
    detail = (f"{tag}/{head[:12]} | commit={signal_commit} anchor={signal_anchor} blob={signal_blob}")
    if marker_exists and not marker_stale:
        # 未陈旧 marker：先核对内容；本地已逐字一致说明事务其实已完成、marker 只是残留，
        # 否则才是真正的未完成/不一致状态 -> conflict。
        if not blob_match or missing_anchors or drift_blob:
            return "conflict", detail + " | 存在未完成事务（本地内容与上游不一致）"
        detail += " | 残留事务marker（内容已逐字核验完整，按 synced 处理）"
    elif marker_exists and marker_stale:
        detail += " | 陈旧marker（>30min，已忽略，不影响本检查）"
    if missing_anchors:
        return "drift", detail + " | 结构锚点缺失"
    if drift_blob:
        return "drift", detail + " | 本地内容≠上游"
    if stale or ref_changed:
        return "drift", detail + f" | 上游有新引用（本地 pin {src.get('pinned_tag')}/{pinned}）"
    return "synced", detail

def _do_check(sources, report=False):
    failed = False
    records = []
    for src in sources:
        code, detail = _status(src)
        print(f"[check] {src['id']}: {code} | {detail}")
        records.append({"id": src["id"], "code": code, "detail": detail,
                        "time": time.strftime("%Y-%m-%d %H:%M:%S")})
        if code != "synced":
            failed = True
    if report:
        TXN_DIR.mkdir(parents=True, exist_ok=True)
        _atomic_write_bytes(TXN_DIR / "status.json",
                            json.dumps(records, ensure_ascii=False, indent=2).encode("utf-8"))
        print(f"[report] {TXN_DIR / 'status.json'}")
    return 1 if failed else 0

def _fetch_blob(repo, blob_sha, timeout=90):
    """按 tree 给的 blob SHA 精确取内容：gh api git/blobs（走已登录 gh，稳定）。
    返回 bytes 或 None。SHA 由调用方用 _git_blob_sha 复核。"""
    info = api(f"repos/{repo}/git/blobs/{blob_sha}", timeout=timeout)
    if (isinstance(info, dict) and info.get("encoding") == "base64"
            and isinstance(info.get("content"), str)):
        return base64.b64decode(info["content"])
    return None

def _prune_extras(target, src, tree):
    """原地删除工作树中不属于保留集的内容（含 .git 与无用顶层目录）。
    先删文件，再自底向上删空目录，最后兜底清 .git。"""
    keep = set(_tree_blobs(tree, src))
    removed = 0
    for p in list(target.rglob("*")):
        rel = p.relative_to(target).as_posix()
        if rel == ".git" or rel.startswith(".git/"):
            continue  # .git 单独兜底处理
        if p.is_file() or p.is_symlink():
            if rel not in keep:
                _remove_path(p)
                removed += 1
    for p in sorted(target.rglob("*"), key=lambda x: len(x.parts), reverse=True):
        if p.is_dir() and not any(p.iterdir()):
            _remove_path(p)
    git = target / ".git"
    if git.exists():
        freed = sum(f.stat().st_size for f in git.rglob("*") if f.is_file())
        q = _remove_path(git)
        print(f"    隔离本地 .git（{freed/1e6:.1f}MB -> {q.relative_to(SKILL_ROOT)}）")
        removed += 1
    return removed

def _sync_inplace(src, tree, head):
    """③ 同步：按保留集逐文件下载 + SHA 校验 + 原地写入；返回 (channel, plan)。
    plan = (need_n, cached_n)，need_n 为需下载数，cached_n 为本地已一致跳过数。"""
    target = _source_dir(src)
    keep = _tree_blobs(tree, src)
    local = _local_blobs(target, src)
    need = {rel: sha for rel, sha in keep.items() if local.get(rel) != sha}
    cached = len(keep) - len(need)
    channel = "gh-api-blobs"
    if need:
        results = {}
        with ThreadPoolExecutor(max_workers=DOWNLOAD_WORKERS) as ex:
            futures = {ex.submit(_fetch_blob, src["repo"], sha): rel for rel, sha in need.items()}
            for fut in as_completed(futures):
                rel = futures[fut]
                data = fut.result()
                if data is None:
                    raise OSError(f"下载失败: {rel}")
                if _git_blob_sha(data) != need[rel]:
                    raise OSError(f"SHA 校验不符: {rel}")
                results[rel] = data
        for rel, data in results.items():  # 全部校验通过后才统一写盘
            _atomic_write_bytes(target.joinpath(*rel.split("/")), data)
    return channel, (len(need), cached)

def _do_sync(sources, force=False, only=None):
    failed = False
    for src in sources:
        sid = src["id"]
        if only and sid not in only:
            continue
        target = _source_dir(src)
        marker = TXN_DIR / f".{target.name}.sync-recovery.json"
        marker_exists, marker_stale, _ = _marker_state(marker)
        try:
            rel = resolve_ref(src)
        except ValueError as error:
            print(f"  [{sid}] {error}")
            failed = True
            continue
        if rel is None:
            print(f"  [{sid}] 无法解析上游引用（{src.get('ref', 'latest_release_tag')}）")
            failed = True
            continue
        ref_name, head = rel
        tree = index_tree(src["repo"], head)
        if tree is None:
            print(f"  [{sid}] ①识别失败：无法读取上游 tree")
            failed = True
            continue
        # ① 识别：tree 已取到（纯元数据，未下载任何文件内容）
        print(f"  [{sid}] ①识别：上游 tree 共 {len(tree)} 个文件（仅元数据，零文件内容下载）")
        # ② 裁剪：内存算出保留集，先打印裁剪量（源级 include 决定）
        keep_n = len(_tree_blobs(tree, src))
        trim_n = len(tree) - keep_n
        keep_b = sum(n["size"] for r, n in tree.items() if _relevant(r, src))
        trim_b = sum(n["size"] for r, n in tree.items() if not _relevant(r, src))
        keep_dirs = "顶层配置" + ("+" + "/".join(sorted(_src_keep_dirs(src))) if _src_keep_dirs(src) else "")
        print(f"  [{sid}] ②裁剪：保留 {keep_n} 个/{keep_b/1e6:.2f}MB，裁掉 {trim_n} 个/{trim_b/1e6:.2f}MB "
              f"（{keep_dirs}）")
        code, detail = _status(src, tree=tree, tag=ref_name, head=head)
        if code == "conflict":
            print(f"  [{sid}] 存在未完成事务（{detail}），先跳过（需人工核查 {marker}）")
            failed = True
            continue
        if marker_exists and marker_stale:
            retired = marker.with_name(marker.name + ".done-stale-" + time.strftime("%Y%m%d-%H%M%S"))
            try:
                marker.rename(retired)
                print(f"  [{sid}] 退役陈旧事务 marker（>30min）：{retired.name}")
            except OSError:
                print(f"  [{sid}] 陈旧 marker 退役失败（{marker.name}），继续按最新状态同步")
        if code == "synced" and not force:
            # 内容已最新：仍需原地清掉残留的 .git / 无用顶层目录（纯本地、零下载）
            pruned = _prune_extras(target, src, tree)
            if pruned:
                _append_synclog([f"{sid}: 纯本地裁剪 {pruned} 项（含残留 .git/无用目录），零下载"])
            print(f"  [{sid}] 本地已逐字一致，无需下载（{detail}）")
            continue
        # ③ 同步：逐文件下载 + 校验 + 原地写入
        TXN_DIR.mkdir(parents=True, exist_ok=True)
        try:
            _atomic_write_bytes(marker, json.dumps({
                "version": 1, "target": target.name, "phase": "syncing",
                "started_at": time.time(),
                "old_pin": src.get("pinned_sha"), "new_pin": head,
            }, ensure_ascii=False).encode())
            channel, (need_n, cached_n) = _sync_inplace(src, tree, head)
            pruned = _prune_extras(target, src, tree)
            new_fp = _snapshot_fingerprint(target, src)
            if not _blobs_match(_local_blobs(target, src), tree, src) or new_fp != _fingerprint(_tree_blobs(tree, src)):
                raise OSError("同步后逐字校验不符")
            def commit():
                src["pinned_sha"] = head
                src["pinned_tag"] = ref_name
                src["snapshot_sha256"] = new_fp
                _write_manifest()
            commit()
            _append_synclog([
                f"{sid}: {src.get('pinned_tag') or '?'} → {ref_name}；head {(src.get('pinned_sha') or '')[:12]} → {head[:12]}；"
                f"快照 {new_fp[:12]}；通道 {channel}；下载 {need_n}/跳过 {cached_n}/裁剪 {pruned}"
            ])
            print(f"  [{sid}] 已同步到 {ref_name}/{head[:12]}（{channel}；下载 {need_n}、跳过 {cached_n}）")
        except OSError as error:
            print(f"  [{sid}] 同步失败（{error}）；已写入文件均通过 SHA 校验，可重跑幂等修复")
            failed = True
        finally:
            if marker.exists():
                marker.rename(marker.with_name(marker.name + ".done-" + time.strftime("%Y%m%d-%H%M%S")))
    return 1 if failed else 0

USAGE = __doc__

def main():
    args = sys.argv[1:]
    if any(a in ("-h", "--help", "/?") for a in args):
        print(USAGE)
        return 0
    check = "--check" in args
    report = "--report" in args
    force = "--force" in args
    only = set()
    if "--only" in args:
        idx = args.index("--only")
        if idx + 1 < len(args):
            only.add(args[idx + 1])
    sources = CFG.get("sources", [])
    if check:
        return _do_check(sources, report=report)
    return _do_sync(sources, force=force, only=only)

if __name__ == "__main__":
    sys.exit(main())
