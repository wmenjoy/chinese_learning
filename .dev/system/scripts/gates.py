#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
完成门槛与过程留痕（system-v27，只用 Python 3 标准库，3.8 及以上）。

子命令：
  gates.py run [--change 变更] [--stage 阶段] [--dry-run] [--json]
  gates.py scope [--change 变更] [--base 基线] [--json]
  gates.py coverage [--report 文件] [--format auto|go|lcov|cobertura]
                    [--base 基线] [--threshold 0.8] [--json]
  gates.py event --change 变更 --phase 阶段 --event enter|exit|rework|blocked|escalate
                 [--result ...] [--reason ...] [--json]
  gates.py status [--change 变更] [--json]
  gates.py prune [--keep 份数] [--days 天数] [--dry-run] [--json]

过程数据写在 .dev/.runtime/runs/<变更>/（应被 .gitignore 忽略），不进 Git。
"""
from __future__ import annotations

import argparse
import datetime
import fnmatch
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

STATUS_PASS = "pass"
STATUS_FAIL = "fail"
STATUS_UNVERIFIED = "unverified"
STATUS_NA = "not_applicable"
STATUS_STALE = "stale"
STATUS_WARN = "warn"

STATUS_CN = {
    STATUS_PASS: "通过",
    STATUS_FAIL: "未通过",
    STATUS_UNVERIFIED: "未验证",
    STATUS_NA: "不适用",
    STATUS_STALE: "已过期",
    STATUS_WARN: "告警",
}

EVENT_TYPES = ("enter", "exit", "rework", "blocked", "escalate", "agent")
DEFAULT_EXCLUDE = (
    "*_test.go",
    "*_test.py",
    "**/test_*.py",
    "**/__tests__/**",
    "**/*.pb.go",
    "**/*_gen.go",
    "**/*_generated.*",
    "**/vendor/**",
    "**/node_modules/**",
    "**/third_party/**",
    "**/migrations/**",
    "**/.dev/**",
)


# ---------------------------------------------------------------- 基础


def now_iso():
    # 本地时区偏移（盒子已设为 Asia/Shanghai）
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def now_stamp():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def read_text(p):
    try:
        return Path(p).read_text(encoding="utf-8")
    except Exception:
        return None


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-%d" % os.getpid())
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def append_jsonl(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def find_project(start=None):
    d = Path(start or os.getcwd()).resolve()
    for cand in [d] + list(d.parents):
        link = cand / ".dev-link.yaml"
        if link.is_file() and not (cand / ".dev").is_dir():
            t = read_text(link) or ""
            m = re.search(r"^\s*(?:planning(?:_repo)?|path|repo)\s*:\s*[\"']?([^\"'#\n]+)", t, re.M)
            if m:
                p = (cand / m.group(1).strip()).resolve()
                if (p / ".dev").is_dir():
                    return p
        if (cand / ".dev").is_dir():
            return cand
    try:
        r = subprocess.run(
            ["git", "-C", str(d), "rev-parse", "--show-toplevel"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
        )
        if r.returncode == 0 and r.stdout.strip():
            return Path(r.stdout.decode("utf-8", "replace").strip()).resolve()
    except Exception:
        pass
    return d


def runtime_runs(project, change=None):
    base = Path(project) / ".dev" / ".runtime" / "runs"
    if change:
        return base / change
    return base


def redact(text):
    if not text:
        return text
    patterns = (
        (re.compile(r"(?i)(api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|password)\s*[:=]\s*\S+"),
         r"\1=<已遮盖>"),
        (re.compile(r"(?i)Bearer\s+[A-Za-z0-9\-._~+/]+=*"), "Bearer <已遮盖>"),
        (re.compile(r"(?i)-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
         "<已遮盖私钥>"),
    )
    out = text
    for pat, repl in patterns:
        out = pat.sub(repl, out)
    return out


# ---------------------------------------------------------------- 配置


def _parse_simple_yaml_section(text, section):
    """从 .dev/config.yaml 抽出某一段的简单键值与一层列表，不依赖 PyYAML。"""
    out = {}
    in_sec = False
    list_key = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if re.match(r"^%s\s*:" % re.escape(section), line):
            in_sec = True
            list_key = None
            continue
        if in_sec and re.match(r"^[A-Za-z0-9_]+\s*:", line) and not line.startswith((" ", "\t")):
            break
        if not in_sec:
            continue
        m = re.match(r"^\s{2}([A-Za-z0-9_]+)\s*:\s*(.*)$", line)
        if m:
            key, val = m.group(1), m.group(2).strip()
            list_key = None
            if val == "" or val == "|" or val == ">":
                list_key = key
                out[key] = {} if key in ("commands", "coverage", "scope", "hidden_tests") else []
                continue
            if val.startswith("[") and val.endswith("]"):
                items = [x.strip().strip("\"'" ) for x in val[1:-1].split(",") if x.strip()]
                out[key] = items
            elif val.lower() in ("true", "yes"):
                out[key] = True
            elif val.lower() in ("false", "no"):
                out[key] = False
            else:
                try:
                    if "." in val:
                        out[key] = float(val)
                    else:
                        out[key] = int(val)
                except ValueError:
                    out[key] = val.strip("\"'" )
            continue
        m2 = re.match(r"^\s{4}([A-Za-z0-9_]+)\s*:\s*(.*)$", line)
        if m2 and list_key and isinstance(out.get(list_key), dict):
            k, v = m2.group(1), m2.group(2).strip()
            if v.startswith("[") and v.endswith("]"):
                out[list_key][k] = [x.strip().strip("\"'" ) for x in v[1:-1].split(",") if x.strip()]
            elif v.lower() in ("true", "yes"):
                out[list_key][k] = True
            elif v.lower() in ("false", "no"):
                out[list_key][k] = False
            else:
                try:
                    if "." in v:
                        out[list_key][k] = float(v)
                    else:
                        out[list_key][k] = int(v)
                except ValueError:
                    out[list_key][k] = v.strip("\"'" )
            continue
        m3 = re.match(r"^\s{4}-\s+(.*)$", line)
        if m3 and list_key and isinstance(out.get(list_key), list):
            out[list_key].append(m3.group(1).strip().strip("\"'" ))
            continue
        m4 = re.match(r"^\s{6}-\s+(.*)$", line)
        if m4 and list_key and isinstance(out.get(list_key), dict):
            # nested list under coverage.exclude etc. — last key may be list
            # handled via commands/coverage as dict of scalars mostly
            pass
    return out


def load_quality_gates(project):
    cfg_path = Path(project) / ".dev" / "config.yaml"
    defaults = {
        "commands": {},
        "coverage": {
            "enabled": False,
            "format": "auto",
            "report": None,
            "threshold": None,
            "exclude": list(DEFAULT_EXCLUDE),
        },
        "scope": {"enabled": True},
        "hidden_tests": {"enabled": False, "command": None},
    }
    if not cfg_path.is_file():
        return defaults
    text = read_text(cfg_path) or ""
    sec = _parse_simple_yaml_section(text, "quality_gates")
    if not sec:
        return defaults
    cmds = sec.get("commands") if isinstance(sec.get("commands"), dict) else {}
    defaults["commands"].update(cmds)
    cov = sec.get("coverage") if isinstance(sec.get("coverage"), dict) else {}
    defaults["coverage"].update(cov)
    if "exclude" in cov and isinstance(cov["exclude"], list):
        defaults["coverage"]["exclude"] = cov["exclude"]
    sc = sec.get("scope") if isinstance(sec.get("scope"), dict) else {}
    defaults["scope"].update(sc)
    if "scope" in sec and isinstance(sec["scope"], bool):
        defaults["scope"]["enabled"] = sec["scope"]
    ht = sec.get("hidden_tests") if isinstance(sec.get("hidden_tests"), dict) else {}
    defaults["hidden_tests"].update(ht)
    if sec.get("hidden_tests") is True:
        defaults["hidden_tests"]["enabled"] = True
    return defaults


def load_observability(project):
    cfg_path = Path(project) / ".dev" / "config.yaml"
    out = {"events": "auto"}  # auto | on | off
    if not cfg_path.is_file():
        return out
    text = read_text(cfg_path) or ""
    sec = _parse_simple_yaml_section(text, "observability")
    if sec.get("events") in ("auto", "on", "off"):
        out["events"] = sec["events"]
    return out


def events_enabled(project, level):
    obs = load_observability(project)
    mode = obs.get("events", "auto")
    if mode == "on":
        return True
    if mode == "off":
        return False
    # auto：中等、复杂开启；轻量关闭
    return level in ("中等", "复杂", "medium", "complex")


# ---------------------------------------------------------------- 变更解析


def list_changes(project, include_archived=False):
    root = Path(project) / ".dev" / "changes"
    out = []
    if not root.is_dir():
        return out
    for p in sorted(root.iterdir()):
        if not p.is_dir() or p.name.startswith("."):
            continue
        if p.name == "archive":
            if include_archived:
                for a in sorted(p.iterdir()):
                    if a.is_dir():
                        out.append(a)
            continue
        out.append(p)
    return out


def resolve_change(project, name=None):
    """返回 (Path|None, error)。"""
    root = Path(project) / ".dev" / "changes"
    if name:
        # 精确
        for cand in [root / name, root / "archive" / name]:
            if cand.is_dir():
                return cand, None
        # 去日期前缀匹配
        matches = []
        for d in list_changes(project, include_archived=True):
            bare = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", d.name)
            if d.name == name or bare == name:
                matches.append(d)
        if len(matches) == 1:
            return matches[0], None
        if len(matches) > 1:
            return None, "多个匹配：%s" % ", ".join(m.name for m in matches)
        return None, "找不到变更：%s" % name
    # 当前指针
    ptr = Path(project) / ".dev" / ".runtime" / "current-change"
    if ptr.is_file():
        n = (read_text(ptr) or "").strip()
        if n:
            d, err = resolve_change(project, n)
            if d:
                return d, None
    active = [d for d in list_changes(project) if d.is_dir()]
    if len(active) == 1:
        return active[0], None
    if not active:
        return None, "没有进行中的变更"
    return None, "有多个进行中的变更，请用 --change 指定"


def read_level(change_dir):
    st = read_text(change_dir / "state.yaml") or ""
    m = re.search(r"^level:\s*[\"']?([^\"\'#\n]+)", st, re.M)
    return (m.group(1).strip() if m else "") or ""


def read_base_branch(change_dir, project):
    st = read_text(change_dir / "state.yaml") or ""
    m = re.search(r"^\s+base:\s*[\"']?([^\"\'#\n]+)", st, re.M)
    if m and m.group(1).strip():
        return m.group(1).strip()
    for cand in ("main", "master"):
        r = git(project, ["rev-parse", "--verify", cand], check=False)
        if r and r.returncode == 0:
            return cand
    return "HEAD~1"


# ---------------------------------------------------------------- Git


def git(project, args, check=False):
    try:
        return subprocess.run(
            ["git", "-C", str(project)] + list(args),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60,
        )
    except Exception as e:
        if check:
            raise
        return None


def git_head(project):
    r = git(project, ["rev-parse", "HEAD"])
    if r and r.returncode == 0:
        return r.stdout.strip()
    return None


def git_merge_base(project, base):
    r = git(project, ["merge-base", base, "HEAD"])
    if r and r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip()
    r2 = git(project, ["rev-parse", base])
    if r2 and r2.returncode == 0:
        return r2.stdout.strip()
    return None


def worktree_fingerprint(project):
    """HEAD + 工作区是否脏 + diff/未跟踪内容的短哈希。"""
    head = git_head(project) or "nogit"
    dirty = False
    payload = head
    r = git(project, ["status", "--porcelain"])
    if r and r.returncode == 0:
        porcelain = r.stdout
        dirty = bool(porcelain.strip())
        payload += "\n" + porcelain
    r2 = git(project, ["diff", "HEAD"])
    if r2 and r2.returncode == 0:
        payload += "\n" + r2.stdout
    fp = hashlib.sha256(payload.encode("utf-8", "replace")).hexdigest()[:16]
    return {"head": head, "dirty": dirty, "worktree_fingerprint": fp}


def code_state(project, base=None):
    st = worktree_fingerprint(project)
    if base:
        st["base"] = git_merge_base(project, base) or base
    return st


def is_stale(saved_state, project):
    if not saved_state:
        return True
    cur = worktree_fingerprint(project)
    if saved_state.get("head") != cur.get("head"):
        return True
    if saved_state.get("worktree_fingerprint") != cur.get("worktree_fingerprint"):
        return True
    return False


def changed_files(project, base_ref):
    """返回 [(status, path), ...]；含未跟踪文件。"""
    mb = git_merge_base(project, base_ref) or base_ref
    out = []
    r = git(project, ["diff", "--name-status", mb])
    if r and r.returncode == 0:
        for line in r.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) >= 2:
                # 重命名：R100\told\tnew
                if parts[0].startswith("R") and len(parts) >= 3:
                    out.append((parts[0], parts[-1]))
                else:
                    out.append((parts[0], parts[1]))
    r2 = git(project, ["ls-files", "--others", "--exclude-standard"])
    if r2 and r2.returncode == 0:
        for p in r2.stdout.splitlines():
            if p.strip():
                out.append(("?", p.strip()))
    return out, mb


def diff_numstat(project, base_ref):
    mb = git_merge_base(project, base_ref) or base_ref
    added = deleted = 0
    r = git(project, ["diff", "--numstat", mb])
    if r and r.returncode == 0:
        for line in r.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) >= 3:
                try:
                    if parts[0] != "-":
                        added += int(parts[0])
                    if parts[1] != "-":
                        deleted += int(parts[1])
                except ValueError:
                    pass
    return added, deleted


def changed_lines_from_diff(project, base_ref, path_filter=None):
    """
    解析 git diff --unified=0，返回 {relpath: set(line_numbers)}。
    只计新增/修改后的行；删除不计。未跟踪文件整文件计入（若可读）。
    """
    mb = git_merge_base(project, base_ref) or base_ref
    result = {}
    r = git(project, ["diff", "--unified=0", mb])
    if not r or r.returncode != 0:
        return result
    cur = None
    for line in r.stdout.splitlines():
        if line.startswith("+++ b/"):
            cur = line[6:]
            if cur == "/dev/null":
                cur = None
            continue
        if line.startswith("+++ "):
            continue
        m = re.match(r"^@@\s+-\d+(?:,\d+)?\s+\+(\d+)(?:,(\d+))?\s+@@", line)
        if m and cur:
            start = int(m.group(1))
            count = int(m.group(2) or "1")
            if count == 0:
                continue
            if path_filter and not path_filter(cur):
                continue
            result.setdefault(cur, set()).update(range(start, start + count))
    # 未跟踪
    r2 = git(project, ["ls-files", "--others", "--exclude-standard"])
    if r2 and r2.returncode == 0:
        for p in r2.stdout.splitlines():
            p = p.strip()
            if not p:
                continue
            if path_filter and not path_filter(p):
                continue
            fp = Path(project) / p
            if not fp.is_file():
                continue
            try:
                n = sum(1 for _ in fp.open("rb"))
            except OSError:
                continue
            if n:
                result.setdefault(p, set()).update(range(1, n + 1))
    return result


# ---------------------------------------------------------------- 覆盖率解析


def detect_coverage_format(path):
    p = Path(path)
    name = p.name.lower()
    if name.endswith(".xml") or "cobertura" in name or "coverage.xml" in name:
        return "cobertura"
    if "lcov" in name or name.endswith(".info"):
        return "lcov"
    text = read_text(p) or ""
    head = text[:2000]
    if head.lstrip().startswith("<?xml") or "<coverage" in head or "<packages" in head:
        return "cobertura"
    if "TN:" in head or "SF:" in head:
        return "lcov"
    if "mode:" in head.split("\n", 1)[0] or re.search(r"\.go:\d+\.\d+,", head):
        return "go"
    # go coverprofile 典型行
    if re.search(r"^\S+:\d+\.\d+,\d+\.\d+\s+\d+\s+\d+", text, re.M):
        return "go"
    return None


def parse_go_coverprofile(text):
    """返回 {relpath: {line: hits}}，按语句块展开到行。"""
    out = {}
    for line in text.splitlines():
        if line.startswith("mode:") or not line.strip():
            continue
        # file:startLine.startCol,endLine.endCol numStmt count
        m = re.match(r"^(.+):(\d+)\.(\d+),(\d+)\.(\d+)\s+(\d+)\s+(\d+)\s*$", line)
        if not m:
            continue
        path = m.group(1)
        # 去掉模块前缀中可能的绝对路径，保留末尾相对感：取最后一个 src/ 之后或原样
        sl = int(m.group(2))
        el = int(m.group(4))
        hits = int(m.group(7))
        bucket = out.setdefault(path, {})
        for ln in range(sl, el + 1):
            prev = bucket.get(ln, 0)
            bucket[ln] = max(prev, hits)
    return normalize_paths(out)


def parse_lcov(text):
    out = {}
    cur = None
    for line in text.splitlines():
        if line.startswith("SF:"):
            cur = line[3:].strip()
            out.setdefault(cur, {})
        elif line.startswith("DA:") and cur is not None:
            parts = line[3:].split(",")
            if len(parts) >= 2:
                try:
                    ln = int(parts[0])
                    hits = int(float(parts[1]))
                except ValueError:
                    continue
                out[cur][ln] = max(out[cur].get(ln, 0), hits)
        elif line.strip() == "end_of_record":
            cur = None
    return normalize_paths(out)


def parse_cobertura(text):
    out = {}
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return out
    # 兼容带或不带命名空间
    def strip_ns(tag):
        if "}" in tag:
            return tag.rsplit("}", 1)[-1]
        return tag

    for el in root.iter():
        if strip_ns(el.tag) != "class":
            continue
        filename = el.attrib.get("filename") or el.attrib.get("name") or ""
        if not filename:
            continue
        # 有些工具把 package 路径和 filename 分开
        pkg = ""
        parent = None
        # 找 package
        for p in root.iter():
            pass
        lines = {}
        for child in el.iter():
            if strip_ns(child.tag) == "line":
                try:
                    ln = int(child.attrib.get("number") or child.attrib.get("line") or 0)
                    hits = int(float(child.attrib.get("hits") or 0))
                except ValueError:
                    continue
                if ln:
                    lines[ln] = max(lines.get(ln, 0), hits)
        if lines:
            out.setdefault(filename, {}).update(lines)
    # package name + filename
    for pkg in root.iter():
        if strip_ns(pkg.tag) != "package":
            continue
        pname = pkg.attrib.get("name") or ""
        for cls in pkg:
            if strip_ns(cls.tag) != "class":
                continue
            filename = cls.attrib.get("filename") or cls.attrib.get("name") or ""
            if pname and filename and not filename.startswith(pname.replace(".", "/")):
                full = (pname.replace(".", "/") + "/" + filename).replace("//", "/")
            else:
                full = filename
            for child in cls.iter():
                if strip_ns(child.tag) == "line":
                    try:
                        ln = int(child.attrib.get("number") or 0)
                        hits = int(float(child.attrib.get("hits") or 0))
                    except ValueError:
                        continue
                    if ln:
                        out.setdefault(full or filename, {})[ln] = max(
                            out.get(full or filename, {}).get(ln, 0), hits
                        )
    return normalize_paths(out)


def normalize_paths(mapping):
    """尽量把绝对路径压成相对路径键；同时保留原键。"""
    out = {}
    for path, lines in mapping.items():
        p = path.replace("\\", "/")
        # 去掉常见前缀噪音
        for marker in ("/src/", "/lib/", "/app/"):
            if marker in p:
                p2 = p.split(marker, 1)[1]
                # 保留 marker 后的一段，同时加上合理前缀
                # 更稳妥：取最后有意义的相对段
                out[p2] = _merge_line_maps(out.get(p2), lines)
        out[p] = _merge_line_maps(out.get(p), lines)
        base = Path(p).name
        # 不单独用 basename 合并（易冲突），只保留完整与去前缀形式
    return out


def _merge_line_maps(a, b):
    out = dict(a or {})
    for k, v in (b or {}).items():
        out[k] = max(out.get(k, 0), v)
    return out


def match_coverage_file(changed_path, coverage_map):
    """在覆盖率 map 中找与改动文件对应的条目。"""
    cp = changed_path.replace("\\", "/")
    if cp in coverage_map:
        return coverage_map[cp]
    # 后缀匹配
    best = None
    best_len = -1
    for k, v in coverage_map.items():
        kk = k.replace("\\", "/")
        if cp.endswith(kk) or kk.endswith(cp) or cp.endswith("/" + Path(kk).name):
            if len(kk) > best_len:
                best = v
                best_len = len(kk)
        # Go 模块路径：github.com/foo/bar/pkg/x.go vs pkg/x.go
        if kk.endswith("/" + cp) or cp.endswith("/" + kk.split("/")[-1]) and kk.endswith(cp.split("/")[-1]):
            if cp.split("/")[-1] == kk.split("/")[-1] and len(kk) > best_len:
                best = v
                best_len = len(kk)
    return best


def path_excluded(path, patterns):
    p = path.replace("\\", "/")
    for pat in patterns or []:
        if fnmatch.fnmatch(p, pat) or fnmatch.fnmatch(Path(p).name, pat):
            return True
        # **/ 形式
        if "/**/" in pat or pat.startswith("**/"):
            if fnmatch.fnmatch(p, pat):
                return True
            # 也试每一段
            parts = p.split("/")
            for i in range(len(parts)):
                sub = "/".join(parts[i:])
                if fnmatch.fnmatch(sub, pat.lstrip("*/")):
                    return True
    # 生成代码标记：调用方在有文件时再查
    return False


def looks_generated(project, relpath):
    fp = Path(project) / relpath
    if not fp.is_file():
        return False
    try:
        head = fp.open("r", encoding="utf-8", errors="replace").read(400)
    except OSError:
        return False
    return "code generated" in head.lower() and "do not edit" in head.lower()


def compute_changed_line_coverage(changed, coverage_map, project, exclude_patterns, threshold):
    """
    changed: {path: set(lines)}
    coverage_map: {path: {line: hits}}
    返回结果字典。
    """
    denom = 0
    numer = 0
    uncovered = []
    considered = []
    for path, lines in sorted(changed.items()):
        if path_excluded(path, exclude_patterns):
            continue
        if looks_generated(project, path):
            continue
        cov = match_coverage_file(path, coverage_map)
        for ln in sorted(lines):
            # 若覆盖率 map 有该文件，只统计覆盖率里出现过的可执行行；
            # 若该行完全不在 cover map 中，仍计入分母（视为未覆盖的可执行意图），
            # 但若整个文件都不在 cover map，则该文件所有改动行计入分母为未覆盖。
            denom += 1
            hits = 0
            if cov is not None:
                hits = cov.get(ln, 0)
            if hits > 0:
                numer += 1
            else:
                uncovered.append("%s:%d" % (path, ln))
            considered.append(path)
    if denom == 0:
        return {
            "status": STATUS_NA,
            "value": None,
            "threshold": threshold,
            "covered": 0,
            "total": 0,
            "uncovered": [],
            "reason": "没有可统计的改动行（可能只改了排除路径或注释）",
        }
    ratio = numer / float(denom)
    st = STATUS_PASS if (threshold is None or ratio >= float(threshold)) else STATUS_FAIL
    return {
        "status": st,
        "value": round(ratio, 4),
        "threshold": threshold,
        "covered": numer,
        "total": denom,
        "uncovered": uncovered[:200],
        "files_considered": sorted(set(considered)),
    }


def load_coverage_report(path, fmt=None):
    text = read_text(path)
    if text is None:
        return None, None, "无法读取覆盖率报告：%s" % path
    fmt = fmt or detect_coverage_format(path)
    if fmt == "go":
        return parse_go_coverprofile(text), "go", None
    if fmt == "lcov":
        return parse_lcov(text), "lcov", None
    if fmt == "cobertura":
        return parse_cobertura(text), "cobertura", None
    return None, None, "无法识别覆盖率格式（支持 go / lcov / cobertura）"


# ---------------------------------------------------------------- 范围


TASK_FILE_RE = re.compile(
    r"文件[：:]\s*([^；;\n]+)",
)


def parse_planned_files(tasks_md):
    """从 tasks.md 提取声明的文件路径集合。"""
    planned = set()
    if not tasks_md:
        return planned
    for m in TASK_FILE_RE.finditer(tasks_md):
        chunk = m.group(1)
        # 去掉“新建 / 修改 / 测试”等标签后的路径
        chunk = re.sub(r"（[^）]*）", "", chunk)
        chunk = re.sub(r"\([^)]*\)", "", chunk)
        for part in re.split(r"[,，、\s]+", chunk):
            part = part.strip().strip("`'")
            if not part:
                continue
            if part in ("新建", "修改", "测试", "无", "-", "—"):
                continue
            # 过滤纯中文说明
            if re.fullmatch(r"[\u4e00-\u9fff]+", part):
                continue
            planned.add(part.replace("\\", "/"))
    return planned


def scope_check(project, change_dir, base=None):
    base = base or read_base_branch(change_dir, project)
    files, mb = changed_files(project, base)
    added, deleted = diff_numstat(project, base)
    tasks = read_text(change_dir / "tasks.md") or ""
    planned = parse_planned_files(tasks)
    actual = []
    for st, path in files:
        # 忽略 .dev/ 变更文档
        if path.startswith(".dev/"):
            continue
        actual.append(path)
    actual_set = set(actual)
    # 计划匹配：允许前缀/后缀模糊
    def is_planned(p):
        if p in planned:
            return True
        for pl in planned:
            if p.endswith(pl) or pl.endswith(p) or fnmatch.fnmatch(p, pl):
                return True
        return False

    unplanned = sorted(p for p in actual_set if not is_planned(p))
    missing = sorted(p for p in planned if p not in actual_set and not any(a.endswith(p) or p.endswith(a) for a in actual_set))
    if not planned:
        status = STATUS_NA if not actual else STATUS_WARN
        reason = "tasks.md 未声明文件清单" if not planned else None
    elif unplanned:
        status = STATUS_WARN
        reason = "存在未计划文件"
    else:
        status = STATUS_PASS
        reason = None
    return {
        "id": "scope",
        "status": status,
        "base": mb,
        "changed_files": sorted(actual_set),
        "planned_files": sorted(planned),
        "unplanned_files": unplanned,
        "planned_but_unchanged": missing,
        "lines_added": added,
        "lines_deleted": deleted,
        "reason": reason,
    }


# ---------------------------------------------------------------- 事件


def append_event(project, change, phase, event, result=None, reason=None, actor=None, session=None, extra=None):
    if event not in EVENT_TYPES:
        raise ValueError("未知事件类型：%s" % event)
    runs = runtime_runs(project, change)
    # 大小保护
    path = runs / "events.jsonl"
    if path.is_file() and path.stat().st_size > 1024 * 1024:
        return {"ok": False, "error": "events.jsonl 超过 1MB，已停止追加"}
    obj = {
        "ts": now_iso(),
        "change": change,
        "phase": phase,
        "event": event,
    }
    if result is not None:
        obj["result"] = result
    if reason:
        obj["reason"] = reason
    if actor:
        obj["actor"] = actor
    if session:
        obj["session"] = session
    if extra:
        obj.update(extra)
    append_jsonl(path, obj)
    return {"ok": True, "path": str(path), "event": obj}


def load_events(project, change):
    path = runtime_runs(project, change) / "events.jsonl"
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def aggregate_events(events):
    """返回各阶段耗时（秒）、返工次数、卡点列表。"""
    phase_durations = {}
    open_enter = {}
    rework = 0
    blocked = []
    for ev in events:
        phase = ev.get("phase") or ""
        et = ev.get("event")
        ts = ev.get("ts")
        try:
            t = datetime.datetime.fromisoformat(ts) if ts else None
        except ValueError:
            t = None
        if et == "enter" and t:
            open_enter[phase] = t
        elif et == "exit" and t and phase in open_enter:
            delta = (t - open_enter.pop(phase)).total_seconds()
            phase_durations[phase] = phase_durations.get(phase, 0.0) + max(0.0, delta)
        elif et == "rework":
            rework += 1
        elif et == "blocked":
            blocked.append({"phase": phase, "reason": ev.get("reason"), "ts": ts})
    return {
        "phase_durations_sec": {k: round(v, 1) for k, v in phase_durations.items()},
        "rework_count": rework,
        "blocked": blocked,
        "event_count": len(events),
    }


# ---------------------------------------------------------------- 运行门槛


def shell_command(cmd, cwd, timeout=600):
    """运行 shell 命令字符串，返回 (exit_code, stdout, stderr, duration)."""
    t0 = time.time()
    try:
        proc = subprocess.run(
            cmd, shell=True, cwd=str(cwd),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=timeout,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or "", time.time() - t0
    except subprocess.TimeoutExpired as e:
        return 124, (e.stdout or "") if isinstance(e.stdout, str) else "", "超时", time.time() - t0
    except OSError as e:
        return 127, "", str(e), time.time() - t0


def parse_test_counts(output):
    """尽力从常见测试输出中提取通过/失败数。"""
    text = output or ""
    failed = passed = None
    # go test
    m = re.search(r"FAIL\s+", text)
    m2 = re.findall(r"^ok\s+", text, re.M)
    if m2 or "PASS" in text or "FAIL" in text:
        fails = len(re.findall(r"^--- FAIL:", text, re.M))
        passes = len(re.findall(r"^--- PASS:", text, re.M))
        if fails or passes:
            return passes, fails
    # pytest
    m = re.search(r"=+\s*(\d+)\s+passed", text)
    m3 = re.search(r"(\d+)\s+failed", text)
    if m or m3:
        passed = int(m.group(1)) if m else 0
        failed = int(m3.group(1)) if m3 else 0
        return passed, failed
    # jest
    m = re.search(r"Tests:\s*(?:(\d+)\s+failed,\s*)?(?:(\d+)\s+passed)", text)
    if m:
        return int(m.group(2) or 0), int(m.group(1) or 0)
    return passed, failed


def hidden_tests_dir():
    env = os.environ.get("DEV_HIDDEN_TESTS_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    return None


def run_gate_command(project, gate_id, cmd, runs_dir, stamp, timeout=600):
    if not cmd:
        return {
            "id": gate_id,
            "command": None,
            "status": STATUS_NA,
            "reason": "未配置命令",
        }
    code, out, err, dur = shell_command(cmd, project, timeout=timeout)
    log_name = "%s-%s.log" % (stamp, gate_id)
    log_path = runs_dir / "logs" / log_name
    log_path.parent.mkdir(parents=True, exist_ok=True)
    blob = redact(("STDOUT\n" + out + "\nSTDERR\n" + err)[:500000])
    log_path.write_text(blob, encoding="utf-8")
    passed, failed = parse_test_counts(out + "\n" + err)
    status = STATUS_PASS if code == 0 else STATUS_FAIL
    if code in (127, 124):
        status = STATUS_UNVERIFIED
    item = {
        "id": gate_id,
        "command": cmd,
        "exit_code": code,
        "duration_sec": round(dur, 2),
        "status": status,
        "log": str(log_path),
    }
    if passed is not None:
        item["passed"] = passed
    if failed is not None:
        item["failed"] = failed
        if failed > 0:
            item["status"] = STATUS_FAIL
    if code == 124:
        item["reason"] = "命令超时"
    if code == 127:
        item["reason"] = "命令不可用"
    return item


def run_hidden_tests(project, qg, runs_dir, stamp):
    ht = qg.get("hidden_tests") or {}
    hdir = hidden_tests_dir()
    if not ht.get("enabled") and not hdir:
        return {
            "id": "hidden_tests",
            "status": STATUS_NA,
            "reason": "未配置隐藏测试",
        }
    if not hdir or not hdir.is_dir():
        return {
            "id": "hidden_tests",
            "status": STATUS_UNVERIFIED,
            "reason": "已启用但找不到 DEV_HIDDEN_TESTS_DIR 目录",
        }
    cmd = ht.get("command")
    if not cmd:
        return {
            "id": "hidden_tests",
            "status": STATUS_UNVERIFIED,
            "reason": "已配置目录但未配置 quality_gates.hidden_tests.command",
            "dir_set": True,
        }
    # 只允许把目录路径作为环境变量传给命令；输出脱敏：只保留计数
    env_cmd = "DEV_HIDDEN_TESTS_DIR=%s %s" % (shlex.quote(str(hdir)), cmd)
    code, out, err, dur = shell_command(env_cmd, project)
    passed, failed = parse_test_counts(out + "\n" + err)
    # 从输出中尽量抽失败编号，不保留正文
    fail_ids = re.findall(r"\b(?:FAIL|FAILED|失败)[:\s#]*([A-Za-z0-9._-]+)", out + "\n" + err)
    fail_ids = list(dict.fromkeys(fail_ids))[:50]
    status = STATUS_PASS if code == 0 and (failed is None or failed == 0) else STATUS_FAIL
    if code in (127, 124):
        status = STATUS_UNVERIFIED
    # 不写原始输出到日志文件，只写摘要
    log_path = runs_dir / "logs" / ("%s-hidden_tests.summary.log" % stamp)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    summary = "hidden_tests exit=%s passed=%s failed=%s fail_ids=%s\n" % (
        code, passed, failed, ",".join(fail_ids)
    )
    log_path.write_text(summary, encoding="utf-8")
    return {
        "id": "hidden_tests",
        "status": status,
        "exit_code": code,
        "duration_sec": round(dur, 2),
        "passed": passed,
        "failed": failed,
        "failed_ids": fail_ids,
        "log": str(log_path),
        "note": "仅记录计数与失败编号，不保存隐藏测试正文",
    }


def overall_status(gates):
    order = [STATUS_FAIL, STATUS_UNVERIFIED, STATUS_WARN, STATUS_STALE, STATUS_PASS, STATUS_NA]
    statuses = [g.get("status") for g in gates]
    if STATUS_FAIL in statuses:
        return STATUS_FAIL
    if STATUS_UNVERIFIED in statuses:
        return STATUS_UNVERIFIED
    if STATUS_WARN in statuses:
        return STATUS_WARN
    if all(s in (STATUS_PASS, STATUS_NA) for s in statuses):
        return STATUS_PASS
    return STATUS_UNVERIFIED


def cmd_run(args):
    project = Path(args.project).resolve() if args.project else find_project()
    change_dir, err = resolve_change(project, args.change)
    if err:
        print(json.dumps({"error": err}, ensure_ascii=False) if args.json else "错误：%s" % err)
        return 2
    change = change_dir.name
    stage = args.stage or "verify"
    qg = load_quality_gates(project)
    base = args.base or read_base_branch(change_dir, project)
    stamp = now_stamp()
    runs = runtime_runs(project, change)
    runs.mkdir(parents=True, exist_ok=True)
    (runs / "logs").mkdir(exist_ok=True)

    planned = []
    cmds = qg.get("commands") or {}
    for key in ("build", "lint", "typecheck", "test"):
        if cmds.get(key):
            planned.append((key if key != "test" else "test_all", cmds[key]))
    if args.dry_run:
        info = {
            "change": change,
            "stage": stage,
            "dry_run": True,
            "commands": [{"id": i, "command": c} for i, c in planned],
            "scope": qg.get("scope", {}).get("enabled", True),
            "coverage": qg.get("coverage"),
            "hidden_tests": qg.get("hidden_tests"),
        }
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    gates = []
    for gid, cmd in planned:
        gates.append(run_gate_command(project, gid, cmd, runs, stamp))

    if qg.get("scope", {}).get("enabled", True):
        sc = scope_check(project, change_dir, base=base)
        gates.append(sc)

    cov_cfg = qg.get("coverage") or {}
    if cov_cfg.get("enabled") or cov_cfg.get("report") or cov_cfg.get("threshold") is not None:
        report = cov_cfg.get("report")
        if report:
            rpath = Path(report)
            if not rpath.is_absolute():
                rpath = project / rpath
            cmap, fmt, cerr = load_coverage_report(rpath, cov_cfg.get("format") or "auto")
            if cerr:
                gates.append({
                    "id": "coverage_changed",
                    "status": STATUS_UNVERIFIED,
                    "reason": cerr,
                })
            else:
                changed = changed_lines_from_diff(project, base)
                result = compute_changed_line_coverage(
                    changed, cmap, project,
                    cov_cfg.get("exclude") or DEFAULT_EXCLUDE,
                    cov_cfg.get("threshold"),
                )
                result["id"] = "coverage_changed"
                result["format"] = fmt
                result["report"] = str(rpath)
                gates.append(result)
        else:
            gates.append({
                "id": "coverage_changed",
                "status": STATUS_UNVERIFIED,
                "reason": "已启用覆盖率但未配置 quality_gates.coverage.report",
            })
    else:
        gates.append({
            "id": "coverage_changed",
            "status": STATUS_NA,
            "reason": "未配置覆盖率门槛",
        })

    gates.append(run_hidden_tests(project, qg, runs, stamp))

    state = code_state(project, base)
    metrics = {
        "change": change,
        "stage": stage,
        "level": read_level(change_dir),
        "ts": now_iso(),
        "code_state": state,
        "gates": gates,
        "overall": overall_status(gates),
    }
    out_path = runs / ("metrics-%s-%s.json" % (stage, stamp))
    write_json(out_path, metrics)
    write_json(runs / "metrics-latest.json", metrics)

    if args.json:
        print(json.dumps(metrics, ensure_ascii=False, indent=2))
    else:
        print("变更：%s  阶段：%s  总评：%s" % (change, stage, STATUS_CN.get(metrics["overall"], metrics["overall"])))
        for g in gates:
            print("  - %-20s %s" % (g.get("id"), STATUS_CN.get(g.get("status"), g.get("status"))))
        print("证据：%s" % out_path)
    # 失败返回 1，未验证返回 3，成功 0
    if metrics["overall"] == STATUS_FAIL:
        return 1
    if metrics["overall"] == STATUS_UNVERIFIED:
        return 3
    return 0


def cmd_scope(args):
    project = Path(args.project).resolve() if args.project else find_project()
    change_dir, err = resolve_change(project, args.change)
    if err:
        print(json.dumps({"error": err}, ensure_ascii=False) if args.json else "错误：%s" % err)
        return 2
    sc = scope_check(project, change_dir, base=args.base)
    if args.json:
        print(json.dumps(sc, ensure_ascii=False, indent=2))
    else:
        print("范围检查：%s" % STATUS_CN.get(sc["status"], sc["status"]))
        print("改动文件 %d；未计划 %d；计划未改 %d；+%d/-%d" % (
            len(sc["changed_files"]), len(sc["unplanned_files"]),
            len(sc["planned_but_unchanged"]), sc["lines_added"], sc["lines_deleted"]))
        if sc["unplanned_files"]:
            print("未计划文件：")
            for f in sc["unplanned_files"]:
                print("  - %s" % f)
    return 0 if sc["status"] in (STATUS_PASS, STATUS_NA) else 1


def cmd_coverage(args):
    project = Path(args.project).resolve() if args.project else find_project()
    report = args.report
    qg = load_quality_gates(project)
    cov_cfg = qg.get("coverage") or {}
    if not report:
        report = cov_cfg.get("report")
    if not report:
        msg = "请用 --report 指定覆盖率文件，或在 .dev/config.yaml 配置 quality_gates.coverage.report"
        print(json.dumps({"error": msg}, ensure_ascii=False) if args.json else "错误：%s" % msg)
        return 2
    rpath = Path(report)
    if not rpath.is_absolute():
        rpath = project / rpath
    fmt = args.format if args.format != "auto" else (cov_cfg.get("format") or "auto")
    if fmt == "auto":
        fmt = None
    cmap, detected, cerr = load_coverage_report(rpath, fmt)
    if cerr:
        print(json.dumps({"status": STATUS_UNVERIFIED, "reason": cerr}, ensure_ascii=False, indent=2) if args.json else "错误：%s" % cerr)
        return 3
    base = args.base or "main"
    # 若有变更，用变更 base
    if args.change:
        change_dir, err = resolve_change(project, args.change)
        if not err:
            base = args.base or read_base_branch(change_dir, project)
    changed = changed_lines_from_diff(project, base)
    threshold = args.threshold if args.threshold is not None else cov_cfg.get("threshold")
    exclude = cov_cfg.get("exclude") or DEFAULT_EXCLUDE
    result = compute_changed_line_coverage(changed, cmap, project, exclude, threshold)
    result["format"] = detected
    result["report"] = str(rpath)
    result["base"] = base
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("格式：%s  状态：%s" % (detected, STATUS_CN.get(result["status"], result["status"])))
        if result.get("value") is not None:
            print("改动行覆盖率：%.1f%%  （%s/%s）  阈值：%s" % (
                result["value"] * 100, result["covered"], result["total"],
                ("%.0f%%" % (float(threshold) * 100)) if threshold is not None else "未设"))
        if result.get("uncovered"):
            print("未覆盖示例：")
            for u in result["uncovered"][:20]:
                print("  - %s" % u)
        if result.get("reason"):
            print("说明：%s" % result["reason"])
    if result["status"] == STATUS_FAIL:
        return 1
    if result["status"] == STATUS_UNVERIFIED:
        return 3
    return 0


def cmd_event(args):
    project = Path(args.project).resolve() if args.project else find_project()
    change_dir, err = resolve_change(project, args.change)
    if err:
        print(json.dumps({"error": err}, ensure_ascii=False) if args.json else "错误：%s" % err)
        return 2
    level = read_level(change_dir)
    if not args.force and not events_enabled(project, level):
        msg = {"ok": False, "skipped": True, "reason": "当前级别默认不记事件（可用 observability.events 覆盖，或 --force）"}
        print(json.dumps(msg, ensure_ascii=False, indent=2) if args.json else "跳过：%s" % msg["reason"])
        return 0
    try:
        res = append_event(
            project, change_dir.name, args.phase, args.event,
            result=args.result, reason=args.reason, actor=args.actor,
        )
    except ValueError as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False) if args.json else "错误：%s" % e)
        return 2
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        if res.get("ok"):
            print("已记录事件：%s/%s → %s" % (args.phase, args.event, res["path"]))
        else:
            print("未记录：%s" % res.get("error"))
            return 1
    return 0


def load_latest_metrics(project, change):
    path = runtime_runs(project, change) / "metrics-latest.json"
    if not path.is_file():
        return None, str(path)
    try:
        return json.loads(path.read_text(encoding="utf-8")), str(path)
    except json.JSONDecodeError:
        return None, str(path)


def load_agents(project, change):
    path = runtime_runs(project, change) / "agents.jsonl"
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def cmd_status(args):
    project = Path(args.project).resolve() if args.project else find_project()
    change_dir, err = resolve_change(project, args.change)
    if err:
        print(json.dumps({"error": err}, ensure_ascii=False) if args.json else "错误：%s" % err)
        return 2
    change = change_dir.name
    metrics, mpath = load_latest_metrics(project, change)
    events = load_events(project, change)
    agg = aggregate_events(events)
    agents = load_agents(project, change)
    stale = False
    gates = []
    overall = STATUS_UNVERIFIED
    if metrics:
        stale = is_stale(metrics.get("code_state"), project)
        gates = list(metrics.get("gates") or [])
        overall = metrics.get("overall") or overall
        if stale:
            overall = STATUS_STALE
            for g in gates:
                if g.get("status") == STATUS_PASS:
                    g = dict(g)
                    g["status"] = STATUS_STALE
    info = {
        "change": change,
        "level": read_level(change_dir),
        "metrics_path": mpath if metrics else None,
        "evidence_stale": stale,
        "overall": overall if metrics else STATUS_UNVERIFIED,
        "gates": gates,
        "process": agg,
        "agents": {
            "count": len(agents),
            "timeouts": sum(1 for a in agents if a.get("timeout") or a.get("exit_code") == 124),
            "latest": agents[-3:] if agents else [],
        },
        "code_state_now": code_state(project),
        "code_state_evidence": (metrics or {}).get("code_state"),
    }
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        print("变更：%s   级别：%s" % (change, info["level"] or "未记录"))
        print("总评：%s%s" % (
            STATUS_CN.get(info["overall"], info["overall"]),
            "（证据已过期，需重跑）" if stale else "",
        ))
        if not metrics:
            print("完成门槛：未记录")
        else:
            print("完成门槛：")
            for g in gates:
                extra = ""
                if g.get("id") == "coverage_changed" and g.get("value") is not None:
                    extra = "  %.1f%%" % (g["value"] * 100)
                if g.get("unplanned_files"):
                    extra = "  未计划 %d" % len(g["unplanned_files"])
                if g.get("failed") is not None:
                    extra = "  失败 %s" % g["failed"]
                print("  - %-20s %-8s%s" % (
                    g.get("id"), STATUS_CN.get(g.get("status"), g.get("status")), extra))
            print("证据：%s" % mpath)
        print("过程：事件 %d；返工 %d；阶段耗时 %s" % (
            agg["event_count"], agg["rework_count"],
            agg["phase_durations_sec"] or "无",
        ))
        print("外部调用：%d 次（超时 %d）" % (info["agents"]["count"], info["agents"]["timeouts"]))
    return 0


def cmd_prune(args):
    project = Path(args.project).resolve() if args.project else find_project()
    root = runtime_runs(project)
    if not root.is_dir():
        msg = {"pruned": [], "note": "没有 .dev/.runtime/runs/"}
        print(json.dumps(msg, ensure_ascii=False, indent=2) if args.json else msg["note"])
        return 0
    keep = args.keep
    days = args.days
    now = time.time()
    pruned = []
    for change_dir in sorted(root.iterdir()):
        if not change_dir.is_dir():
            continue
        metrics_files = sorted(change_dir.glob("metrics-*-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        # 保留 latest
        for i, f in enumerate(metrics_files):
            drop = False
            if keep is not None and i >= keep:
                drop = True
            if days is not None and (now - f.stat().st_mtime) > days * 86400:
                drop = True
            if drop:
                if args.dry_run:
                    pruned.append(str(f))
                else:
                    try:
                        f.unlink()
                        pruned.append(str(f))
                    except OSError:
                        pass
        # 清理 logs 中过旧文件
        log_dir = change_dir / "logs"
        if log_dir.is_dir() and days is not None:
            for f in log_dir.iterdir():
                if f.is_file() and (now - f.stat().st_mtime) > days * 86400:
                    if args.dry_run:
                        pruned.append(str(f))
                    else:
                        try:
                            f.unlink()
                            pruned.append(str(f))
                        except OSError:
                            pass
        # 空变更目录可选删除
        if args.drop_empty and not args.dry_run:
            if change_dir.is_dir() and not any(change_dir.iterdir()):
                try:
                    change_dir.rmdir()
                    pruned.append(str(change_dir))
                except OSError:
                    pass
    info = {"pruned": pruned, "count": len(pruned), "dry_run": bool(args.dry_run)}
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        print("%s清理 %d 项" % ("将" if args.dry_run else "已", len(pruned)))
        for p in pruned[:50]:
            print("  - %s" % p)
    return 0


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project", default=None, help="项目根目录")
    common.add_argument("--json", action="store_true", help="JSON 输出")
    ap = argparse.ArgumentParser(description="完成门槛与过程留痕（system-v27）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("run", parents=[common], help="按配置执行完成门槛并写证据")
    p.add_argument("--change", default=None)
    p.add_argument("--stage", default="verify")
    p.add_argument("--base", default=None)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("scope", parents=[common], help="比对改动文件与 tasks.md 清单")
    p.add_argument("--change", default=None)
    p.add_argument("--base", default=None)
    p.set_defaults(func=cmd_scope)

    p = sub.add_parser("coverage", parents=[common], help="计算改动行覆盖率（go/lcov/cobertura）")
    p.add_argument("--change", default=None)
    p.add_argument("--report", default=None)
    p.add_argument("--format", default="auto", choices=["auto", "go", "lcov", "cobertura"])
    p.add_argument("--base", default=None)
    p.add_argument("--threshold", type=float, default=None)
    p.set_defaults(func=cmd_coverage)

    p = sub.add_parser("event", parents=[common], help="追加阶段事件")
    p.add_argument("--change", required=True)
    p.add_argument("--phase", required=True)
    p.add_argument("--event", required=True, choices=list(EVENT_TYPES))
    p.add_argument("--result", default=None)
    p.add_argument("--reason", default=None)
    p.add_argument("--actor", default=None)
    p.add_argument("--force", action="store_true", help="忽略级别开关强制记录")
    p.set_defaults(func=cmd_event)

    p = sub.add_parser("status", parents=[common], help="汇总门槛与过程")
    p.add_argument("--change", default=None)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("prune", parents=[common], help="清理旧的运行日志")
    p.add_argument("--keep", type=int, default=None, help="每个变更保留最近 N 份 metrics")
    p.add_argument("--days", type=int, default=None, help="删除超过 N 天的文件")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--drop-empty", action="store_true")
    p.set_defaults(func=cmd_prune)

    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
