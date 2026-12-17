#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
会话开始 / 压缩后恢复线索（system-v27 补充；system-v29 增加外部代理路由漂移提示）。只用 Python 3 标准库，3.8 及以上。

由安装脚本生成的会话开始钩子（Claude Code、Codex、Qoder、Qoder CN、Antigravity CLI 的
dev-system-session-start*.py，以及 OpenCode 插件、Pi 扩展）在输出 harness/session-start.md
的固定引导之后调用本脚本，取得一段简短的恢复线索：

- 项目里没有进行中的变更时，什么都不输出（钩子输出与原来完全相同）。
- 有进行中的变更时，输出：变更名、state.yaml 的 phase 和 next（过滤 <...>、TODO、待填写 等占位）、
  已有的 context.md / context-auto.md 的路径和修改时间；钩子输入 source 为 compact 时先提示
  上下文刚被压缩。
- system-v27：变更的 handoff.status 为 ready 时，列出待接手交接包的 stage 与文件；source 为 compact
  时，或钩子输入 transcript_path 指向的文件达到阈值（默认 300 KB，可用 .dev/config.yaml 的
  sessions.rotate_transcript_kb 调整）时，提示在当前阶段/任务边界做一次管理者交接（轮换）。最多列出 3 个变更，整体不超过约 1200 字符、16 行。

本脚本只读项目文件，不写入、不修改任何文件；任何异常都静默忽略并以 0 退出，不影响会话开始。

用法：
  session_digest.py [--cwd 目录]        从标准输入读取钩子 JSON（可选），向标准输出打印恢复线索
  session_digest.py --full [--cwd 目录]  先打印 harness/session-start.md 分隔线之后的引导，再打印恢复线索
"""
import datetime
import json
import os
import re
import sys
from pathlib import Path

DONE_STATUS = ("已完成", "已归档")
MAX_CHANGES = 3
MAX_CHARS = 1200
MAX_LINES = 16
NOTE = "以上仅为恢复线索，以实际文件和 git 状态为准。"
COMPACT_NOTE = "上下文刚被压缩：请先查看下面列出的 context.md 和压缩前自动快照 context-auto.md，再继续。"
# system-v27：管理者轮换提示
ROTATE_COMPACT_NOTE = "已发生上下文压缩，建议在当前阶段/任务边界做一次管理者交接（轮换）。"
ROTATE_TRANSCRIPT_NOTE = "会话日志约 %d KB（达到阈值 %d KB），建议在当前阶段/任务边界做一次管理者交接（轮换）。"
DEFAULT_ROTATE_KB = 300
PLACEHOLDER_WORDS = ("todo", "tbd", "待填写", "待补充", "待定", "未填写")


def read_text(p):
    try:
        return Path(p).read_text(encoding="utf-8")
    except Exception:
        return None


def read_hook_input(stream=None):
    """非阻塞地读取钩子 JSON。标准输入是终端、为空、非法或迟迟不关闭时返回 {}。"""
    stream = stream if stream is not None else sys.stdin
    try:
        if stream is None or stream.isatty():
            return {}
    except Exception:
        return {}
    raw = ""
    try:
        fd = stream.fileno()
        import select
        chunks = []
        total = 0
        while total < 1 << 20:
            ready, _, _ = select.select([fd], [], [], 0.5)
            if not ready:
                break
            b = os.read(fd, 65536)
            if not b:
                break
            chunks.append(b)
            total += len(b)
        raw = b"".join(chunks).decode("utf-8", "replace")
    except Exception:
        try:
            raw = stream.read()
        except Exception:
            raw = ""
    if not raw or not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def find_project(start):
    """从 start 向上找含 .dev/ 的目录；多仓库时沿代码仓库的 .dev-link.yaml 找规划仓。找不到返回 None。"""
    try:
        d = Path(start).resolve()
    except Exception:
        return None
    for cand in [d] + list(d.parents):
        link = cand / ".dev-link.yaml"
        if link.is_file() and not (cand / ".dev").is_dir():
            t = read_text(link) or ""
            m = re.search(r"^\s*(?:planning(?:_repo)?|path|repo)\s*:\s*[\"']?([^\"'#\n]+)", t, re.M)
            if m:
                try:
                    p = (cand / m.group(1).strip()).resolve()
                except Exception:
                    p = None
                if p is not None and (p / ".dev").is_dir():
                    return p
        if (cand / ".dev" / "changes").is_dir() or ((cand / ".dev").is_dir() and (cand / ".dev" / "README.md").is_file()):
            return cand
        if (cand / ".dev").is_dir() and cand != Path.home().resolve():
            return cand
    return None


def clean_value(v):
    """去掉引号和行尾注释；占位文字返回空串。"""
    s = (v or "").strip()
    if s[:1] in ("'", '"') and s[-1:] == s[:1] and len(s) >= 2:
        s = s[1:-1].strip()
    else:
        s = re.sub(r"\s+#.*$", "", s).strip()
    if not s:
        return ""
    if re.search(r"<[^>]*>", s) or s.startswith("<"):
        return ""
    low = s.lower()
    if any(w in low for w in PLACEHOLDER_WORDS):
        return ""
    if s in ("-", "~", "null", "None", "[]", "{}"):
        return ""
    return s


def state_field(text, key):
    m = re.search(r"^%s:[ \t]*(.*)$" % re.escape(key), text or "", re.M)
    if not m:
        return ""
    val = m.group(1)
    if val.strip() in ("|", ">", "|-", ">-"):
        # 多行写法：取下一行
        rest = (text or "")[m.end():].lstrip("\n").split("\n", 1)[0]
        val = rest.strip()
    return val


def active_changes(project):
    ch = Path(project) / ".dev" / "changes"
    out = []
    if not ch.is_dir():
        return out
    try:
        dirs = sorted(ch.iterdir())
    except OSError:
        return out
    for d in dirs:
        if not d.is_dir() or d.name == "archive":
            continue
        st_path = d / "state.yaml"
        if not st_path.is_file():
            continue
        st = read_text(st_path) or ""
        status = clean_value(state_field(st, "status")) or state_field(st, "status").strip()
        phase_raw = state_field(st, "phase").strip().strip("'\"")
        if status in DONE_STATUS or phase_raw in DONE_STATUS:
            continue
        out.append({
            "name": d.name,
            "dir": d,
            "phase": clean_value(state_field(st, "phase")),
            "next": clean_value(state_field(st, "next")),
            "mtime": st_path.stat().st_mtime if st_path.exists() else 0,
            "handoff_status": nested_field(st, "handoff", "status"),
            "handoff_stage": nested_field(st, "handoff", "stage"),
            "handoff_file": nested_field(st, "handoff", "file"),
        })
    return out


def pointer_change(project, sid=""):
    rt = Path(project) / ".dev" / ".runtime"
    cands = []
    if sid:
        cands.append(rt / "sessions" / re.sub(r"[^A-Za-z0-9_.\-]", "_", sid)[:120])
    cands.append(rt / "current-change")
    for p in cands:
        if p.is_file():
            v = (read_text(p) or "").strip().split("\n")[0].strip()
            if v and "/" not in v:
                return v
    return ""


def mtime_local(p):
    try:
        return datetime.datetime.fromtimestamp(Path(p).stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return "未知"


def rel(project, p):
    try:
        return Path(p).relative_to(project).as_posix()
    except ValueError:
        return str(p)


def short(s, n=120):
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def nested_field(text, parent, key):
    """读取 state.yaml 中 parent 下的子键；也支持 parent: {k: v, ...} 的行内写法。"""
    lines = (text or "").splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^%s:[ \t]*(.*)$" % re.escape(parent), line)
        if not m:
            continue
        inline = m.group(1).strip()
        if inline.startswith("{"):
            mm = re.search(r"(?:^|[,{\s])%s\s*:\s*([^,}]+)" % re.escape(key), inline)
            return mm.group(1).strip().strip("'\"") if mm else ""
        for sub in lines[i + 1:]:
            if sub.strip() and not sub[0].isspace():
                break
            mm = re.match(r"^\s+%s:[ \t]*(.*)$" % re.escape(key), sub)
            if mm:
                return mm.group(1).strip().strip("'\"")
        return ""
    return ""


def rotate_threshold_kb(project):
    t = read_text(Path(project) / ".dev" / "config.yaml") or ""
    v = nested_field(t, "sessions", "rotate_transcript_kb")
    v = re.sub(r"\s+#.*$", "", v or "").strip()
    try:
        n = float(v)
        if n > 0:
            return n
    except ValueError:
        pass
    return DEFAULT_ROTATE_KB


def transcript_size_kb(hook):
    tp = hook.get("transcript_path")
    if not isinstance(tp, str) or not tp:
        return None
    try:
        p = Path(os.path.expanduser(tp))
        if not p.is_file():
            return None
        return p.stat().st_size / 1024.0
    except Exception:
        return None



def external_routing_hint(home=None, project=None):
    """纯本地毫秒级漂移检查；无变化返回空串，有变化返回一行提示。绝不阻塞、不抛错。"""
    try:
        here = Path(__file__).resolve().parent
        import importlib.util
        spec = importlib.util.spec_from_file_location('_dev_ext_agents', str(here / 'external_agents.py'))
        if spec is None or spec.loader is None:
            return ''
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        result = mod.check_drift(home=home, project_dir=project)
        summary = (result or {}).get('summary') or ''
        if not summary:
            return ''
        return '- ' + summary.strip()
    except Exception:
        return ''



def build_digest(project, hook):
    active = active_changes(project)
    if not active:
        return ""
    sid = hook.get("session_id") or hook.get("sessionID") or ""
    sid = sid if isinstance(sid, str) else ""
    ptr = pointer_change(project, sid)
    names = [x["name"] for x in active]
    if ptr in names:
        active.sort(key=lambda x: (x["name"] != ptr, x["name"]))
    source = hook.get("source")
    source = source.lower() if isinstance(source, str) else ""

    head = ["", "---", "恢复线索（会话开始时从项目 .dev/ 动态读取，只列路径和时间，不注入文件内容）："]
    if source == "compact":
        head.append("- " + COMPACT_NOTE)
    elif source == "resume":
        head.append("- 这是恢复的会话：先按下面的线索核对进行中的变更。")

    body = []
    shown = active[:MAX_CHANGES]
    for x in shown:
        parts = []
        if x["phase"]:
            parts.append("阶段 " + short(x["phase"], 30))
        if x["next"]:
            parts.append("下一步：" + short(x["next"]))
        mark = "（当前变更记录指向它）" if ptr and x["name"] == ptr and len(active) > 1 else ""
        body.append("- 变更 %s%s%s" % (x["name"], mark, ("：" + "；".join(parts)) if parts else ""))
        for fn, label in (("context.md", "知识转储"), ("context-auto.md", "压缩前自动快照")):
            f = x["dir"] / fn
            if f.is_file():
                body.append("  - %s %s（更新 %s）" % (label, rel(project, f), mtime_local(f)))
        if x.get("handoff_status") == "ready":
            stage = clean_value(x.get("handoff_stage") or "") or "未标明"
            hf = clean_value(x.get("handoff_file") or "") or "handoff/to-manager.md"
            body.append("  - 待接手交接包：stage=%s，文件=%s（接手后先读交接包并校验，再按 next 继续）"
                        % (short(stage, 30), rel(project, x["dir"] / hf)))
    if len(active) > len(shown):
        body.append("- ……另有 %d 个进行中的变更未列出，见 .dev/changes/" % (len(active) - len(shown)))

    jr = Path(project) / ".dev" / "journal"
    extra = []
    if jr.is_dir():
        jfiles = [jr / "context.md", jr / "context-auto.md"]
        try:
            for sub in sorted(jr.iterdir()):
                if sub.is_dir():
                    jfiles += [sub / "context.md", sub / "context-auto.md"]
        except OSError:
            pass
        for f in jfiles:
            if f.is_file():
                extra.append("- .dev/journal/ 下的 %s：%s（更新 %s）" % (f.name, rel(project, f), mtime_local(f)))

    notes = []
    if source == "compact":
        notes.append("- " + ROTATE_COMPACT_NOTE)
    size_kb = transcript_size_kb(hook)
    if size_kb is not None:
        thr = rotate_threshold_kb(project)
        if size_kb >= thr:
            notes.append("- " + ROTATE_TRANSCRIPT_NOTE % (int(size_kb), int(thr)))

    tail = [NOTE]
    # 体积上限：先去掉 journal 补充，再逐个去掉变更条目，始终保留结尾说明。
    def fits(lines):
        return len(lines) <= MAX_LINES and len("\n".join(lines)) + 1 <= MAX_CHARS

    lines = head + body + extra + notes + tail
    if not fits(lines):
        extra = []
        lines = head + body + notes + tail
    while not fits(lines) and len(body) > 1:
        # 从末尾去掉一个变更及其附属行
        idx = max(i for i, l in enumerate(body) if l.startswith("- "))
        body = body[:idx]
        lines = head + body + ["- ……其余进行中的变更见 .dev/changes/"] + notes + tail
    text = "\n".join(lines) + "\n"
    if len(text) > MAX_CHARS:
        text = text[: MAX_CHARS - len(NOTE) - 3].rstrip() + "\n…\n" + NOTE + "\n"
    return text


def session_text():
    here = Path(__file__).resolve()
    p = here.parent.parent / "harness" / "session-start.md"
    t = read_text(p)
    if t is None:
        return ""
    parts = t.split("\n---\n", 1)
    return (parts[1] if len(parts) == 2 else t).strip() + "\n"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    full = "--full" in argv
    cwd = None
    if "--cwd" in argv:
        i = argv.index("--cwd")
        if i + 1 < len(argv):
            cwd = argv[i + 1]
    out = session_text() if full else ""
    try:
        hook = read_hook_input()
        if not cwd:
            c = hook.get("cwd")
            cwd = c if isinstance(c, str) and c and os.path.isdir(c) else os.getcwd()
        project = find_project(cwd)
        if project is not None:
            digest = build_digest(project, hook)
            if digest:
                if out and not out.endswith("\n"):
                    out += "\n"
                out += digest
        # system-v30：外部代理路由漂移一行提示（无变化零输出；不阻塞）
        hint = external_routing_hint(project=project if project is not None else cwd)
        if hint:
            if out and not out.endswith("\n"):
                out += "\n"
            if "恢复线索" not in out:
                out += "\n---\n外部 CLI 执行引擎路由（非 agents/*.md）：\n"
            out += hint + "\n"
    except Exception:
        pass
    try:
        sys.stdout.write(out)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
