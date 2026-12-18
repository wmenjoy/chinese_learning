#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
统一资产包管理（system-v27，只用 Python 3 标准库，3.8 及以上）。

把外部技能、脚手架模板、运维模板和知识约定装进本机或项目，供 /dev-scaffold、
/dev-extract、宿主技能目录使用。核心约定：

  - 标准包：含 pack.yaml + skills/ + templates/scaffold|ops + knowledge/
  - 社区包：无 pack.yaml 时自动发现 skills/*/SKILL.md 或 */SKILL.md
  - 注册表：~/.dev-system/packs.yaml；安装目录 ~/.dev-system/packs/<name>/
  - 硬规则：绝不覆盖任何核心 dev-* 技能

用法：
  packs.py add [<git-url|本地路径>] [--name] [--ref] [--include] [--scope user|project] [--dry-run]
  packs.py list                         # 同时显示当前默认资产包仓库
  packs.py set-default [<url>] [--clear] # 设置/查看默认资产包仓库
  packs.py update [name]
  packs.py sync [--tool ...] [--project] [--copy] [--dry-run]
  packs.py remove <name>
  packs.py init-pack <目标目录> --name <包名> [--from-user-templates]
  packs.py bundle <目标目录> [--name]   # init-pack 的别名；仅用于全新空仓库首次建仓
  packs.py set-local-repo [<path>] [--clear]
  packs.py publish --from <源> --kind <kind> [--name ...] [--commit] [--dry-run]
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

CORE_PREFIX = "dev-"
REGISTRY_NAME = "packs.yaml"
PACKS_DIRNAME = "packs"
TEMPLATES_DIRNAME = "templates"
MANIFEST_NAME = "pack.yaml"

# 默认资产包仓库（system-v26）。解析优先级：
#   命令行显式传入 <url> > 环境变量 DEV_PACKS_DEFAULT_URL > ~/.dev-system/packs.yaml 的 default_repo > DEFAULT_PACK_URL
DEFAULT_PACK_URL = "git@192.168.131.1:develop/components/ai-tools/ai_template.git"
DEFAULT_PACK_NAME = "ai_template"
ENV_DEFAULT_URL = "DEV_PACKS_DEFAULT_URL"


def resolve_default_url(data) -> tuple:
    """返回 (默认地址, 来源说明)。"""
    env = os.environ.get(ENV_DEFAULT_URL, "").strip()
    if env:
        return env, "环境变量 " + ENV_DEFAULT_URL
    reg = str((data or {}).get("default_repo") or "").strip()
    if reg:
        return reg, "注册表 default_repo"
    return DEFAULT_PACK_URL, "内置默认 DEFAULT_PACK_URL"

# 与 install.py 对齐的宿主技能目录（项目级 / 用户级）
SHARED_SKILL_TOOLS = {"codex", "opencode", "pi", "agy", "deepseek", "cursor"}


def now_text() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M") + " 北京时间"


def home_root(home: Optional[str] = None) -> Path:
    return Path(home).expanduser().resolve() if home else Path.home()


def registry_path(home: Optional[str] = None) -> Path:
    return home_root(home) / ".dev-system" / REGISTRY_NAME


def packs_root(home: Optional[str] = None) -> Path:
    return home_root(home) / ".dev-system" / PACKS_DIRNAME


def user_templates_root(home: Optional[str] = None) -> Path:
    return home_root(home) / ".dev-system" / TEMPLATES_DIRNAME


def q(s: Any) -> str:
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def unq(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        out, i, body = [], 1, s[1:-1]
        while i <= len(body):
            c = body[i - 1]
            if c == "\\" and i < len(body):
                out.append(body[i])
                i += 2
                continue
            out.append(c)
            i += 1
        return "".join(out)
    return s


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: List[str], cwd: Optional[Path] = None, check: bool = True,
        timeout: Optional[int] = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, cwd=str(cwd) if cwd else None, check=check,
        capture_output=True, text=True, timeout=timeout,
    )


# ---------- 极简 YAML（本脚本写出的子集） ----------

def parse_simple_yaml(text: str) -> Dict[str, Any]:
    """解析本脚本写出的扁平/一层嵌套 YAML（字符串、列表、简单映射列表）。"""
    data: Dict[str, Any] = {}
    section: Optional[str] = None
    cur: Optional[Dict[str, Any]] = None
    list_key: Optional[str] = None

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        # 缩进层级
        indent = len(line) - len(line.lstrip(" "))
        body = line.strip()

        if indent == 0:
            key, _, val = body.partition(":")
            key, val = key.strip(), val.strip()
            section = None
            cur = None
            list_key = None
            if val == "[]":
                data[key] = []
            elif val == "":
                section = key
                data.setdefault(section, [] if key in ("packs", "skills", "templates", "knowledge",
                                                       "recommended_stacks", "include") else {})
                if key not in ("packs",) and not isinstance(data[key], list):
                    # mapping section like pack top-level fields already handled
                    if key in ("skills", "templates", "knowledge", "recommended_stacks", "include"):
                        data[key] = []
                    else:
                        data[key] = {}
            else:
                data[key] = unq(val) if val.startswith('"') else (True if val == "true" else
                                                                  False if val == "false" else
                                                                  int(val) if val.isdigit() else unq(val))
            continue

        # 新 pack 条目：恰好两空格缩进的 "- key:"
        if section == "packs" and indent == 2 and body.startswith("- "):
            rest = body[2:].strip()
            cur = {}
            list_key = None
            data.setdefault("packs", []).append(cur)
            if ":" in rest and not rest.startswith("{"):
                k, _, v = rest.partition(":")
                cur[k.strip()] = unq(v.strip()) if v.strip() else ""
            continue

        if cur is not None and indent >= 4:
            if body.startswith("- "):
                if list_key:
                    cur.setdefault(list_key, []).append(unq(body[2:].strip()))
                continue
            k, _, v = body.partition(":")
            k, v = k.strip(), v.strip()
            if v == "":
                list_key = k
                cur[k] = []
            elif v == "[]":
                cur[k] = []
                list_key = None
            else:
                # enabled: true/false
                if v in ("true", "false") and k == "enabled":
                    cur[k] = (v == "true")
                else:
                    cur[k] = unq(v) if v.startswith('"') else v
                list_key = None
            continue

        # top-level list section (skills: / templates: under pack.yaml)
        if section in ("skills", "templates", "knowledge", "recommended_stacks", "include") and body.startswith("- "):
            data.setdefault(section, []).append(unq(body[2:].strip()))
            continue

        if section and isinstance(data.get(section), dict) and indent >= 2:
            k, _, v = body.partition(":")
            data[section][k.strip()] = unq(v.strip()) if v.strip().startswith('"') else v.strip()
            continue

    return data


def dump_registry(packs: List[Dict[str, Any]], default_repo: Optional[str] = None, local_repo: Optional[str] = None) -> str:
    lines = [
        "# 本机资产包注册表（system-v26）。由 scripts/packs.py 写入。",
        "# 只记录包名、来源、版本/commit、启用状态与包含内容摘要；不记录凭据。",
        "updated_at: " + q(now_text()),
    ]
    if default_repo:
        lines.append("# default_repo：add 不传地址时使用的默认仓库；可用 set-default 修改。")
        lines.append("default_repo: " + q(default_repo))
    if local_repo:
        lines.append("# local_repo：publish 使用的本地可写工作仓；可用 set-local-repo 修改。")
        lines.append("local_repo: " + q(local_repo))
    lines.append("packs:")
    if not packs:
        lines[-1] = "packs: []"
        return "\n".join(lines) + "\n"
    for p in packs:
        lines.append("  - name: " + q(p.get("name", "")))
        for key in ("source", "ref", "commit", "path", "scope", "installed_at", "enabled"):
            if key not in p:
                continue
            val = p[key]
            if isinstance(val, bool):
                lines.append("    %s: %s" % (key, "true" if val else "false"))
            else:
                lines.append("    %s: %s" % (key, q(val)))
        for list_key in ("skills", "templates", "knowledge", "skipped_core"):
            items = p.get(list_key) or []
            if not items:
                lines.append("    %s: []" % list_key)
            else:
                lines.append("    %s:" % list_key)
                for it in items:
                    lines.append("      - " + q(it))
    return "\n".join(lines) + "\n"


def dump_pack_yaml(meta: Dict[str, Any]) -> str:
    lines = [
        "# 资产包清单（system-v26）。由 packs.py init-pack / bundle 生成。",
        "name: " + q(meta["name"]),
        "version: " + q(meta.get("version", "0.1.0")),
        "description: " + q(meta.get("description", "")),
    ]
    for key in ("skills", "templates", "knowledge", "recommended_stacks"):
        items = meta.get(key) or []
        if not items:
            lines.append("%s: []" % key)
        else:
            lines.append("%s:" % key)
            for it in items:
                lines.append("  - " + q(it))
    return "\n".join(lines) + "\n"


def read_registry(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {"packs": []}
    data = parse_simple_yaml(path.read_text(encoding="utf-8"))
    if not isinstance(data.get("packs"), list):
        data["packs"] = []
    return data


def write_registry(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_registry(data.get("packs") or [], data.get("default_repo"), data.get("local_repo")), encoding="utf-8")


# ---------- 发现与冲突 ----------

def discover_pack(root: Path) -> Dict[str, Any]:
    """解析 pack.yaml 或自动发现技能/模板。"""
    root = root.resolve()
    meta: Dict[str, Any] = {
        "name": root.name,
        "version": "0.0.0",
        "description": "",
        "skills": [],
        "templates": [],
        "knowledge": [],
        "recommended_stacks": [],
        "discovered": False,
    }
    mf = root / MANIFEST_NAME
    if mf.is_file():
        parsed = parse_simple_yaml(mf.read_text(encoding="utf-8"))
        for k in ("name", "version", "description"):
            if parsed.get(k):
                meta[k] = str(parsed[k])
        for k in ("skills", "templates", "knowledge", "recommended_stacks"):
            if isinstance(parsed.get(k), list) and parsed[k]:
                meta[k] = [str(x) for x in parsed[k]]
    else:
        meta["discovered"] = True

    # 始终用磁盘扫描补全（manifest 可作白名单意图；空则全量发现）
    skills = []
    skills_dir = root / "skills"
    if skills_dir.is_dir():
        for d in sorted(skills_dir.iterdir()):
            if d.is_dir() and (d / "SKILL.md").is_file():
                skills.append(d.name)
    else:
        # 社区仓库：顶层 */SKILL.md
        for d in sorted(root.iterdir()):
            if d.is_dir() and (d / "SKILL.md").is_file():
                skills.append(d.name)
    if not meta["skills"]:
        meta["skills"] = skills
    else:
        # 保留清单顺序，但只保留实际存在的
        exist = set(skills)
        meta["skills"] = [s for s in meta["skills"] if s in exist] or skills

    templates = []
    for kind in ("scaffold", "ops"):
        tdir = root / "templates" / kind
        if tdir.is_dir():
            for d in sorted(tdir.iterdir()):
                if d.is_dir():
                    templates.append("%s/%s" % (kind, d.name))
    if not meta["templates"]:
        meta["templates"] = templates

    knowledge = []
    kdir = root / "knowledge"
    if kdir.is_dir():
        for p in sorted(kdir.rglob("*")):
            if p.is_file() and p.suffix in (".md", ".yaml", ".yml"):
                knowledge.append(p.relative_to(kdir).as_posix())
    if not meta["knowledge"]:
        meta["knowledge"] = knowledge

    return meta


def is_core_skill(name: str) -> bool:
    return name.startswith(CORE_PREFIX)


def filter_skills(skills: List[str], include: Optional[List[str]] = None
                  ) -> Tuple[List[str], List[str], List[str]]:
    """返回 (可安装, 跳过的核心冲突, 被 include 过滤掉的)。"""
    skipped_core, filtered, kept = [], [], []
    include_set = set(include) if include else None
    for s in skills:
        if is_core_skill(s):
            skipped_core.append(s)
            continue
        if include_set is not None and s not in include_set:
            filtered.append(s)
            continue
        kept.append(s)
    return kept, skipped_core, filtered


# ---------- git / 本地获取 ----------

def is_git_url(src: str) -> bool:
    if src.startswith(("git@", "ssh://", "git://", "http://", "https://", "file://")):
        return True
    if src.endswith(".git"):
        return True
    return False


def git_rev_parse(repo: Path, rev: str = "HEAD") -> str:
    try:
        r = run(["git", "rev-parse", "--short", rev], cwd=repo, check=True)
        return r.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ""


def fetch_source(src: str, dest: Path, ref: Optional[str], dry_run: bool) -> str:
    """拉取到 dest，返回 commit short hash。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dry_run:
        return "dry-run"

    path = Path(src)
    if path.exists() and path.is_dir() and not is_git_url(src):
        if dest.exists():
            shutil.rmtree(dest)
        # 若是 git 仓库，clone；否则复制
        if (path / ".git").exists():
            run(["git", "clone", "--", str(path.resolve()), str(dest)], check=True)
            if ref:
                run(["git", "checkout", "--force", ref], cwd=dest, check=True)
        else:
            shutil.copytree(path, dest, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"))
        return git_rev_parse(dest) if (dest / ".git").exists() else "local"

    # remote / file:// git
    url = src
    if dest.exists():
        shutil.rmtree(dest)
    cmd = ["git", "clone"]
    if ref:
        cmd += ["--branch", ref]
    cmd += ["--", url, str(dest)]
    run(cmd, check=True)
    return git_rev_parse(dest)


def skill_dir_for_tool(tool: str, scope: str, project: Path, home: Path) -> Path:
    P = scope == "project"
    if tool in SHARED_SKILL_TOOLS:
        return (project / ".agents" / "skills") if P else home / ".agents" / "skills"
    if tool == "claude":
        return (project / ".claude" / "skills") if P else home / ".claude" / "skills"
    if tool == "qoder":
        return (project / ".qoder" / "skills") if P else home / ".qoder" / "skills"
    if tool == "qoder-cn":
        return (project / ".qoder" / "skills") if P else home / ".qoder-cn" / "skills"
    raise ValueError("未知工具：%s" % tool)


def link_or_copy(src: Path, dest: Path, copy: bool, dry_run: bool) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dry_run:
        return "dry-run"
    if dest.exists() or dest.is_symlink():
        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        else:
            shutil.rmtree(dest)
    if copy:
        if src.is_dir():
            shutil.copytree(src, dest)
        else:
            shutil.copy2(src, dest)
        return "copy"
    try:
        os.symlink(src, dest, target_is_directory=src.is_dir())
        return "link"
    except OSError:
        if src.is_dir():
            shutil.copytree(src, dest)
        else:
            shutil.copy2(src, dest)
        return "copy-fallback"


# ---------- 子命令 ----------

def cmd_add(args: argparse.Namespace) -> int:
    home = home_root(args.home)
    reg_path = registry_path(home)
    data = read_registry(reg_path)
    src = args.source
    from_default = False
    default_origin = ""
    if not src:
        src, default_origin = resolve_default_url(data)
        from_default = True
        print("未指定地址，使用默认资产包仓库（%s）：%s" % (default_origin, src))
    name = args.name
    include = [x.strip() for x in (args.include or "").split(",") if x.strip()] or None

    # 预览发现（本地路径可直接读；远程 dry-run 只能提示）
    tmp_preview = None
    if Path(src).exists() and Path(src).is_dir() and not is_git_url(src):
        meta = discover_pack(Path(src))
    elif args.dry_run and is_git_url(src):
        print("dry-run: 来源地址：%s" % src)
        print("dry-run: 将从 %s 克隆到 ~/.dev-system/packs/<name>/ 并解析 pack.yaml / 自动发现" % src)
        print("dry-run: 核心 dev-* 技能若存在将跳过并告警")
        return 0
    else:
        # 先装到临时名再改
        meta = None

    if from_default and not name and meta is None:
        name = DEFAULT_PACK_NAME if src == DEFAULT_PACK_URL else None
    tentative = name or (meta["name"] if meta else Path(src.rstrip("/").split("/")[-1]).stem.replace(".git", ""))
    tentative = re.sub(r"[^a-zA-Z0-9._-]+", "-", tentative).strip("-") or "pack"
    dest = packs_root(home) / tentative

    if args.dry_run and meta:
        kept, skipped, _ = filter_skills(meta["skills"], include)
        print("dry-run: 包名=%s 技能=%s 模板=%s 将跳过核心=%s" % (
            tentative, kept, meta["templates"], skipped))
        return 0

    try:
        commit = fetch_source(src, dest, args.ref, dry_run=False)
    except (subprocess.CalledProcessError, OSError) as e:
        print("拉取失败：%s" % e, file=sys.stderr)
        if isinstance(e, subprocess.CalledProcessError) and e.stderr:
            print(e.stderr, file=sys.stderr)
        return 2

    meta = discover_pack(dest)
    if name:
        meta["name"] = name
        # 若目录名与最终名不同，重命名
        final = packs_root(home) / meta["name"]
        if final != dest:
            if final.exists():
                shutil.rmtree(final)
            dest.rename(final)
            dest = final
    else:
        # 用 meta.name 对齐目录
        final = packs_root(home) / meta["name"]
        if final != dest:
            if final.exists():
                shutil.rmtree(final)
            dest.rename(final)
            dest = final

    kept, skipped_core, _ = filter_skills(meta["skills"], include)
    if skipped_core:
        print("警告：跳过核心技能（禁止覆盖）: %s" % ", ".join(skipped_core))

    # 写回精简 pack.yaml（若原本没有）
    if meta.get("discovered") and not (dest / MANIFEST_NAME).is_file():
        (dest / MANIFEST_NAME).write_text(dump_pack_yaml({
            "name": meta["name"], "version": meta["version"],
            "description": meta.get("description") or "自动发现的资产包",
            "skills": kept, "templates": meta["templates"],
            "knowledge": meta["knowledge"],
            "recommended_stacks": meta.get("recommended_stacks") or [],
        }), encoding="utf-8")

    entry = {
        "name": meta["name"],
        "source": src,
        "ref": args.ref or "",
        "commit": commit,
        "path": str(dest),
        "scope": args.scope,
        "installed_at": now_text(),
        "enabled": True,
        "skills": kept,
        "templates": meta["templates"],
        "knowledge": meta["knowledge"],
        "skipped_core": skipped_core,
    }
    packs = [p for p in data.get("packs") or [] if p.get("name") != meta["name"]]
    packs.append(entry)
    data["packs"] = packs
    write_registry(reg_path, data)
    print("已安装资产包 %s（commit=%s，技能 %d，模板 %d，跳过核心 %d）" % (
        meta["name"], commit, len(kept), len(meta["templates"]), len(skipped_core)))
    print("下一步：packs.py sync --tool <宿主> 同步到技能目录；或 /dev-scaffold 使用模板。")
    return 0


def cmd_set_default(args: argparse.Namespace) -> int:
    reg_path = registry_path(args.home)
    data = read_registry(reg_path)
    if args.clear:
        data.pop("default_repo", None)
        write_registry(reg_path, data)
        print("已清除注册表中的 default_repo。")
    elif args.url:
        data["default_repo"] = args.url.strip()
        write_registry(reg_path, data)
        print("已把默认资产包仓库写入 %s：%s" % (reg_path, args.url.strip()))
    durl, dorigin = resolve_default_url(read_registry(reg_path))
    print("当前默认资产包仓库（%s）：%s" % (dorigin, durl))
    if os.environ.get(ENV_DEFAULT_URL):
        print("注意：环境变量 %s 的优先级高于注册表 default_repo。" % ENV_DEFAULT_URL)
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    data = read_registry(registry_path(args.home))
    packs = data.get("packs") or []
    durl, dorigin = resolve_default_url(data)
    lrepo, lorigin = resolve_local_repo(home_root(args.home), data)
    if args.json:
        print(json.dumps({"default_repo": durl, "default_repo_origin": dorigin, "local_repo": str(lrepo), "local_repo_origin": lorigin, "packs": packs}, ensure_ascii=False, indent=2))
        return 0
    print("默认资产包仓库（%s）：%s" % (dorigin, durl))
    print("默认本地工作仓（%s）：%s" % (lorigin, lrepo))
    if not packs:
        print("尚未安装资产包。用 packs.py add 添加（不传地址时使用上面的默认仓库）。")
        return 0
    for p in packs:
        print("- %s  enabled=%s  commit=%s  skills=%d  templates=%d  source=%s" % (
            p.get("name"), p.get("enabled"), p.get("commit"),
            len(p.get("skills") or []), len(p.get("templates") or []),
            p.get("source")))
        if p.get("skipped_core"):
            print("    跳过核心: %s" % ", ".join(p["skipped_core"]))
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    home = home_root(args.home)
    data = read_registry(registry_path(home))
    packs = data.get("packs") or []
    targets = packs
    if args.name:
        targets = [p for p in packs if p.get("name") == args.name]
        if not targets:
            print("未找到资产包：%s" % args.name, file=sys.stderr)
            return 1
    rc = 0
    for p in targets:
        path = Path(p.get("path") or packs_root(home) / p["name"])
        src = p.get("source") or ""
        if not path.is_dir():
            print("跳过 %s：目录不存在" % p.get("name"), file=sys.stderr)
            rc = 1
            continue
        if not (path / ".git").exists():
            print("跳过 %s：非 git 来源（本地复制），请重新 add" % p.get("name"))
            continue
        old = p.get("commit") or git_rev_parse(path)
        try:
            if p.get("ref"):
                run(["git", "fetch", "--", "origin", p["ref"]], cwd=path, check=True)
                run(["git", "checkout", "--force", p["ref"]], cwd=path, check=True)
                run(["git", "pull", "--ff-only"], cwd=path, check=False)
            else:
                r = run(["git", "pull", "--ff-only"], cwd=path, check=False)
                if r.returncode != 0:
                    print("更新 %s 失败（非快进？）：%s" % (p.get("name"), r.stderr.strip()), file=sys.stderr)
                    rc = 1
                    continue
        except (subprocess.CalledProcessError, FileNotFoundError) as e:
            print("更新失败 %s：%s" % (p.get("name"), e), file=sys.stderr)
            rc = 1
            continue
        new = git_rev_parse(path)
        meta = discover_pack(path)
        kept, skipped_core, _ = filter_skills(meta["skills"])
        if skipped_core:
            print("警告：%s 跳过核心技能: %s" % (p.get("name"), ", ".join(skipped_core)))
        p["commit"] = new
        p["skills"] = kept
        p["templates"] = meta["templates"]
        p["knowledge"] = meta["knowledge"]
        p["skipped_core"] = skipped_core
        print("已更新 %s：%s → %s（技能 %d，模板 %d）" % (
            p.get("name"), old, new, len(kept), len(meta["templates"])))
    write_registry(registry_path(home), data)
    return rc


def cmd_sync(args: argparse.Namespace) -> int:
    home = home_root(args.home)
    project = Path(args.project).resolve() if args.project else Path.cwd()
    data = read_registry(registry_path(home))
    packs = [p for p in (data.get("packs") or []) if p.get("enabled", True)]
    tools = []
    for t in (args.tool or []):
        tools += [x.strip() for x in t.split(",") if x.strip()]
    if not tools:
        tools = ["claude"]

    # 同步模板索引到 ~/.dev-system/templates/
    troot = user_templates_root(home)
    actions = []
    for p in packs:
        proot = Path(p.get("path") or packs_root(home) / p["name"])
        if not proot.is_dir():
            continue
        # templates
        for rel in p.get("templates") or []:
            src = proot / "templates" / rel
            if not src.is_dir():
                continue
            dest = troot / "packs" / p["name"] / rel
            # 也在统一索引下留一层 packs/<name>/...；scaffold 技能会查 packs 目录
            kind = "link-template"
            if not args.dry_run:
                kind = link_or_copy(src, dest, copy=args.copy, dry_run=False)
            actions.append(("template", p["name"], rel, kind))
        # skills -> host dirs
        for tool in tools:
            try:
                sdir = skill_dir_for_tool(tool, "project" if args.project else "user", project, home)
            except ValueError as e:
                print(str(e), file=sys.stderr)
                continue
            # 无 project 时用 user 范围
            if not args.project:
                sdir = skill_dir_for_tool(tool, "user", project, home)
            for sk in p.get("skills") or []:
                if is_core_skill(sk):
                    print("警告：拒绝同步核心技能 %s" % sk)
                    continue
                src = proot / "skills" / sk
                if not (src / "SKILL.md").is_file():
                    # 社区顶层布局
                    alt = proot / sk
                    src = alt if (alt / "SKILL.md").is_file() else src
                if not (src / "SKILL.md").is_file():
                    continue
                dest = sdir / sk
                if dest.exists() and is_core_skill(sk):
                    continue
                # 若目标已是核心体系技能目录中的 dev-*，上面已拦；同名非核心则覆盖链接
                kind = "dry-run"
                if not args.dry_run:
                    kind = link_or_copy(src, dest, copy=args.copy, dry_run=False)
                actions.append(("skill", tool, sk, kind))

    if not actions:
        print("没有可同步的内容（检查 packs.yaml 是否有启用的包）。")
        return 0
    for a in actions:
        print("%s  %s  %s  (%s)" % a)
    print("共 %d 项%s" % (len(actions), "（dry-run）" if args.dry_run else ""))
    return 0


def cmd_remove(args: argparse.Namespace) -> int:
    home = home_root(args.home)
    reg_path = registry_path(home)
    data = read_registry(reg_path)
    name = args.name
    packs = data.get("packs") or []
    target = next((p for p in packs if p.get("name") == name), None)
    if not target:
        print("未找到资产包：%s" % name, file=sys.stderr)
        return 1
    # 清理模板索引链接
    tdir = user_templates_root(home) / "packs" / name
    if tdir.exists():
        shutil.rmtree(tdir)
    # 不自动删除各宿主技能链接（避免误删用户自建）；提示用户可再 sync 或手动删
    path = Path(target.get("path") or packs_root(home) / name)
    if path.exists():
        shutil.rmtree(path)
    data["packs"] = [p for p in packs if p.get("name") != name]
    write_registry(reg_path, data)
    print("已移除资产包 %s 及其本地目录与模板索引。宿主技能目录中的链接如需清理请手动删除或重新 sync。" % name)
    return 0


def collect_user_templates(home: Path) -> Dict[str, List[Path]]:
    root = user_templates_root(home)
    out = {"scaffold": [], "ops": [], "knowledge": []}
    for kind in ("scaffold", "ops"):
        d = root / kind
        if d.is_dir():
            out[kind] = [p for p in sorted(d.iterdir()) if p.is_dir()]
    k = root / "knowledge"
    if k.is_dir():
        out["knowledge"] = [p for p in sorted(k.rglob("*")) if p.is_file()]
    return out


def cmd_init_pack(args: argparse.Namespace) -> int:
    home = home_root(args.home)
    dest = Path(args.target).expanduser().resolve()
    name = args.name
    if dest.exists() and any(dest.iterdir()) and not args.force:
        # 允许空目录；非空需 --force
        print("目标目录非空：%s（加 --force 覆盖生成结构）" % dest, file=sys.stderr)
        return 1
    dest.mkdir(parents=True, exist_ok=True)

    skills: List[str] = []
    templates: List[str] = []
    knowledge: List[str] = []

    if args.from_user_templates:
        collected = collect_user_templates(home)
        for kind in ("scaffold", "ops"):
            for src in collected[kind]:
                rel = "%s/%s" % (kind, src.name)
                target = dest / "templates" / kind / src.name
                if target.exists():
                    shutil.rmtree(target)
                shutil.copytree(src, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                templates.append(rel)
        for src in collected["knowledge"]:
            rel = src.relative_to(user_templates_root(home) / "knowledge").as_posix()
            target = dest / "knowledge" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
            knowledge.append(rel)

    # 可选：从 --skills-dir 复制
    if getattr(args, "skills_dir", None):
        sd = Path(args.skills_dir).expanduser().resolve()
        if sd.is_dir():
            for d in sorted(sd.iterdir()):
                if d.is_dir() and (d / "SKILL.md").is_file():
                    if is_core_skill(d.name):
                        print("警告：跳过核心技能，不打进资产包：%s" % d.name)
                        continue
                    t = dest / "skills" / d.name
                    if t.exists():
                        shutil.rmtree(t)
                    shutil.copytree(d, t, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                    skills.append(d.name)

    # 扫描目标里已有内容
    meta = discover_pack(dest)
    skills = skills or meta["skills"]
    templates = templates or meta["templates"]
    knowledge = knowledge or meta["knowledge"]
    # 过滤核心
    skills, skipped, _ = filter_skills(skills)
    if skipped:
        for s in skipped:
            p = dest / "skills" / s
            if p.exists():
                shutil.rmtree(p)
        print("警告：已从资产包中移除核心技能目录：%s" % ", ".join(skipped))

    pack_meta = {
        "name": name,
        "version": args.version or "0.1.0",
        "description": args.description or ("从用户模板打包的资产包 %s" % name),
        "skills": skills,
        "templates": templates,
        "knowledge": knowledge,
        "recommended_stacks": [t.split("/", 1)[-1] for t in templates if t.startswith("scaffold/")],
    }
    (dest / MANIFEST_NAME).write_text(dump_pack_yaml(pack_meta), encoding="utf-8")
    readme = dest / "README.md"
    if not readme.exists() or args.force:
        readme.write_text(
            "# %s\n\n%s\n\n## 使用\n\n"
            "```bash\n"
            "python3 /path/to/system/scripts/packs.py add <本仓库 git-url>\n"
            "python3 /path/to/system/scripts/packs.py sync --tool claude\n"
            "```\n\n"
            "或在对话中调用 `/dev-packs add <git-url>`。\n" % (name, pack_meta["description"]),
            encoding="utf-8",
        )
    print("已生成资产包：%s" % dest)
    print("  pack.yaml / README.md 已写入；技能 %d，模板 %d，知识 %d" % (
        len(skills), len(templates), len(knowledge)))
    push_url, push_origin = resolve_default_url(read_registry(registry_path(home)))
    print("说明：init-pack / bundle 仅用于全新空仓库首次建仓。向已有资产包仓库增量追加或更新模板，请使用 packs.py publish。")
    print("下一步（仅全新空仓）：在该目录 git init && git add . && git commit，然后推送到资产包仓库，例如：")
    print("  git remote add origin %s && git push -u origin main   （推送目标示例，来源：%s）" % (push_url, push_origin))
    print("  若该仓库是别人的资产包，请改成你自己的仓库地址。")
    print("其他机器：packs.py add（不传地址即用默认仓库）或 packs.py add <git-url>，再 packs.py sync")
    return 0



# ======================================================================
# system-v27：本地工作仓、增量发布（publish）、set-local-repo
# 规范见 harness/pack-conventions.md
# ======================================================================

PUBLISH_KINDS = ("scaffold", "ops", "knowledge", "skill")
TEMPLATE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
VAR_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_.-]*)\s*\}\}")
LOCAL_REPO_DIRNAME = "pack-repos"
ENV_LOCAL_REPO = "DEV_PACKS_LOCAL_REPO"
SECRET_HINTS = (
    re.compile(r"(?i)(api[_-]?key|secret[_-]?key|access[_-]?token|password)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{12,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b(?:10|192\.168)\.\d{1,3}\.\d{1,3}\.\d{1,3}\b"),
    re.compile(r"\b172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}\b"),
)


def resolve_local_repo(home: Path, data: Dict[str, Any], explicit: Optional[str] = None) -> Tuple[Path, str]:
    """--repo > DEV_PACKS_LOCAL_REPO > 注册表 local_repo > 默认 ~/.dev-system/pack-repos/ai_template/"""
    if explicit:
        return Path(explicit).expanduser().resolve(), "--repo 参数"
    env = os.environ.get(ENV_LOCAL_REPO, "").strip()
    if env:
        return Path(env).expanduser().resolve(), "环境变量 " + ENV_LOCAL_REPO
    reg = str((data or {}).get("local_repo") or "").strip()
    if reg:
        return Path(reg).expanduser().resolve(), "注册表 local_repo"
    return home_root(home) / ".dev-system" / LOCAL_REPO_DIRNAME / DEFAULT_PACK_NAME, "默认路径"


def _git(repo: Path, *args: str, check: bool = False) -> subprocess.CompletedProcess:
    return run(["git", "-C", str(repo)] + list(args), check=check)


def _is_git_repo(path: Path) -> bool:
    if not path.is_dir():
        return False
    r = _git(path, "rev-parse", "--is-inside-work-tree")
    return r.returncode == 0 and r.stdout.strip() == "true"


def _origin_url(path: Path) -> str:
    r = _git(path, "remote", "get-url", "origin")
    return r.stdout.strip() if r.returncode == 0 else ""


def _is_dirty(path: Path) -> bool:
    r = _git(path, "status", "--porcelain")
    return bool(r.stdout.strip())


def _current_branch(path: Path) -> str:
    r = _git(path, "rev-parse", "--abbrev-ref", "HEAD")
    return r.stdout.strip() if r.returncode == 0 else ""


def valid_asset_name(name: str) -> bool:
    return bool(name) and bool(TEMPLATE_NAME_RE.match(name))


def scan_variables(root: Path) -> List[str]:
    found: List[str] = []
    files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file())
    for p in files:
        if p.name == "template.yaml":
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for m in VAR_RE.finditer(text):
            if m.group(1) not in found:
                found.append(m.group(1))
    return found


def secret_warnings(root: Path) -> List[str]:
    hits: List[str] = []
    files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file())
    for p in files:
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for pat in SECRET_HINTS:
            if pat.search(text):
                hits.append(p.name)
                break
    return hits


def dump_template_yaml(name: str, kind: str, stack: str, description: str, variables: List[str]) -> str:
    lines = [
        "# 模板元数据（system-v27）。本地模板库与资产包仓库使用同一格式，见 harness/pack-conventions.md。",
        "name: " + q(name),
        "kind: " + q(kind),
        "stack: " + q(stack or name),
        'version: "0.1.0"',
        "description: " + q(description or ""),
    ]
    if variables:
        lines.append("variables:")
        for v in variables:
            lines.append("  - name: " + q(v))
            lines.append('    description: ""')
            lines.append('    default: ""')
            lines.append("    required: true")
    else:
        lines.append("variables: []")
    lines.append("updated_at: " + q(datetime.date.today().isoformat()))
    return "\n".join(lines) + "\n"


def merge_pack_manifest(repo: Path, kind: str, name: str, rel_entry: str, dry_run: bool) -> str:
    """增量合并 pack.yaml：保留已有字段与条目，只去重追加。返回说明。"""
    mf = repo / MANIFEST_NAME
    if mf.is_file():
        parsed = parse_simple_yaml(mf.read_text(encoding="utf-8"))
        meta = {
            "name": str(parsed.get("name") or repo.name),
            "version": str(parsed.get("version") or "0.1.0"),
            "description": str(parsed.get("description") or ""),
        }
        for k in ("skills", "templates", "knowledge", "recommended_stacks"):
            meta[k] = [str(x) for x in (parsed.get(k) or [])] if isinstance(parsed.get(k), list) else []
        action = "合并"
    else:
        meta = {"name": repo.name, "version": "0.1.0", "description": "资产包 %s" % repo.name,
                "skills": [], "templates": [], "knowledge": [], "recommended_stacks": []}
        action = "新建"
    key = {"scaffold": "templates", "ops": "templates", "knowledge": "knowledge", "skill": "skills"}[kind]
    if rel_entry not in meta[key]:
        meta[key].append(rel_entry)
    if kind == "scaffold":
        stack = name
        if stack not in meta["recommended_stacks"]:
            meta["recommended_stacks"].append(stack)
    if not dry_run:
        mf.write_text(dump_pack_yaml(meta), encoding="utf-8")
    return "%s pack.yaml：%s 追加 %s" % (action, key, rel_entry)


def _copy_replace(src: Path, dest: Path) -> None:
    if dest.exists() or dest.is_symlink():
        if dest.is_dir() and not dest.is_symlink():
            shutil.rmtree(dest)
        else:
            dest.unlink()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"))
    else:
        shutil.copy2(src, dest)


def _collect_publish_items(args, home: Path) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """返回 (条目列表, 错误)。条目：kind, name, src(Path)"""
    items: List[Dict[str, Any]] = []
    if args.from_user_templates:
        root = user_templates_root(home)
        for kind in ("scaffold", "ops"):
            if args.kind and args.kind != kind:
                continue
            d = root / kind
            if d.is_dir():
                for p in sorted(d.iterdir()):
                    if p.is_dir() and (not args.name or p.name == args.name):
                        items.append({"kind": kind, "name": p.name, "src": p})
        if not args.kind or args.kind == "knowledge":
            k = root / "knowledge"
            if k.is_dir():
                for p in sorted(k.rglob("*.md")):
                    nm = p.stem
                    if not args.name or nm == args.name:
                        items.append({"kind": "knowledge", "name": nm, "src": p})
        if not items:
            return [], "用户模板库中没有匹配的模板：%s" % root
        return items, None
    if not args.from_path:
        return [], "需要 --from <源目录或文件>，或 --from-user-templates"
    src = Path(args.from_path).expanduser().resolve()
    if not src.exists():
        return [], "源不存在：%s" % src
    kind = args.kind
    if not kind:
        return [], "需要 --kind scaffold|ops|knowledge|skill"
    name = args.name or (src.stem if src.is_file() else src.name)
    items.append({"kind": kind, "name": name, "src": src})
    return items, None


def _target_for(repo: Path, kind: str, name: str) -> Tuple[Path, str]:
    if kind in ("scaffold", "ops"):
        return repo / "templates" / kind / name, "%s/%s" % (kind, name)
    if kind == "knowledge":
        return repo / "knowledge" / (name + ".md"), name + ".md"
    return repo / "skills" / name, name


def _msg_for(kind: str, name: str, updated: bool) -> str:
    verb = "update" if updated else "add"
    if kind in ("scaffold", "ops"):
        return "feat(template): %s %s/%s" % (verb, kind, name)
    if kind == "skill":
        return "feat(skill): %s %s" % (verb, name)
    return "docs(knowledge): %s %s" % (verb, name)


def cmd_publish(args: argparse.Namespace) -> int:
    home = home_root(args.home)
    data = read_registry(registry_path(home))
    dry = bool(args.dry_run)
    if args.push and not args.commit:
        print("错误：--push 只能与 --commit 一起使用。", file=sys.stderr)
        return 2
    if args.push and getattr(args, "local_only", False):
        print("错误：--local-only 与 --push 不能同时使用。", file=sys.stderr)
        return 2

    items, err = _collect_publish_items(args, home)
    if err:
        print("错误：%s" % err, file=sys.stderr)
        return 2

    # 1. 名称与核心技能校验
    for it in items:
        if not valid_asset_name(it["name"]):
            print("错误：名称不符合规范（短 kebab-case，^[a-z0-9][a-z0-9-]*$，不允许空格、中文）：%r" % it["name"], file=sys.stderr)
            return 2
        if it["kind"] == "skill" and is_core_skill(it["name"]):
            print("错误：拒绝发布核心技能 %s（核心 dev-* 不进入资产包）" % it["name"], file=sys.stderr)
            return 2
        if it["kind"] == "skill" and not (it["src"] / "SKILL.md").is_file():
            print("错误：技能源目录缺少 SKILL.md：%s" % it["src"], file=sys.stderr)
            return 2
        if it["kind"] in ("scaffold", "ops") and not it["src"].is_dir():
            print("错误：%s 模板源必须是目录：%s" % (it["kind"], it["src"]), file=sys.stderr)
            return 2
        if it["kind"] == "knowledge" and not it["src"].is_file():
            print("错误：knowledge 源必须是文件：%s" % it["src"], file=sys.stderr)
            return 2

    # 2. 解析本地工作仓并准备
    repo, repo_origin = resolve_local_repo(home, data, args.repo)
    remote_arg = (args.remote or "").strip()
    local_only = bool(getattr(args, "local_only", False))
    default_url, default_src = resolve_default_url(data)
    remote_url = remote_arg or default_url
    remote_src = "--remote 参数" if remote_arg else default_src
    print("本地工作仓（%s）：%s" % (repo_origin, repo))
    print("默认远端（%s）：%s%s" % (remote_src, remote_url, "（--local-only：不绑定、不推送远端）" if local_only else ""))
    planned: List[str] = []
    has_remote = False
    bound_now = False
    if not repo.exists() and local_only:
        print("错误：--local-only 需要一个已存在的本地 git 工作仓，但 %s 不存在。去掉 --local-only 可从默认远端克隆：git clone %s %s" % (repo, remote_url, repo), file=sys.stderr)
        return 3
    if not repo.exists():
        remote = remote_url
        planned.append("git clone %s %s" % (remote, repo))
        if dry:
            print("dry-run: 工作仓不存在，将克隆远端（不执行、不联网）：%s" % remote)
            has_remote = True
        else:
            repo.parent.mkdir(parents=True, exist_ok=True)
            r = run(["git", "clone", "--", remote, str(repo)], check=False)
            if r.returncode != 0:
                print("错误：克隆失败（不会执行 git init）：%s" % (r.stderr or "").strip(), file=sys.stderr)
                return 3
            print("已克隆远端到本地工作仓（场景 A）。")
            has_remote = bool(_origin_url(repo)) or True
    elif not _is_git_repo(repo):
        if any(repo.iterdir()):
            print("错误：%s 已存在但不是 git 仓库。为避免误操作已停止；请确认路径，或用 init-pack 处理全新空目录。" % repo, file=sys.stderr)
            return 3
        print("错误：%s 是空目录且不是 git 仓库。publish 不会执行 git init；全新空仓首次建仓请先用 init-pack 并 git init，或指定 --remote 让其克隆。" % repo, file=sys.stderr)
        return 3
    else:
        origin = _origin_url(repo)
        has_remote = bool(origin)
        if has_remote:
            if _is_dirty(repo):
                print("错误：本地工作仓有未提交改动，已安全中止。请先提交或处理这些改动后再发布：", file=sys.stderr)
                print(_git(repo, "status", "--short").stdout, file=sys.stderr)
                return 4
            planned.append("git pull --ff-only")
            if dry:
                print("dry-run: 将在干净的工作仓执行 git pull --ff-only（不执行、不联网）")
            else:
                r = _git(repo, "pull", "--ff-only")
                if r.returncode != 0:
                    print("错误：git pull --ff-only 失败，已停止：%s" % (r.stderr or "").strip(), file=sys.stderr)
                    return 4
                print("已同步远端（git pull --ff-only）。")
        elif local_only:
            print("本地工作仓没有 origin；已指定 --local-only，保持纯本地仓，直接增量写入并在本地当前分支提交。")
        else:
            # 已存在的本地仓没有 origin：自动关联默认远端（纯本地 git config，不联网、不 pull）
            planned.append("git remote add origin %s" % remote_url)
            if dry:
                print("dry-run: 将自动关联默认远端 origin: %s（纯本地 git config，不执行、不联网）" % remote_url)
            else:
                r = _git(repo, "remote", "add", "origin", remote_url)
                if r.returncode != 0:
                    print("错误：自动关联默认远端失败：%s" % (r.stderr or "").strip(), file=sys.stderr)
                    return 3
                print("已自动关联默认远端 origin: %s（纯本地配置，未联网、未推送）" % remote_url)
            has_remote = True
            bound_now = True

    # 3. 同名冲突预检（全部通过才写入）
    for it in items:
        target, _ = _target_for(repo, it["kind"], it["name"])
        it["exists"] = target.exists()
        if it["exists"] and not args.update:
            print("错误：目标仓库已有同名 %s：%s。默认不覆盖；更新请加 --update，或换一个 --name。" % (it["kind"], target), file=sys.stderr)
            return 5

    results = []
    for it in items:
        kind, name, src = it["kind"], it["name"], it["src"]
        target, rel_entry = _target_for(repo, kind, name)
        warns = secret_warnings(src)
        if warns:
            print("警告：%s 中疑似含密钥、内网 IP 等敏感内容，请确认已脱敏：%s" % (name, ", ".join(sorted(set(warns))[:5])))
        gen_meta = False
        if dry:
            planned.append("写入 %s" % target)
        else:
            _copy_replace(src, target)
            if kind in ("scaffold", "ops") and not (target / "template.yaml").is_file():
                variables = scan_variables(target)
                stack = args.stack or name
                (target / "template.yaml").write_text(
                    dump_template_yaml(name, kind, stack, args.description or "", variables), encoding="utf-8")
                gen_meta = True
            elif kind in ("scaffold", "ops"):
                gen_meta = False
        note = merge_pack_manifest(repo, kind, name, rel_entry, dry)
        results.append({"kind": kind, "name": name, "updated": bool(it["exists"]), "target": str(target),
                        "template_yaml_generated": gen_meta, "manifest": note})
        print("%s %s/%s → %s%s" % ("将更新" if it["exists"] and dry else ("更新" if it["exists"] else ("将新增" if dry else "新增")),
                                   kind, name, target, "（已生成 template.yaml）" if gen_meta else ""))
        print("  " + note)

    # 6. 提交与推送
    commit_msgs = [_msg_for(r["kind"], r["name"], r["updated"]) for r in results]
    committed = False
    branch_used = ""
    if args.commit:
        if len(commit_msgs) == 1:
            message = commit_msgs[0]
        else:
            message = "feat(template): publish %d assets" % len(commit_msgs)
        first = results[0]
        if args.branch:
            branch = args.branch
        elif has_remote and not args.direct:
            branch = "tpl/%s-%s" % ("update" if first["updated"] else "add", first["name"])
        else:
            branch = ""
        if dry:
            planned.append("git checkout -b %s" % branch if branch else "在当前分支提交")
            planned.append("git commit -m %r" % message)
        else:
            if branch:
                exists = _git(repo, "rev-parse", "--verify", "--quiet", "refs/heads/" + branch).returncode == 0
                r = _git(repo, "checkout", branch) if exists else _git(repo, "checkout", "-b", branch)
                if r.returncode != 0:
                    print("错误：切换分支失败：%s" % (r.stderr or "").strip(), file=sys.stderr)
                    return 6
            branch_used = _current_branch(repo)
            paths = [MANIFEST_NAME]
            for rr in results:
                tp = Path(rr["target"])
                paths.append(tp.relative_to(repo).as_posix())
            _git(repo, "add", "-A", "--", *paths)
            c = _git(repo, "commit", "-m", message)
            if c.returncode != 0:
                if len(commit_msgs) > 1:
                    body = "\n".join("- " + m for m in commit_msgs)
                    c = _git(repo, "commit", "-m", message, "-m", body)
                if c.returncode != 0:
                    print("提交失败：%s" % ((c.stderr or "") + (c.stdout or "")).strip(), file=sys.stderr)
                    return 6
            committed = True
            print("已本地提交：%s（分支 %s）" % (message, branch_used or "当前分支"))
    else:
        print("未提交（未传 --commit）。")

    if not dry and _is_git_repo(repo):
        print("--- git status ---")
        print(_git(repo, "status", "--short", "--branch").stdout.rstrip())
        st = _git(repo, "show", "--stat", "--oneline", "HEAD") if committed else _git(repo, "diff", "--stat")
        if st.stdout.strip():
            print("--- 变更摘要 ---")
            print(st.stdout.rstrip())

    if args.push and committed and not dry:
        br = branch_used or _current_branch(repo)
        if local_only or not has_remote:
            print("错误：%s，无法推送。去掉 --local-only 重新发布以自动关联默认远端 origin: %s" % ("已指定 --local-only（纯本地）" if local_only else "本地仓没有 origin", remote_url), file=sys.stderr)
            return 7
        pr = _git(repo, "push", "-u", "origin", br)
        if pr.returncode != 0:
            print("推送失败：%s" % (pr.stderr or "").strip(), file=sys.stderr)
            return 7
        print("已推送 origin/%s。" % br)
    elif committed:
        br = branch_used or "HEAD"
        print("本地提交只写入本地工作仓，不等于已发布到远端。")
        if local_only or not has_remote:
            print("已按 --local-only 保持纯本地（无 origin），未推送。以后需要共享时：git -C %s remote add origin %s && git -C %s push -u origin %s" % (repo, remote_url, repo, br))
        else:
            print("默认不推送。确认后可执行：git -C %s push -u origin %s   （origin = %s；或再次运行并加 --push）" % (repo, br, remote_url if bound_now or not _origin_url(repo) else _origin_url(repo)))
    elif not args.commit and not dry:
        print("提示：本地提交需显式 --commit；推送到远端（origin = %s）需用户确认或显式 --push。" % remote_url)
    if dry:
        print("dry-run 计划（未修改任何文件、未联网）：")
        for p in planned:
            print("  - " + p)
    if args.json:
        print(json.dumps({"repo": str(repo), "dry_run": dry, "committed": committed, "results": results}, ensure_ascii=False, indent=2))
    return 0


def cmd_set_local_repo(args: argparse.Namespace) -> int:
    reg_path = registry_path(args.home)
    data = read_registry(reg_path)
    if args.clear:
        data.pop("local_repo", None)
        write_registry(reg_path, data)
        print("已清除注册表中的 local_repo。")
    elif args.path:
        p = str(Path(args.path).expanduser().resolve())
        data["local_repo"] = p
        write_registry(reg_path, data)
        print("已把本地工作仓写入 %s：%s" % (reg_path, p))
    repo, origin = resolve_local_repo(home_root(args.home), read_registry(reg_path))
    print("当前默认本地工作仓（%s）：%s" % (origin, repo))
    if os.environ.get(ENV_LOCAL_REPO):
        print("注意：环境变量 %s 的优先级高于注册表 local_repo。" % ENV_LOCAL_REPO)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="统一资产包管理（system-v27）")
    ap.add_argument("--home", default=None, help="用户主目录，默认 ~")
    ap.add_argument("--json", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_add = sub.add_parser("add", help="添加 git 或本地资产包")
    p_add.add_argument("source", nargs="?", default=None,
                       help="git-url 或本地路径；省略时使用默认资产包仓库")
    p_add.add_argument("--name", default=None)
    p_add.add_argument("--ref", default=None, help="分支或标签")
    p_add.add_argument("--include", default=None, help="逗号分隔技能白名单")
    p_add.add_argument("--scope", choices=["user", "project"], default="user")
    p_add.add_argument("--dry-run", action="store_true")

    p_list = sub.add_parser("list", help="列出已安装资产包")

    p_up = sub.add_parser("update", help="更新 git 来源资产包")
    p_up.add_argument("name", nargs="?", default=None)

    p_sync = sub.add_parser("sync", help="同步技能与模板到宿主/索引")
    p_sync.add_argument("--tool", action="append", default=[], help="宿主，可重复或逗号分隔")
    p_sync.add_argument("--project", default=None, help="项目根；省略则同步到用户级技能目录")
    p_sync.add_argument("--copy", action="store_true")
    p_sync.add_argument("--dry-run", action="store_true")

    p_def = sub.add_parser("set-default", help="把默认资产包仓库写入 ~/.dev-system/packs.yaml 的 default_repo")
    p_def.add_argument("url", nargs="?", default=None, help="默认仓库地址；省略时显示当前默认")
    p_def.add_argument("--clear", action="store_true", help="清除注册表中的 default_repo")

    p_lr = sub.add_parser("set-local-repo", help="设置/查看/清除 publish 使用的本地可写工作仓（packs.yaml 的 local_repo）")
    p_lr.add_argument("path", nargs="?", default=None)
    p_lr.add_argument("--clear", action="store_true")

    p_pub = sub.add_parser("publish", help="向已有资产包仓库增量发布一个或多个模板/技能/知识（绝不 git init，默认不 push）")
    p_pub.add_argument("--from", dest="from_path", default=None, help="源目录（scaffold/ops/skill）或文件（knowledge）")
    p_pub.add_argument("--from-user-templates", action="store_true", help="从 ~/.dev-system/templates 批量发布；配合 --kind/--name 可只选部分")
    p_pub.add_argument("--kind", choices=list(PUBLISH_KINDS), default=None)
    p_pub.add_argument("--name", default=None)
    p_pub.add_argument("--repo", default=None, help="本地工作仓路径")
    p_pub.add_argument("--remote", default=None, help="工作仓不存在时克隆的远端地址")
    p_pub.add_argument("--stack", default=None)
    p_pub.add_argument("--description", default=None)
    p_pub.add_argument("--update", action="store_true", help="允许覆盖同名模板")
    p_pub.add_argument("--branch", default=None)
    p_pub.add_argument("--direct", action="store_true", help="不切新分支，直接在当前分支提交")
    p_pub.add_argument("--commit", action="store_true", help="按规范提交信息本地提交")
    p_pub.add_argument("--push", action="store_true", help="仅与 --commit 一起使用；显式要求才推送")
    p_pub.add_argument("--local-only", action="store_true", help="纯本地：不克隆、不关联默认远端 origin、不推送")
    p_pub.add_argument("--dry-run", action="store_true")

    p_rm = sub.add_parser("remove", help="移除资产包")
    p_rm.add_argument("name")

    p_init = sub.add_parser("init-pack", help="仅用于全新空仓库首次建仓；向已有资产包仓库增量追加/更新请用 publish")
    p_init.add_argument("target", help="目标目录")
    p_init.add_argument("--name", required=True)
    p_init.add_argument("--from-user-templates", action="store_true")
    p_init.add_argument("--skills-dir", default=None, help="额外技能目录（跳过 dev-*）")
    p_init.add_argument("--version", default="0.1.0")
    p_init.add_argument("--description", default=None)
    p_init.add_argument("--force", action="store_true")

    p_bundle = sub.add_parser("bundle", help="init-pack 的别名；仅用于全新空仓库首次建仓，增量追加请用 publish")
    p_bundle.add_argument("target")
    p_bundle.add_argument("--name", required=True)
    p_bundle.add_argument("--from-user-templates", action="store_true")
    p_bundle.add_argument("--skills-dir", default=None)
    p_bundle.add_argument("--version", default="0.1.0")
    p_bundle.add_argument("--description", default=None)
    p_bundle.add_argument("--force", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "add":
        return cmd_add(args)
    if args.cmd == "list":
        return cmd_list(args)
    if args.cmd == "set-default":
        return cmd_set_default(args)
    if args.cmd == "update":
        return cmd_update(args)
    if args.cmd == "sync":
        return cmd_sync(args)
    if args.cmd == "remove":
        return cmd_remove(args)
    if args.cmd in ("init-pack", "bundle"):
        return cmd_init_pack(args)
    if args.cmd == "publish":
        return cmd_publish(args)
    if args.cmd == "set-local-repo":
        return cmd_set_local_repo(args)
    ap.error("未知命令")
    return 2


if __name__ == "__main__":
    sys.exit(main())
