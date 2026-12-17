#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CLI 引擎注册与本机实证层（system-v31）。

三层边界：
  - 注册层 supported_engines：内置适配器 + 用户 tools: 自定义
  - 本机实证层 usable/verified：external-agents-state.json

本模块不做路由定档。内置 hint_profile 仅作 setup 向导提示，绝不越权定档。
纯 Python 标准库。
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

STATE_NAME = "external-agents-state.json"
HELP_TIMEOUT = 20
ROLES_NAME = "external-agent-roles.yaml"
HOST_SUBAGENT = "host_subagent"

ERROR_CLASSES = (
    "auth_expired", "quota_exceeded", "model_not_found", "cli_flag_error",
    "timeout", "not_installed", "unknown",
)

# hint_profile 仅供 setup 向导展示；路由定档不读此字段
BUILTIN_ADAPTERS = {
    "claude": {
        "cmd": "claude", "cmds": ["claude"],
        "version_args": ["--version"], "probe_args": ["--help"],
        "invoke_template": "claude -p", "default_model": "", "enabled": True,
        "family": "anthropic", "hint_profile": "deep",
    },
    "codex": {
        "cmd": "codex", "cmds": ["codex"],
        "version_args": ["--version"], "probe_args": ["--help"],
        "invoke_template": "codex exec", "default_model": "", "enabled": True,
        "family": "openai", "hint_profile": "light",
    },
    "gemini": {
        "cmd": "gemini", "cmds": ["gemini"],
        "version_args": ["--version"], "probe_args": ["--help"],
        "invoke_template": "gemini -p", "default_model": "", "enabled": True,
        "family": "google", "hint_profile": "deep",
    },
    "opencode": {
        "cmd": "opencode", "cmds": ["opencode"],
        "version_args": ["--version"], "probe_args": ["--help"],
        "invoke_template": "opencode run", "default_model": "", "enabled": True,
        "family": "unknown", "hint_profile": "light",
    },
    "agy": {
        "cmd": "agy", "cmds": ["agy"],
        "version_args": ["--version"], "probe_args": ["--help"],
        "invoke_template": "agy -p", "default_model": "", "enabled": True,
        "family": "unknown", "hint_profile": "ui",
    },
    "pi": {
        "cmd": "pi", "cmds": ["pi"],
        "version_args": ["--version"], "probe_args": ["--help"],
        "invoke_template": "pi --print", "default_model": "", "enabled": True,
        "family": "unknown", "hint_profile": "light",
    },
    "dsh": {
        "cmd": "dsh", "cmds": ["dsh"],
        "version_args": ["--version"], "probe_args": ["--help"],
        "invoke_template": "dsh headless", "default_model": "", "enabled": True,
        "family": "deepseek", "hint_profile": "deep",
    },
}

FAMILY_HINTS = {
    "claude": "anthropic", "codex": "openai", "gemini": "google",
    "opencode": "unknown", "agy": "unknown",
    "pi": "unknown", "dsh": "deepseek", "deepseek": "deepseek",
}


def system_dir(home=None):
    if home is not None:
        return Path(home).expanduser() / ".dev-system"
    env = os.environ.get("DEV_SYSTEM_HOME")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".dev-system"


def state_path(home=None):
    return system_dir(home) / STATE_NAME


def roles_config_path(home=None):
    return system_dir(home) / ROLES_NAME


def now_iso():
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def now_stamp():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def family_of(name):
    """工具默认家族（不含模型名推断；完整推断见 infer_model_family）。"""
    if not name:
        return "unknown"
    key = str(name).strip().lower()
    if key in FAMILY_HINTS:
        return FAMILY_HINTS[key]
    for k, fam in FAMILY_HINTS.items():
        if k in key:
            return fam
    return "unknown"



class YamlError(Exception):
    def __init__(self, msg, line=None, key=None):
        self.line = line
        self.key = key
        super().__init__(msg)


def _yaml_unquote(s):
    s = (s or "").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        return s[1:-1]
    if s in ("null", "~", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    try:
        if s.isdigit() or (s.startswith("-") and s[1:].isdigit()):
            return int(s)
    except Exception:
        pass
    return s


def _yaml_quote(s):
    if s is None:
        return '""'
    if isinstance(s, bool):
        return "true" if s else "false"
    if isinstance(s, int):
        return str(s)
    s = str(s)
    if s == "" or any(c in s for c in ":#{}[]&*!|>'%@" + '"') or s.strip() != s or "\n" in s:
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return s


def load_nested_yaml(text):
    """解析缩进式 YAML 子集为 dict/list/scalar。出错抛 YamlError（带行号）。"""
    if text is None:
        return {}
    raw_lines = text.splitlines()
    # (indent, content, lineno)
    rows = []
    for idx, ln in enumerate(raw_lines, 1):
        if "\t" in ln[: len(ln) - len(ln.lstrip(" \t"))]:
            raise YamlError("第 %d 行使用了制表符缩进" % idx, line=idx)
        # strip comments (simple)
        cut = ln
        in_q = None
        buf = []
        for ch in ln:
            if in_q:
                buf.append(ch)
                if ch == in_q:
                    in_q = None
                continue
            if ch in ('"', "'"):
                in_q = ch
                buf.append(ch)
                continue
            if ch == "#":
                break
            buf.append(ch)
        body = "".join(buf).rstrip()
        if not body.strip():
            continue
        ind = len(body) - len(body.lstrip(" "))
        rows.append((ind, body.strip(), idx))

    def parse_block(start, indent):
        i = start
        # decide map vs list by first item
        if i >= len(rows):
            return {}, i
        if rows[i][0] < indent:
            return {}, i
        if rows[i][1].startswith("- ") or rows[i][1] == "-":
            lst = []
            while i < len(rows) and rows[i][0] >= indent:
                ind, body, lineno = rows[i]
                if ind < indent:
                    break
                if ind > indent:
                    raise YamlError("第 %d 行缩进不一致" % lineno, line=lineno)
                if not (body.startswith("- ") or body == "-"):
                    break
                item = body[1:].strip()
                if item == "":
                    raise YamlError("第 %d 行空列表项" % lineno, line=lineno)
                if ":" in item and not item.startswith(("'", '"', "[")):
                    # inline key of mapping item
                    k, _, rest = item.partition(":")
                    sub = {k.strip(): _yaml_unquote(rest.strip()) if rest.strip() else None}
                    i += 1
                    # following keys at deeper indent
                    if i < len(rows) and rows[i][0] > indent:
                        nested, i = parse_block(i, rows[i][0] if rest.strip() == "" and rows[i][0] > indent else indent + 2)
                        # Actually: continuation keys aligned under first key
                        # Re-parse continuation as map at dash_col-ish indent
                    # simpler approach: if next lines indented more than '-', parse as map merge
                    if i < len(rows) and rows[i][0] > indent and not rows[i][1].startswith("-"):
                        more, i = parse_block(i, rows[i][0])
                        if isinstance(more, dict):
                            if sub[k.strip()] is None and k.strip() in more:
                                pass
                            sub.update(more)
                    # if value empty and next is nested under key
                    if rest.strip() == "" and i < len(rows) and rows[i][0] > indent:
                        val, i = parse_block(i, rows[i][0])
                        sub[k.strip()] = val
                    lst.append(sub)
                else:
                    lst.append(_yaml_unquote(item))
                    i += 1
            return lst, i
        # mapping
        m = {}
        while i < len(rows) and rows[i][0] >= indent:
            ind, body, lineno = rows[i]
            if ind < indent:
                break
            if ind > indent:
                raise YamlError("第 %d 行缩进不一致" % lineno, line=lineno)
            if body.startswith("-"):
                break
            if ":" not in body:
                raise YamlError("第 %d 行不是键:值" % lineno, line=lineno)
            k, _, rest = body.partition(":")
            key = k.strip()
            rest = rest.strip()
            i += 1
            if rest != "":
                m[key] = _yaml_unquote(rest)
                continue
            if i >= len(rows) or rows[i][0] <= indent:
                m[key] = None
                continue
            val, i = parse_block(i, rows[i][0])
            m[key] = val
        return m, i

    if not rows:
        return {}
    if rows[0][0] != 0:
        raise YamlError("第 %d 行顶层不得缩进" % rows[0][2], line=rows[0][2])
    data, end = parse_block(0, 0)
    if end != len(rows):
        raise YamlError("第 %d 行结构无法继续解析" % rows[end][2], line=rows[end][2])
    return data if isinstance(data, dict) else {"_root": data}


def dump_nested_yaml(data, header_lines=None):
    lines = list(header_lines or [])

    def emit(obj, indent):
        pad = " " * indent
        if isinstance(obj, dict):
            if not obj:
                return
            for k, v in obj.items():
                if isinstance(v, (dict, list)):
                    lines.append("%s%s:" % (pad, k))
                    if isinstance(v, dict) and not v:
                        lines[-1] = "%s%s: {}" % (pad, k)
                    elif isinstance(v, list) and not v:
                        lines[-1] = "%s%s: []" % (pad, k)
                    else:
                        emit(v, indent + 2)
                else:
                    lines.append("%s%s: %s" % (pad, k, _yaml_quote(v if v is not None else "")))
        elif isinstance(obj, list):
            for it in obj:
                if isinstance(it, dict):
                    first = True
                    for k, v in it.items():
                        if first:
                            if isinstance(v, (dict, list)):
                                lines.append("%s- %s:" % (pad, k))
                                emit(v, indent + 4)
                            else:
                                lines.append("%s- %s: %s" % (pad, k, _yaml_quote(v if v is not None else "")))
                            first = False
                        else:
                            if isinstance(v, (dict, list)):
                                lines.append("%s  %s:" % (pad, k))
                                emit(v, indent + 4)
                            else:
                                lines.append("%s  %s: %s" % (pad, k, _yaml_quote(v if v is not None else "")))
                else:
                    lines.append("%s- %s" % (pad, _yaml_quote(it)))

    emit(data, 0)
    return chr(10).join(lines)



def load_state(home=None):
    p = state_path(home)
    if not p.exists():
        return {"version": 1, "tools": {}, "updated_at": ""}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"version": 1, "tools": {}, "updated_at": "", "error": "state 顶层不是对象"}
        data.setdefault("version", 1)
        data.setdefault("tools", {})
        if not isinstance(data["tools"], dict):
            data["tools"] = {}
        return data
    except Exception as e:
        return {"version": 1, "tools": {}, "updated_at": "", "error": str(e)}


def save_state(home, state):
    p = state_path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    state = dict(state or {})
    state["version"] = 1
    state["updated_at"] = now_iso()
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(p))
    return p



def merged_adapters(roles_cfg=None):
    """内置适配器 + 配置 tools: 合并。不做路由定档。"""
    out = {k: dict(v) for k, v in BUILTIN_ADAPTERS.items()}
    tools = (roles_cfg or {}).get("tools") if isinstance(roles_cfg, dict) else None
    if isinstance(tools, dict):
        for name, conf in tools.items():
            if not isinstance(conf, dict):
                continue
            base = dict(out.get(name) or {
                "cmd": name, "cmds": [name],
                "version_args": ["--version"], "probe_args": ["--help"],
                "invoke_template": name, "default_model": "", "enabled": True,
                "family": family_of(name), "hint_profile": "",
            })
            base.update(conf)
            if "cmd" in conf and "cmds" not in conf:
                base["cmds"] = [conf["cmd"]]
            base.setdefault("cmd", name)
            base.setdefault("cmds", [base.get("cmd") or name])
            base.setdefault("enabled", True)
            out[str(name)] = base
    return out



def _file_mtime(path):
    try:
        return int(os.path.getmtime(path))
    except OSError:
        return None



def _run_capture(argv, timeout=20, runner=None):
    if runner is not None:
        return runner(argv, timeout=timeout)
    try:
        p = subprocess.run(list(argv), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout)
        return p.returncode, (p.stdout or b"").decode("utf-8", "replace"), (p.stderr or b"").decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except OSError as e:
        return 127, "", "%s" % e



def list_supported_engines(roles_cfg=None):
    """注册层：系统认识/支持的 CLI 引擎清单（内置适配器 + 用户 tools:）。不代表本机已装或可用。"""
    adapters = merged_adapters(roles_cfg)
    out = []
    custom = (roles_cfg or {}).get('tools') or {}
    for name, conf in sorted(adapters.items()):
        if conf.get('enabled') is False:
            continue
        if name in custom:
            source = 'custom'
        elif name in BUILTIN_ADAPTERS:
            source = 'builtin'
        else:
            source = 'inventory'
        out.append({
            'name': name,
            'cmd': conf.get('cmd') or name,
            'cmds': list(conf.get('cmds') or [conf.get('cmd') or name]),
            'source': source,
            'hint_profile': conf.get('hint_profile') or conf.get('tier') or '',
            'family': conf.get('family') or family_of(name),
            'enabled': True,
            'note': '系统支持/认识的 CLI 引擎；不代表本机已安装或探活通过',
        })
    return out


def list_usable_engines(state=None, home=None):
    """本机实证层。usable_engines 特指 status==verified 的当前可用池。"""
    state = state if state is not None else load_state(home)
    tools = state.get('tools') or {}
    buckets = {k: [] for k in ('verified', 'degraded', 'stale', 'failed', 'not_installed', 'other')}
    for name, ts in sorted(tools.items()):
        status = ts.get('status') or ('not_installed' if not ts.get('installed') else 'other')
        entry = {
            'name': name,
            'status': status,
            'installed': bool(ts.get('installed')),
            'path': ts.get('path') or '',
            'version': ts.get('version') or '',
            'last_ok_at': ts.get('last_ok_at') or '',
            'last_error_class': ts.get('last_error_class') or '',
        }
        buckets[status if status in buckets else 'other'].append(entry)
    return {
        'usable_engines': list(buckets['verified']),
        'verified': buckets['verified'],
        'degraded': buckets['degraded'],
        'stale': buckets['stale'],
        'failed': buckets['failed'],
        'not_installed': buckets['not_installed'],
        'other': buckets['other'],
    }


def verified_names(state=None, home=None, probe_results=None):
    """默认路由候选池：仅 verified。"""
    if probe_results:
        names = [pr['name'] for pr in probe_results if pr.get('ok') or pr.get('status') == 'verified']
        if names:
            return names
    usable = list_usable_engines(state=state, home=home)
    return [e['name'] for e in usable.get('usable_engines') or []]


def scan_local(home=None, roles_cfg=None):
    """L0 纯本地扫描：PATH/路径/版本/mtime，不联网、不调模型。"""
    adapters = merged_adapters(roles_cfg)
    found = {}
    for name, conf in adapters.items():
        if conf.get("enabled") is False:
            continue
        cmds = conf.get("cmds") or [conf.get("cmd") or name]
        located = None
        used = None
        for c in cmds:
            located = shutil.which(c)
            if located:
                used = c
                break
        if not located:
            found[name] = {
                "name": name, "installed": False, "path": "", "command": "",
                "version": "", "mtime": None, "status": "not_installed",
            }
            continue
        real = os.path.realpath(located)
        version = ""
        vargs = conf.get("version_args") or ["--version"]
        code, out, err = _run_capture([real] + list(vargs), timeout=HELP_TIMEOUT)
        if code == 0:
            version = (out or err).strip().splitlines()[0][:200] if (out or err).strip() else ""
        else:
            # fallback help header
            code2, out2, err2 = _run_capture([real, "--help"], timeout=HELP_TIMEOUT)
            blob = (out2 or err2).strip()
            version = blob.splitlines()[0][:200] if blob else ""
        found[name] = {
            "name": name, "installed": True, "path": real, "command": used,
            "version": version, "mtime": _file_mtime(real), "status": "scanned",
        }
    return found



def classify_error(msg):
    s = (msg or "").lower()
    if not s:
        return "unknown"
    if "timeout" in s or "超时" in s or "timed out" in s:
        return "timeout"
    if any(x in s for x in ("auth", "login", "unauthor", "not logged", "未登录", "鉴权", "401", "forbidden", "403")):
        return "auth_expired"
    if any(x in s for x in ("quota", "rate limit", "额度", "用量", "billing", "insufficient")):
        return "quota_exceeded"
    if any(x in s for x in ("unknown model", "model not found", "invalid model", "no such model", "模型不存在", "模型下线")):
        return "model_not_found"
    if any(x in s for x in ("unknown option", "unrecognized arguments", "invalid option", "no such option", "unexpected argument", "参数")):
        return "cli_flag_error"
    if any(x in s for x in ("not found", "no such file", "command not found", "未安装")):
        return "not_installed"
    return chr(10).join(lines)



def probe_one(name, entry, adapter, runner=None, dry_run=False):
    """L1 最小只读探活。"""
    if dry_run:
        return {"name": name, "ok": True, "status": "verified", "dry_run": True, "detail": "dry-run"}
    if not entry or not entry.get("installed") or not entry.get("path"):
        return {"name": name, "ok": False, "status": "failed", "error_class": "not_installed", "detail": "未安装"}
    args = list(adapter.get("probe_args") or ["--help"])
    code, out, err = _run_capture([entry["path"]] + args, timeout=HELP_TIMEOUT, runner=runner)
    detail = (err or out or "").strip()[:500]
    if code == 124 or detail == "timeout":
        return {"name": name, "ok": False, "status": "failed", "error_class": "timeout", "detail": detail or "timeout"}
    if code != 0:
        ec = classify_error(detail)
        return {"name": name, "ok": False, "status": "failed", "error_class": ec, "detail": detail or ("exit %s" % code)}
    return {"name": name, "ok": True, "status": "verified", "detail": (out or "").strip().splitlines()[0][:200] if out else "ok"}



def update_state_from_scan(state, scanned, probe_results=None):
    tools = state.setdefault("tools", {})
    now = now_iso()
    for name, entry in scanned.items():
        cur = dict(tools.get(name) or {})
        prev_path = cur.get("path")
        prev_ver = cur.get("version")
        prev_mtime = cur.get("mtime")
        cur.update({
            "path": entry.get("path") or "",
            "command": entry.get("command") or "",
            "version": entry.get("version") or "",
            "mtime": entry.get("mtime"),
            "installed": bool(entry.get("installed")),
            "last_scanned_at": now,
        })
        if not entry.get("installed"):
            cur["status"] = "not_installed"
        tools[name] = cur
        # fingerprint change markers kept for refresh decisions
        cur["_path_changed"] = bool(prev_path and entry.get("path") and prev_path != entry.get("path"))
        cur["_ver_changed"] = bool(prev_ver and entry.get("version") and prev_ver != entry.get("version"))
        cur["_mtime_changed"] = bool(prev_mtime and entry.get("mtime") and prev_mtime != entry.get("mtime"))
    if probe_results:
        for pr in probe_results:
            name = pr["name"]
            cur = dict(tools.get(name) or {})
            cur["status"] = pr.get("status") or ("verified" if pr.get("ok") else "failed")
            cur["last_probed_at"] = now
            if pr.get("ok"):
                cur["last_ok_at"] = now
                cur.pop("degraded", None)
                cur.pop("last_error_class", None)
                cur.pop("last_error", None)
                cur.pop("circuit_until", None)
            else:
                cur["last_error_class"] = pr.get("error_class") or "unknown"
                cur["last_error"] = pr.get("detail") or ""
            tools[name] = cur
    state["tools"] = tools
    return state



def is_stale(tool_state, stale_after_days=30):
    if not tool_state:
        return False
    last = tool_state.get("last_ok_at") or tool_state.get("last_probed_at") or ""
    if not last:
        return tool_state.get("status") in ("verified", "scanned", "degraded", "failed", "stale")
    try:
        # accept ISO or older
        dt = datetime.datetime.strptime(last[:19], "%Y-%m-%dT%H:%M:%S")
    except Exception:
        return False
    return (datetime.datetime.now() - dt).days >= int(stale_after_days or 30)



def mark_stale_tools(state, stale_after_days=30):
    tools = state.get("tools") or {}
    for name, ts in tools.items():
        if ts.get("status") == "verified" and is_stale(ts, stale_after_days):
            ts["status"] = "stale"
            tools[name] = ts
    state["tools"] = tools
    return state





# ---------- no-heredoc file args & invoke helpers ----------
_HEREDOC_RE = re.compile(r"(<<\s*|<<<)")


def assert_no_heredoc(command_str_or_argv):
    s = command_str_or_argv if isinstance(command_str_or_argv, str) else " ".join(str(x) for x in command_str_or_argv)
    if _HEREDOC_RE.search(s):
        raise ValueError("禁止使用 heredoc (<< / <<<)；请改用临时文件传参（prepare_file_arg）")
    return True


def prepare_file_arg(content, suffix=".txt", prefix="dev-agent-", dir=None):
    """把多行文本写入临时文件，返回路径。"""
    d = dir or tempfile.gettempdir()
    fd, path = tempfile.mkstemp(prefix=prefix, suffix=suffix, dir=d, text=True)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(content if content is not None else "")
    return path


def build_invoke_command(template, mapping=None, extra_args=None):
    """根据模板与占位符构造 argv；保证无 heredoc。"""
    mapping = dict(mapping or {})
    if isinstance(template, list):
        tokens = [str(x) for x in template]
    else:
        tokens = str(template).split()
    out = []
    for tok in tokens:
        t = tok
        for k, v in mapping.items():
            t = t.replace("{" + k + "}", "" if v is None else str(v))
        if t == "" and ("{model}" in tok or "{effort}" in tok):
            continue
        out.append(t)
    if extra_args:
        out.extend(str(x) for x in extra_args)
    assert_no_heredoc(out)
    return out


def check_process_liveness(pid):
    """活性安全：exited 才可安全重派；running / unverifiable / lost 禁止双写重派。"""
    if pid is None or pid == "":
        return {"status": "unverifiable", "pid": None, "safe_to_redispatch": False,
                "reason": "未提供 pid"}
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return {"status": "unverifiable", "pid": pid, "safe_to_redispatch": False,
                "reason": "pid 非法"}
    if pid <= 0:
        return {"status": "unverifiable", "pid": pid, "safe_to_redispatch": False,
                "reason": "pid 非法"}
    try:
        os.kill(pid, 0)
        return {"status": "running", "pid": pid, "safe_to_redispatch": False,
                "reason": "进程仍在运行，禁止双写重派"}
    except ProcessLookupError:
        return {"status": "exited", "pid": pid, "safe_to_redispatch": True,
                "reason": "进程已退出，可安全重派"}
    except PermissionError:
        return {"status": "unverifiable", "pid": pid, "safe_to_redispatch": False,
                "reason": "无权限确认进程状态（不等同已退出）"}
    except OSError as e:
        return {"status": "lost", "pid": pid, "safe_to_redispatch": False,
                "reason": "活性检查异常：%s（不等同已退出）" % e}


# ---- system-v31：本机真实模型清单 / 家族推断 / 模型名校验 ----

SECRET_KEY_RE = re.compile(
    r"(api[_-]?key|access[_-]?key|secret|token|password|passwd|authorization|credential|bearer)",
    re.I,
)

PLACEHOLDER_MODEL_RE = re.compile(
    r"(默认最高档|最高档|待定|占位|TBD|TODO|unknown|placeholder|changeme|your[_-]?model)",
    re.I,
)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

# 模型名 → 真实底层家族（按实际模型字符串匹配，优先于工具默认家族）
MODEL_FAMILY_PATTERNS = [
    (re.compile(r"deepseek|\bdsh\b", re.I), "deepseek"),
    (re.compile(r"claude|sonnet|opus|haiku|anthropic", re.I), "anthropic"),
    (re.compile(r"\bgpt\b|o3|o4|codex|openai", re.I), "openai"),
    (re.compile(r"gemini|google", re.I), "google"),
    (re.compile(r"qwen|dashscope|alibaba", re.I), "alibaba"),
    (re.compile(r"glm|zhipu|chatglm", re.I), "zhipu"),
    (re.compile(r"minimax", re.I), "minimax"),
    (re.compile(r"grok|xai", re.I), "xai"),
    (re.compile(r"mistral|mixtral", re.I), "mistral"),
    (re.compile(r"llama|meta-llama", re.I), "meta"),
]

# 各工具尝试拉模型列表的只读命令（失败则跳过，绝不编造）
MODEL_LIST_COMMANDS = {
    "opencode": [["opencode", "models"]],
    "claude": [["claude", "models"], ["claude", "--list-models"]],
    "codex": [["codex", "models"], ["codex", "--list-models"]],
    "gemini": [["gemini", "models"], ["gemini", "--list-models"]],
    "agy": [["agy", "models"], ["agy", "--list-models"]],
    "pi": [["pi", "models"], ["pi", "--list-models"]],
    "dsh": [["dsh", "models"], ["dsh", "--list-models"]],
}

# 可能含 model 字段的本机配置文件（只读 model 相关键；遇到密钥键一律跳过）
MODEL_CONFIG_CANDIDATES = {
    "claude": ["~/.claude/settings.json", "~/.config/claude/settings.json"],
    "codex": ["~/.codex/config.json", "~/.codex/config.toml", "~/.config/codex/config.json"],
    "gemini": ["~/.gemini/settings.json", "~/.config/gemini/settings.json"],
    "opencode": ["~/.config/opencode/config.json", "~/.opencode/config.json"],
    "agy": ["~/.agy/config.json", "~/.config/agy/config.json"],
    "pi": ["~/.pi/config.json", "~/.config/pi/config.json"],
    "dsh": ["~/.dsh/config.json", "~/.config/dsh/config.json", "~/.deepseek/config.json"],
}


def validate_model_name(model):
    """允许空串（跟随 CLI 默认）。非空时拦截中文、空白、占位词。
    返回 (ok: bool, error: str|None)。"""
    if model is None:
        return True, None
    s = str(model)
    if s == "":
        return True, None
    if s.strip() != s or any(ch.isspace() for ch in s):
        return False, "模型名不能包含空白字符（空格/制表符/换行）；需要跟随 CLI 默认时请留空"
    if CJK_RE.search(s):
        return False, "模型名不能包含中文字符；需要跟随 CLI 默认时请留空（model: \"\"），不要写中文占位词"
    if PLACEHOLDER_MODEL_RE.search(s):
        return False, "模型名看起来像占位词（如 TBD/TODO/默认最高档/unknown）；请填写本机真实模型名，或留空跟随 CLI 默认"
    return True, None


def family_from_model_string(model):
    """仅根据模型字符串推断家族；无法判断返回 unknown。"""
    if not model:
        return "unknown"
    s = str(model)
    for pat, fam in MODEL_FAMILY_PATTERNS:
        if pat.search(s):
            return fam
    return "unknown"


def infer_model_family(tool=None, model=None, underlying_model=None, model_map=None):
    """优先按实际映射到底层模型判断家族，其次显式 model 名，最后工具默认家族。

    model_map 形如 {tool: underlying_model} 或 {tool:model: underlying}。
    """
    underlying = underlying_model
    mmap = model_map or {}
    if not underlying and tool:
        t = str(tool)
        m = str(model or "")
        if m and (t + ":" + m) in mmap:
            underlying = mmap.get(t + ":" + m)
        elif t in mmap:
            underlying = mmap.get(t)
    # 1) 真实底层模型
    if underlying:
        fam = family_from_model_string(underlying)
        if fam != "unknown":
            return fam
    # 2) 显式 model 名
    if model:
        fam = family_from_model_string(model)
        if fam != "unknown":
            return fam
    # 3) 工具默认
    if tool:
        return family_of(tool)
    return "unknown"


def _is_secret_key(key):
    return bool(SECRET_KEY_RE.search(str(key or "")))


def _collect_model_values(obj, out, path=""):
    """递归收集可能的模型名字段；跳过密钥键。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if _is_secret_key(k):
                continue
            lk = str(k).lower()
            child = (path + "." + lk) if path else lk
            if lk in ("model", "model_name", "default_model", "main_model", "chat_model",
                      "completion_model", "llm_model", "primary_model") and isinstance(v, str):
                if v.strip() and not _is_secret_key(v):
                    out.append(v.strip())
            elif lk in ("models", "available_models", "model_list") and isinstance(v, list):
                for it in v:
                    if isinstance(it, str) and it.strip():
                        out.append(it.strip())
                    elif isinstance(it, dict):
                        _collect_model_values(it, out, child)
            else:
                _collect_model_values(v, out, child)
    elif isinstance(obj, list):
        for it in obj:
            _collect_model_values(it, out, path)


def _parse_loose_json(text):
    try:
        return json.loads(text)
    except Exception:
        return None


def _parse_models_from_cli_output(text):
    """从 CLI 输出尽力解析模型名；解析不出就返回空，绝不编造。"""
    found = []
    if not text:
        return found
    # JSON 优先
    data = _parse_loose_json(text.strip())
    if data is not None:
        _collect_model_values(data, found)
        return _dedupe_models(found)
    # 逐行：跳过表头/说明，取看起来像模型 id 的 token
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        low = s.lower()
        if low.startswith("model") and ("name" in low or "id" in low) and len(s) < 40:
            continue  # 表头
        # 常见：纯模型名，或 "model_id  description"
        token = s.split()[0].strip(",|")
        if not token or "/" == token:
            continue
        ok, _ = validate_model_name(token)
        if not ok:
            continue
        # 过滤明显不是模型的词
        if token.lower() in ("usage", "help", "options", "commands", "name", "id", "provider"):
            continue
        if len(token) < 2 or len(token) > 120:
            continue
        found.append(token)
    return _dedupe_models(found)


def _dedupe_models(items):
    seen = set()
    out = []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _read_model_config_file(path):
    """读取配置文件中的模型字段；绝不返回密钥值。失败返回 []。"""
    p = Path(path).expanduser()
    if not p.is_file():
        return []
    try:
        raw = p.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []
    # 粗滤：整文件若主要是密钥则仍只解析结构中的 model 键
    found = []
    if p.suffix.lower() == ".json" or raw.lstrip().startswith("{"):
        data = _parse_loose_json(raw)
        if data is not None:
            _collect_model_values(data, found)
            return _dedupe_models(found)
    # 极简 toml/yaml：只匹配 model 相关行，值去掉引号；跳过密钥行
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith(";"):
            continue
        if _is_secret_key(s.split("=", 1)[0].split(":", 1)[0]):
            continue
        m = re.match(r"^(?:model|default_model|model_name)\s*[:=]\s*(.+)$", s, re.I)
        if not m:
            continue
        val = m.group(1).strip().strip(",").strip('"').strip("'")
        if val and not _is_secret_key(val):
            ok, _ = validate_model_name(val)
            if ok and val:
                found.append(val)
    return _dedupe_models(found)


def list_models(tool=None, home=None, roles_cfg=None, runner=None, timeout=15):
    """只读查询本机 CLI 真实可用模型。拉不到返回空列表并说明，绝不编造。

    返回：
      {
        "tools": {
          name: {
            "models": [...],
            "underlying_model": "" 或首个映射,
            "underlying_map": {model_or_default: underlying},
            "source": "cli"|"config"|"none",
            "notes": [...],
          }, ...
        },
        "model_map": {tool: underlying, "tool:model": underlying},
        "notes": [...],
      }
    """
    adapters = merged_adapters(roles_cfg)
    names = [tool] if tool else list(adapters.keys())
    tools_out = {}
    model_map = {}
    global_notes = []

    for name in names:
        if not name or name == HOST_SUBAGENT:
            continue
        adapter = adapters.get(name) or {}
        notes = []
        models = []
        source = "none"
        underlying_map = {}

        # 1) CLI 自报
        for argv in MODEL_LIST_COMMANDS.get(name) or []:
            cmd0 = argv[0]
            bin_path = shutil.which(cmd0)
            if not bin_path:
                continue
            real_argv = [bin_path] + list(argv[1:])
            code, out, err = _run_capture(real_argv, timeout=timeout, runner=runner)
            text = (out or "") + ("\n" + err if err and not out else "")
            parsed = _parse_models_from_cli_output(text)
            if parsed:
                models = parsed
                source = "cli"
                notes.append("来自命令：%s" % " ".join(argv))
                break
            if code != 0:
                notes.append("命令失败（已忽略，不编造）：%s → exit %s" % (" ".join(argv), code))
            else:
                notes.append("命令无模型输出（已忽略，不编造）：%s" % " ".join(argv))

        # 2) 本地配置文件中的 model 字段
        if not models:
            for cand in MODEL_CONFIG_CANDIDATES.get(name) or []:
                got = _read_model_config_file(cand)
                if got:
                    models = got
                    source = "config"
                    notes.append("来自配置文件：%s（已跳过任何密钥字段）" % cand)
                    break

        if not models:
            notes.append("未拉到本机模型列表；推荐与配置请使用 model: \"\"（跟随 CLI 默认），严禁编造模型名")

        # underlying：若配置/列表里能看出底层，记录映射；否则空
        underlying = models[0] if models else ""
        if underlying:
            underlying_map[""] = underlying
            model_map[name] = underlying
            for m in models:
                underlying_map[m] = m
                model_map["%s:%s" % (name, m)] = m

        tools_out[name] = {
            "models": models,
            "underlying_model": underlying,
            "underlying_map": underlying_map,
            "source": source,
            "notes": notes,
            "family_default": family_of(name),
            "family_effective": infer_model_family(tool=name, model="", underlying_model=underlying),
        }

    return {"tools": tools_out, "model_map": model_map, "notes": global_notes}


def score_model_for_tier(model, tier):
    """按经验给模型名打分，仅用于在本机真实列表中排序；列表为空则不调用。"""
    s = (model or "").lower()
    if tier == "light":
        keys = ("flash", "haiku", "mini", "lite", "small", "fast")
    elif tier == "deep":
        keys = ("astra", "opus", "fable", "pro", "reasoning", "max", "ultra", "large")
    else:  # standard
        keys = ("sol", "sonnet", "medium", "plus", "standard")
    score = 0
    for i, k in enumerate(keys):
        if k in s:
            score += 100 - i
    return score


def pick_model_for_tier(models, tier):
    """从本机真实模型列表中挑一个；列表空则返回 ""。"""
    if not models:
        return ""
    ranked = sorted(models, key=lambda m: (-score_model_for_tier(m, tier), m))
    # 若最高分仍为 0，仍返回列表第一项（真实存在），不编造
    return ranked[0]


def domain_tool_preferences():
    """领域 → 偏好工具顺序（无对口则调用方标暂不启用）。"""
    return {
        "product-ui": ["agy", "claude", "opencode", "pi"],
        "security": ["claude", "codex", "gemini", "dsh"],
        "ops-release": ["codex", "claude", "opencode", "dsh"],
        "docs": ["claude", "gemini", "opencode", "pi", "codex"],
        "image-gen": ["agy"],
    }

