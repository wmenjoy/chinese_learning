#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
管理页面（system-v31：主看板只读；配置区可写。源自 system-v18 生成静态页面；system-v21 起默认启动本机只读服务。只用 Python 3 标准库，3.8 及以上）。
system-v22：记忆按包和层分组，显示文档标题、索引中的说明和更新时间，并单独列出 .dev/journal/ 会话日志；
最近归档的变更默认展开目标和进度；当前变更只按明确的当前变更记录标记，记录缺失时不再退回唯一一个进行中的变更。

读取项目 .dev/ 中的文件，生成中文 HTML 页面：变更按阶段排列的看板、每个变更的目标与进度、
项目记忆（经验库、术语表、架构决定记录、会话日志）。页面只是 .dev/ 的查看层，不保存另一份目标、进度或记忆；
文件是唯一依据。脚本不修改任何源文件，不写 .gitignore。

默认（不带 --static、不带 --output）：在前台启动一个只读的本机服务，只监听 127.0.0.1。每次打开或刷新页面时
重新读取 .dev/ 并生成当前页面，不依赖以前写出的 dashboard.html。页面开着时每 15 秒自动重新读取一次。
地址形如 http://127.0.0.1:<端口>/p/<项目标识>/，项目标识由项目目录的绝对路径算出；请求里的项目标识与本服务
的项目不一致时返回 404，不会悄悄显示别的项目。默认端口 8765 被占用时自动改用空闲端口，并打印实际地址。
主看板只读；配置区（/config）允许经 Host/Origin/Token 校验的 POST 保存配置。按 Ctrl+C 停止。它不是常驻守护进程。

--static 或 --output：保留原来的静态导出，只写一个输出文件，默认是 .dev/.runtime/dashboard.html。
静态页面里的报告链接按相对 .dev/.runtime/ 生成；服务模式下改为只显示报告路径。

脚本不会被安装、初始化、钩子或任何技能自动运行。只有用户要求查看页面时才手动运行。
脚本属于工具体系：项目级安装在 .dev/system/scripts/，用户级安装在 ~/.dev-system/scripts/。

用法（在项目根目录运行；多仓库时在规划仓运行；不在根目录时用 --project 指定）：
  dashboard.py [--project 项目目录] [--port 端口] [--refresh 秒数] [--archived]          启动本机只读服务
  dashboard.py --static [--project 项目目录] [--output 输出文件] [--archived]           导出静态页面
"""
import argparse
import datetime
import errno
import hashlib
import json
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import html
import importlib.util
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load_changes():
    p = HERE / "changes.py"
    spec = importlib.util.spec_from_file_location("dev_changes", str(p))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = _load_changes()

try:
    import dashboard_config as DCFG
except Exception:
    DCFG = None
try:
    import projects_registry as PREF
except Exception:
    PREF = None

# 看板的列。每列只对应 state.yaml 里已有的 phase 取值（见 templates/state.yaml），不新增阶段。
COLUMNS = [
    ("澄清", ["路由", "澄清"]),
    ("规格", ["规格"]),
    ("计划", ["计划", "待确认", "已确认"]),
    ("实现", ["实现", "排错"]),
    ("验证", ["验证"]),
    ("审查", ["审查"]),
    ("收尾", ["归档", "写回", "收尾", "已完成"]),
]
KNOWN_PHASES = {p for _, ps in COLUMNS for p in ps}
MAX_MEM_CHARS = 6000


def esc(s):
    return html.escape(s or "", quote=True)


def read(p):
    return C.read_text(p) or ""


def rel(project, p):
    try:
        return Path(p).resolve().relative_to(Path(project).resolve()).as_posix()
    except Exception:
        return str(p)


# ---------- 极简 Markdown 渲染（只做标题、列表、表格、代码块、段落；其余按纯文本） ----------
def _inline(s):
    s = esc(s)
    s = re.sub(r"\x60([^\x60]+)\x60", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    return s


def md(text, limit=None):
    if text is None:
        return ""
    truncated = False
    if limit and len(text) > limit:
        text = text[:limit]
        truncated = True
    out = []
    lines = text.split("\n")
    i = 0
    in_code = False
    list_open = False
    para = []

    def close_para():
        if para:
            out.append("<p>" + "<br>".join(_inline(x) for x in para) + "</p>")
            para.clear()

    def close_list():
        nonlocal list_open
        if list_open:
            out.append("</ul>")
            list_open = False

    while i < len(lines):
        ln = lines[i]
        if ln.strip().startswith("\x60\x60\x60"):
            close_para(); close_list()
            if in_code:
                out.append("</code></pre>")
                in_code = False
            else:
                out.append("<pre><code>")
                in_code = True
            i += 1
            continue
        if in_code:
            out.append(esc(ln) + "\n")
            i += 1
            continue
        if not ln.strip():
            close_para(); close_list()
            i += 1
            continue
        if ln.lstrip().startswith("<!--"):
            # 跳过注释（可能跨行）
            while i < len(lines) and "-->" not in lines[i]:
                i += 1
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if m:
            close_para(); close_list()
            lvl = min(len(m.group(1)) + 2, 6)
            out.append("<h%d>%s</h%d>" % (lvl, _inline(m.group(2)), lvl))
            i += 1
            continue
        if ln.lstrip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1]):
            close_para(); close_list()
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append(lines[i])
                i += 1
            out.append("<table>")
            for k, r in enumerate(rows):
                if k == 1:
                    continue
                cells = [c.strip() for c in r.strip().strip("|").split("|")]
                tag = "th" if k == 0 else "td"
                out.append("<tr>" + "".join("<%s>%s</%s>" % (tag, _inline(c), tag) for c in cells) + "</tr>")
            out.append("</table>")
            continue
        m = re.match(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$", ln)
        if m:
            close_para()
            if not list_open:
                out.append("<ul>")
                list_open = True
            item = m.group(1)
            cb = re.match(r"^\[(.)\]\s*(.*)$", item)
            if cb:
                mark = "☑" if cb.group(1) in ("x", "X") else "☐"
                item_html = mark + " " + _inline(cb.group(2))
            else:
                item_html = _inline(item)
            out.append("<li>" + item_html + "</li>")
            i += 1
            continue
        close_list()
        if re.match(r"^\s*(-{3,}|\*{3,})\s*$", ln):
            close_para()
            out.append("<hr>")
            i += 1
            continue
        para.append(ln.strip())
        i += 1
    close_para(); close_list()
    if in_code:
        out.append("</code></pre>")
    if truncated:
        out.append('<p class="muted">（内容较长，只显示前 %d 个字符，完整内容见原文件）</p>' % limit)
    return "\n".join(out)


def section(text, title):
    """取出 Markdown 中标题文字以 title 开头的一节（到同级或更高级标题为止）。"""
    lines = (text or "").split("\n")
    start = None
    level = 0
    fence = False
    for i, ln in enumerate(lines):
        if ln.strip().startswith("\x60\x60\x60"):
            fence = not fence
        if fence:
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if not m:
            continue
        if start is None:
            if m.group(2).strip().startswith(title):
                start = i + 1
                level = len(m.group(1))
        elif len(m.group(1)) <= level:
            return "\n".join(lines[start:i]).strip()
    if start is None:
        return None
    return "\n".join(lines[start:]).strip()


def strip_placeholders(text):
    """模板占位（整行只有 <...>）不算内容。"""
    if text is None:
        return None
    kept = [l for l in text.split("\n") if not re.match(r"^\s*(?:[-*]\s+)?(?:\*\*[^*]+\*\*[:：]?)?\s*<[^>]*>\s*$", l)]
    t = "\n".join(kept).strip()
    return t


# ---------- 数据收集 ----------
def task_lines(d):
    t = read(Path(d) / "tasks.md")
    out = []
    for ln in t.split("\n"):
        m = re.match(r"^\s*[-*]\s+\[(.)\]\s+(\d+(?:\.\d+)*.*)$", ln)
        if m:
            out.append((m.group(1) in ("x", "X"), m.group(2).strip()))
    return out


def approvals(state_text):
    root = None
    try:
        root = C.parse_state(state_text, "state.yaml")
    except Exception:
        return []
    n = root.get("approvals") if root is not None else None
    res = []
    if n is not None and getattr(n, "kind", "") == "list":
        for it in n.items:
            if getattr(it, "kind", "") == "map":
                parts = []
                for k in ("what", "by", "at"):
                    v = C.node_scalar(it.get(k)) if it.get(k) is not None else ""
                    if v:
                        parts.append(v)
                if parts:
                    res.append(" · ".join(parts))
    return res


def collect_change(project, c):
    d = Path(c["path"])
    prop = read(d / "proposal.md")
    goal = None
    goal_src = ""
    if prop.strip():
        why = strip_placeholders(section(prop, "为什么"))
        what = strip_placeholders(section(prop, "改什么"))
        goal = {"为什么": why, "改什么": what}
        goal_src = "proposal.md"
    st = read(d / "state.yaml")
    info = dict(c)
    info["dir_path"] = d
    info["goal"] = goal
    info["goal_src"] = goal_src
    info["proposal_exists"] = bool(prop.strip())
    info["tasks"] = task_lines(d)
    info["counts"] = C.task_counts(d)
    info["progress"] = read(d / "progress.md")
    info["approvals"] = approvals(st)
    info["blocked_by"] = C.top_scalar(st, "blocked_by") if st else ""
    reps = []
    for name, label in (("review-requirements.md", "需求审查"), ("review-design.md", "设计审查"),
                        ("review-plan.md", "计划审查"), ("verification.md", "验证报告"), ("review.md", "代码审查")):
        if (d / name).is_file():
            reps.append((label, name))
    info["reports"] = reps
    return info


def mtime_str(p):
    try:
        return datetime.datetime.fromtimestamp(Path(p).stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def doc_title(p):
    """文档标题：第一个 Markdown 标题；没有时用文件名。"""
    for ln in read(p).split("\n"):
        m = re.match(r"^#{1,6}\s+(.*?)\s*#*\s*$", ln.strip())
        if m and m.group(1).strip():
            return m.group(1).strip()
    return Path(p).stem


def _cell_name(c):
    c = c.strip()
    m = re.search(r"\]\(([^)]+)\)", c)
    if m:
        c = m.group(1)
    return c.strip("` ").split("#")[0].strip()


def index_descriptions(index_path):
    """从目录 index.md 中取各文件的说明：表格（文件 | 内容）或列表（- file.md：说明 / - [标题](file.md)：说明）。"""
    out = {}
    if not index_path or not Path(index_path).is_file():
        return out
    for ln in read(index_path).split("\n"):
        t = ln.strip()
        if t.startswith("|") and not re.match(r"^\|?\s*:?-{2,}", t):
            cells = [c.strip() for c in t.strip("|").split("|")]
            if len(cells) >= 2 and cells[0] not in ("文件", "文档", "路径"):
                name = _cell_name(cells[0])
                if name.endswith(".md"):
                    out.setdefault(name, cells[1])
                    out.setdefault(Path(name).name, cells[1])
            continue
        m = re.match(r"^[-*+]\s+(?:\[[^\]]*\]\(([^)]+)\)|`?([^`\s：:—]+\.md)`?)\s*(?:[:：]|\s[—-]\s|—)\s*(.+)$", t)
        if m:
            name = (m.group(1) or m.group(2)).split("#")[0]
            out.setdefault(name, m.group(3).strip())
            out.setdefault(Path(name).name, m.group(3).strip())
    return out


def memory_entry(project, p, desc="", is_index=False):
    title = doc_title(p)
    summ = ("索引：" if is_index else "") + esc(title)
    if desc and desc.strip() != title.strip():
        summ += ' <span class="desc">— %s</span>' % esc(desc)
    meta = '<span class="muted path">%s ｜ 更新：%s</span>' % (esc(rel(project, p)), esc(mtime_str(p) or "未知"))
    if "knowledge" in Path(p).parts or "guides" in Path(p).parts:
        try:
            meta += size_badge(file_size_info(p, MEMORY_LIMIT))
        except Exception:
            pass
    return "<details%s><summary>%s %s</summary>%s</details>" % (" open" if is_index else "", summ, meta, md(read(p), MAX_MEM_CHARS))


def group_label(parts):
    if not parts:
        return "经验库根目录"
    if len(parts) == 1:
        return ("思考清单 " if parts[0] == "guides" else "目录 ") + parts[0]
    return "包 %s / 层 %s" % (parts[0], "/".join(parts[1:]))


def render_dir_group(project, label, d, files):
    """一个目录一组：index.md 放在最前并默认展开，其余按文件名排列。"""
    desc = index_descriptions(d / "index.md")
    idx_files = [q for q in files if q.name == "index.md" and q.parent == d]
    rest = [q for q in files if q not in idx_files]
    latest = max((mtime_str(q) for q in files), default="")
    h = ['<div class="memgroup"><h4>%s <span class="muted">%s ｜ %d 个文件%s</span></h4>' % (
        esc(label), esc(rel(project, d) + "/"), len(files), (" ｜ 最近更新：" + esc(latest)) if latest else "")]
    for q in idx_files:
        h.append(memory_entry(project, q, is_index=True))
    if not idx_files:
        h.append('<p class="muted">这个目录没有 index.md。</p>')
    for q in rest:
        key = q.relative_to(d).as_posix()
        h.append(memory_entry(project, q, desc.get(key) or desc.get(q.name) or ""))
    h.append("</div>")
    return "\n".join(h)


def by_dir(files):
    groups = {}
    for q in files:
        groups.setdefault(q.parent, []).append(q)
    return sorted(groups.items(), key=lambda kv: kv[0].as_posix())


def glossary_terms(files):
    """术语表中的术语数：粗体名称后跟冒号的行（模板写法 **术语**：）。"""
    n = 0
    for q in files:
        if q.name == "GLOSSARY-MAP.md":
            continue
        for ln in read(q).split("\n"):
            if re.match(r"^\s*\*\*[^*]+\*\*\s*[:：]", ln) and "<术语>" not in ln:
                n += 1
    return n


def glossary_decisions(project):
    """各变更（含已归档）progress.md 中关于术语表的已记录判断。只读取，不补写。"""
    out = []
    for c in C.all_changes(project):
        q = Path(c["path"]) / "progress.md"
        if not q.is_file():
            continue
        for ln in read(q).split("\n"):
            t = ln.strip().lstrip("-* ").strip()
            if "术语表" in t and "<" not in t:
                out.append((c["dir"], rel(project, q), t))
    return out


def journal_mentions(journal_files, c):
    names = {c["dir"], C.split_dated(c["dir"])[1]}
    for q in journal_files:
        t = read(q)
        if any(n and n in t for n in names):
            return True
    return False



def memory_files(project):
    dev = Path(project) / ".dev"
    groups = []
    kn = dev / "knowledge"
    files = []
    if kn.is_dir():
        for p in sorted(kn.rglob("*.md")):
            files.append(p)
    groups.append(("经验库 .dev/knowledge/", files))
    gl = dev / "glossary"
    groups.append(("术语表 .dev/glossary/", sorted(gl.rglob("*.md")) if gl.is_dir() else []))
    dc = dev / "decisions"
    groups.append(("架构决定记录 .dev/decisions/", sorted(dc.rglob("*.md")) if dc.is_dir() else []))
    specs = dev / "specs"
    spec_files = sorted(specs.rglob("spec.md")) if specs.is_dir() else []
    return groups, spec_files


# ---------- 记忆文件体积体检（system-v27 补充，只读） ----------
# 默认阈值：.dev/README.md 超过 200 行或约 2500 token；单个经验库 / 思考清单文件超过 300 行或约 3500 token。
README_LIMIT = (200, 2500)
MEMORY_LIMIT = (300, 3500)
SIZE_HINT = "体积偏大，建议拆分或改为索引"


def estimate_tokens(text):
    """粗略 token 估算：CJK 字符每个约 1 token，其余字符约每 4 个 1 token。"""
    cjk = 0
    other = 0
    for ch in text:
        o = ord(ch)
        if 0x2E80 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF or 0x20000 <= o <= 0x2FA1F:
            cjk += 1
        else:
            other += 1
    return cjk + (other + 3) // 4


def file_size_info(p, limit):
    text = read(p)
    lines = len(text.splitlines())
    tokens = estimate_tokens(text)
    return {"lines": lines, "tokens": tokens, "oversized": lines > limit[0] or tokens > limit[1]}


def size_badge(info):
    s = ' <span class="muted">%d 行 ｜ 约 %d token</span>' % (info["lines"], info["tokens"])
    if info["oversized"]:
        s += ' <span class="tag warn">%s</span>' % SIZE_HINT
    return s


def memory_size_targets(project):
    """返回 [(路径, 阈值)]：.dev/README.md、.dev/guides/ 下的 md（若有）、经验库 .dev/knowledge/ 下的全部 md（含 guides/）。"""
    dev = Path(project) / ".dev"
    out = []
    if (dev / "README.md").is_file():
        out.append((dev / "README.md", README_LIMIT))
    g = dev / "guides"
    if g.is_dir():
        out += [(q, MEMORY_LIMIT) for q in sorted(g.rglob("*.md"))]
    kn = dev / "knowledge"
    if kn.is_dir():
        out += [(q, MEMORY_LIMIT) for q in sorted(kn.rglob("*.md"))]
    return out


def render_memory_sizes(project):
    targets = memory_size_targets(project)
    h = ['<h3 id="memory-size">记忆文件体积</h3>']
    h.append('<p class="muted">只读统计，每次打开重新计算。阈值：.dev/README.md 超过 %d 行或约 %d token；经验库和思考清单中的单个文件超过 %d 行或约 %d token。token 为粗略估算（中日韩字符每个约 1 token，其余约每 4 个字符 1 token）。</p>' % (
        README_LIMIT + MEMORY_LIMIT))
    if not targets:
        h.append('<p class="muted">没有找到 .dev/README.md 或 .dev/knowledge/ 下的文件。</p>')
        return h
    big = [q for q, lim in targets if file_size_info(q, lim)["oversized"]]
    if big:
        h.append('<p><span class="tag warn">%d 个文件%s</span></p>' % (len(big), SIZE_HINT))
    else:
        h.append('<p class="muted">%d 个文件，均未超过阈值。</p>' % len(targets))
    h.append('<table class="mini"><tr><th>文件</th><th>行数</th><th>估算 token</th><th>提示</th></tr>')
    for q, lim in targets:
        info = file_size_info(q, lim)
        h.append('<tr><td>%s</td><td>%d</td><td>%d</td><td>%s</td></tr>' % (
            esc(rel(project, q)), info["lines"], info["tokens"],
            ('<span class="tag warn">%s</span>' % SIZE_HINT) if info["oversized"] else ""))
    h.append('</table>')
    return h


# ---------- 生成 ----------
CSS = """
body{font-family:-apple-system,"PingFang SC","Microsoft YaHei","Noto Sans CJK SC",sans-serif;margin:0;background:#f6f7f9;color:#222;line-height:1.55}
header{background:#1f2a44;color:#fff;padding:18px 28px}
header h1{margin:0 0 4px;font-size:22px}
header p{margin:2px 0;font-size:13px;color:#cfd6e6}
nav{background:#fff;border-bottom:1px solid #ddd;padding:8px 28px;position:sticky;top:0;z-index:2}
nav a{margin-right:16px;color:#1f2a44;text-decoration:none;font-size:14px}
main{padding:16px 28px 40px}
h2{border-bottom:2px solid #1f2a44;padding-bottom:4px;margin-top:32px}
.board{display:flex;gap:10px;overflow-x:auto;padding-bottom:8px}
.col{flex:1 0 170px;background:#eceff4;border-radius:8px;padding:8px;min-height:80px}
.col h3{margin:4px 4px 8px;font-size:15px}
.col .phases{font-size:11px;color:#667;margin:-4px 4px 8px}
.card{display:block;background:#fff;border:1px solid #d6dbe4;border-radius:6px;padding:8px;margin-bottom:8px;text-decoration:none;color:#222;font-size:13px}
.card:hover{border-color:#1f2a44}
.card .name{font-weight:600;word-break:break-all}
.tag{display:inline-block;font-size:11px;padding:0 6px;border-radius:10px;background:#e3e8f2;margin:2px 4px 0 0}
.tag.warn{background:#fde2e1;color:#8a1c13}
.tag.cur{background:#d9f2d9;color:#1d5e1d}
.bar{height:6px;background:#e3e8f2;border-radius:3px;margin-top:6px;overflow:hidden}
.bar span{display:block;height:100%;background:#3b7ddd}
.change{background:#fff;border:1px solid #d6dbe4;border-radius:8px;padding:12px 18px;margin:14px 0}
.change h3{margin-top:4px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}
.box{background:#fafbfc;border:1px solid #e3e8f2;border-radius:6px;padding:8px 12px}
.box h4{margin:4px 0}
.muted{color:#778;font-size:12px}
code{background:#eef1f6;padding:0 3px;border-radius:3px}
pre{background:#eef1f6;padding:8px;overflow-x:auto;border-radius:4px}
table.mini{width:100%;font-size:13px;border-collapse:collapse;margin:8px 0}table.mini th,table.mini td{border-bottom:1px solid #e5e7eb;padding:4px 6px;text-align:left}table{border-collapse:collapse;font-size:13px}
td,th{border:1px solid #d6dbe4;padding:3px 8px}
details{margin:6px 0}
summary{cursor:pointer;font-weight:600}
.memgroup{background:#fff;border:1px solid #d6dbe4;border-radius:8px;padding:6px 14px;margin:10px 0}
.memgroup h4{margin:6px 0}
.desc{font-weight:400;color:#445}
.path{font-weight:400;margin-left:6px}
.recent{border-left:4px solid #3b7ddd;padding-left:10px}
ul{padding-left:22px}
"""


def progress_text(info):
    cnt = info["counts"]
    if cnt is None:
        return "没有 tasks.md"
    done, total = cnt
    return "任务 %d/%d" % (done, total)


def card(info, current):
    name = info["dir"]
    tags = []
    if name == current:
        tags.append('<span class="tag cur">当前变更</span>')
    if info.get("phase"):
        tags.append('<span class="tag">阶段：%s</span>' % esc(info["phase"]))
    if info.get("status"):
        cls = " warn" if info["status"] in ("暂停", "阻塞") else ""
        tags.append('<span class="tag%s">%s</span>' % (cls, esc(info["status"])))
    if info.get("level"):
        tags.append('<span class="tag">%s</span>' % esc(info["level"]))
    if info.get("parent"):
        tags.append('<span class="tag">父：%s</span>' % esc(info["parent"]))
    bar = ""
    cnt = info["counts"]
    if cnt and cnt[1]:
        bar = '<div class="bar"><span style="width:%d%%"></span></div>' % int(100 * cnt[0] / cnt[1])
    return ('<a class="card" href="#c-%s"><div class="name">%s</div><div>%s</div>'
            '<div class="muted">%s</div>%s</a>') % (esc(name), esc(name), "".join(tags), esc(progress_text(info)), bar)



def load_gates_summary(project, change_name):
    """读取 gates 证据；旧变更没有 runtime 时优雅降级。"""
    runs = Path(project) / ".dev" / ".runtime" / "runs" / change_name
    latest = runs / "metrics-latest.json"
    out = {
        "available": False,
        "overall": None,
        "stale": False,
        "gates": [],
        "process": {},
        "agents": {},
        "metrics_path": None,
    }
    if not latest.is_file():
        return out
    try:
        metrics = json.loads(latest.read_text(encoding="utf-8"))
    except Exception:
        return out
    out["available"] = True
    out["overall"] = metrics.get("overall")
    out["gates"] = metrics.get("gates") or []
    out["metrics_path"] = str(latest)
    out["code_state"] = metrics.get("code_state")
    # events
    events_path = runs / "events.jsonl"
    events = []
    if events_path.is_file():
        for line in events_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except Exception:
                pass
    rework = sum(1 for e in events if e.get("event") == "rework")
    out["process"] = {"event_count": len(events), "rework_count": rework}
    agents_path = runs / "agents.jsonl"
    agents = []
    if agents_path.is_file():
        for line in agents_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                agents.append(json.loads(line))
            except Exception:
                pass
    out["agents"] = {
        "count": len(agents),
        "timeouts": sum(1 for a in agents if a.get("timeout") or a.get("exit_code") == 124),
    }
    # stale: compare fingerprint if possible
    try:
        import gates as _gates
        out["stale"] = _gates.is_stale(metrics.get("code_state"), project)
    except Exception:
        out["stale"] = False
    return out


def render_gates_box(gs):
    STATUS_CN = {
        "pass": "通过", "fail": "未通过", "unverified": "未验证",
        "not_applicable": "不适用", "stale": "已过期", "warn": "告警",
    }
    if not gs.get("available"):
        return '<div class="box"><h4>完成门槛</h4><p class="muted">未记录（尚无 .dev/.runtime/runs 证据）</p></div>'
    overall = gs.get("overall")
    stale = gs.get("stale")
    label = STATUS_CN.get(overall, overall or "未记录")
    if stale:
        label += "（证据可能已过期）"
    rows = []
    for g in gs.get("gates") or []:
        st = STATUS_CN.get(g.get("status"), g.get("status"))
        extra = ""
        if g.get("value") is not None:
            extra = " %.1f%%" % (float(g["value"]) * 100)
        if g.get("unplanned_files"):
            extra = " 未计划%d" % len(g["unplanned_files"])
        if g.get("failed") is not None:
            extra = " 失败%s" % g["failed"]
        rows.append("<tr><td>%s</td><td>%s%s</td></tr>" % (esc(g.get("id")), esc(st), esc(extra)))
    proc = gs.get("process") or {}
    agents = gs.get("agents") or {}
    table = '<table class="mini"><thead><tr><th>门槛</th><th>状态</th></tr></thead><tbody>%s</tbody></table>' % (''.join(rows) or '<tr><td colspan=2 class=muted>无</td></tr>')
    meta = "事件 %s；返工 %s；外部调用 %s（超时 %s）" % (
        proc.get("event_count", 0), proc.get("rework_count", 0),
        agents.get("count", 0), agents.get("timeouts", 0),
    )
    return ('<div class="box"><h4>完成门槛与可观测性</h4>'
            '<p>总评：<strong>%s</strong></p>%s'
            '<p class="muted">%s</p></div>') % (esc(label), table, esc(meta))


def change_detail(project, info):
    d = info["dir_path"]
    h = ['<div class="change" id="c-%s">' % esc(info["dir"])]
    h.append("<h3>%s%s</h3>" % (esc(info["dir"]), "（已归档）" if info["archived"] else ""))
    meta = []
    for k, label in (("scenario", "场景"), ("level", "级别"), ("phase", "阶段"), ("status", "状态"),
                     ("priority", "优先级"), ("assignee", "负责人"), ("created", "创建"), ("completed", "完成"),
                     ("parent", "父变更")):
        if info.get(k):
            meta.append("%s：%s" % (label, esc(info[k])))
    if info.get("children"):
        meta.append("子变更：" + esc("、".join(info["children"])))
    h.append('<p class="muted">' + " ｜ ".join(meta) + "</p>")
    if info.get("state_error"):
        h.append('<p class="tag warn">state.yaml 读取有问题：%s</p>' % esc(info["state_error"]))
    h.append('<div class="grid">')
    # 目标
    h.append('<div class="box"><h4>目标</h4>')
    g = info["goal"]
    if g is None:
        h.append('<p class="muted">未记录：没有 proposal.md。</p>')
    else:
        h.append('<p class="muted">来源：%s（已确认的目标以提案为准）</p>' % esc(rel(project, d / "proposal.md")))
        h.append("<p><strong>为什么</strong></p>" + (md(g["为什么"]) if g["为什么"] else '<p class="muted">未记录</p>'))
        h.append("<p><strong>改什么</strong></p>" + (md(g["改什么"]) if g["改什么"] else '<p class="muted">未记录</p>'))
    h.append("</div>")
    # 进度
    h.append('<div class="box"><h4>进度</h4>')
    h.append('<p class="muted">来源：state.yaml、tasks.md 的复选框、progress.md</p>')
    h.append("<p>当前阶段：%s；下一步：%s</p>" % (esc(info.get("phase") or "未记录"), esc(info.get("next") or "未记录")))
    if info.get("blocked_by"):
        h.append("<p>阻塞：%s</p>" % esc(info["blocked_by"]))
    h.append("<p>%s</p>" % esc(progress_text(info)))
    if info["tasks"]:
        h.append("<ul>" + "".join("<li>%s %s</li>" % ("☑" if done else "☐", esc(t)) for done, t in info["tasks"]) + "</ul>")
    if info["approvals"]:
        h.append("<p>确认记录：</p><ul>" + "".join("<li>%s</li>" % esc(a) for a in info["approvals"]) + "</ul>")
    if info["reports"]:
        if SERVE_MODE:
            h.append("<p>报告：" + "、".join("%s（%s）" % (esc(l), esc(rel(project, d / f))) for l, f in info["reports"]) + "</p>")
        else:
            h.append("<p>报告：" + "、".join('<a href="%s">%s</a>' % (esc(os.path.relpath(str(d / f), str(Path(project) / ".dev" / ".runtime"))), esc(l)) for l, f in info["reports"]) + "</p>")
    h.append("</div>")
    # 完成门槛（system-v27）
    gs = load_gates_summary(project, info["dir"])
    h.append(render_gates_box(gs))
    h.append("</div>")
    if info["progress"].strip():
        h.append("<details><summary>执行记录 progress.md</summary>%s</details>" % md(info["progress"], MAX_MEM_CHARS))
    h.append("</div>")
    return "\n".join(h)


DEFAULT_PORT = 8765
DEFAULT_REFRESH = 15


def project_key(project):
    """项目标识：项目目录绝对路径的短哈希。同一台机器上不同项目的标识不同。"""
    if project is None:
        return global_key()
    return hashlib.sha256(str(Path(project).resolve()).encode("utf-8")).hexdigest()[:12]


def global_key():
    """无项目（仅全局配置）时的固定标识。"""
    return "global"


LIVE_SCRIPT = """<script>
(function () {
  var every = %d * 1000;
  function key(d, i) { var s = d.querySelector("summary"); return s ? s.textContent : String(i); }
  function refresh() {
    fetch(location.pathname + location.search, {cache: "no-store"}).then(function (r) {
      if (!r.ok) { throw new Error(r.status); }
      return r.text();
    }).then(function (t) {
      var doc = new DOMParser().parseFromString(t, "text/html");
      var open = {};
      document.querySelectorAll("details").forEach(function (d, i) { open[key(d, i)] = d.open; });
      var y = window.scrollY;
      document.body.innerHTML = doc.body.innerHTML;
      document.querySelectorAll("details").forEach(function (d, i) { var k = key(d, i); if (k in open) { d.open = open[k]; } });
      window.scrollTo(0, y);
      var n = document.getElementById("live-note"); if (n) { n.textContent = ""; }
    }).catch(function () {
      var n = document.getElementById("live-note");
      if (n) { n.textContent = "自动刷新失败：服务可能已经停止。下面显示的是上一次读取的内容。"; }
    });
  }
  setInterval(refresh, every);
})();
</script>"""


def recent_archived(archived):
    """完成日期最新的已归档变更；没有完成日期时用目录的修改日期。"""
    if not archived:
        return []

    def key(i):
        c = (i.get("completed") or "").strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}", c):
            return c[:10]
        try:
            return datetime.datetime.fromtimestamp(Path(i["path"]).stat().st_mtime).strftime("%Y-%m-%d")
        except Exception:
            return ""
    top = max(key(i) for i in archived)
    return [i for i in archived if key(i) == top]



def render_external_routing(project):
    """展示 6 阶段 primary/fallback/档位 与工具健康状态。失败时给出告警，不崩溃。"""
    h = ['<h2 id="external-routing">外部 CLI 执行引擎路由</h2>',
         '<p class="muted">执行层：~/.dev-system/external-agent-roles.yaml 与 external-agents-state.json；与内容层内部角色 agents/*.md 分离。本区块只读；请到「配置」区编辑。</p>']
    try:
        here = Path(__file__).resolve().parent
        import importlib.util
        spec = importlib.util.spec_from_file_location('_dev_ext_agents_dash', str(here / 'external_agents.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        rep = mod.status_report(home=None, project_dir=project)
        if rep.get('routing_enabled') is False:
            h.append('<p class="warn"><strong>外部路由总开关：已关闭</strong>（全流程静默 host_subagent）。可用 /dev-agents enable 开启。</p>')
        else:
            er = rep.get('external_routing') or {}
            feats = er.get('features') or {}
            h.append('<p>外部路由：<strong>已启用</strong>；dynamic_tiers=%s；auto_escalation=%s；drift_hints=%s</p>' % (
                feats.get('dynamic_tiers', True), feats.get('auto_escalation', True), feats.get('drift_hints', True)))
        if rep.get('warnings'):
            for w in rep['warnings']:
                h.append('<p class="warn">%s</p>' % esc(w))
        
        # 三层：内容角色不在此展示；注册层 vs 实证层分栏
        h.append('<p><b>系统支持的 CLI 引擎</b>（注册层，不等于本机可用）</p><ul>')
        for e in (rep.get('supported_engines') or []):
            h.append('<li>%s <span class="muted">(%s)</span></li>' % (esc(e.get('name') or ''), esc(e.get('source') or '')))
        if not rep.get('supported_engines'):
            h.append('<li class="muted">(无)</li>')
        h.append('</ul>')
        h.append('<p><b>本机当前可用 Verified</b>（实证层；默认路由只从此池选取）</p><ul>')
        for e in (rep.get('usable_engines') or []):
            h.append('<li>%s</li>' % esc(e.get('name') or ''))
        if not rep.get('usable_engines'):
            h.append('<li class="muted">(无 — 将兜底 host_subagent)</li>')
        h.append('</ul>')
        h.append('<table><tr><th>阶段</th><th>primary</th><th>fallback</th><th>生效</th></tr>')
        for st, info in (rep.get('stages') or {}).items():
            prim = info.get('primary') or {}
            fb = info.get('fallback') or {}
            eff = info.get('effective') or {}
            mark = '（降级）' if eff.get('degraded') else ''
            h.append('<tr><td>%s</td><td>%s %s</td><td>%s %s</td><td>%s%s</td></tr>' % (
                esc(st), esc(prim.get('tool') or ''), esc(prim.get('model') or '(默认)'),
                esc(fb.get('tool') or ''), esc(fb.get('model') or '(默认)'),
                esc(eff.get('tool') or ''), esc(mark)))
        h.append('</table>')
        tools = rep.get('tools') or {}
        if tools:
            h.append('<p><b>外部 CLI 健康</b></p><ul>')
            for name, ts in sorted(tools.items()):
                h.append('<li>%s：%s%s</li>' % (
                    esc(name), esc(ts.get('status') or '?'),
                    ' / degraded' if ts.get('degraded') else ''))
            h.append('</ul>')
        domains = rep.get('domains') or {}
        if domains:
            h.append('<p><b>领域覆盖</b></p><ul>')
            for dk, info in domains.items():
                eff = info.get('effective') or {}
                h.append('<li>%s → %s</li>' % (esc(dk), esc(eff.get('tool') or '')))
            h.append('</ul>')
    except Exception as e:
        h.append('<p class="warn">无法读取外部 CLI 路由：%s（已安全忽略）</p>' % esc(str(e)))
    return h



def _project_switcher_html(current_project, serve_state=None):
    items = []
    if PREF is not None:
        try:
            items = PREF.list_projects(home=(serve_state or {}).get("home"))
        except Exception:
            items = []
    cur = None
    if current_project is not None:
        try:
            cur = str(Path(current_project).resolve())
        except Exception:
            cur = None
    parts = [
        '<div id="switcher" style="background:#fff;border-bottom:1px solid #ddd;padding:8px 28px;">',
        '<strong style="margin-right:8px;">项目切换</strong>',
        '<a href="/p/global/" style="margin-right:10px;%s">仅全局配置</a>' % ("font-weight:700;" if cur is None else ""),
    ]
    for it in items:
        path = it.get("path") or ""
        st = it.get("status") or ""
        label = "%s（%s）" % (it.get("name") or path, st)
        if it.get("has_dev"):
            key = project_key(path)
            style = "font-weight:700;" if path == cur else ""
            parts.append('<a href="/p/%s/" style="margin-right:10px;%s">%s</a>' % (key, style, esc(label)))
        else:
            parts.append('<span class="muted" style="margin-right:10px;">%s</span>' % esc(label))
    parts.append('<span class="muted">登记：~/.dev-system/projects.yaml（与项目级/用户级安装无关）</span></div>')
    return "".join(parts)


def _build_global_only(project, live=False, refresh=DEFAULT_REFRESH, serve_state=None, now=None):
    now = now or datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    key = global_key()
    h = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        "<title>开发体系管理页面</title><style>%s</style></head><body>" % CSS,
        "<header><h1>开发体系管理页面</h1>",
        "<p>模式：仅本机全局配置（当前不是已初始化的项目）。不擅自创建 .dev/。</p>",
        "<p>全局配置：~/.dev-system/external-agent-roles.yaml ｜ 项目登记：~/.dev-system/projects.yaml</p>",
        "<p>项目级：python3 .dev/system/scripts/dashboard.py ｜ 用户级：python3 ~/.dev-system/scripts/dashboard.py</p></header>",
        _project_switcher_html(None, serve_state=serve_state),
        '<nav><a href="/p/%s/config">打开配置区</a></nav><main>' % key,
        "<h2>说明</h2>",
        "<p>当前没有可用的项目 <code>.dev/</code>。可编辑本机全局模型路由；要看看板或改项目配置，请从上方切换到已登记项目，或先 /dev-init。</p>",
        '<p class="muted">对话入口：/dev-agents</p></main>',
    ]
    if live:
        h.append(LIVE_SCRIPT % refresh)
    h.append("</body></html>")
    return chr(10).join(h)


def build(project, include_archived, live=False, refresh=DEFAULT_REFRESH, serve_state=None):
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    if project is None or not (Path(project) / ".dev").is_dir():
        return _build_global_only(project, live=live, refresh=refresh, serve_state=serve_state, now=now)
    changes = C.all_changes(project)
    # system-v22：只按明确的当前变更记录标记。记录缺失或失效时，不把唯一一个进行中的变更（可能是遗留的旧变更）当作当前变更。
    cur, cur_note = C.read_pointer(project)
    current = cur["dir"] if cur else ""
    active = [collect_change(project, c) for c in changes if not c["archived"]]
    archived = [collect_change(project, c) for c in changes if c["archived"]]

    h = ['<!DOCTYPE html>', '<html lang="zh-CN"><head><meta charset="utf-8">',
         '<meta name="viewport" content="width=device-width,initial-scale=1">',
         "<title>开发体系管理页面</title><style>%s</style></head><body>" % CSS]
    h.append("<header><h1>开发体系管理页面</h1>")
    if live:
        h.append("<p>项目：%s ｜ 项目标识：%s ｜ 本次读取时间：%s（北京时间）</p>" % (esc(str(project)), esc(project_key(project)), esc(now)))
        h.append("<p>只读查看层：内容全部来自项目 .dev/ 下的文件，页面不保存另一份目标、进度或记忆。每次打开或刷新都重新读取文件；页面开着时每 %d 秒自动重新读取一次。默认开发流程不依赖本页面。<span id=\"live-note\" class=\"warn\"></span></p></header>" % refresh)
        h.append('<noscript><meta http-equiv="refresh" content="%d"></noscript>' % refresh)
    else:
        h.append("<p>项目：%s ｜ 生成时间：%s（北京时间）</p>" % (esc(str(project)), esc(now)))
        h.append("<p>只读查看层：内容全部来自项目 .dev/ 下的文件，页面不保存另一份目标、进度或记忆。这是生成当时的静态快照，文件有变化时重新导出。默认开发流程不依赖本页面。</p></header>")
    h.append(_project_switcher_html(project, serve_state=serve_state))
    if live:
        h.append('<nav><a href="#board">按阶段看板</a><a href="#changes">目标与进度</a><a href="#memory">记忆</a><a href="#specs">主规格</a><a href="%sconfig">配置</a></nav><main>' % ('/p/%s/' % project_key(project)))
    else:
        h.append('<nav><a href="#board">按阶段看板</a><a href="#changes">目标与进度</a><a href="#memory">记忆</a><a href="#specs">主规格</a></nav><main>')

    # 看板
    h.append('<h2 id="board">按阶段看板</h2>')
    h.append('<p class="muted">按各变更 state.yaml 的 phase 排列。列名只是分组，卡片上写的是 state.yaml 中的实际阶段。</p>')
    if current:
        h.append('<p class="muted">当前变更记录：%s</p>' % esc(current))
    else:
        others = "、".join(i["dir"] for i in active)
        h.append('<p class="muted">当前变更：没有有效的当前变更记录（%s）。页面不把其他未归档的变更标为当前变更。%s</p>' % (
            esc(cur_note.rstrip("。")), ("未归档的变更：" + esc(others) + "。") if others else ""))
    cols = {name: [] for name, _ in COLUMNS}
    other = []
    for info in active:
        ph = info.get("phase") or ""
        placed = False
        for name, ps in COLUMNS:
            if ph in ps:
                cols[name].append(info)
                placed = True
                break
        if not placed:
            other.append(info)
    h.append('<div class="board">')
    for name, ps in COLUMNS:
        h.append('<div class="col"><h3>%s（%d）</h3><div class="phases">phase：%s</div>' % (esc(name), len(cols[name]), esc("、".join(ps))))
        for info in cols[name]:
            h.append(card(info, current))
        h.append("</div>")
    if other:
        h.append('<div class="col"><h3>其他（%d）</h3><div class="phases">phase 为空或不在已知取值中</div>' % len(other))
        for info in other:
            h.append(card(info, current))
        h.append("</div>")
    h.append("</div>")
    if not active:
        h.append('<p class="muted">没有未归档的变更。</p>')
    done_active = [i for i in active if i.get("status") in C.DONE_STATUS]
    if done_active:
        h.append('<p class="muted">状态已是“已完成”但尚未归档的变更：%s</p>' % esc("、".join(i["dir"] for i in done_active)))

    # 目标与进度
    h.append('<h2 id="changes">目标与进度</h2>')
    for info in active:
        h.append(change_detail(project, info))
    recent = recent_archived(archived)
    if recent and not include_archived:
        h.append('<h3 class="recent">最近归档的变更</h3>')
        h.append('<p class="muted">完成日期最新的已归档变更，默认展开目标和进度。</p>')
        for info in recent:
            h.append(change_detail(project, info))
    rest_arch = archived if include_archived else [i for i in archived if i not in recent]
    if rest_arch:
        h.append("<details%s><summary>%s（%d）</summary>" % (" open" if include_archived else "", "已归档变更" if include_archived else "更早归档的变更", len(rest_arch)))
        if include_archived:
            for info in rest_arch:
                h.append(change_detail(project, info))
        else:
            h.append("<ul>" + "".join('<li>%s：%s%s</li>' % (esc(i["dir"]), esc(i.get("status") or "未记录"), ("，完成：" + esc(i["completed"])) if i.get("completed") else "") for i in rest_arch) + "</ul>")
            h.append('<p class="muted">加 --archived 可展开这些变更的目标与进度。</p>')
        h.append("</details>")

    # 外部代理路由健康
    h.extend(render_external_routing(project))

    # 记忆
    groups, spec_files = memory_files(project)
    dev = Path(project) / ".dev"
    h.append('<h2 id="memory">记忆</h2>')
    h.append('<p class="muted">来源：.dev/knowledge/、.dev/glossary/、.dev/decisions/、.dev/journal/。这里只显示，不修改。更新时间是文件的修改时间（北京时间）。</p>')
    h.extend(render_memory_sizes(project))
    gmap = dict(groups)
    kn_files = gmap.get("经验库 .dev/knowledge/", [])
    h.append("<h3>经验库 .dev/knowledge/（%d 个文件）</h3>" % len(kn_files))
    if not kn_files:
        h.append('<p class="muted">尚未记录。</p>')
    for d, files in by_dir(kn_files):
        parts = d.relative_to(dev / "knowledge").parts
        h.append(render_dir_group(project, group_label(parts), d, files))
    gl_files = gmap.get("术语表 .dev/glossary/", [])
    n_terms = glossary_terms(gl_files)
    h.append("<h3>术语表 .dev/glossary/（%d 个术语）</h3>" % n_terms)
    if n_terms == 0:
        h.append('<p>尚未记录：术语表里还没有术语。</p>')
        dec = glossary_decisions(project)
        if dec:
            h.append('<p class="muted">变更记录中关于术语表的已有判断（原样列出）：</p><ul>' + "".join(
                '<li>%s（%s）：%s</li>' % (esc(cd), esc(src), esc(t)) for cd, src, t in dec) + "</ul>")
        else:
            h.append('<p class="muted">变更记录中没有关于术语表的判断记录。</p>')
        h.append('<p class="muted">按 rules/07-memory.md，术语表为空而已有规格或项目文档已经使用稳定的领域术语时，结束时的写回判断应把这些术语收进术语表。</p>')
    for d, files in by_dir(gl_files):
        h.append(render_dir_group(project, "术语表", d, files))
    dc_files = gmap.get("架构决定记录 .dev/decisions/", [])
    h.append("<h3>架构决定记录 .dev/decisions/（%d 个文件）</h3>" % len(dc_files))
    if not dc_files:
        h.append('<p>尚未记录：还没有架构决定记录。只有难以逆转、需要说明背景的取舍才写决定记录，所以为空不一定表示遗漏。</p>')
    for d, files in by_dir(dc_files):
        h.append(render_dir_group(project, "架构决定记录", d, files))
    jr = dev / "journal"
    j_files = sorted(jr.rglob("*.md")) if jr.is_dir() else []
    h.append('<h3 id="journal">会话日志 .dev/journal/（%d 个文件）</h3>' % len(j_files))
    h.append('<p class="muted">按开发者分目录记录会话过程。页面只显示已有记录，不补写日志。</p>')
    if not j_files:
        h.append('<p>尚未记录：还没有会话日志。</p>')
    for d, files in by_dir(j_files):
        label = "会话日志根目录" if d == jr else "开发者 " + d.relative_to(jr).as_posix()
        h.append(render_dir_group(project, label, d, files))
    if j_files:
        missing = [i["dir"] for i in recent_archived(archived) + [x for x in active if x.get("status") in C.DONE_STATUS]
                   if not journal_mentions(j_files, i)]
        if missing:
            h.append('<p class="muted">会话日志中没有提到最近完成或归档的变更：%s。日志最后更新：%s。页面不补写日志内容。</p>' % (
                esc("、".join(missing)), esc(max(mtime_str(q) for q in j_files))))
    h.append('<h2 id="specs">主规格</h2>')
    if not spec_files:
        h.append('<p class="muted">没有主规格。</p>')
    for p in spec_files:
        h.append("<details><summary>%s</summary>%s</details>" % (esc(rel(project, p)), md(read(p), MAX_MEM_CHARS)))
    h.append("</main>")
    if live:
        h.append(LIVE_SCRIPT % refresh)
    h.append("</body></html>\n")
    return "\n".join(h)


SERVE_MODE = False


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def server_bind(self):
        # Windows 上 SO_REUSEADDR 允许抢占已占用的端口，这里不用它，端口被占用时才能发现并换端口。
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_handler(state, include_archived, refresh, csrf_token=None):
    """state: {current, initial, home, allowed}. current 可为 None（仅全局）。"""
    if csrf_token is None:
        csrf_token = DCFG.new_csrf_token() if DCFG else "disabled"

    def refresh_allowed():
        allowed = {global_key(): None}
        init = state.get("initial")
        if init is not None:
            try:
                ip = Path(init).resolve()
                if (ip / ".dev").is_dir():
                    allowed[project_key(ip)] = ip
            except Exception:
                pass
        if PREF is not None:
            try:
                for it in PREF.list_projects(home=state.get("home")):
                    if it.get("exists") and it.get("has_dev"):
                        rp = Path(it["path"]).resolve()
                        allowed[project_key(rp)] = rp
            except Exception:
                pass
        state["allowed"] = allowed
        return allowed

    refresh_allowed()

    class Handler(BaseHTTPRequestHandler):
        server_version = "dev-dashboard"
        sys_version = ""

        def log_message(self, fmt, *args):
            pass

        def _send(self, code, body, ctype="text/html; charset=utf-8", extra=None):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def _host_ok(self):
            host = (self.headers.get("Host") or "").strip().lower()
            name = host.rsplit(":", 1)[0] if ":" in host and not host.startswith("[") else host
            return name in ("127.0.0.1", "localhost")

        def _project_for_key(self, key):
            allowed = refresh_allowed()
            if key not in allowed:
                return False
            return allowed[key]

        def do_GET(self):
            if not self._host_ok():
                self._send(403, "<p>只接受通过 127.0.0.1 或 localhost 的访问。</p>")
                return
            path = urlsplit(self.path).path
            if path in ("/", "/p", "/p/"):
                cur = state.get("current")
                loc = "/p/%s/" % (project_key(cur) if cur is not None else global_key())
                self._send(302, "", extra={"Location": loc})
                return
            parts = [x for x in path.split("/") if x]
            if len(parts) < 2 or parts[0] != "p":
                self._send(404, "<p>未知地址。</p>")
                return
            key = parts[1]
            project = self._project_for_key(key)
            if project is False:
                self._send(404, "<p>这个地址不属于本服务允许的项目（仅启动项目或 projects.yaml 已登记且含 .dev/ 的项目）。</p>")
                return
            state["current"] = project
            if project is not None and PREF is not None:
                try:
                    PREF.register_project(project, home=state.get("home"), touch_opened=True)
                except Exception:
                    pass
            base = "/p/%s/" % key
            rest = "/" + "/".join(parts[2:]) if len(parts) > 2 else "/"
            if rest in ("/config", "/config/"):
                if DCFG is None:
                    self._send(500, "<p>配置模块不可用。</p>")
                    return
                try:
                    page = DCFG.render_config_page(
                        project, key, csrf_token,
                        port=self.server.server_address[1],
                        home=state.get("home"),
                        serve_state=state,
                    )
                except Exception as e:
                    self._send(500, "<p>生成配置页失败：%s</p>" % esc(repr(e)))
                    return
                self._send(200, page)
                return
            if rest not in ("/", ""):
                self._send(404, "<p>未知地址。看板 %s ；配置 %sconfig</p>" % (base, base))
                return
            try:
                page = build(project, include_archived, live=True, refresh=refresh, serve_state=state)
            except Exception as e:
                self._send(500, "<p>读取失败：%s</p>" % esc(repr(e)))
                return
            self._send(200, page)

        do_HEAD = do_GET

        def _ro(self):
            self._send(405, "<p>此路径只接受 GET 和 HEAD。</p>", extra={"Allow": "GET, HEAD"})

        def do_POST(self):
            if not self._host_ok():
                self._send(403, "<p>只接受通过 127.0.0.1 或 localhost 的访问。</p>")
                return
            path = urlsplit(self.path).path
            parts = [x for x in path.split("/") if x]
            if len(parts) < 4 or parts[0] != "p" or parts[2] != "api":
                self._send(405, "<p>此路径不接受 POST。</p>", extra={"Allow": "GET, HEAD"})
                return
            key = parts[1]
            project = self._project_for_key(key)
            if project is False:
                self._send(403, '{"ok":false,"error":"项目不允许"}')
                return
            action = "/".join(parts[3:])
            if DCFG is None:
                self._send(500, '{"ok":false,"error":"配置模块不可用"}')
                return
            DCFG.handle_config_api(
                self, project, action, csrf_token, self.server.server_address[1],
                home=state.get("home"), serve_state=state,
            )

        do_PUT = do_DELETE = do_PATCH = _ro

    return Handler


def serve(project, include_archived, port, refresh, home=None):
    global SERVE_MODE
    SERVE_MODE = True
    state = {
        "current": Path(project).resolve() if project is not None else None,
        "initial": Path(project).resolve() if project is not None else None,
        "home": home,
        "allowed": {},
    }
    if project is not None and PREF is not None:
        try:
            PREF.register_project(project, home=home, touch_opened=True)
        except Exception:
            pass
    try:
        csrf = DCFG.new_csrf_token() if DCFG else "disabled"
        srv = _Server(("127.0.0.1", port), make_handler(state, include_archived, refresh, csrf))
    except OSError as e:
        if port == 0 or e.errno not in (errno.EADDRINUSE, errno.EACCES, getattr(errno, "WSAEADDRINUSE", -1)):
            print("无法监听 127.0.0.1:%d：%s" % (port, e), file=sys.stderr)
            return 2
        csrf = DCFG.new_csrf_token() if DCFG else "disabled"
        srv = _Server(("127.0.0.1", 0), make_handler(state, include_archived, refresh, csrf))
        print("端口 %d 已被占用（可能是另一个项目的管理页面），改用空闲端口 %d。" % (port, srv.server_address[1]))
    actual = srv.server_address[1]
    key = project_key(state["current"]) if state["current"] is not None else global_key()
    url = "http://127.0.0.1:%d/p/%s/" % (actual, key)
    if state["current"] is None:
        print("模式：仅本机全局配置（当前目录没有 .dev/）", flush=True)
    else:
        print("项目：%s" % state["current"], flush=True)
    print("管理页面地址：%s" % url, flush=True)
    print("配置区地址：%sconfig" % url, flush=True)
    print("配置文件：~/.dev-system/external-agent-roles.yaml ；项目登记：~/.dev-system/projects.yaml ；对话入口：/dev-agents", flush=True)
    print("启动：项目级 python3 .dev/system/scripts/dashboard.py ｜ 用户级 python3 ~/.dev-system/scripts/dashboard.py", flush=True)
    print("只监听 127.0.0.1。看板只读；配置区可保存（Host/Origin/Token 校验）。按 Ctrl+C 停止。页面开着时每 %d 秒自动重新读取看板。" % refresh, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    print("管理页面服务已停止。")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="开发体系管理页面（system-v31）。看板只读；配置区可写。项目级：.dev/system/scripts/dashboard.py；用户级：~/.dev-system/scripts/dashboard.py。")
    ap.add_argument("--project", help="项目根目录（默认向上查找 .dev/；找不到时服务模式可只编辑全局配置）")
    ap.add_argument("--static", action="store_true", help="导出静态页面，不启动服务")
    ap.add_argument("--output", help="静态导出输出文件")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="服务端口（默认 %d）" % DEFAULT_PORT)
    ap.add_argument("--refresh", type=int, default=DEFAULT_REFRESH, help="自动刷新秒数（默认 %d）" % DEFAULT_REFRESH)
    ap.add_argument("--archived", action="store_true", help="展开已归档变更")
    ap.add_argument("--register-project", metavar="DIR", default=None, help="登记项目到 ~/.dev-system/projects.yaml 后退出")
    ap.add_argument("--list-projects", action="store_true", help="列出已登记项目")
    ap.add_argument("--unregister-project", metavar="DIR", default=None, help="移除项目登记")
    ap.add_argument("--home", default=None, help="用户主目录（测试）；也可用 DEV_SYSTEM_HOME")
    args = ap.parse_args(argv)

    if args.list_projects:
        if PREF is None:
            print("项目登记模块不可用", file=sys.stderr)
            return 2
        for it in PREF.list_projects(home=args.home):
            print("%s	%s	%s" % (it.get("name"), it.get("path"), it.get("status")))
        return 0
    if args.register_project:
        if PREF is None:
            print("项目登记模块不可用", file=sys.stderr)
            return 2
        res = PREF.register_project(args.register_project, home=args.home)
        print(res)
        return 0 if res.get("ok") else 2
    if args.unregister_project:
        if PREF is None:
            print("项目登记模块不可用", file=sys.stderr)
            return 2
        res = PREF.unregister_project(args.unregister_project, home=args.home)
        print(res)
        return 0 if res.get("ok") else 2

    if args.project:
        project = Path(args.project).resolve()
    else:
        project = C.find_project(Path.cwd())
    has_dev = bool(project is not None and (Path(project) / ".dev").is_dir())

    if not (args.static or args.output):
        if args.refresh < 1:
            print("--refresh 必须是大于 0 的秒数。", file=sys.stderr)
            return 2
        return serve(project if has_dev else None, args.archived, args.port, args.refresh, home=args.home)

    if not has_dev:
        print("没有找到 .dev/。静态导出请在项目根目录运行，或用 --project 指定。", file=sys.stderr)
        return 2
    project = Path(project).resolve()
    dev = project / ".dev"
    out = Path(args.output).resolve() if args.output else project / ".dev" / ".runtime" / "dashboard.html"
    try:
        out.relative_to(dev.resolve())
        inside_dev = True
    except ValueError:
        inside_dev = False
    if inside_dev:
        try:
            out.relative_to((dev / ".runtime").resolve())
        except ValueError:
            print("输出文件不能放在 .dev/ 中 .dev/.runtime/ 以外的位置：%s" % out, file=sys.stderr)
            return 2
    if PREF is not None:
        try:
            PREF.register_project(project, home=args.home, touch_opened=True)
        except Exception:
            pass
    page = build(project, args.archived)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp-%d" % os.getpid())
    tmp.write_text(page, encoding="utf-8")
    os.replace(str(tmp), str(out))
    print("已生成：%s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
