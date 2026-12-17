#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
会话接续工具（只用 Python 3 标准库，3.8 及以上）。

列出当前项目在七个编码工具（Claude Code、Codex、OpenCode、Pi、Antigravity CLI、
DeepSeek Harness、Qoder）本地保存的会话，或把其中一个会话提取成已遮盖敏感信息的
接续简报，并给出该工具自己的恢复命令（已核实的才给出）。

本脚本只读各工具的会话存储，从不写入、修改或删除其中的文件。
OpenCode 的会话数据库以只读、immutable 方式打开，不会创建 -wal/-shm 文件。

用法：
  sessions.py list    [--project 目录] [--tool 工具] [--limit N] [--all-projects] [--json]
  sessions.py sources [--json]
  sessions.py brief   <工具> <会话id> [--project 目录] [--out 文件 | --record [变更名]] [--max-chars N]
  sessions.py state   [--project 目录] [--json]
  sessions.py snapshot --tool 工具 [--project 目录] [--id 会话id] [--transcript 文件] [--max-chars N]

会话存储位置和恢复命令的来源见 INSTALL.md“会话接续工具”一节。

snapshot 供压缩前钩子（Claude Code、Codex、Qoder 的 PreCompact；Pi 扩展、OpenCode 插件）调用：
从标准输入读取钩子 JSON（session_id、transcript_path、cwd 等），把当前会话只读提取成自动快照，
写入项目内：只有一个进行中的变更时写该变更目录的 context-auto.md；没有变更时按 dev-dump
的规则写 .dev/journal/ 下；有多个进行中的变更时，如果项目的当前变更记录（.dev/.runtime/，system-v14）
指出其中一个进行中的变更，写入该变更目录，否则写 .dev/journal/context-auto.md 并在文件中说明。
变更目录可能带 YYYY-MM-DD- 前缀，也可能是以前的无日期目录，两者都识别。
快照不替代模型整理的 context.md。snapshot 不向标准输出写内容（Claude Code 会把 PreCompact 钩子的
标准输出当作压缩摘要的指示），出错时只写标准错误，并且总是以 0 退出，不影响压缩。
"""
import argparse
import datetime
import json
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS = ["claude", "codex", "opencode", "pi", "agy", "deepseek", "qoder"]
TOOL_NAMES = {
    "claude": "Claude Code", "codex": "Codex", "opencode": "OpenCode", "pi": "Pi",
    "agy": "Antigravity CLI", "deepseek": "DeepSeek Harness", "qoder": "Qoder",
}

SOURCES = {
    "claude": {
        "store": "~/.claude/projects/<工作目录中非字母数字字符换成 ->/<会话id>.jsonl（CLAUDE_CONFIG_DIR 可改根目录）",
        "store_verified": True,
        "resume": "claude --resume <会话id>；最近一个会话：claude --continue",
        "resume_verified": True,
        "source": "Claude Code 官方文档 Manage sessions（code.claude.com/docs/en/sessions）",
    },
    "codex": {
        "store": "$CODEX_HOME/sessions（默认 ~/.codex/sessions）下的 rollout-*.jsonl；已归档的在 archived_sessions",
        "store_verified": True,
        "resume": "codex resume <会话id>；最近一个会话：codex resume --last",
        "resume_verified": True,
        "source": "Codex 官方文档 App troubleshooting（会话位置）、CLI reference（codex resume）",
    },
    "opencode": {
        "store": "~/.local/share/opencode/opencode.db（OPENCODE_DB 可改位置；XDG_DATA_HOME 设置时在其下的 opencode/）",
        "store_verified": True,
        "resume": "交互界面中用 /sessions（或 Ctrl+X L）选择会话；非交互：opencode run --session <会话id> \"<后续要求>\"；精简界面：opencode mini --session <会话id>",
        "resume_verified": True,
        "source": "OpenCode 官方文档 Troubleshooting（数据库位置）、CLI commands（run/mini --session）、TUI（/sessions）",
    },
    "pi": {
        "store": "~/.pi/agent/sessions/--<路径>--/<时间>_<会话id>.jsonl（--session-dir、PI_CODING_AGENT_SESSION_DIR、设置 sessionDir 可改位置）",
        "store_verified": True,
        "resume": "pi --session <会话id>；最近一个会话：pi --continue；会话中：/resume",
        "resume_verified": True,
        "source": "Pi 官方文档 Sessions and Context、Session Format（github.com/earendil-works/pi packages/coding-agent/docs）",
    },
    "agy": {
        "store": "~/.gemini/antigravity-cli/brain/<会话id>/.system_generated/logs/transcript.jsonl；最近会话缓存在 ~/.gemini/antigravity-cli/cache/last_conversations.json",
        "store_verified": True,
        "resume": "agy --conversation <会话id>；最近一个会话：agy -c（agy --continue）；会话中：/resume <会话id>",
        "resume_verified": True,
        "source": "Antigravity 官方文档 Hooks（transcriptPath）、Resume command、Managing conversations；记录各字段官方未公开，按第三方描述尽力解析",
    },
    "deepseek": {
        "store": "$DSH_HOME/sessions（默认 ~/.dsh/sessions）/<项目目录>--/<会话id>/session.vN.jsonl[.zstd]；默认 zstd 压缩",
        "store_verified": True,
        "resume": "dsh tui --resume <会话>；非交互：dsh --profile headless --session-id <会话id> \"<后续要求>\"",
        "resume_verified": True,
        "source": "DeepSeek Harness 源码：packages/bundle/base/cordis.patch.yml（root: dshHomePath('sessions')）、session-persistence-jsonl/src/format.ts、docs/cli-help.md",
    },
    "qoder": {
        "store": "~/.qoder/projects/<处理后的项目路径名>/<会话id>.jsonl（QODER_CONFIG_DIR 可改根目录）",
        "store_verified": True,
        "resume": "qoder --resume <会话id>；最近一个会话：qoder --continue；会话中：/resume",
        "resume_verified": True,
        "source": "Qoder 官方文档 Session Management（docs.qoder.com/cli/sessions）；记录各字段官方未公开，按与 Claude Code 相近的结构尽力解析",
    },
}


def home_dir():
    return Path(os.path.expanduser("~"))


def expand(p):
    return Path(os.path.expanduser(str(p)))


def norm(p):
    try:
        return os.path.normcase(os.path.realpath(str(p)))
    except Exception:
        return os.path.normcase(os.path.abspath(str(p)))


def in_project(cwd, project):
    """会话的工作目录是项目目录，或在项目目录之下。"""
    if not cwd:
        return False
    c, p = norm(cwd), norm(project)
    return c == p or c.startswith(p.rstrip(os.sep) + os.sep)


def read_text(p):
    try:
        with open(str(p), "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def iter_jsonl(p):
    t = read_text(p)
    if t is None:
        return
    for line in t.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if isinstance(o, dict):
            yield o


def mtime_iso(p):
    try:
        return datetime.datetime.fromtimestamp(os.path.getmtime(str(p)), datetime.timezone.utc).isoformat()
    except OSError:
        return ""


def to_local(ts):
    if ts is None or ts == "":
        return ""
    try:
        if isinstance(ts, (int, float)):
            v = float(ts)
            if v > 1e12:
                v /= 1000.0
            return datetime.datetime.fromtimestamp(v).strftime("%Y-%m-%d %H:%M")
        s = str(ts).replace("Z", "+00:00")
        d = datetime.datetime.fromisoformat(s)
        if d.tzinfo is not None:
            d = d.astimezone()
        return d.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(ts)[:16]


def sort_key(ts):
    if ts is None or ts == "":
        return 0.0
    try:
        if isinstance(ts, (int, float)):
            v = float(ts)
            return v / 1000.0 if v > 1e12 else v
        s = str(ts).replace("Z", "+00:00")
        d = datetime.datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.astimezone()
        return d.timestamp()
    except Exception:
        return 0.0


def walk_files(root, suffix):
    out = []
    root = Path(root)
    if not root.is_dir():
        return out
    for dp, dns, fns in os.walk(str(root)):
        for fn in fns:
            if fn.endswith(suffix):
                out.append(Path(dp) / fn)
    return out


def short(s, n=80):
    s = re.sub(r"\s+", " ", (s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


REDACT = "<已遮盖>"
_REDACT_PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), REDACT),
    (re.compile(r"(?i)(authorization\s*[:=]\s*)(?:bearer|basic|token)?\s*[^\s\"',]+"), r"\1" + REDACT),
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._\-+/=]{8,}"), r"\1 " + REDACT),
    (re.compile(r"(?i)([\"']?\b(?:password|passwd|pwd|secret|client_secret|api[_-]?key|apikey|access[_-]?key|secret[_-]?key|token|access[_-]?token|refresh[_-]?token|auth[_-]?token|private[_-]?key)\b[\"']?\s*[:=]\s*)([\"']?)([^\s\"',;&]{3,})\2"),
     r"\1\2" + REDACT + r"\2"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), REDACT),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"), REDACT),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"), REDACT),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), REDACT),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"), REDACT),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"), REDACT),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"), REDACT),
    (re.compile(r"(://[^/\s:@]+:)([^/\s@]+)(@)"), r"\1" + REDACT + r"\3"),
]


def redact(text):
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    for pat, rep in _REDACT_PATTERNS:
        text = pat.sub(rep, text)
    return text


PATH_KEYS = ("file_path", "path", "filePath", "notebook_path", "TargetFile", "AbsolutePath", "target_file", "file")
CMD_KEYS = ("command", "cmd", "CommandLine", "commandLine")


def blocks_text(content):
    if isinstance(content, str):
        return content
    parts = []
    if isinstance(content, list):
        for b in content:
            if isinstance(b, str):
                parts.append(b)
            elif isinstance(b, dict):
                if b.get("type") in ("text", "input_text", "output_text", None) and isinstance(b.get("text"), str):
                    parts.append(b["text"])
    return "\n".join(p for p in parts if p)


def tool_activity(name, inp):
    files, cmds = [], []
    if isinstance(inp, str):
        try:
            inp = json.loads(inp)
        except ValueError:
            cmds.append(inp)
            inp = None
    if isinstance(inp, dict):
        for k in PATH_KEYS:
            v = inp.get(k)
            if isinstance(v, str) and v:
                files.append(v)
        for k in CMD_KEYS:
            v = inp.get(k)
            if isinstance(v, str) and v:
                cmds.append(v)
            elif isinstance(v, list):
                cmds.append(" ".join(str(x) for x in v))
    return files, cmds


class Brief:
    def __init__(self):
        self.turns = []
        self.files = []
        self.cmds = []
        self.notes = []
        self.title = ""
        self.cwd = ""

    def add(self, role, text):
        text = (text or "").strip()
        if text:
            self.turns.append((role, text))

    def tool(self, name, inp):
        f, c = tool_activity(name, inp)
        for x in f:
            if x not in self.files:
                self.files.append(x)
        for x in c:
            self.cmds.append("%s: %s" % (name or "命令", short(x, 160)))


def looks_like_bootstrap(text):
    t = text.lstrip()
    return t.startswith("<environment_context>") or t.startswith("<system-reminder>") or \
        t.startswith("<user_instructions>") or t.startswith("# AGENTS.md instructions")


# ---------------------------------------------------------------- Claude Code / Qoder（JSONL 记录）

def claude_like_scan(path, b, collect_turns=True):
    first_user = ""
    cwd = ""
    for o in iter_jsonl(path):
        if not cwd and isinstance(o.get("cwd"), str):
            cwd = o["cwd"]
        if o.get("type") == "summary" and isinstance(o.get("summary"), str) and not b.title:
            b.title = o["summary"]
        if o.get("type") == "custom-title" and isinstance(o.get("customTitle"), str):
            b.title = o["customTitle"]
        msg = o.get("message")
        if not isinstance(msg, dict):
            continue
        t = o.get("type")
        content = msg.get("content")
        if t == "user" and o.get("isCompactSummary") is True:
            if collect_turns:
                b.add("压缩摘要", blocks_text(content))
            continue
        if t == "user":
            txt = ""
            if isinstance(content, str):
                txt = content
            elif isinstance(content, list):
                txt = "\n".join(blk["text"] for blk in content
                                if isinstance(blk, dict) and blk.get("type") == "text" and isinstance(blk.get("text"), str))
            if txt and not looks_like_bootstrap(txt):
                if not first_user:
                    first_user = txt
                if collect_turns:
                    b.add("用户", txt)
        elif t == "assistant" and isinstance(content, list):
            texts = []
            for blk in content:
                if not isinstance(blk, dict):
                    continue
                if blk.get("type") == "text" and isinstance(blk.get("text"), str):
                    texts.append(blk["text"])
                elif blk.get("type") == "tool_use":
                    b.tool(blk.get("name"), blk.get("input"))
            if collect_turns and texts:
                b.add("助手", "\n\n".join(texts))
    if not b.title:
        b.title = short(first_user)
    return cwd


def _dirname_matches(name, project):
    enc = re.sub(r"[^A-Za-z0-9]", "-", str(Path(project).resolve()))
    return name == enc


def _list_jsonl_project_dirs(tool, base, project, allp):
    out = []
    if not base.is_dir():
        return out
    for d in sorted(base.iterdir()):
        if not d.is_dir():
            continue
        index = {}
        idx = read_text(d / "sessions-index.json")
        if idx:
            try:
                for e in (json.loads(idx).get("entries") or []):
                    if isinstance(e, dict) and isinstance(e.get("id"), str):
                        index[e["id"]] = e
            except Exception:
                pass
        for f in sorted(d.glob("*.jsonl")):
            sid = f.stem
            b = Brief()
            cwd = claude_like_scan(f, b, collect_turns=False)
            e = index.get(sid) or {}
            cwd = cwd or e.get("cwd") or ""
            if not allp and not in_project(cwd, project):
                if cwd or not _dirname_matches(d.name, project):
                    continue
            if e.get("title"):
                b.title = e["title"]
            out.append(dict(tool=tool, id=sid, cwd=cwd, updated=mtime_iso(f),
                            title=redact(b.title), path=str(f)))
    return out


def list_claude(project, allp):
    base = expand(os.environ.get("CLAUDE_CONFIG_DIR") or (home_dir() / ".claude")) / "projects"
    return _list_jsonl_project_dirs("claude", base, project, allp)


def list_qoder(project, allp):
    base = expand(os.environ.get("QODER_CONFIG_DIR") or (home_dir() / ".qoder")) / "projects"
    return _list_jsonl_project_dirs("qoder", base, project, allp)


# ---------------------------------------------------------------- Codex

def _codex_cmd(args):
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            return args
    if isinstance(args, dict):
        for k in ("cmd", "command"):
            if isinstance(args.get(k), str):
                return args[k]
        if isinstance(args.get("argv"), list):
            return " ".join(str(x) for x in args["argv"])
    return ""


def codex_scan(path, b, collect_turns=True):
    meta = {}
    first_user = ""
    for o in iter_jsonl(path):
        p = o.get("payload")
        if o.get("type") == "session_meta" and isinstance(p, dict):
            meta = p
            continue
        if o.get("type") == "compacted":
            if collect_turns:
                b.add("标记", "——上下文在此被压缩——")
            continue
        if not isinstance(p, dict):
            continue
        pt = p.get("type")
        if pt in ("function_call", "custom_tool_call"):
            name = p.get("name") or "工具"
            if pt == "function_call":
                cmd = _codex_cmd(p.get("arguments"))
                if cmd:
                    b.cmds.append("%s: %s" % (name, short(cmd, 160)))
                else:
                    b.tool(name, p.get("arguments"))
            else:
                b.tool(name, p.get("input"))
            continue
        if pt == "local_shell_call":
            act = p.get("action") or {}
            cmd = act.get("command") if isinstance(act, dict) else None
            if isinstance(cmd, list):
                cmd = " ".join(str(x) for x in cmd)
            if cmd:
                b.cmds.append("shell: %s" % short(cmd, 160))
            continue
        if o.get("type") == "response_item" and pt == "message":
            role = p.get("role")
            txt = blocks_text(p.get("content"))
            if role not in ("user", "assistant") or not txt:
                continue
            if role == "user":
                if looks_like_bootstrap(txt):
                    continue
                if not first_user:
                    first_user = txt
                if collect_turns:
                    b.add("用户", txt)
            elif collect_turns:
                b.add("助手", txt)
    if not b.title:
        b.title = short(first_user)
    return meta


def list_codex(project, allp):
    ch = expand(os.environ.get("CODEX_HOME") or (home_dir() / ".codex"))
    out = []
    for sub in ("sessions", "archived_sessions"):
        for f in walk_files(ch / sub, ".jsonl"):
            b = Brief()
            meta = codex_scan(f, b, collect_turns=False)
            cwd = meta.get("cwd") or ""
            if not allp and not in_project(cwd, project):
                continue
            m = re.match(r"^rollout-.*?-([0-9a-fA-F\-]{36})$", f.stem)
            sid = meta.get("id") or (m.group(1) if m else f.stem)
            out.append(dict(tool="codex", id=str(sid), cwd=cwd, updated=mtime_iso(f),
                            title=redact(b.title) + ("（已归档）" if sub == "archived_sessions" else ""),
                            path=str(f)))
    return out


# ---------------------------------------------------------------- Pi

def pi_active_path(entries):
    """按 id/parentId 从最后一条有 id 的记录回溯到根，得到当前分支。"""
    by_id = {e.get("id"): e for e in entries if isinstance(e.get("id"), str)}
    leaf = None
    for e in reversed(entries):
        if isinstance(e.get("id"), str):
            leaf = e
            break
    path, seen = [], set()
    cur = leaf
    while cur is not None and cur.get("id") not in seen:
        seen.add(cur.get("id"))
        path.append(cur)
        pid = cur.get("parentId")
        cur = by_id.get(pid) if isinstance(pid, str) else None
    path.reverse()
    return path


def pi_scan(path, b, collect_turns=True):
    entries = list(iter_jsonl(path))
    header = entries[0] if entries and entries[0].get("type") == "session" else {}
    first_user = ""
    for e in pi_active_path(entries):
        t = e.get("type")
        if t == "session_info" and isinstance(e.get("name"), str) and e["name"].strip():
            b.title = e["name"].strip()
            continue
        if t == "compaction":
            if collect_turns:
                b.add("标记", "——上下文在此被压缩——")
                if isinstance(e.get("summary"), str):
                    b.add("压缩摘要", e["summary"])
            continue
        if t != "message" or not isinstance(e.get("message"), dict):
            continue
        m = e["message"]
        role = m.get("role")
        if role == "user":
            txt = blocks_text(m.get("content"))
            if txt and not looks_like_bootstrap(txt):
                if not first_user:
                    first_user = txt
                if collect_turns:
                    b.add("用户", txt)
        elif role == "assistant":
            texts = []
            for blk in m.get("content") if isinstance(m.get("content"), list) else []:
                if isinstance(blk, dict):
                    if blk.get("type") == "text" and isinstance(blk.get("text"), str):
                        texts.append(blk["text"])
                    elif blk.get("type") == "toolCall":
                        b.tool(blk.get("name"), blk.get("arguments"))
            if collect_turns and texts:
                b.add("助手", "\n\n".join(texts))
        elif role == "bashExecution" and isinstance(m.get("command"), str):
            b.cmds.append("bash: %s" % short(m["command"], 160))
    if not b.title:
        b.title = short(first_user)
    return header


def pi_session_roots(project):
    roots = []
    env = os.environ.get("PI_CODING_AGENT_SESSION_DIR")
    if env:
        roots.append(expand(env))
    agent = expand(os.environ.get("PI_CODING_AGENT_DIR") or (home_dir() / ".pi" / "agent"))
    for sf in (agent / "settings.json", Path(project) / ".pi" / "settings.json"):
        t = read_text(sf)
        if t:
            try:
                sd = json.loads(t).get("sessionDir")
                if isinstance(sd, str) and sd:
                    p = expand(sd)
                    roots.append(p if p.is_absolute() else Path(project) / p)
            except Exception:
                pass
    roots.append(agent / "sessions")
    out = []
    for r in roots:
        if str(r) not in [str(x) for x in out]:
            out.append(r)
    return out


def list_pi(project, allp):
    out, seen = [], set()
    for root in pi_session_roots(project):
        for f in walk_files(root, ".jsonl"):
            if str(f) in seen:
                continue
            seen.add(str(f))
            b = Brief()
            header = pi_scan(f, b, collect_turns=False)
            if not header:
                continue
            cwd = header.get("cwd") or ""
            if not allp and not in_project(cwd, project):
                continue
            sid = header.get("id")
            if not isinstance(sid, str):
                base = f.stem
                sid = base.split("_", 1)[1] if "_" in base else base
            out.append(dict(tool="pi", id=sid, cwd=cwd, updated=mtime_iso(f),
                            title=redact(b.title), path=str(f)))
    return out


# ---------------------------------------------------------------- OpenCode（SQLite，只读）

def opencode_db():
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    d = Path(xdg) / "opencode" if xdg else home_dir() / ".local" / "share" / "opencode"
    ov = os.environ.get("OPENCODE_DB", "").strip()
    if ov:
        if ov == ":memory:":
            return None
        p = expand(ov)
        return p if p.is_absolute() else d / p
    primary = d / "opencode.db"
    if primary.is_file():
        return primary
    best = None
    if d.is_dir():
        for f in d.glob("opencode-*.db"):
            if best is None or f.stat().st_mtime > best.stat().st_mtime:
                best = f
    return best


def open_ro(db):
    uri = Path(db).resolve().as_uri() + "?mode=ro&immutable=1"
    return sqlite3.connect(uri, uri=True)


def _cols(con, table):
    try:
        return [r[1] for r in con.execute("PRAGMA table_info(%s)" % table)]
    except sqlite3.Error:
        return []


def list_opencode(project, allp, notes):
    db = opencode_db()
    if db is None or not Path(db).is_file():
        return []
    out = []
    con = None
    try:
        con = open_ro(db)
        cols = _cols(con, "session")
        if not cols:
            notes.append("OpenCode：数据库 %s 中没有 session 表，可能是版本不同，未读取。" % db)
            return []
        cwdcol = "directory" if "directory" in cols else ("cwd" if "cwd" in cols else None)
        sel = ["id"] + ([cwdcol] if cwdcol else []) + [c for c in ("title", "time_updated", "time_created", "parent_id") if c in cols]
        for row in con.execute("SELECT %s FROM session" % ", ".join(sel)):
            r = dict(zip(sel, row))
            cwd = (r.get(cwdcol) or "") if cwdcol else ""
            if not allp and not in_project(cwd, project):
                continue
            title = r.get("title") or ""
            if r.get("parent_id"):
                title = ((title + " ") if title else "") + "（子会话）"
            out.append(dict(tool="opencode", id=str(r["id"]), cwd=cwd,
                            updated=r.get("time_updated") or r.get("time_created") or "",
                            title=redact(title), path=str(db)))
    except sqlite3.Error as e:
        notes.append("OpenCode：读取数据库 %s 失败：%s" % (db, e))
    finally:
        if con is not None:
            con.close()
    return out


def opencode_extract(db, sid, b):
    con = open_ro(db)
    try:
        mcols = _cols(con, "message")
        pcols = _cols(con, "part")
        if not mcols:
            b.notes.append("数据库中没有 message 表。")
            return
        order = "time_created" if "time_created" in mcols else "rowid"
        msgs = [(r[0], r[1]) for r in con.execute(
            "SELECT id, data FROM message WHERE session_id = ? ORDER BY %s" % order, (sid,))]
        parts = {}
        if pcols:
            porder = "time_created" if "time_created" in pcols else "rowid"
            for mid, data in con.execute("SELECT message_id, data FROM part WHERE session_id = ? ORDER BY %s" % porder, (sid,)):
                parts.setdefault(mid, []).append(data)
        cur = con.execute("SELECT * FROM session WHERE id = ?", (sid,))
        srow = cur.fetchone()
        if srow:
            sd = dict(zip([d[0] for d in cur.description], srow))
            b.title = sd.get("title") or ""
            b.cwd = sd.get("directory") or sd.get("cwd") or ""
    finally:
        con.close()
    first_user = ""
    for mid, data in msgs:
        try:
            md = json.loads(data)
        except Exception:
            continue
        role = md.get("role")
        texts = []
        for praw in parts.get(mid, []):
            try:
                pd = json.loads(praw)
            except Exception:
                continue
            pt = pd.get("type")
            if pt == "text" and isinstance(pd.get("text"), str):
                texts.append(pd["text"])
            elif pt == "tool":
                st = pd.get("state") if isinstance(pd.get("state"), dict) else {}
                b.tool(pd.get("tool"), st.get("input"))
            elif pt == "compaction":
                b.add("标记", "——上下文在此被压缩——")
        txt = "\n".join(texts)
        if role == "user" and txt and not looks_like_bootstrap(txt):
            if not first_user:
                first_user = txt
            b.add("用户", txt)
        elif role == "assistant" and txt:
            b.add("助手", txt)
    if not b.title:
        b.title = short(first_user)


# ---------------------------------------------------------------- Antigravity CLI

def agy_root():
    return home_dir() / ".gemini" / "antigravity-cli"


def agy_workspace_map():
    """conversationId -> workspace。官方文档只说明了 cache/last_conversations.json（工作目录 -> 最近会话）；
    history.jsonl 的格式来自第三方描述，只在存在时用作补充。"""
    m = {}
    for o in iter_jsonl(agy_root() / "history.jsonl"):
        cid, ws = o.get("conversationId"), o.get("workspace")
        if isinstance(cid, str) and isinstance(ws, str):
            m[cid] = ws
    t = read_text(agy_root() / "cache" / "last_conversations.json")
    if t:
        try:
            d = json.loads(t)
            if isinstance(d, dict):
                for ws, cid in d.items():
                    if isinstance(cid, str) and isinstance(ws, str):
                        m.setdefault(cid, ws)
        except Exception:
            pass
    return m


def agy_transcript(cid):
    d = agy_root() / "brain" / cid / ".system_generated" / "logs"
    cands = [p for p in (d / "transcript.jsonl", d / "transcript_full.jsonl") if p.is_file()]
    if not cands:
        return None
    return max(cands, key=lambda p: p.stat().st_size)


def agy_scan(path, b, collect_turns=True):
    first_user = ""
    for o in iter_jsonl(path):
        t = o.get("type")
        content = o.get("content") if isinstance(o.get("content"), str) else ""
        if t == "USER_INPUT":
            m = re.search(r"<USER_REQUEST>(.*?)</USER_REQUEST>", content, re.S)
            txt = (m.group(1) if m else content).strip()
            if txt:
                if not first_user:
                    first_user = txt
                if collect_turns:
                    b.add("用户", txt)
        elif t == "PLANNER_RESPONSE":
            if collect_turns and content:
                b.add("助手", content)
            for tc in o.get("tool_calls") or []:
                if isinstance(tc, dict):
                    b.tool(tc.get("name"), tc.get("args"))
        elif t == "CHECKPOINT":
            if collect_turns:
                b.add("标记", "——检查点（上下文可能在此被压缩）——")
    if not b.title:
        b.title = short(first_user)


def list_agy(project, allp, notes):
    brain = agy_root() / "brain"
    out = []
    if not brain.is_dir():
        return out
    wmap = agy_workspace_map()
    unknown = 0
    for d in sorted(brain.iterdir()):
        if not d.is_dir():
            continue
        f = agy_transcript(d.name)
        if f is None:
            continue
        cwd = wmap.get(d.name, "")
        if not allp and not in_project(cwd, project):
            if not cwd:
                unknown += 1
            continue
        b = Brief()
        agy_scan(f, b, collect_turns=False)
        out.append(dict(tool="agy", id=d.name, cwd=cwd, updated=mtime_iso(f),
                        title=redact(b.title), path=str(f)))
    if unknown and not allp:
        notes.append("Antigravity CLI：%d 个会话无法确定所属工作目录（记录中没有工作目录，缓存和 history.jsonl 中也没有对应项），未列出；加 --all-projects 可列出全部。" % unknown)
    return out


# ---------------------------------------------------------------- DeepSeek Harness

def dsh_root():
    return expand(os.environ.get("DSH_HOME") or (home_dir() / ".dsh")) / "sessions"


def dsh_read(path):
    """返回 (文本, 说明)。zstd 压缩的日志在 Python 3.14+ 用标准库解压，否则尝试系统 zstd 命令（只读，输出到标准输出）。"""
    data = Path(path).read_bytes()
    if str(path).endswith(".zstd"):
        try:
            from compression import zstd  # Python 3.14+
            data = zstd.decompress(data)
        except Exception:
            try:
                r = subprocess.run(["zstd", "-d", "-c", str(path)], stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, timeout=60)
                if r.returncode != 0:
                    raise RuntimeError(r.stderr.decode("utf-8", "replace").strip())
                data = r.stdout
            except Exception as e:
                return None, "日志是 zstd 压缩的，当前环境无法解压（需要 Python 3.14+ 或系统 zstd 命令）：%s" % e
    return data.decode("utf-8", "replace"), ""


def dsh_logs():
    root = dsh_root()
    out = []
    if not root.is_dir():
        return out
    pat = re.compile(r"^session(?:\.v(\d+))?\.jsonl(\.zstd)?$")
    for dp, dns, fns in os.walk(str(root)):
        best = None
        for fn in fns:
            m = pat.match(fn)
            if m:
                v = int(m.group(1) or 0)
                if best is None or v > best[0]:
                    best = (v, Path(dp) / fn)
        if best:
            out.append(best[1])
    return out


def dsh_scan(text, b, collect_turns=True):
    header = {}
    first_user = ""
    for i, line in enumerate(text.splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if not isinstance(o, dict):
            continue
        t = o.get("type")
        if i == 0 and t == "session":
            header = o
            continue
        d = o.get("data") if isinstance(o.get("data"), dict) else {}
        if t == "session/title" and isinstance(d.get("title"), str):
            b.title = d["title"]
        elif t == "user/message":
            txt = blocks_text(d.get("content"))
            if txt and not looks_like_bootstrap(txt):
                if not first_user:
                    first_user = txt
                if collect_turns:
                    b.add("用户", txt)
        elif t == "assistant/message":
            msg = d.get("message") if isinstance(d.get("message"), dict) else {}
            txt = blocks_text(msg.get("content"))
            if collect_turns and txt:
                b.add("助手", txt)
        elif t == "tool/call":
            b.tool(d.get("name"), d.get("arguments"))
        elif t == "compaction/summary" and collect_turns:
            b.add("标记", "——上下文在此被压缩——")
    if not b.title:
        b.title = short(first_user)
    return header


def list_deepseek(project, allp, notes):
    out = []
    for f in dsh_logs():
        text, why = dsh_read(f)
        b = Brief()
        header = dsh_scan(text, b, collect_turns=False) if text is not None else {}
        if text is None:
            notes.append("DeepSeek Harness：%s：%s" % (f, why))
        cwd = header.get("cwd") or ""
        if not allp and not in_project(cwd, project):
            if text is None and not cwd:
                notes.append("DeepSeek Harness：上面这个会话无法判断所属项目，未列出。")
            continue
        sid = header.get("id") or f.parent.name
        out.append(dict(tool="deepseek", id=str(sid), cwd=cwd, updated=mtime_iso(f),
                        title=redact(b.title) + ("（压缩，未能读取）" if text is None else ""), path=str(f)))
    return out


# ---------------------------------------------------------------- 汇总

def collect(project, tools, allp):
    res, notes = [], []
    for t in tools:
        try:
            if t == "claude":
                res += list_claude(project, allp)
            elif t == "qoder":
                res += list_qoder(project, allp)
            elif t == "codex":
                res += list_codex(project, allp)
            elif t == "pi":
                res += list_pi(project, allp)
            elif t == "opencode":
                res += list_opencode(project, allp, notes)
            elif t == "agy":
                res += list_agy(project, allp, notes)
            elif t == "deepseek":
                res += list_deepseek(project, allp, notes)
        except Exception as e:  # 某个工具的存储格式变化不应影响其他工具
            notes.append("%s：读取失败：%s" % (TOOL_NAMES[t], e))
    res.sort(key=lambda r: sort_key(r["updated"]), reverse=True)
    return res, notes


def find_session(project, tool, sid, notes):
    res, n = collect(project, [tool], True)
    notes += n
    exact = [r for r in res if r["id"] == sid]
    if exact:
        return exact[0]
    pre = [r for r in res if r["id"].startswith(sid)] if sid else []
    if len(pre) == 1:
        return pre[0]
    if len(pre) > 1:
        raise SystemExit("会话 id 前缀 %s 对应多个会话：%s" % (sid, "、".join(r["id"] for r in pre)))
    raise SystemExit("没有找到 %s 的会话 %s" % (TOOL_NAMES[tool], sid))


def extract(tool, s, b):
    p = s["path"]
    if tool in ("claude", "qoder"):
        b.cwd = claude_like_scan(p, b) or s.get("cwd", "")
    elif tool == "codex":
        b.cwd = codex_scan(p, b).get("cwd") or ""
    elif tool == "pi":
        b.cwd = pi_scan(p, b).get("cwd") or ""
    elif tool == "opencode":
        opencode_extract(p, s["id"], b)
    elif tool == "agy":
        agy_scan(p, b)
        b.cwd = s.get("cwd", "")
    elif tool == "deepseek":
        text, why = dsh_read(p)
        if text is None:
            b.notes.append(why)
        else:
            b.cwd = dsh_scan(text, b).get("cwd") or ""


# ---------------------------------------------------------------- 项目状态

def read_state(project):
    out = []
    ch = Path(project) / ".dev" / "changes"
    if not ch.is_dir():
        return out
    for d in sorted(ch.iterdir()):
        if not d.is_dir() or d.name == "archive":
            continue
        st = read_text(d / "state.yaml") or ""
        info = {"change": d.name}
        for k in ("phase", "status", "level", "next"):
            m = re.search(r"^%s:\s*(.*)$" % k, st, re.M)
            info[k] = m.group(1).strip() if m else ""
        info["context_dump"] = (d / "context.md").is_file()
        out.append(info)
    return out


def git_summary(project):
    try:
        r = subprocess.run(["git", "-C", str(project), "status", "--short", "--branch"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        if r.returncode != 0:
            return ""
        st = r.stdout.decode("utf-8", "replace").strip()
        r2 = subprocess.run(["git", "-C", str(project), "log", "--oneline", "-5"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        lg = r2.stdout.decode("utf-8", "replace").strip() if r2.returncode == 0 else ""
        return st + ("\n\n最近提交：\n" + lg if lg else "")
    except Exception:
        return ""


FENCE = chr(96) * 3


def fill_resume(text, sid):
    """把恢复命令中的会话 id 占位符换成实际的会话 id，使其可以直接复制。"""
    q = shlex.quote(sid) if sid else sid
    return text.replace("<会话id>", q).replace("<会话>", q)


def render_brief(tool, s, b, project, max_chars):
    src = SOURCES[tool]
    L = []
    L.append("# 会话接续简报：%s %s" % (TOOL_NAMES[tool], s["id"]))
    L.append("")
    L.append("生成时间：%s（本地时间）。简报是提取时的记录；继续之前以项目文件（.dev/changes/）和 git 为准。" %
             datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
    L.append("")
    L.append("- 工具：%s" % TOOL_NAMES[tool])
    L.append("- 会话 id：%s" % s["id"])
    L.append("- 工作目录：%s" % (b.cwd or s.get("cwd") or "（记录中没有）"))
    L.append("- 最后更新：%s" % to_local(s.get("updated")))
    L.append("- 标题或首条用户消息：%s" % (b.title or s.get("title") or "（无）"))
    L.append("- 会话文件：%s（只读）" % s["path"])
    if src["resume_verified"]:
        L.append("- 在同一工具中恢复：%s" % fill_resume(src["resume"], s["id"]))
    else:
        L.append("- 在同一工具中恢复：该工具的恢复命令未能核实，请用本简报接续。")
    L.append("")
    for n in b.notes:
        L.append("> 注意：%s" % n)
    if b.notes:
        L.append("")
    L.append("## 会话中动过的文件和执行过的命令")
    if b.files:
        L.append("文件：")
        for f in b.files[:200]:
            L.append("- %s" % f)
    if b.cmds:
        L.append("命令（最多列出最后 60 条）：")
        for c in b.cmds[-60:]:
            L.append("- %s" % c)
    if not b.files and not b.cmds:
        L.append("（会话记录中没有可识别的工具调用）")
    L.append("")
    L.append("## 项目中的变更状态")
    states = read_state(project)
    if states:
        for x in states:
            L.append("- .dev/changes/%s/：阶段 %s，状态 %s，下一步 %s%s" % (
                x["change"], x["phase"] or "?", x["status"] or "?", x["next"] or "?",
                "；有知识转储 context.md" if x["context_dump"] else ""))
    else:
        L.append("（项目中没有未归档的变更目录）")
    g = git_summary(project)
    if g:
        L.append("")
        L.append("git 状态：")
        L.append(FENCE)
        L.append(g)
        L.append(FENCE)
    L.append("")
    L.append("## 对话（用户与助手的文字）")
    body = []
    for role, text in b.turns:
        body.append("### %s" % role)
        body.append(text)
        body.append("")
    txt = "\n".join(body)
    if max_chars and len(txt) > max_chars:
        head = max_chars // 4
        tail = max_chars - head
        txt = txt[:head] + "\n\n……（中间省略 %d 个字符；需要时用 --max-chars 调大）……\n\n" % (len(txt) - max_chars) + txt[-tail:]
    L.append(txt if txt else "（没有提取到对话文字）")
    return redact("\n".join(L) + "\n")


# ---------------------------------------------------------------- 命令

def cmd_list(args, project):
    tools = TOOLS if not args.tool else args.tool
    res, notes = collect(project, tools, args.all_projects)
    if args.limit and args.limit > 0:
        res = res[: args.limit]
    if args.json:
        print(json.dumps({"project": str(project), "sessions": res, "notes": notes}, ensure_ascii=False, indent=2))
        return 0
    print("项目：%s%s" % (project, "（列出所有项目的会话）" if args.all_projects else ""))
    if not res:
        print("没有找到会话。")
    else:
        print("%-10s %-38s %-16s %-30s %s" % ("工具", "会话 id", "最后更新", "工作目录", "标题或首条用户消息"))
        for r in res:
            print("%-10s %-38s %-16s %-30s %s" % (r["tool"], r["id"], to_local(r["updated"]),
                                                 short(r["cwd"] or "?", 30), short(r["title"], 60)))
    for n in dict.fromkeys(notes):
        print("说明：" + n)
    return 0


def cmd_sources(args, project):
    if args.json:
        print(json.dumps(SOURCES, ensure_ascii=False, indent=2))
        return 0
    for t in TOOLS:
        s = SOURCES[t]
        print("%s（%s）" % (TOOL_NAMES[t], t))
        print("  会话存储：%s%s" % (s["store"], "" if s["store_verified"] else "（未核实）"))
        print("  恢复方式：%s%s" % (s["resume"], "" if s["resume_verified"] else "（未核实）"))
        print("  来源：%s" % s["source"])
    return 0


def cmd_state(args, project):
    states = read_state(project)
    if args.json:
        print(json.dumps(states, ensure_ascii=False, indent=2))
        return 0
    if not states:
        print("项目中没有未归档的变更目录。")
    for x in states:
        print(".dev/changes/%s/：阶段 %s，状态 %s，级别 %s，下一步 %s%s" % (
            x["change"], x["phase"] or "?", x["status"] or "?", x["level"] or "?", x["next"] or "?",
            "；有知识转储 context.md" if x["context_dump"] else ""))
    return 0


def cmd_brief(args, project):
    if args.tool not in TOOLS:
        raise SystemExit("未知工具：%s（可选：%s）" % (args.tool, "、".join(TOOLS)))
    notes = []
    s = find_session(project, args.tool, args.id, notes)
    b = Brief()
    b.notes += notes
    extract(args.tool, s, b)
    text = render_brief(args.tool, s, b, project, args.max_chars)
    if args.record is not None:
        change = args.record
        if not change:
            active = [x["change"] for x in read_state(project)]
            ptr, _ = _pointer_change(project, s["id"])
            if len(active) == 1:
                change = active[0]
            elif ptr and ptr in active:
                change = ptr
            else:
                raise SystemExit("--record 需要指定变更名：项目中有 %d 个未归档变更。" % len(active))
        if not re.match(r"^[a-z0-9][a-z0-9\-]*$", change):
            raise SystemExit("变更名不合法：%s" % change)
        d = resolve_change_dir(project, change)
        out = d / ("session-brief-%s-%s.md" % (args.tool, re.sub(r"[^A-Za-z0-9_.\-]", "_", s["id"])))
    elif args.out:
        out = Path(args.out)
    else:
        d = Path(tempfile.gettempdir()) / "dev-session-briefs"
        d.mkdir(parents=True, exist_ok=True)
        out = d / ("session-brief-%s-%s.md" % (args.tool, re.sub(r"[^A-Za-z0-9_.\-]", "_", s["id"])))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(str(out))
    return 0



# ---------------------------------------------------------------- system-v14：带日期的变更目录与当前变更记录

DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}-(.+)$")


def resolve_change_dir(project, change):
    """找到未归档的变更目录：先按目录名精确匹配；找不到时按去掉 YYYY-MM-DD- 前缀后的名称匹配。"""
    ch = Path(project) / ".dev" / "changes"
    d = ch / change
    if d.is_dir() and change != "archive":
        return d
    base = DATE_PREFIX.match(change).group(1) if DATE_PREFIX.match(change) else change
    hits = []
    if ch.is_dir():
        for x in sorted(ch.iterdir()):
            if not x.is_dir() or x.name == "archive":
                continue
            m = DATE_PREFIX.match(x.name)
            if m and m.group(1) == base:
                hits.append(x)
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        raise SystemExit("变更名 %s 对应多个变更目录：%s。请给出完整目录名。" % (change, "、".join(h.name for h in hits)))
    raise SystemExit("变更目录不存在：%s" % d)


def _pointer_change(project, sid=""):
    """读取项目内的当前变更记录。返回（变更目录名或空串，说明）。失效的记录返回空串。"""
    rt = Path(project) / ".dev" / ".runtime"
    cands = []
    if sid:
        key = re.sub(r"[^A-Za-z0-9_.\-]", "_", sid)[:120]
        cands.append((rt / "sessions" / key, "会话级当前变更记录"))
    for e in ("DEV_SESSION", "CLAUDE_SESSION_ID", "CODEX_THREAD_ID"):
        v = os.environ.get(e)
        if v and not sid:
            key = re.sub(r"[^A-Za-z0-9_.\-]", "_", v)[:120]
            cands.append((rt / "sessions" / key, "会话级当前变更记录"))
            break
    cands.append((rt / "current-change", "当前变更记录 .dev/.runtime/current-change"))
    notes = []
    for p, label in cands:
        if not p.is_file():
            continue
        val = (read_text(p) or "").strip().split("\n")[0].strip()
        if not val:
            continue
        d = Path(project) / ".dev" / "changes" / val
        if not d.is_dir() or val == "archive" or "/" in val:
            notes.append("%s指向的变更 %s 不存在或已归档，视为失效。" % (label, val))
            continue
        st = read_text(d / "state.yaml") or ""
        m = re.search(r"^status:\s*(.*)$", st, re.M)
        status = m.group(1).strip() if m else ""
        if status in DONE_STATUS:
            notes.append("%s指向的变更 %s 状态为“%s”，视为失效。" % (label, val, status))
            continue
        return val, "%s指出当前变更是 %s。" % (label, val)
    return "", " ".join(notes)


# ---------------------------------------------------------------- 压缩前自动快照（system-v13）

SNAPSHOT_NAME = "context-auto.md"
DONE_STATUS = ("已完成", "已归档")


def project_root_of(start):
    """从钩子给出的工作目录向上找 git 仓库根目录；不是 git 仓库时就用该目录。"""
    d = Path(start).resolve()
    try:
        r = subprocess.run(["git", "-C", str(d), "rev-parse", "--show-toplevel"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            return Path(r.stdout.decode("utf-8", "replace").strip()).resolve()
    except Exception:
        pass
    return d


def choose_snapshot_target(project, sid=""):
    """返回（目标文件，位置说明）。"""
    states = read_state(project)
    active = [x for x in states if x.get("status", "") not in DONE_STATUS]
    if len(active) == 1:
        d = Path(project) / ".dev" / "changes" / active[0]["change"]
        return d / SNAPSHOT_NAME, "项目中只有一个进行中的变更 %s，写入该变更目录。" % active[0]["change"]
    j = Path(project) / ".dev" / "journal"
    if len(active) > 1:
        ptr, pnote = _pointer_change(project, sid)
        if ptr and ptr in [x["change"] for x in active]:
            d = Path(project) / ".dev" / "changes" / ptr
            return d / SNAPSHOT_NAME, "项目中有 %d 个进行中的变更；%s写入该变更目录。" % (len(active), pnote)
        names = "、".join(x["change"] for x in active)
        return j / SNAPSHOT_NAME, ("项目中有 %d 个进行中的变更（%s），无法确定本次会话属于哪一个，因此不写入任何变更目录，"
                                   "改为写入 .dev/journal/%s。读取时请自行判断它对应哪个变更。" % (len(active), names, SNAPSHOT_NAME)
                                   + ((" " + pnote) if pnote else ""))
    subs = sorted(d for d in j.iterdir() if d.is_dir()) if j.is_dir() else []
    if len(subs) == 1:
        return subs[0] / SNAPSHOT_NAME, "项目中没有进行中的变更，按 dev-dump 的规则写入唯一的开发者笔记目录 .dev/journal/%s/。" % subs[0].name
    if len(subs) > 1:
        return j / SNAPSHOT_NAME, "项目中没有进行中的变更，.dev/journal/ 下有多个开发者目录，无法确定是哪一位，写入 .dev/journal/%s。" % SNAPSHOT_NAME
    return j / SNAPSHOT_NAME, "项目中没有进行中的变更，按 dev-dump 的规则写入 .dev/journal/%s。" % SNAPSHOT_NAME


def _id_from_transcript(tool, path):
    p = Path(path)
    if tool == "agy":
        # .../brain/<会话id>/.system_generated/logs/transcript.jsonl
        for anc in p.parents:
            if anc.parent.name == "brain":
                return anc.name
        return ""
    if tool == "deepseek":
        return p.parent.name
    if tool == "pi":
        for o in iter_jsonl(p):
            if o.get("type") == "session" and isinstance(o.get("id"), str):
                return o["id"]
            break
        m = re.search(r"_(.+)$", p.name.split(".jsonl")[0])
        return m.group(1) if m else p.stem
    if tool == "codex":
        for o in iter_jsonl(p):
            if o.get("type") == "session_meta" and isinstance(o.get("payload"), dict):
                return o["payload"].get("id") or ""
            break
    return p.name.split(".jsonl")[0]


def render_snapshot(tool, s, b, project, where, trigger, max_chars, problem=""):
    L = []
    L.append("# 自动快照（压缩前自动提取，未经整理）")
    L.append("")
    L.append("本文件由压缩前钩子调用 sessions.py snapshot 自动写入，是当前会话的只读提取，不是模型整理的知识转储 context.md。")
    L.append("它可能包含无关内容，也可能缺少会话记录尚未写入的最近消息。以 context.md、state.yaml、progress.md、tasks.md 和 git 为准；")
    L.append("本文件只在这些都不够时作为补充线索。下一次压缩会覆盖本文件。")
    L.append("")
    L.append("- 生成时间：%s（本地时间）" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
    L.append("- 工具：%s" % TOOL_NAMES[tool])
    if trigger:
        L.append("- 压缩触发方式：%s" % trigger)
    L.append("- 位置说明：%s" % where)
    if s:
        L.append("- 会话 id：%s" % s["id"])
        L.append("- 会话文件：%s（只读）" % s["path"])
        L.append("- 工作目录：%s" % (b.cwd or s.get("cwd") or "（记录中没有）"))
        if SOURCES[tool]["resume_verified"]:
            L.append("- 在同一工具中恢复：%s" % fill_resume(SOURCES[tool]["resume"], s["id"]))
    if problem:
        L.append("- 注意：%s" % problem)
    for n in (b.notes if b else []):
        L.append("- 注意：%s" % n)
    L.append("")
    L.append("## 项目中的变更状态")
    states = read_state(project)
    if states:
        for x in states:
            L.append("- .dev/changes/%s/：阶段 %s，状态 %s，下一步 %s%s" % (
                x["change"], x["phase"] or "?", x["status"] or "?", x["next"] or "?",
                "；有知识转储 context.md" if x["context_dump"] else ""))
    else:
        L.append("（项目中没有未归档的变更目录）")
    g = git_summary(project)
    if g:
        L.append("")
        L.append("git 状态：")
        L.append(FENCE)
        L.append(g)
        L.append(FENCE)
    if b is not None and s:
        L.append("")
        L.append("## 会话中动过的文件和执行过的命令")
        if b.files:
            L.append("文件：")
            for f in b.files[:200]:
                L.append("- %s" % f)
        if b.cmds:
            L.append("命令（最多列出最后 60 条）：")
            for c in b.cmds[-60:]:
                L.append("- %s" % c)
        if not b.files and not b.cmds:
            L.append("（会话记录中没有可识别的工具调用）")
        L.append("")
        L.append("## 对话（用户与助手的文字）")
        body = []
        for role, text in b.turns:
            body.append("### %s" % role)
            body.append(text)
            body.append("")
        txt = "\n".join(body)
        if max_chars and len(txt) > max_chars:
            head = max_chars // 4
            tail = max_chars - head
            txt = txt[:head] + "\n\n……（中间省略 %d 个字符）……\n\n" % (len(txt) - max_chars) + txt[-tail:]
        L.append(txt if txt else "（没有提取到对话文字）")
    return redact("\n".join(L) + "\n")


def cmd_snapshot(args, project_arg):
    try:
        _snapshot(args)
    except BaseException as e:  # 钩子失败不得影响压缩
        try:
            sys.stderr.write("sessions.py snapshot：%s\n" % e)
        except Exception:
            pass
    return 0


def _snapshot(args):
    tool = args.tool
    if tool not in TOOLS:
        raise ValueError("未知工具：%s" % tool)
    hook = {}
    if not sys.stdin.isatty():
        raw = sys.stdin.read()
        if raw.strip():
            try:
                hook = json.loads(raw)
            except ValueError:
                hook = {}
    if not isinstance(hook, dict):
        hook = {}
    sid = args.id or hook.get("session_id") or hook.get("sessionID") or ""
    tpath = args.transcript or hook.get("transcript_path") or ""
    if not isinstance(sid, str):
        sid = str(sid)
    if not isinstance(tpath, str):
        tpath = ""
    trigger = hook.get("trigger") or hook.get("reason") or ""
    if not isinstance(trigger, str):
        trigger = ""
    if args.project:
        project = Path(args.project).resolve()
    else:
        cwd = hook.get("cwd") if isinstance(hook.get("cwd"), str) and hook.get("cwd") else os.getcwd()
        project = project_root_of(cwd)
    if norm(project) == norm(home_dir()):
        raise ValueError("项目目录是用户主目录，不写入快照：%s" % project)

    notes = []
    s = None
    problem = ""
    if tpath and tool != "opencode" and Path(tpath).is_file():
        s = dict(tool=tool, id=sid or _id_from_transcript(tool, tpath), cwd="", updated=mtime_iso(Path(tpath)),
                 title="", path=str(tpath))
    elif sid:
        try:
            s = find_session(project, tool, sid, notes)
        except SystemExit as e:
            problem = str(e)
    else:
        problem = "钩子输入中没有会话 id 或会话文件路径，未能提取会话内容。"
    b = None
    if s:
        b = Brief()
        b.notes += notes
        try:
            extract(tool, s, b)
        except Exception as e:
            b.notes.append("提取会话内容失败：%s" % e)
    target, where = choose_snapshot_target(project, sid)
    text = render_snapshot(tool, s, b, project, where, trigger, args.max_chars, problem)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp-%d" % os.getpid())
    tmp.write_text(text, encoding="utf-8")
    os.replace(str(tmp), str(target))


def main(argv=None):
    ap = argparse.ArgumentParser(description="列出或提取各编码工具保存的会话（只读）")
    sub = ap.add_subparsers(dest="cmd")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project", default=os.getcwd(), help="项目目录，默认当前目录")
    common.add_argument("--json", action="store_true")
    p = sub.add_parser("list", parents=[common])
    p.add_argument("--tool", action="append", choices=TOOLS)
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--all-projects", action="store_true")
    sub.add_parser("sources", parents=[common])
    sub.add_parser("state", parents=[common])
    p = sub.add_parser("brief", parents=[common])
    p.add_argument("tool")
    p.add_argument("id")
    p.add_argument("--out", default=None, help="写入指定文件")
    p.add_argument("--record", nargs="?", const="", default=None, help="写入项目 .dev/changes/<变更名>/，只在用户要求记录时使用")
    p.add_argument("--max-chars", type=int, default=60000)
    p = sub.add_parser("snapshot", help="压缩前钩子调用：把当前会话只读提取成项目内的自动快照 context-auto.md")
    p.add_argument("--project", default=None, help="项目目录；默认从钩子输入的 cwd 或当前目录找 git 根目录")
    p.add_argument("--tool", required=True, choices=TOOLS)
    p.add_argument("--id", default=None)
    p.add_argument("--transcript", default=None)
    p.add_argument("--max-chars", type=int, default=30000)
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 2
    if args.cmd == "snapshot":
        return cmd_snapshot(args, None)
    project = Path(args.project or os.getcwd()).resolve()
    return {"list": cmd_list, "sources": cmd_sources, "state": cmd_state, "brief": cmd_brief, "snapshot": cmd_snapshot}[args.cmd](args, project)


if __name__ == "__main__":
    sys.exit(main())
