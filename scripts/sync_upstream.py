#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pyinstaller 上游源码快照同步机制（台账式，本地不留 .git）。

设计范式对齐 skill-upstream-sync（VBA/xlwings、fastapi、fasthtml-desktop）：
  * manifest.json 是唯一台账：一个 git 源，pin 到最新 release tag 的 commit SHA。
  * latest release tag 由 gh api releases/latest 发现；tag -> commit SHA 后锁定。
  * 同步严格三段式，绝不整仓下载后再裁剪（省流量）：
      ① 识别：gh api git/trees 只取文件清单 + blob SHA/size（纯元数据，零文件内容）；
      ② 裁剪：内存白名单算出保留集（include.dirs + 全部顶层配置文件），先打印裁剪量；
      ③ 同步：对每个保留文件按 blob SHA 逐一下载内容（gh api git/blobs，走已登录 gh），
         算 git blob SHA 与 tree 比对，通过才原地写入；本地已一致的文件跳过、零下载。
  * 全程不产生本地 .git、不建临时目录：直接在 local_dir 工作树原地下载与写入。
  * 写入边界严格限定：local_dir、manifest.json、SYNCLOG.md、.sync_upstream/。

用法：
    python scripts/sync_upstream.py --check          # 只检测，不写盘；有待处理项退出码 1
    python scripts/sync_upstream.py                  # 检测并同步更新（首次即建立快照）
    python scripts/sync_upstream.py --ensure         # 同无参数（首次安装必做）
    python scripts/sync_upstream.py --force          # 强制重拉指定源（默认全部）
    python scripts/sync_upstream.py --only <id>      # 仅处理单个源
"""
from __future__ import annotations
import base64, fnmatch, hashlib, json, os, re, shutil, stat, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
MANIFEST = SKILL_ROOT / "manifest.json"
SYNCLOG = SKILL_ROOT / "SYNCLOG.md"
TXN_DIR = SKILL_ROOT / ".sync_upstream"
TIMEOUT, RETRIES, RETRY_SLEEP = 600, 3, 3
MAX_DOWNLOAD_BYTES = 64 * 1024 * 1024
HASH_CHUNK = 1024 * 1024
WINDOWS_MAX_PATH = 260
DOWNLOAD_WORKERS = 10

CFG = json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
INCLUDE = CFG["include"]
KEEP_DIRS = set(INCLUDE["dirs"])
EXCLUDE_PATTERNS = ["__pycache__/", "*.pyc", "*.pyo", "*.pyd", ".git/", ".sync_upstream/",
                    "*.egg-info/", ".pytest_cache/", ".mypy_cache/", ".venv/", "node_modules/"]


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


def latest_release(repo, timeout=60):
    """返回 (tag, commit_sha)；releases/latest -> commits/<tag> 取精确 SHA。"""
    info = _gh_api(f"repos/{repo}/releases/latest", timeout=timeout)
    tag = info.get("tag_name") if isinstance(info, dict) else None
    if not isinstance(tag, str) or not tag or any(c.isspace() or ord(c) < 32 for c in tag):
        return None
    info = _gh_api(f"repos/{repo}/commits/{tag}", timeout=timeout)
    sha = info.get("sha") if isinstance(info, dict) else None
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", sha):
        return None
    return tag, sha.lower()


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
    data = _gh_api(f"repos/{repo}/git/trees/{sha}?recursive=1", timeout=timeout)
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


def _is_excluded(rel):
    if rel == ".git" or rel.startswith(".git/"):
        return True
    # 排除清单由 manifest 驱动（台账唯一事实来源），叠加通用缓存/临时产物规则
    for pat in EXCLUDE_PATTERNS + CFG["include"].get("exclude", []):
        if fnmatch.fnmatch(rel, pat):
            return True
        if pat.endswith("/") and (rel.startswith(pat) or f"/{pat}" in rel):
            return True
        if "*" not in pat and "?" not in pat and (rel == pat or rel.startswith(pat + "/")):
            return True
    return False


def _is_kept(rel):
    """白名单保留：全部顶层配置文件 + include.dirs 子树；其余顶层目录一律裁掉。"""
    parts = rel.split("/")
    if len(parts) == 1:
        return True
    return parts[0] in KEEP_DIRS


def _relevant(rel):
    return _is_kept(rel) and not _is_excluded(rel)


def _tree_blobs(tree):
    return {rel: node["sha"] for rel, node in tree.items() if _relevant(rel)}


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


def _local_blobs(content):
    local = {}
    if content.exists() and not content.is_symlink():
        for p in content.rglob("*"):
            rel = p.relative_to(content).as_posix()
            if not _relevant(rel):
                continue
            if p.is_symlink():
                local[rel] = "<invalid-non-regular>"
            elif p.is_file():
                local[rel] = _git_file_blob_sha(p)
            elif not p.is_dir():
                local[rel] = "<invalid-non-regular>"
    return local


def _blobs_match(local, tree):
    return local == _tree_blobs(tree)


def _fingerprint(blobs):
    d = hashlib.sha256()
    for rel, blob in sorted(blobs.items()):
        d.update(rel.encode("utf-8") + b"\0")
        d.update(blob.encode("ascii") + b"\0")
    return d.hexdigest()


def _snapshot_fingerprint(content, blobs=None):
    return _fingerprint(_local_blobs(content) if blobs is None else blobs)


def _force_rmtree(path):
    """健壮删除目录树：Windows 下 .git/objects 等多为只读文件，先清只读位再删。"""
    root = str(path)
    if not os.path.isdir(root):
        return
    for base, dirs, files in os.walk(root, topdown=False):
        for name in files:
            try:
                os.chmod(os.path.join(base, name), stat.S_IWRITE)
            except OSError:
                pass
        for name in dirs:
            try:
                os.chmod(os.path.join(base, name), stat.S_IWRITE)
            except OSError:
                pass
    shutil.rmtree(root, ignore_errors=True)


def _remove_path(path):
    if path.is_symlink() or path.is_file():
        try:
            path.unlink(missing_ok=True)
        except OSError:
            os.chmod(path, stat.S_IWRITE)
            path.unlink(missing_ok=True)
    elif path.exists():
        _force_rmtree(path)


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
        if tmp.exists():
            tmp.unlink()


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
    for protected in ("scripts", "manifest.json", "SKILL.md", "SYNCLOG.md", "README.md"):
        p = (SKILL_ROOT / protected).resolve()
        if resolved == p or resolved.is_relative_to(p) or p.is_relative_to(resolved):
            raise OSError(f"local_dir 覆盖自研路径 {protected}: {local_dir!r}")
    return target


def _source_dir(src):
    return _validate_source(src)


def _status(src, tree=None, tag=None, head=None):
    """返回 (code, detail)。code: synced / drift / missing / conflict / failed"""
    sid = src["id"]
    try:
        target = _source_dir(src)
    except OSError as error:
        return "failed", f"路径无效: {error}"
    marker = TXN_DIR / f".{target.name}.sync-recovery.json"
    if marker.exists():
        return "conflict", "存在未完成事务"
    if tag is None or head is None:
        rel = latest_release(src["repo"], timeout=40)
        if rel is None:
            return "failed", "无法检测最新 release tag"
        tag, head = rel
    pinned = (src.get("pinned_sha") or "")[:12]
    stale = head[:12] != pinned
    tag_changed = src.get("pinned_tag") != tag
    if not target.exists() or not any(target.iterdir()):
        return "missing", f"快照缺失；上游 {tag}/{head[:12]}"
    if tree is None:
        tree = index_tree(src["repo"], head, timeout=60)
    if tree is None:
        return "failed", "无法读取上游 tree"
    expected = src.get("snapshot_sha256")
    local = _local_blobs(target)
    fp = _fingerprint(local)
    if not _blobs_match(local, tree):
        return "drift", f"本地内容≠上游 {tag}/{head[:12]}"
    if expected and fp != expected:
        return "drift", f"快照指纹与台账不符（pin {pinned}）"
    if stale or tag_changed:
        return "drift", f"上游有新 release {tag}/{head[:12]}（本地 pin {src.get('pinned_tag')}/{pinned}）"
    return "synced", f"{tag}/{head[:12]} 逐字一致"


def _do_check(sources):
    failed = False
    for src in sources:
        code, detail = _status(src)
        print(f"[check] {src['id']}: {detail}")
        if code != "synced":
            failed = True
    return 1 if failed else 0


def _fetch_blob(repo, blob_sha, timeout=90):
    """按 tree 给的 blob SHA 精确取内容：gh api git/blobs（走已登录 gh，稳定）。
    返回 bytes 或 None。SHA 由调用方用 _git_blob_sha 复核。"""
    for attempt in range(RETRIES):
        try:
            result = run([GH, "api", f"repos/{repo}/git/blobs/{blob_sha}"],
                         timeout=timeout, env=gh_env())
            if result.returncode == 0 and result.stdout.strip():
                info = json.loads(result.stdout)
                if (isinstance(info, dict) and info.get("encoding") == "base64"
                        and isinstance(info.get("content"), str)):
                    return base64.b64decode(info["content"])
        except (subprocess.SubprocessError, OSError, json.JSONDecodeError, ValueError):
            pass
        if attempt < RETRIES - 1:
            time.sleep(RETRY_SLEEP)
    return None


def _prune_extras(target, keep):
    """原地删除工作树中不属于保留集的内容（含 .git 与无用顶层目录）。
    先删文件，再自底向上删空目录，最后兜底清 .git。"""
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
        _force_rmtree(git)
        print(f"    裁剪本地 .git（{freed/1e6:.1f}MB）")
        removed += 1
    return removed


def _sync_inplace(src, tree, head):
    """③ 同步：按保留集逐文件下载 + SHA 校验 + 原地写入；返回 (channel, plan)。
    plan = (need_n, cached_n)，need_n 为需下载数，cached_n 为本地已一致跳过数。"""
    target = _source_dir(src)
    keep = _tree_blobs(tree)
    local = _local_blobs(target)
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
        if marker.exists():
            print(f"  [{sid}] 存在未完成事务，先跳过（需人工核查 {marker}）")
            failed = True
            continue
        rel = latest_release(src["repo"])
        if rel is None:
            print(f"  [{sid}] 无法检测最新 release tag")
            failed = True
            continue
        tag, head = rel
        tree = index_tree(src["repo"], head)
        if tree is None:
            print(f"  [{sid}] ①识别失败：无法读取上游 tree")
            failed = True
            continue
        # ① 识别：tree 已取到（纯元数据，未下载任何文件内容）
        print(f"  [{sid}] ①识别：上游 tree 共 {len(tree)} 个文件（仅元数据，零文件内容下载）")
        # ② 裁剪：内存算出保留集，先打印裁剪量
        keep_n = len(_tree_blobs(tree))
        trim_n = len(tree) - keep_n
        keep_b = sum(n["size"] for r, n in tree.items() if _relevant(r))
        trim_b = sum(n["size"] for r, n in tree.items() if not _relevant(r))
        print(f"  [{sid}] ②裁剪：保留 {keep_n} 个/{keep_b/1e6:.2f}MB，裁掉 {trim_n} 个/{trim_b/1e6:.2f}MB "
              f"（顶层配置+{'/'.join(sorted(KEEP_DIRS))}）")
        code, detail = _status(src, tree=tree, tag=tag, head=head)
        if code == "synced" and not force:
            # 内容已最新：仍需原地清掉残留的 .git / 无用顶层目录（纯本地、零下载）
            pruned = _prune_extras(target, _tree_blobs(tree))
            if pruned:
                _append_synclog([f"{sid}: 纯本地裁剪 {pruned} 项（含残留 .git/无用目录），零下载"])
            print(f"  [{sid}] 本地已逐字一致，无需下载（{detail}）")
            continue
        # ③ 同步：逐文件下载 + 校验 + 原地写入
        TXN_DIR.mkdir(parents=True, exist_ok=True)
        marker = TXN_DIR / f".{target.name}.sync-recovery.json"
        try:
            _atomic_write_bytes(marker, json.dumps({
                "version": 1, "target": target.name, "phase": "syncing",
                "old_pin": src.get("pinned_sha"), "new_pin": head,
            }, ensure_ascii=False).encode())
            channel, (need_n, cached_n) = _sync_inplace(src, tree, head)
            pruned = _prune_extras(target, _tree_blobs(tree))
            new_fp = _snapshot_fingerprint(target)
            if not _blobs_match(_local_blobs(target), tree) or new_fp != _fingerprint(_tree_blobs(tree)):
                raise OSError("同步后逐字校验不符")
            def commit():
                src["pinned_sha"] = head
                src["pinned_tag"] = tag
                src["snapshot_sha256"] = new_fp
                _write_manifest()
            commit()
            _append_synclog([
                f"{sid}: {src.get('pinned_tag') or '?'} → {tag}；head {(src.get('pinned_sha') or '')[:12]} → {head[:12]}；"
                f"快照 {new_fp[:12]}；通道 {channel}；下载 {need_n}/跳过 {cached_n}/裁剪 {pruned}"
            ])
            print(f"  [{sid}] 已同步到 {tag}/{head[:12]}（{channel}；下载 {need_n}、跳过 {cached_n}）")
        except OSError as error:
            print(f"  [{sid}] 同步失败（{error}）；已写入文件均通过 SHA 校验，可重跑幂等修复")
            failed = True
        finally:
            marker.unlink(missing_ok=True)
    return 1 if failed else 0


USAGE = __doc__


def main():
    args = sys.argv[1:]
    if any(a in ("-h", "--help", "/?") for a in args):
        print(USAGE)
        return 0
    check = "--check" in args
    force = "--force" in args
    only = set()
    if "--only" in args:
        idx = args.index("--only")
        if idx + 1 < len(args):
            only.add(args[idx + 1])
    sources = CFG.get("sources", [])
    if check:
        return _do_check(sources)
    return _do_sync(sources, force=force, only=only)


if __name__ == "__main__":
    sys.exit(main())
