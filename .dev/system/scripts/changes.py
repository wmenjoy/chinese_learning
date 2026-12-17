#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
变更管理脚本（system-v15，只用 Python 3 标准库，3.8 及以上）。

只操作项目自己的 .dev/：列出变更、查看/设置/清除当前变更、按日期命名创建变更目录、
记录父子变更、归档（只移动目录，不合并规格）、给出简短的上下文摘要。
脚本属于工具体系：项目级安装在 .dev/system/scripts/，用户级安装在 ~/.dev-system/scripts/。
它读写的是项目（或规划仓）的 .dev/，从不写用户主目录。

用法（在项目根目录运行；多仓库时在规划仓运行；不在根目录时用 --project 指定）：
  changes.py list    [--all] [--json]
  changes.py current [--json]                      显示当前变更
  changes.py current set <变更> [--session 键]     记录当前变更
  changes.py current clear [--session 键]
  changes.py new <变更名> [--date YYYY-MM-DD] [--parent 父变更] [--level 级别] [--scenario 场景]
                 [--priority 优先级] [--creator 创建人] [--assignee 负责人] [--no-current]
  changes.py link <父变更> <子变更>...             记录父子关系（写双方的 state.yaml）
  changes.py archive <变更> [--date YYYY-MM-DD] [--dry-run]
  changes.py summary [<变更>] [--json]
  changes.py resolve <名称>                        把变更名解析成目录
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)$")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9\-]*$")
DONE_STATUS = ("已完成", "已归档")
RUNTIME_DIR = ".runtime"
POINTER = "current-change"
SESSION_ENVS = ("DEV_SESSION", "CLAUDE_SESSION_ID", "CODEX_THREAD_ID")


# ---------------------------------------------------------------- 基础

def read_text(p):
    try:
        return Path(p).read_text(encoding="utf-8")
    except Exception:
        return None


def write_text(p, text):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp-%d" % os.getpid())
    tmp.write_text(text, encoding="utf-8")
    os.replace(str(tmp), str(p))


def find_project(start):
    """从 start 向上找含 .dev/ 的目录；多仓库时沿代码仓库的 .dev-link.yaml 找规划仓；都没有时用 git 根目录。"""
    d = Path(start).resolve()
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
        r = subprocess.run(["git", "-C", str(d), "rev-parse", "--show-toplevel"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            return Path(r.stdout.decode("utf-8", "replace").strip()).resolve()
    except Exception:
        pass
    return d


def check_not_home(project):
    try:
        if Path(project).resolve() == Path.home().resolve() and not (Path(project) / ".dev").is_dir():
            raise SystemExit("项目目录是用户主目录，而且没有 .dev/。请在项目根目录运行，或用 --project 指定项目。")
    except RuntimeError:
        pass


def today():
    return datetime.date.today().isoformat()


def now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def valid_date(s):
    try:
        datetime.datetime.strptime(s, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def split_dated(dirname):
    """返回（日期或空串，去掉日期前缀后的名称）。"""
    m = DATE_RE.match(dirname)
    if m and valid_date(m.group(1)):
        return m.group(1), m.group(2)
    return "", dirname


# ---------------------------------------------------------------- state.yaml（受限 YAML 子集的结构化读写，不依赖 YAML 库）
#
# 支持 templates/state.yaml 所记录的结构：顶层映射；嵌套映射（workspace、tasks、paused、verification、review）；
# 标量列表（skipped、children）；映射列表（approvals、agents、sessions）；简单的流式列表 [a, b]。
# 保留注释、空行、键的顺序和未知键。更新只改动相关的行，写回后重新解析并核对目标字段。
# 遇到子集之外的写法（锚点、别名、标签、多行字符串、流式映射、文档分隔符、制表符缩进、异常缩进、重复键、
# 无法安全读取的引号）时抛出 StateYamlError，调用方停止并报告，不猜测、不改写。

class StateYamlError(Exception):
    pass


class _Scalar:
    def __init__(self, text, raw, line):
        self.kind = "scalar"
        self.text = text      # 解析后的值
        self.raw = raw        # 原文（不含注释）
        self.line = line


class _Map:
    def __init__(self):
        self.kind = "map"
        self.entries = []     # [(key, node, key_line_index)]

    def get(self, key):
        for k, n, _ in self.entries:
            if k == key:
                return n
        return None

    def has(self, key):
        return any(k == key for k, _, _ in self.entries)


class _List:
    def __init__(self):
        self.kind = "list"
        self.items = []       # [node]
        self.flow = False


KEY_RE = re.compile(r"^([^\s:#\[\]{}&*!|>'\"%@\x60][^:#]*?)\s*:(?:\s+(.*))?$")


def _split_comment(s):
    """把一行分成（内容，注释）。引号内的 # 不算注释。"""
    q = None
    for i, c in enumerate(s):
        if q:
            if c == q:
                q = None
            continue
        if c in "\"'" and (i == 0 or s[i - 1] in " \t:[,"):
            q = c
            continue
        if c == "#" and (i == 0 or s[i] and s[i - 1] in " \t"):
            return s[:i], s[i:]
    return s, ""


def _parse_scalar(raw, lineno):
    raw = raw.strip()
    if raw == "":
        return _Scalar("", "", lineno)
    c0 = raw[0]
    if c0 in "&*!":
        raise StateYamlError("第 %d 行使用了锚点、别名或标签，本脚本不处理这种写法" % lineno)
    if c0 in "|>":
        raise StateYamlError("第 %d 行使用了多行字符串（| 或 >），本脚本不处理这种写法" % lineno)
    if c0 == "{":
        raise StateYamlError("第 %d 行使用了流式映射 {...}，本脚本不处理这种写法" % lineno)
    if c0 in "\"'":
        if len(raw) < 2 or raw[-1] != c0 or raw.count(c0) != 2:
            raise StateYamlError("第 %d 行的引号写法无法安全读取" % lineno)
        return _Scalar(raw[1:-1], raw, lineno)
    if c0 == "[":
        raise StateYamlError("第 %d 行的流式列表位置不对" % lineno)
    if ": " in raw or raw.endswith(":"):
        raise StateYamlError("第 %d 行的标量中含有“: ”，无法安全读取" % lineno)
    return _Scalar(raw, raw, lineno)


def _parse_flow_list(raw, lineno):
    raw = raw.strip()
    if not raw.endswith("]"):
        raise StateYamlError("第 %d 行的流式列表没有在同一行结束" % lineno)
    inner = raw[1:-1].strip()
    lst = _List()
    lst.flow = True
    if not inner:
        return lst
    parts, cur, q = [], "", None
    for c in inner:
        if q:
            cur += c
            if c == q:
                q = None
            continue
        if c in "\"'":
            q = c
            cur += c
            continue
        if c in "[]{}":
            raise StateYamlError("第 %d 行的流式列表中有嵌套结构，本脚本不处理" % lineno)
        if c == ",":
            parts.append(cur)
            cur = ""
            continue
        cur += c
    if q:
        raise StateYamlError("第 %d 行的流式列表引号没有闭合" % lineno)
    parts.append(cur)
    for p in parts:
        if not p.strip():
            raise StateYamlError("第 %d 行的流式列表中有空项" % lineno)
        lst.items.append(_parse_scalar(p, lineno))
    return lst


class _Parser:
    def __init__(self, text):
        self.lines = text.split("\n")
        self.n = len(self.lines)

    def info(self, i):
        """返回（缩进，内容）。空行或注释行返回 None。"""
        ln = self.lines[i]
        if "\t" in ln[:len(ln) - len(ln.lstrip(" \t"))]:
            raise StateYamlError("第 %d 行用制表符缩进，本脚本不处理" % (i + 1))
        body, _ = _split_comment(ln)
        if body.strip() == "":
            return None
        if body.strip() in ("---", "...") or body.startswith("--- ") or body.startswith("%"):
            raise StateYamlError("第 %d 行是文档分隔符或指令，本脚本不处理" % (i + 1))
        return len(body) - len(body.lstrip(" ")), body.strip()

    def next_content(self, i):
        while i < self.n:
            if self.info(i) is not None:
                return i
            i += 1
        return None

    def parse(self):
        root = _Map()
        i = self.next_content(0)
        if i is None:
            return root
        ind, body = self.info(i)
        if ind != 0:
            raise StateYamlError("第 %d 行的顶层内容有缩进" % (i + 1))
        if body == "-" or body.startswith("- "):
            raise StateYamlError("state.yaml 的顶层应当是映射，第 %d 行是列表项" % (i + 1))
        end = self.parse_map(root, 0, 0)
        j = self.next_content(end)
        if j is not None:
            raise StateYamlError("第 %d 行的缩进与前面的结构对不上" % (j + 1))
        return root

    def parse_map(self, m, i, indent):
        while True:
            i = self.next_content(i)
            if i is None:
                return self.n
            ind, body = self.info(i)
            if ind < indent:
                return i
            if ind > indent:
                raise StateYamlError("第 %d 行的缩进比同级的键更深" % (i + 1))
            if body == "-" or body.startswith("- "):
                raise StateYamlError("第 %d 行在映射中出现了列表项" % (i + 1))
            km = KEY_RE.match(body)
            if not km:
                raise StateYamlError("第 %d 行不是“键: 值”的写法" % (i + 1))
            key = km.group(1).strip()
            if m.has(key):
                raise StateYamlError("第 %d 行的键 %s 重复" % (i + 1, key))
            rest = (km.group(2) or "").strip()
            if rest:
                node = _parse_flow_list(rest, i + 1) if rest.startswith("[") else _parse_scalar(rest, i + 1)
                m.entries.append((key, node, i))
                i += 1
                continue
            # 值为空：看下一处内容是更深的嵌套，还是同缩进的列表
            j = self.next_content(i + 1)
            if j is None:
                m.entries.append((key, _Scalar("", "", i + 1), i))
                return self.n
            ind2, body2 = self.info(j)
            if ind2 > indent or (ind2 == indent and (body2 == "-" or body2.startswith("- "))):
                if body2 == "-" or body2.startswith("- "):
                    lst = _List()
                    m.entries.append((key, lst, i))
                    i = self.parse_list(lst, j, ind2)
                else:
                    sub = _Map()
                    m.entries.append((key, sub, i))
                    i = self.parse_map(sub, j, ind2)
                continue
            m.entries.append((key, _Scalar("", "", i + 1), i))
            i += 1

    def parse_list(self, lst, i, indent):
        while True:
            i = self.next_content(i)
            if i is None:
                return self.n
            ind, body = self.info(i)
            if ind < indent:
                return i
            if ind > indent:
                raise StateYamlError("第 %d 行的缩进比列表项更深" % (i + 1))
            if not (body == "-" or body.startswith("- ")):
                return i
            item = body[1:].strip()
            if item == "":
                raise StateYamlError("第 %d 行是空的列表项" % (i + 1))
            km = KEY_RE.match(item)
            if km and not item.startswith(("\"", "'", "[")):
                # 映射项：第一对键值写在“- ”之后，其余键对齐到第一对键
                sub = _Map()
                key = km.group(1).strip()
                rest = (km.group(2) or "").strip()
                dash_col = ind + 1 + (len(body[1:]) - len(body[1:].lstrip(" ")))
                if rest:
                    node = _parse_flow_list(rest, i + 1) if rest.startswith("[") else _parse_scalar(rest, i + 1)
                    sub.entries.append((key, node, i))
                    j = i + 1
                else:
                    j2 = self.next_content(i + 1)
                    if j2 is not None and self.info(j2)[0] > dash_col:
                        raise StateYamlError("第 %d 行的列表项中有空值后又有嵌套内容，本脚本不处理" % (i + 1))
                    sub.entries.append((key, _Scalar("", "", i + 1), i))
                    j = i + 1
                k = self.next_content(j)
                if k is not None:
                    ind3, body3 = self.info(k)
                    if ind3 == dash_col and not (body3 == "-" or body3.startswith("- ")):
                        j = self.parse_map(sub, k, dash_col)
                    elif ind3 > indent and ind3 != dash_col and not (body3 == "-" or body3.startswith("- ") and ind3 < dash_col):
                        if ind3 > dash_col or KEY_RE.match(body3):
                            raise StateYamlError("第 %d 行的缩进与列表项中的键对不上" % (k + 1))
                lst.items.append(sub)
                i = j
                continue
            if item.startswith("["):
                raise StateYamlError("第 %d 行的列表项是流式列表，本脚本不处理" % (i + 1))
            lst.items.append(_parse_scalar(item, i + 1))
            i += 1
            k = self.next_content(i)
            if k is not None and self.info(k)[0] > indent:
                raise StateYamlError("第 %d 行的缩进比列表项更深" % (k + 1))


def parse_state(text, where="state.yaml"):
    try:
        return _Parser(text or "").parse()
    except StateYamlError as e:
        raise StateYamlError("%s：%s。未修改该文件。" % (where, e))


def _unset(v):
    return v == "" or v.startswith("<")


def node_scalar(node):
    if node is None:
        return ""
    if node.kind != "scalar":
        return ""
    return "" if _unset(node.text) else node.text


def top_scalar(text, key, where="state.yaml"):
    root = parse_state(text, where)
    return node_scalar(root.get(key))


def top_list(text, key, where="state.yaml"):
    root = parse_state(text, where)
    n = root.get(key)
    if n is None:
        return []
    if n.kind == "list":
        return [x.text for x in n.items if x.kind == "scalar" and not _unset(x.text)]
    if n.kind == "scalar" and not _unset(n.text):
        return [n.text]
    return []


def nested_scalar(text, parent, key, where="state.yaml"):
    root = parse_state(text, where)
    p = root.get(parent)
    if p is None or p.kind != "map":
        return ""
    return node_scalar(p.get(key))


def _fmt_scalar(v):
    v = str(v)
    if v == "":
        return ""
    if (v[0] in "&*!|>{[\"'#%@\x60-" or v != v.strip() or ": " in v or v.endswith(":") or " #" in v
            or v in ("~", "null", "Null", "NULL", "true", "false", "yes", "no")):
        return json.dumps(v, ensure_ascii=False)
    return v


def _block_end(lines, start, key_indent):
    """键所在行 start 之后，属于该键的值的最后一行之后的位置（不含块末尾的空行和注释行，它们留在原处）。"""
    end = start + 1
    last = start + 1
    while end < len(lines):
        ln = lines[end]
        body, _ = _split_comment(ln)
        if body.strip() == "":
            end += 1
            continue
        ind = len(ln) - len(ln.lstrip(" "))
        if ind > key_indent or (ind == key_indent and body.strip().startswith("-")):
            end += 1
            last = end
            continue
        break
    return last


def _render_list(key, items, indent, item_indent):
    pad = " " * indent
    if not items:
        return ["%s%s: []" % (pad, key)]
    return ["%s%s:" % (pad, key)] + ["%s- %s" % (" " * item_indent, _fmt_scalar(x)) for x in items]


def set_top(text, key, value=None, items=None):
    """设置或删除顶层标量键或标量列表键。value 和 items 都为 None 时删除该键。保留其他行、注释和未知键。
    调用前文件必须能被 parse_state 解析。"""
    text = text or ""
    root = parse_state(text)
    lines = text.split("\n")
    trailing_nl = text.endswith("\n") or text == ""
    if lines and lines[-1] == "" and trailing_nl:
        lines = lines[:-1]
    entry = None
    for k, n, li in root.entries:
        if k == key:
            entry = (n, li)
    if value is None and items is None:
        if entry is None:
            return text
        n, li = entry
        end = _block_end(lines, li, 0)
        del lines[li:end]
    elif items is not None:
        items = list(items)
        if entry is None:
            while lines and lines[-1] == "":
                lines.pop()
            lines += _render_list(key, items, 0, 2)
        else:
            n, li = entry
            if n.kind == "map":
                raise StateYamlError("键 %s 下面是映射，不能写成列表。未修改该文件。" % key)
            item_indent = 2
            if n.kind == "list" and not n.flow:
                end = _block_end(lines, li, 0)
                for ln in lines[li + 1:end]:
                    if ln.lstrip(" ").startswith("-"):
                        item_indent = len(ln) - len(ln.lstrip(" "))
                        break
            end = _block_end(lines, li, 0)
            kept = [ln for ln in lines[li + 1:end] if _split_comment(ln)[0].strip() == ""]
            lines[li:end] = _render_list(key, items, 0, item_indent) + kept
    else:
        newline_val = _fmt_scalar(value)
        if entry is None:
            # 追加：放在文件末尾的注释块之前没有必要；直接放到末尾
            while lines and lines[-1] == "":
                lines.pop()
            lines.append("%s: %s" % (key, newline_val))
        else:
            n, li = entry
            if n.kind != "scalar":
                raise StateYamlError("键 %s 下面是%s，不能写成单个值。未修改该文件。" % (key, "列表" if n.kind == "list" else "映射"))
            ln = lines[li]
            body, comment = _split_comment(ln)
            km = re.match(r"^(\s*%s\s*:)" % re.escape(key), body)
            head = km.group(1) if km else "%s:" % key
            new = head + ((" " + newline_val) if newline_val else "")
            if comment:
                new += "  " + comment.strip() if newline_val else " " + comment.strip()
            end = _block_end(lines, li, 0)
            lines[li:end] = [new]
    return "\n".join(lines) + ("\n" if trailing_nl or lines else "")


def check_state_file(path, expect_scalars=None, expect_lists=None):
    """写回后重新读取并核对。返回错误说明，没有错误时返回空串。"""
    text = read_text(path)
    if text is None:
        return "写回后读不到 %s" % path
    try:
        root = parse_state(text, str(path))
    except StateYamlError as e:
        return "写回后无法解析：%s" % e
    for k, v in (expect_scalars or {}).items():
        got = root.get(k)
        got_text = got.text if (got is not None and got.kind == "scalar") else None
        if got_text != str(v):
            return "写回后 %s 的值是 %r，预期 %r" % (k, got_text, str(v))
    for k, v in (expect_lists or {}).items():
        n = root.get(k)
        got = [x.text for x in n.items] if (n is not None and n.kind == "list") else None
        if got != list(v):
            return "写回后 %s 的列表是 %r，预期 %r" % (k, got, list(v))
    return ""


def state_error_exit(e):
    raise SystemExit("state.yaml 的写法超出本脚本支持的范围，已停止，没有改写：%s" % e)

# ---------------------------------------------------------------- 变更目录

def changes_root(project):
    return Path(project) / ".dev" / "changes"


def load_change(d, archived):
    st = read_text(d / "state.yaml") or ""
    meta = read_text(d / "change.yaml") or ""
    state_error = ""
    for txt, wp in ((st, d / "state.yaml"), (meta, d / "change.yaml")):
        try:
            parse_state(txt, str(wp))
        except StateYamlError as e:
            state_error = (state_error + "；" if state_error else "") + str(e)
    if state_error:
        st = "" if _bad(d / "state.yaml") else st
        meta = "" if _bad(d / "change.yaml") else meta
    date, base = split_dated(d.name)
    info = {
        "dir": d.name,
        "path": str(d),
        "dated": bool(date),
        "archived": archived,
        "has_state": (d / "state.yaml").is_file(),
    }
    for k in ("phase", "status", "level", "next", "priority", "assignee", "creator", "created", "completed",
              "commit", "pr", "parent"):
        info[k] = top_scalar(st, k)
    info["children"] = top_list(st, "children")
    info["branch"] = nested_scalar(st, "workspace", "branch")
    # 旧版本把父子关系写在 change.yaml；state.yaml 没有记录时才读它，并标出来源
    info["legacy_relation"] = False
    if not info["parent"]:
        p = top_scalar(meta, "parent")
        if p:
            info["parent"] = p
            info["legacy_relation"] = True
    if not info["children"]:
        c = top_list(meta, "children")
        if c:
            info["children"] = c
            info["legacy_relation"] = True
    info["context_dump"] = (d / "context.md").is_file()
    info["auto_snapshot"] = (d / "context-auto.md").is_file()
    info["state_error"] = state_error
    return info


def _bad(p):
    try:
        parse_state(read_text(p) or "", str(p))
        return False
    except StateYamlError:
        return True


def require_readable_state(path):
    """要修改的 state.yaml 必须能按支持的结构读出，否则停止并报告。"""
    if Path(path).is_file():
        try:
            parse_state(read_text(path) or "", str(path))
        except StateYamlError as e:
            state_error_exit(e)


def write_state(path, text, expect_scalars=None, expect_lists=None):
    """写入 state.yaml，然后重新读取并核对目标字段；核对不通过时报错。"""
    try:
        parse_state(text, str(path))
    except StateYamlError as e:
        state_error_exit(e)
    write_text(path, text)
    err = check_state_file(path, expect_scalars, expect_lists)
    if err:
        raise SystemExit("写入 %s 后核对失败：%s" % (path, err))


def all_changes(project):
    out = []
    ch = changes_root(project)
    if not ch.is_dir():
        return out
    for d in sorted(ch.iterdir()):
        if d.is_dir() and d.name != "archive":
            out.append(load_change(d, False))
    arc = ch / "archive"
    if arc.is_dir():
        for d in sorted(arc.iterdir()):
            if d.is_dir():
                out.append(load_change(d, True))
    return out


def is_active(c):
    return (not c["archived"]) and c["status"] not in DONE_STATUS


def resolve(project, name, include_archived=True):
    """按目录名精确匹配；否则按去掉 YYYY-MM-DD- 前缀后的名称匹配。返回候选列表。"""
    name = name.strip().strip("/")
    if name.startswith(".dev/changes/"):
        name = name[len(".dev/changes/"):]
    if name.startswith("archive/"):
        name = name[len("archive/"):]
    name = name.strip("/")
    pool = [c for c in all_changes(project) if include_archived or not c["archived"]]
    exact = [c for c in pool if c["dir"] == name]
    if exact:
        # 未归档的优先
        live = [c for c in exact if not c["archived"]]
        return live or exact
    base = split_dated(name)[1]
    m = [c for c in pool if split_dated(c["dir"])[1] == base]
    live = [c for c in m if not c["archived"]]
    return live or m


def resolve_one(project, name, include_archived=False):
    cands = resolve(project, name, include_archived)
    if not cands:
        raise SystemExit("找不到变更：%s。用 list 查看现有变更。" % name)
    if len(cands) > 1:
        raise SystemExit("名称 %s 对应多个变更目录：%s。请给出完整目录名。" % (name, "、".join(c["dir"] for c in cands)))
    return cands[0]


# ---------------------------------------------------------------- 当前变更指针

def runtime_dir(project):
    return Path(project) / ".dev" / RUNTIME_DIR


def safe_key(s):
    return re.sub(r"[^A-Za-z0-9_.\-]", "_", s)[:120]


def session_key(explicit=None):
    if explicit:
        return safe_key(explicit)
    for e in SESSION_ENVS:
        v = os.environ.get(e)
        if v:
            return safe_key(v)
    return ""


def pointer_files(project, key=""):
    """按优先级返回候选指针文件：（路径，说明）。"""
    rt = runtime_dir(project)
    out = []
    if key:
        out.append((rt / "sessions" / key, "会话级指针 .dev/.runtime/sessions/%s" % key))
    out.append((rt / POINTER, "项目指针 .dev/.runtime/current-change"))
    return out


def read_pointer(project, key=""):
    """返回（变更信息或 None，说明）。指针缺失、指向不存在或已不在进行中的变更时视为失效。"""
    notes = []
    for p, label in pointer_files(project, key):
        if not p.is_file():
            continue
        val = (read_text(p) or "").strip().split("\n")[0].strip()
        if not val:
            notes.append("%s 为空，视为失效。" % label)
            continue
        d = changes_root(project) / val
        if not d.is_dir():
            where = "已归档" if (changes_root(project) / "archive" / val).is_dir() else "不存在"
            notes.append("%s 指向的变更 %s %s，视为失效。" % (label, val, where))
            continue
        c = load_change(d, False)
        if not is_active(c):
            notes.append("%s 指向的变更 %s 状态为“%s”，不再是进行中的变更，视为失效。" % (label, val, c["status"] or "未记录"))
            continue
        return c, "当前变更来自%s：%s" % (label, val)
    return None, "；".join(notes) if notes else "没有记录当前变更。"


def current_or_fallback(project, key=""):
    """返回（当前变更或 None，进行中的变更列表，说明）。"""
    c, note = read_pointer(project, key)
    active = [x for x in all_changes(project) if is_active(x)]
    if c:
        return c, active, note
    if len(active) == 1:
        return active[0], active, note + " 项目中只有一个进行中的变更，即 %s。" % active[0]["dir"]
    return None, active, note


RUNTIME_IGNORE_LINE = ".dev/.runtime/"


def _gitignore_pattern_matches(pattern, path, is_dir):
    """判断一条 .gitignore 规则是否匹配 path（相对项目根目录，目录以 / 结尾时去掉）。返回 True/False，无法判断时 None。"""
    import fnmatch
    pat = pattern.rstrip()
    if not pat or pat.startswith("#"):
        return False
    neg = pat.startswith("!")
    if neg:
        pat = pat[1:]
    if pat.startswith("\\"):
        pat = pat[1:]
    dir_only = pat.endswith("/")
    pat = pat.rstrip("/")
    if not pat:
        return False
    anchored = pat.startswith("/") or "/" in pat
    pat = pat.lstrip("/")
    # 把 gitignore 通配转成正则
    rx = ""
    i = 0
    while i < len(pat):
        c = pat[i]
        if pat.startswith("**/", i):
            rx += "(?:.*/)?"
            i += 3
            continue
        if pat.startswith("**", i):
            rx += ".*"
            i += 2
            continue
        if c == "*":
            rx += "[^/]*"
        elif c == "?":
            rx += "[^/]"
        elif c == "[":
            j = pat.find("]", i + 1)
            if j < 0:
                rx += re.escape(c)
            else:
                rx += pat[i:j + 1]
                i = j
        else:
            rx += re.escape(c)
        i += 1
    if anchored:
        full = "^" + rx + "$"
    else:
        full = "^(?:.*/)?" + rx + "$"
    target = path.rstrip("/")
    m = re.match(full, target) is not None
    if m and dir_only and not is_dir:
        m = False
    # 目录被忽略时，其中的内容也被忽略：检查 path 的各级父目录
    if not m:
        parts = target.split("/")
        for k in range(1, len(parts)):
            if re.match(full, "/".join(parts[:k])):
                m = True
                break
    if not m:
        return False
    return "neg" if neg else True


def project_gitignore_ignores_runtime(project):
    """只看项目根目录的 .gitignore。返回 True（已被忽略）、False（没有被忽略）。"""
    gi = Path(project) / ".gitignore"
    if not gi.is_file():
        return False
    text = read_text(gi)
    if text is None:
        return False
    ignored = False
    for raw in text.split("\n"):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        for probe, is_dir in ((".dev/.runtime", True), (".dev/.runtime/current-change", False)):
            r = _gitignore_pattern_matches(line, probe, is_dir)
            if r == "neg":
                ignored = False
            elif r is True:
                ignored = True
    return ignored


def ensure_runtime_ignored(project):
    """创建运行状态后，确保项目 .gitignore 忽略 .dev/.runtime/。只追加一行，不改已有行；没有 .gitignore 时新建。"""
    if project_gitignore_ignores_runtime(project):
        return ""
    gi = Path(project) / ".gitignore"
    try:
        if gi.exists() and not gi.is_file():
            return "注意：%s 不是普通文件，没有写入忽略规则。请自行确认 .dev/.runtime/ 不被提交。" % gi
        if gi.is_file():
            old = gi.read_text(encoding="utf-8")
            sep = "" if old == "" or old.endswith("\n") else "\n"
            with gi.open("a", encoding="utf-8") as f:
                f.write(sep + RUNTIME_IGNORE_LINE + "\n")
            # 核对：已有内容不变，只多了一行
            new = gi.read_text(encoding="utf-8")
            if not new.startswith(old) or new[len(old):] != sep + RUNTIME_IGNORE_LINE + "\n":
                return "注意：写入 .gitignore 后核对不一致，请检查 .gitignore。"
            return "已在 .gitignore 末尾追加一行 %s（原有内容不变）。" % RUNTIME_IGNORE_LINE
        gi.write_text(RUNTIME_IGNORE_LINE + "\n", encoding="utf-8")
        return "已新建 .gitignore，写入 %s。" % RUNTIME_IGNORE_LINE
    except OSError as e:
        return "注意：无法写入 .gitignore（%s）。请自行加入 %s。" % (e, RUNTIME_IGNORE_LINE)


# ---------------------------------------------------------------- 命令

def cmd_list(args, project):
    cs = all_changes(project)
    if not args.all:
        cs = [c for c in cs if not c["archived"]]
    cur, _, _ = current_or_fallback(project, session_key(args.session))
    ptr, _ = read_pointer(project, session_key(args.session))
    for c in cs:
        c["current"] = bool(ptr and ptr["dir"] == c["dir"])
    if args.json:
        print(json.dumps({"project": str(project), "changes": cs}, ensure_ascii=False, indent=2))
        return 0
    if not cs:
        print("项目中没有%s变更。" % ("" if args.all else "未归档的"))
        return 0
    print("项目：%s" % project)
    for c in cs:
        flags = []
        if c["current"]:
            flags.append("当前")
        if c["archived"]:
            flags.append("已归档")
        if not c["dated"]:
            flags.append("无日期前缀")
        rel = []
        if c["parent"]:
            rel.append("父：%s" % c["parent"])
        if c["children"]:
            rel.append("子：%s" % "、".join(c["children"]))
        extra = []
        if c["priority"]:
            extra.append("优先级 %s" % c["priority"])
        if c["assignee"]:
            extra.append("负责人 %s" % c["assignee"])
        print("- %s%s：阶段 %s，状态 %s，级别 %s%s%s" % (
            c["dir"], ("（%s）" % "，".join(flags)) if flags else "",
            c["phase"] or "?", c["status"] or "?", c["level"] or "?",
            ("，" + "，".join(extra)) if extra else "",
            ("；" + "；".join(rel)) if rel else ""))
    return 0


def cmd_current(args, project):
    key = session_key(args.session)
    if args.action == "set":
        if not args.change:
            raise SystemExit("用法：current set <变更>")
        c = resolve_one(project, args.change, include_archived=False)
        if not is_active(c):
            raise SystemExit("变更 %s 的状态是“%s”，不是进行中的变更，不记为当前变更。" % (c["dir"], c["status"]))
        target = pointer_files(project, key)[0][0]
        write_text(target, c["dir"] + "\n")
        print("已记录当前变更：%s → %s" % (target.relative_to(project).as_posix(), c["dir"]))
        msg = ensure_runtime_ignored(project)
        if msg:
            print(msg)
        return 0
    if args.action == "clear":
        removed = []
        targets = [pointer_files(project, key)[0][0]] if (key and not args.all_sessions) else \
            [p for p, _ in pointer_files(project, "")]
        if args.all_sessions:
            sd = runtime_dir(project) / "sessions"
            if sd.is_dir():
                targets += sorted(sd.iterdir())
        for p in targets:
            if p.is_file():
                p.unlink()
                removed.append(p.relative_to(project).as_posix())
        print("已清除：%s" % ("、".join(removed) if removed else "（没有记录当前变更）"))
        return 0
    c, active, note = current_or_fallback(project, key)
    if args.json:
        print(json.dumps({"current": c, "active": [x["dir"] for x in active], "note": note}, ensure_ascii=False, indent=2))
        return 0
    print(note)
    if c:
        print("当前变更：.dev/changes/%s/" % c["dir"])
    elif active:
        print("进行中的变更有 %d 个，无法确定当前变更：" % len(active))
        for x in active:
            print("- %s：阶段 %s，状态 %s" % (x["dir"], x["phase"] or "?", x["status"] or "?"))
    else:
        print("项目中没有进行中的变更。")
    return 0


def system_root():
    return Path(__file__).resolve().parent.parent


def new_state_text(name, date, opts, parent_dir=None):
    """生成没有占位文字的 state.yaml。只写已知字段；未知的可选字段不写，由后续步骤补写。"""
    L = [
        "# 变更状态文件，由 changes.py new 生成。这里只写已知字段；其余字段在后续步骤中补写。",
        "# 字段含义见体系的 templates/state.yaml。",
        "change: %s" % _fmt_scalar(name),
    ]
    if opts.get("scenario"):
        L.append("scenario: %s" % _fmt_scalar(opts["scenario"]))
    if opts.get("level"):
        L.append("level: %s" % _fmt_scalar(opts["level"]))
    L += [
        "phase: 规格",
        "status: 进行中",
        "next: 编写提案和增量规格（dev-spec）",
        "tasks:",
        "  total: 0",
        "  done: 0",
        "created: %s" % date,
        "updated: %s" % now_str(),
    ]
    for k in ("priority", "creator", "assignee"):
        if opts.get(k):
            L.append("%s: %s" % (k, _fmt_scalar(opts[k])))
    if parent_dir:
        L.append("parent: %s" % _fmt_scalar(parent_dir))
    return "\n".join(L) + "\n"


def cmd_new(args, project):
    name = args.name.strip()
    date = args.date or today()
    if not valid_date(date):
        raise SystemExit("日期格式应为 YYYY-MM-DD：%s" % date)
    d0, base = split_dated(name)
    if d0:
        # 用户给了带日期的完整目录名：沿用其中的日期，不再叠加
        date, name = d0, base
    if not NAME_RE.match(name) or name == "archive":
        raise SystemExit("变更名必须是小写字母、数字和连字符（kebab-case），且不能是 archive：%s" % args.name)
    existing = [c for c in all_changes(project) if not c["archived"] and split_dated(c["dir"])[1] == name]
    if existing:
        raise SystemExit("同名变更已存在：%s。建议继续那个变更，不要重复创建。" % "、".join(".dev/changes/%s/" % c["dir"] for c in existing))
    parent = None
    if args.parent:
        parent = resolve_one(project, args.parent, include_archived=False)
        if parent.get("state_error"):
            state_error_exit(parent["state_error"])
        if parent["parent"]:
            raise SystemExit("父变更 %s 本身是 %s 的子变更。只支持一层父子关系。" % (parent["dir"], parent["parent"]))
        require_readable_state(Path(parent["path"]) / "state.yaml")
    dirname = "%s-%s" % (date, name)
    d = changes_root(project) / dirname
    if d.exists():
        raise SystemExit("目录已存在：%s" % d)
    opts = {k: getattr(args, k) for k in ("priority", "creator", "assignee", "level", "scenario")}
    st = new_state_text(name, date, opts, parent["dir"] if parent else None)
    expect = {"change": name, "phase": "规格", "status": "进行中", "created": date}
    for k, v in opts.items():
        if v:
            expect[k] = v
    if parent:
        expect["parent"] = parent["dir"]
    d.mkdir(parents=True)
    write_state(d / "state.yaml", st, expect)
    print("已创建变更目录：.dev/changes/%s/" % dirname)
    if parent:
        pst_path = Path(parent["path"]) / "state.yaml"
        pst = read_text(pst_path) or ""
        kids = top_list(pst, "children") or list(parent["children"])
        if dirname not in kids:
            kids.append(dirname)
        write_state(pst_path, set_top(pst, "children", items=kids), None, {"children": kids})
        print("已记录父子关系：%s 的子变更加入 %s" % (parent["dir"], dirname))
    if not args.no_current:
        key = session_key(args.session)
        target = pointer_files(project, key)[0][0]
        write_text(target, dirname + "\n")
        print("已记录当前变更：%s" % target.relative_to(project).as_posix())
        msg = ensure_runtime_ignored(project)
        if msg:
            print(msg)
    return 0


def cmd_link(args, project):
    parent = resolve_one(project, args.parent, include_archived=False)
    if parent.get("state_error"):
        state_error_exit(parent["state_error"])
    if parent["parent"]:
        raise SystemExit("父变更 %s 本身是 %s 的子变更。只支持一层父子关系。" % (parent["dir"], parent["parent"]))
    pst_path = Path(parent["path"]) / "state.yaml"
    require_readable_state(pst_path)
    pst = read_text(pst_path) or ""
    kids = top_list(pst, "children") or list(parent["children"])
    todo = []
    for name in args.children:
        c = resolve_one(project, name, include_archived=True)
        if c.get("state_error"):
            state_error_exit(c["state_error"])
        if c["dir"] == parent["dir"]:
            raise SystemExit("变更不能是自己的父变更：%s" % c["dir"])
        if c["children"]:
            raise SystemExit("%s 已有子变更，不能再作为子变更。只支持一层父子关系。" % c["dir"])
        if c["parent"] and c["parent"] not in (parent["dir"], split_dated(parent["dir"])[1]):
            raise SystemExit("%s 已属于父变更 %s。要改挂到别的父变更，先手动修改它的 state.yaml。" % (c["dir"], c["parent"]))
        require_readable_state(Path(c["path"]) / "state.yaml")
        todo.append(c)
    # 全部检查通过后再写入，避免只写了一部分
    for c in todo:
        cst_path = Path(c["path"]) / "state.yaml"
        write_state(cst_path, set_top(read_text(cst_path) or "", "parent", parent["dir"]), {"parent": parent["dir"]})
        if c["dir"] not in kids:
            kids.append(c["dir"])
        print("已记录：%s 是 %s 的子变更" % (c["dir"], parent["dir"]))
    write_state(pst_path, set_top(pst, "children", items=kids), None, {"children": kids})
    return 0


def archive_target_name(dirname, date):
    """已以 YYYY-MM-DD- 开头的目录名原样使用，否则加上日期前缀。不叠加第二个日期。"""
    d, _ = split_dated(dirname)
    return dirname if d else "%s-%s" % (date, dirname)


def cmd_archive(args, project):
    c = resolve_one(project, args.change, include_archived=True)
    if c["archived"]:
        raise SystemExit("变更 %s 已经在归档目录中。" % c["dir"])
    date = args.date or today()
    if not valid_date(date):
        raise SystemExit("日期格式应为 YYYY-MM-DD：%s" % date)
    target_name = archive_target_name(c["dir"], date)
    target = changes_root(project) / "archive" / target_name
    if target.exists():
        raise SystemExit("归档目标已存在：.dev/changes/archive/%s/。保持变更目录原位，请先处理冲突（重命名已有归档或本变更）。" % target_name)
    require_readable_state(Path(c["path"]) / "state.yaml")
    undone = []
    for k in c["children"]:
        kc = resolve(project, k, include_archived=False)
        if kc:
            undone.append(kc[0]["dir"])
    print("归档：.dev/changes/%s/ → .dev/changes/archive/%s/" % (c["dir"], target_name))
    if target_name == c["dir"]:
        print("目录名已带 YYYY-MM-DD 前缀，归档时保持原名，不再加日期。")
    if undone:
        print("注意：子变更 %s 尚未归档。子变更可以独立归档，这里只提醒，不阻止。" % "、".join(undone))
    if args.dry_run:
        print("dry-run：没有移动。")
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(c["path"], str(target))
    st_path = target / "state.yaml"
    st = read_text(st_path)
    if st is not None:
        try:
            st = set_top(st, "status", "已归档")
            if not top_scalar(st, "completed"):
                st = set_top(st, "completed", date)
            completed = top_scalar(st, "completed") or (parse_state(st).get("completed").text if parse_state(st).get("completed") else "")
        except StateYamlError as e:
            state_error_exit(e)
        write_state(st_path, st, {"status": "已归档"})
    # 清除指向该变更的指针
    cleared = []
    rt = runtime_dir(project)
    ptrs = [rt / POINTER] + (sorted((rt / "sessions").iterdir()) if (rt / "sessions").is_dir() else [])
    for p in ptrs:
        if p.is_file() and (read_text(p) or "").strip() == c["dir"]:
            p.unlink()
            cleared.append(p.relative_to(project).as_posix())
    print("已归档。" + ("state.yaml 标记为“已归档”。" if st is not None else "该目录没有 state.yaml。"))
    if cleared:
        print("已清除指向它的当前变更记录：%s" % "、".join(cleared))
    if c["parent"]:
        print("它属于父变更 %s；父变更的 children 记录保留目录名 %s，归档后在 .dev/changes/archive/ 下查找。" % (c["parent"], c["dir"]))
    print("本脚本只移动目录，不合并增量规格。合并主规格仍按 dev-archive 的步骤进行。")
    return 0


def task_counts(d):
    t = read_text(Path(d) / "tasks.md")
    if t is None:
        return None
    total = done = 0
    for ln in t.split("\n"):
        m = re.match(r"^\s*[-*]\s+\[(.)\]\s+\d+(\.\d+)*", ln)
        if m:
            total += 1
            if m.group(1) in ("x", "X"):
                done += 1
    return done, total


def cmd_summary(args, project):
    key = session_key(args.session)
    if args.change:
        c = resolve_one(project, args.change, include_archived=True)
        note = "用户指定的变更。"
    else:
        c, active, note = current_or_fallback(project, key)
    L = ["项目：%s" % project, note]
    if c:
        d = Path(c["path"])
        L.append("变更：.dev/changes/%s%s/" % ("archive/" if c["archived"] else "", c["dir"]))
        L[-1] = "- 阶段 %s，状态 %s，级别 %s" % (c["phase"] or "?", c["status"] or "?", c["level"] or "?")
        tc = task_counts(d)
        if tc:
            L.append("- 任务：%d/%d 已完成（以 tasks.md 复选框为准）" % (tc[0], tc[1]))
        if c["next"]:
            L.append("- 下一步：%s" % c["next"])
        meta = [("%s %s" % (lab, c[k])) for k, lab in (("priority", "优先级"), ("assignee", "负责人"), ("created", "创建"),
                                                     ("completed", "完成"), ("branch", "分支"), ("commit", "提交"), ("pr", "PR")) if c[k] and not c[k].startswith("<")]
        if meta:
            L.append("- " + "，".join(meta))
        if c["parent"] or c["children"]:
            L.append("- 父子关系：%s%s%s" % (("父变更 %s" % c["parent"]) if c["parent"] else "",
                                       "；" if c["parent"] and c["children"] else "",
                                       ("子变更 %s" % "、".join(c["children"])) if c["children"] else ""))
            for k in c["children"]:
                kc = resolve(project, k, include_archived=True)
                if kc:
                    x = kc[0]
                    L.append("  - %s%s：阶段 %s，状态 %s" % (x["dir"], "（已归档）" if x["archived"] else "", x["phase"] or "?", x["status"] or "?"))
                else:
                    L.append("  - %s：找不到对应目录" % k)
        L.append("- 知识转储 context.md：%s；自动快照 context-auto.md：%s" % ("有" if c["context_dump"] else "无", "有" if c["auto_snapshot"] else "无"))
    j = Path(project) / ".dev" / "journal" / "context-auto.md"
    if j.is_file():
        L.append(".dev/journal/context-auto.md 存在（多个进行中变更或没有变更时的自动快照）。")
    others = [x for x in all_changes(project) if is_active(x) and (not c or x["dir"] != c["dir"])]
    if others:
        L.append("其他进行中的变更：%s" % "、".join(x["dir"] for x in others))
    try:
        r = subprocess.run(["git", "-C", str(project), "status", "--short", "--branch"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        if r.returncode == 0:
            g = r.stdout.decode("utf-8", "replace").strip().split("\n")
            L.append("git：%s%s" % (g[0], ("；未提交改动 %d 项" % (len(g) - 1)) if len(g) > 1 else "；没有未提交改动"))
    except Exception:
        pass
    print("\n".join(L))
    return 0


def cmd_resolve(args, project):
    cands = resolve(project, args.name, include_archived=True)
    if not cands:
        print("找不到变更：%s" % args.name)
        return 1
    for c in cands:
        print(".dev/changes/%s%s/" % ("archive/" if c["archived"] else "", c["dir"]))
    return 0 if len(cands) == 1 else 2


def main(argv=None):
    ap = argparse.ArgumentParser(description="管理项目 .dev/changes/ 中的变更（system-v15）")
    ap.add_argument("--project", default=None, help="项目目录，默认从当前目录向上找 .dev/")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("list", help="列出变更")
    p.add_argument("--all", action="store_true", help="包括已归档变更")
    p.add_argument("--json", action="store_true")
    p.add_argument("--session", default=None)
    p = sub.add_parser("current", help="显示、设置或清除当前变更")
    p.add_argument("action", nargs="?", choices=["show", "set", "clear"], default="show")
    p.add_argument("change", nargs="?")
    p.add_argument("--session", default=None, help="会话键：为这个会话单独记录当前变更")
    p.add_argument("--all-sessions", action="store_true", help="clear 时同时清除所有会话级记录")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("new", help="按 YYYY-MM-DD-<变更名> 创建变更目录和 state.yaml")
    p.add_argument("name")
    p.add_argument("--date", default=None)
    p.add_argument("--parent", default=None)
    p.add_argument("--level", default=None)
    p.add_argument("--scenario", default=None)
    p.add_argument("--priority", default=None)
    p.add_argument("--creator", default=None)
    p.add_argument("--assignee", default=None)
    p.add_argument("--no-current", action="store_true", help="创建后不把它记为当前变更")
    p.add_argument("--session", default=None)
    p = sub.add_parser("link", help="记录父子关系")
    p.add_argument("parent")
    p.add_argument("children", nargs="+")
    p = sub.add_parser("archive", help="把变更目录移入归档目录（不合并规格）")
    p.add_argument("change")
    p.add_argument("--date", default=None, help="无日期前缀的目录归档时使用的日期，默认今天")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("summary", help="当前变更或指定变更的简短上下文摘要")
    p.add_argument("change", nargs="?")
    p.add_argument("--session", default=None)
    p = sub.add_parser("resolve", help="把变更名解析成目录")
    p.add_argument("name")
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 2
    project = Path(args.project).resolve() if args.project else find_project(os.getcwd())
    check_not_home(project)
    if not (project / ".dev").is_dir():
        raise SystemExit("没有找到项目的 .dev/：%s。先执行 /dev-init，或用 --project 指定项目。" % project)
    return {"list": cmd_list, "current": cmd_current, "new": cmd_new, "link": cmd_link,
            "archive": cmd_archive, "summary": cmd_summary, "resolve": cmd_resolve}[args.cmd](args, project)


if __name__ == "__main__":
    sys.exit(main())
