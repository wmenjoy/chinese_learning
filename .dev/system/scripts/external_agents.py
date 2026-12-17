#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本机外部编码工具清单、阶段路由与统一 invoke（system-v31，只用 Python 3 标准库，3.8 及以上）。

双文件分离：
  - ~/.dev-system/external-agent-roles.yaml  声明式用户配置（可手改；install/refresh/probe 绝不覆盖）
  - ~/.dev-system/external-agents-state.json 机器运行态（扫描指纹、探活、degraded/stale）
  - ~/.dev-system/external-agents.yaml       机器清单（invoke 用路径；非用户手改配置）

DEV_SYSTEM_HOME 可覆写本机目录（测试隔离）；--home 仍可用。

用法（节选）：
  scan / list / refresh / check / probe / setup / resolve-route / record-outcome
  validate / status / check-drift / roles / set-role / invoke ...
  list-models / recommend / set-tier / set-stage / set-domain
v31：路由决策见 model_router.py，引擎实证见 cli_engines.py；dashboard 配置区可编辑。
新增 enable/disable / active-domains / next-escalation / validate-attempt / check-liveness。
详见 commands/dev-agents.md 与 harness/dispatch-protocol.md。
"""
import argparse
import time
import datetime
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

# system-v30 模块解耦：引擎实证 / 路由决策
import sys as _sys
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in _sys.path:
    _sys.path.insert(0, _SCRIPTS_DIR)
import cli_engines as _cli_engines  # noqa: E402
import model_router as _model_router  # noqa: E402

INVENTORY_NAME = "external-agents.yaml"

def system_dir(home=None):
    """返回本机 .dev-system 目录。优先显式 home；否则 DEV_SYSTEM_HOME；否则 ~/.dev-system。"""
    if home is not None:
        return Path(home).expanduser() / ".dev-system"
    env = os.environ.get("DEV_SYSTEM_HOME")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".dev-system"

HEADER = [
    "# 本机外部编码工具清单（system-v24）。由 scripts/external_agents.py 写入。",
    "# 只记录工具名、可执行文件的实际路径、非交互调用方式和扫描时间；不记录登录状态、凭据或密钥。",
    "# 只放在本机，不写进项目的 .dev/。",
]

# 工具名 -> (命令名候选列表, 非交互调用方式)。写法与 harness/manager.md 第 5.2 节一致。
# 命令名候选按顺序查找，第一个在 PATH 中找到的为准。
# Qoder CN 是独立 CLI：命令 qodercn（Usage 显示 qoderclicn），按用户实测 qodercn -h 核实；
# 绝不回退到国际版 qoder / qodercli。
TOOLS = [
    ("claude", ["claude"], "claude -p"),
    ("codex", ["codex"], "codex exec"),
    ("opencode", ["opencode"], "opencode run"),
    ("pi", ["pi"], "pi --print"),
    ("agy", ["agy"], "agy -p"),
    ("gemini", ["gemini"], "gemini -p"),
    ("qoder", ["qoder", "qodercli"], "qoder -p"),
    ("qoder-cn", ["qodercn", "qoderclicn"], "qodercn -p --no-session-persistence --output-format text"),
    ("deepseek", ["dsh"], "dsh headless"),
]

# invoke 默认参数模板：列表形式，占位符 {bin} {model} {prompt_file} {out} {cwd}
#   {claude_permission_args}（claude）、{qoder_permission_args}（qoder-cn）、{agy_mode_args}（agy）：
#   只读时展开为只读保护参数，非只读时整段省略。
# qoder-cn：--permission-mode 取值 default / accept_edits / bypass_permissions / dont_ask / auto（下划线）。
# agy：--mode 取值 accept-edits / auto / plan（连字符）。
# 复用各 CLI 自己的本机配置：内置模板不传 --config-dir / --settings / --setting-sources /
# --strict-mcp-config / --mcp-config 等会隔离或覆盖用户配置的开关；--model 只在显式指定时传入；
# 权限/执行模式只在 --read-only 时附加只读保护（claude: plan，qoder-cn: default，agy: plan），
# 非只读时省略，沿用工具自身配置的默认模式。
# 实际执行用 subprocess.run(..., shell=False)，禁止把未校验字符串拼进 shell。
INVOKE_TEMPLATES = {
    "claude": ["{bin}", "-p", "--output-format", "text", "--model", "{model}",
               "{claude_permission_args}"],
    "codex": ["{bin}", "exec", "--model", "{model}", "-"],
    "opencode": ["{bin}", "run", "--model", "{model}"],
    "pi": ["{bin}", "--print", "--model", "{model}"],
    "agy": ["{bin}", "-p", "--output-format", "text", "--model", "{model}", "{agy_mode_args}"],
    "gemini": ["{bin}", "-p", "--model", "{model}"],
    "qoder": ["{bin}", "-p", "--model", "{model}"],
    "qoder-cn": ["{bin}", "-p", "--no-session-persistence", "--output-format", "text", "--model", "{model}",
                 "{qoder_permission_args}"],
    "deepseek": ["{bin}", "headless", "--model", "{model}"],
}
# stdin 喂 prompt 的工具（其余把 prompt 作为最后一个位置参数或通过文件）
INVOKE_STDIN_TOOLS = {"codex", "opencode", "pi", "claude", "agy", "gemini", "qoder", "qoder-cn", "deepseek"}
HELP_TIMEOUT = 20


def now_text():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M") + " 北京时间"


def inventory_path(home):
    return system_dir(home) / INVENTORY_NAME


def system_version():
    vf = Path(__file__).resolve().parent.parent / "VERSION"
    try:
        return vf.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def unq(s):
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


def read_inventory(path):
    """读取本脚本写出的清单格式。返回 dict 或 None（不存在或无法读取）。"""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return None
    data = {"tools": [], "unavailable": []}
    section = None
    cur = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            key, _, val = line.partition(":")
            key = key.strip()
            val = val.strip()
            if val == "[]":
                data[key] = []
                section = None
            elif val == "":
                section = key
                data.setdefault(section, [])
            else:
                data[key] = unq(val)
                section = None
            cur = None
            continue
        body = line.strip()
        if body.startswith("- "):
            cur = {}
            if isinstance(data.get(section), list):
                data[section].append(cur)
            body = body[2:]
        if cur is None:
            continue
        k, _, v = body.partition(":")
        cur[k.strip()] = unq(v)
    return data


def write_inventory(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = list(HEADER)
    lines.append("scanned_at: " + q(data["scanned_at"]))
    lines.append("system_version: " + q(data.get("system_version", "")))
    lines.append("scan_reason: " + q(data.get("scan_reason", "")))
    for key in ("tools", "unavailable"):
        items = data.get(key) or []
        if not items:
            lines.append(key + ": []")
            continue
        lines.append(key + ":")
        for it in items:
            first = True
            for k, v in it.items():
                lines.append(("  - " if first else "    ") + k + ": " + q(v))
                first = False
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def can_start(path):
    """用 --help 判断能否非交互启动。不登录、不调用模型。返回 (是否可以, 说明)。"""
    try:
        p = subprocess.run([path, "--help"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=HELP_TIMEOUT)
    except subprocess.TimeoutExpired:
        return False, "--help 超时，没有在非交互方式下结束"
    except OSError as e:
        return False, "无法启动：%s" % e.__class__.__name__
    if p.returncode != 0:
        return False, "--help 退出码 %d" % p.returncode
    return True, ""


def command_candidates(name):
    for n, cmds, _inv in TOOLS:
        if n == name:
            return list(cmds)
    return [name]


def locate_tool(name):
    """按候选命令名顺序在 PATH 中查找。返回 (命令名, 路径) 或 (None, None)。"""
    for cmd in command_candidates(name):
        located = shutil.which(cmd)
        if located:
            return cmd, located
    return None, None


def scan(reason):
    found, unavailable = [], []
    for name, cmds, invocation in TOOLS:
        cmd, located = locate_tool(name)
        if not located:
            continue
        real = os.path.realpath(located)
        ok, why = can_start(real)
        if ok:
            found.append({"name": name, "command": cmd, "path": real, "invocation": invocation})
        else:
            unavailable.append({"name": name, "command": cmd, "path": real, "reason": why})
    return {
        "scanned_at": now_text(),
        "system_version": system_version(),
        "scan_reason": reason,
        "tools": found,
        "unavailable": unavailable,
    }


def check(data):
    """返回需要重新扫描的原因列表；空列表表示清单可用。"""
    reasons = []
    if data is None:
        return ["清单不存在或无法读取"]
    for t in data.get("tools") or []:
        p = t.get("path", "")
        if not p or not os.path.exists(p):
            reasons.append("记下的路径已不存在：%s（%s）" % (t.get("name", "?"), p))
    sv = system_version()
    if sv and data.get("system_version", "") != sv:
        reasons.append("本体系版本已变化：清单记录 %s，当前 %s" % (data.get("system_version", "") or "未记录", sv))
    return reasons


def show(path, data, reasons, as_json, action):
    if as_json:
        print(json.dumps({"inventory": str(path), "action": action, "data": data,
                          "rescan_reasons": reasons}, ensure_ascii=False, indent=2))
        return
    print("清单：%s" % path)
    print("操作：%s" % action)
    if data is None:
        print("清单不存在。")
    else:
        print("扫描时间：%s；体系版本：%s；扫描原因：%s" % (
            data.get("scanned_at", ""), data.get("system_version", "") or "未记录", data.get("scan_reason", "")))
        tools = data.get("tools") or []
        if tools:
            print("可用的外部编码工具（%d）：" % len(tools))
            for t in tools:
                print("  - %s：%s；非交互调用：%s" % (t.get("name", ""), t.get("path", ""), t.get("invocation", "")))
        else:
            print("可用的外部编码工具：没有找到。")
        for t in data.get("unavailable") or []:
            print("  - 找到但未能非交互启动：%s：%s（%s）" % (t.get("name", ""), t.get("path", ""), t.get("reason", "")))
    if reasons:
        print("需要重新扫描：")
        for r in reasons:
            print("  - " + r)
    print("登录是否有效，只在真正调用时判断；清单不记录登录状态。")


ROLES_NAME = "external-agent-roles.yaml"
ROLE_NAMES = ("审查者", "裁定者", "蓝方", "红方", "裁判", "架构角度", "缺口角度")

# 粗略的模型家族归类，用于同家族提醒
FAMILY_HINTS = {
    "claude": "anthropic",
    "sonnet": "anthropic",
    "opus": "anthropic",
    "haiku": "anthropic",
    "codex": "openai",
    "gpt": "openai",
    "o3": "openai",
    "o4": "openai",
    "gemini": "google",
    "glm": "zhipu",
    "deepseek": "deepseek",
    "dsh": "deepseek",
    "minimax": "minimax",
    "grok": "xai",
    "qwen": "alibaba",
    "pi": "unknown",
    "agy": "unknown",
    "opencode": "unknown",
    "qoder": "unknown",
    "qodercn": "unknown",
    "qoderclicn": "unknown",
    "qoder-cn": "unknown",
}


def roles_path(home):
    return roles_config_path(home)


def project_prefs_path(project):
    if not project:
        return None
    return Path(project).expanduser().resolve() / ".dev" / "config.yaml"


def family_of(tool_or_model):
    """兼容旧接口；完整推断请用 cli_engines.infer_model_family。"""
    try:
        return _cli_engines.infer_model_family(tool=tool_or_model, model=tool_or_model)
    except Exception:
        pass
    s = (tool_or_model or "").lower()
    for key, fam in FAMILY_HINTS.items():
        if key in s:
            return fam
    return "unknown"


def read_roles(path):
    """读取角色列表；兼容 v29 声明式文件中的 roles: 段。"""
    cfg, err = load_roles_config_file(path)
    roles = cfg.get("roles") if isinstance(cfg.get("roles"), list) else []
    # legacy flat inventory-style fallback already handled in normalize
    if not roles:
        # try old reader shape
        data = read_inventory(path)
        if data and isinstance(data.get("roles"), list):
            roles = data["roles"]
    return {"roles": roles or []}



def write_roles(path, data):
    """兼容旧接口：写入 roles 列表时保留已有 stages/domains/tools。"""
    cfg, _ = load_roles_config_file(path)
    cfg["roles"] = list((data or {}).get("roles") or [])
    write_roles_config_file(path, cfg, force=True, backup=True)



def get_role(data, name):
    for r in data.get("roles") or []:
        if r.get("name") == name:
            return r
    return None


def set_role(data, name, tool, model=None, note=None):
    roles = list(data.get("roles") or [])
    found = False
    for r in roles:
        if r.get("name") == name:
            r["tool"] = tool
            if model is not None:
                r["model"] = model
            if note is not None:
                r["note"] = note
            found = True
            break
    if not found:
        item = {"name": name, "tool": tool}
        if model:
            item["model"] = model
        if note:
            item["note"] = note
        roles.append(item)
    data["roles"] = roles
    return data


def clear_role(data, name):
    data["roles"] = [r for r in (data.get("roles") or []) if r.get("name") != name]
    return data


def family_check(data, role_a, role_b):
    a = get_role(data, role_a) or {}
    b = get_role(data, role_b) or {}
    fa = family_of((a.get("model") or "") + " " + (a.get("tool") or ""))
    fb = family_of((b.get("model") or "") + " " + (b.get("tool") or ""))
    same = fa == fb and fa != "unknown"
    return {
        "role_a": role_a,
        "role_b": role_b,
        "tool_a": a.get("tool"),
        "tool_b": b.get("tool"),
        "model_a": a.get("model"),
        "model_b": b.get("model"),
        "family_a": fa,
        "family_b": fb,
        "same_family": same,
        "message": ("两个角色属于同一模型家族（%s），开始前建议换成不同家族。" % fa) if same else "模型家族不同或未知，可继续。",
    }



def find_tool_entry(data, tool_name):
    """从清单中找工具；没有清单时退回 shutil.which。"""
    tool_name = (tool_name or "").strip()
    if data:
        for t in data.get("tools") or []:
            if t.get("name") == tool_name:
                if tool_name == "qoder-cn" and _stale_qoder_cn_entry(t):
                    continue
                return t
    # qoder-cn 是独立 CLI（qodercn / qoderclicn），不回退到清单里的国际版 qoder。
    cmd, path = locate_tool(tool_name)
    if path:
        return {"name": tool_name, "command": cmd, "path": path,
                "invoke": TOOLS_DICT.get(tool_name, tool_name)}
    return None


TOOLS_DICT = {name: invoke for name, _cmds, invoke in TOOLS}


def _stale_qoder_cn_entry(entry):
    """旧清单（v26 早期）曾把 qoder-cn 记成国际版 qoder；这种条目不再使用。"""
    cmd = (entry.get("command") or "").strip()
    base = os.path.basename(entry.get("path") or "")
    if cmd in ("qoder", "qodercli"):
        return True
    if not cmd and base in ("qoder", "qodercli"):
        return True
    return False


def parse_invoke_template(raw):
    """把自定义 invoke_template 解析为 token 列表。支持简单空格分词与引号。"""
    if isinstance(raw, list):
        return [str(x) for x in raw]
    tokens, buf, qch = [], [], None
    i = 0
    s = str(raw)
    while i < len(s):
        c = s[i]
        if qch:
            if c == qch:
                qch = None
            elif c == "\\" and i + 1 < len(s):
                buf.append(s[i + 1]); i += 2; continue
            else:
                buf.append(c)
            i += 1
            continue
        if c in ("'", '"'):
            qch = c; i += 1; continue
        if c.isspace():
            if buf:
                tokens.append("".join(buf)); buf = []
            i += 1
            continue
        buf.append(c); i += 1
    if buf:
        tokens.append("".join(buf))
    return tokens


# 可展开成多个参数的占位符：值为参数列表，空列表表示整段省略
LIST_PLACEHOLDERS = ("claude_permission_args", "qoder_permission_args", "agy_mode_args")


def expand_tokens(tokens, mapping):
    out = []
    for tok in tokens:
        key = tok[1:-1] if tok.startswith("{") and tok.endswith("}") else None
        if key in LIST_PLACEHOLDERS:
            out.extend(str(x) for x in (mapping.get(key) or []))
            continue
        t = tok
        for k, v in mapping.items():
            if k in LIST_PLACEHOLDERS:
                continue
            t = t.replace("{" + k + "}", v if v is not None else "")
        # 丢掉因空 model 产生的无意义相邻空串已在列表层处理；保留占位为空的 token 删除
        if t == "" and ("{model}" in tok or "{out}" in tok):
            continue
        # 自定义模板里的权限/模式占位符为空（非只读）时，连同前面的开关一起省略
        if t == "" and any(x in tok for x in ("{permission_mode}", "{qoder_permission_mode}", "{agy_mode}")):
            if out and out[-1] in ("--permission-mode", "--mode"):
                out.pop()
            continue
        out.append(t)
    # 清理连续因缺省 model 留下的裸 "--model"
    cleaned = []
    skip_next = False
    for i, t in enumerate(out):
        if skip_next:
            skip_next = False
            continue
        if t in ("--model", "-m") and (i + 1 >= len(out) or out[i + 1].startswith("-") or out[i + 1] == ""):
            continue
        if t in ("--model", "-m") and i + 1 < len(out) and not out[i + 1]:
            skip_next = True
            continue
        cleaned.append(t)
    return cleaned


def read_custom_invoke_template(data, tool_name):
    if not data:
        return None
    for t in data.get("tools") or []:
        if t.get("name") == tool_name and t.get("invoke_template"):
            return t.get("invoke_template")
    return None


def build_invoke_argv(tool_name, bin_path, model, prompt_file, out_path, cwd, read_only, custom_template=None):
    mapping = {
        "bin": bin_path,
        "model": model or "",
        "prompt_file": str(prompt_file),
        "out": str(out_path),
        "cwd": str(cwd or Path.cwd()),
        "permission_mode": "plan" if read_only else "",
        "qoder_permission_mode": "default" if read_only else "",
        "agy_mode": "plan" if read_only else "",
        # 只读时才附加保护参数；非只读为空列表，整段省略，复用工具自身配置的权限/执行模式
        "claude_permission_args": ["--permission-mode", "plan"] if read_only else [],
        "qoder_permission_args": ["--permission-mode", "default"] if read_only else [],
        "agy_mode_args": ["--mode", "plan"] if read_only else [],
        "read_only_flag": "--read-only" if read_only else "",
    }
    if custom_template:
        tokens = parse_invoke_template(custom_template)
    else:
        tmpl = INVOKE_TEMPLATES.get(tool_name)
        if not tmpl:
            raise ValueError("没有内置 invoke 模板的工具：%s；请在清单中配置 invoke_template" % tool_name)
        tokens = list(tmpl)
        # 默认模板不把 prompt_file 放进 argv：从 stdin 喂入；若模板含 {prompt_file} 则保留
    argv = expand_tokens(tokens, mapping)
    # 去掉空的 read_only_flag
    argv = [a for a in argv if a != ""]
    return argv


def append_agent_log(project, change, info, role=None, family_warning=False, fallback=None):
    """向 .dev/.runtime/runs/<change>/agents.jsonl 追加脱敏记录。不记录环境变量与提示词全文。"""
    if not project or not change:
        return None
    import hashlib, datetime
    from pathlib import Path as _P
    runs = _P(project) / ".dev" / ".runtime" / "runs" / change
    runs.mkdir(parents=True, exist_ok=True)
    path = runs / "agents.jsonl"
    prompt = info.get("prompt_file")
    prompt_hash = None
    if prompt and _P(prompt).is_file():
        try:
            prompt_hash = hashlib.sha256(_P(prompt).read_bytes()).hexdigest()[:16]
        except OSError:
            prompt_hash = None
    out_path = info.get("out")
    out_bytes = 0
    if out_path and _P(out_path).is_file():
        try:
            out_bytes = _P(out_path).stat().st_size
        except OSError:
            out_bytes = 0
    exit_code = info.get("exit_code")
    timeout = exit_code == 124 or bool(info.get("timeout"))
    obj = {
        "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "change": change,
        "role": role,
        "tool": info.get("tool"),
        "model": info.get("model"),
        "duration_sec": info.get("duration_sec"),
        "exit_code": exit_code,
        "timeout": timeout,
        "out": out_path,
        "out_bytes": out_bytes,
        "prompt_hash": prompt_hash,
        "same_family_warning": bool(family_warning),
        "fallback": fallback,
        "read_only": bool(info.get("read_only")),
    }
    with path.open("a", encoding="utf-8") as f:
        import json as _json
        f.write(_json.dumps(obj, ensure_ascii=False) + "\n")
    return str(path)


def invoke_tool(tool_name, bin_path, prompt_file, out_path, model=None, cwd=None,
                timeout=180, read_only=False, dry_run=False, custom_template=None, as_json=False):
    prompt_file = Path(prompt_file)
    out_path = Path(out_path)
    if not prompt_file.is_file():
        raise FileNotFoundError("找不到 prompt 文件：%s" % prompt_file)
    argv = build_invoke_argv(tool_name, bin_path, model, prompt_file, out_path, cwd, read_only, custom_template)
    info = {
        "tool": tool_name,
        "bin": bin_path,
        "argv": argv,
        "cwd": str(cwd or Path.cwd()),
        "timeout": timeout,
        "read_only": read_only,
        "prompt_file": str(prompt_file),
        "out": str(out_path),
        "stdin": "prompt_file",
    }
    if dry_run:
        return 0, info, None
    prompt_text = prompt_file.read_text(encoding="utf-8")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    try:
        proc = subprocess.run(
            argv,
            input=prompt_text,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
            env=None,  # 完整继承当前环境变量（HOME、PATH、XDG_CONFIG_HOME、代理、API Key 等）
        )
    except subprocess.TimeoutExpired as e:
        err = "调用超时（%s 秒）：%s" % (timeout, tool_name)
        out_path.write_text((e.stdout or "") if isinstance(e.stdout, str) else "", encoding="utf-8")
        info["error"] = err
        info["exit_code"] = 124
        info["timeout"] = True
        info["duration_sec"] = round(time.time() - t0, 2)
        return 124, info, err
    except OSError as e:
        info["error"] = str(e)
        info["exit_code"] = 127
        return 127, info, str(e)

    stdout = proc.stdout or ""
    # 若 CLI 自己写了 out 且非空则保留；否则用 stdout
    if out_path.is_file() and out_path.stat().st_size > 0 and "{out}" in str(custom_template or ""):
        pass
    else:
        out_path.write_text(stdout, encoding="utf-8")
    info["exit_code"] = proc.returncode
    info["duration_sec"] = round(time.time() - t0, 2)
    info["stderr"] = (proc.stderr or "")[:4000]
    if proc.returncode != 0:
        return proc.returncode, info, (proc.stderr or stdout or "外部工具失败")[:2000]
    return 0, info, None


# === BEGIN system-v29 routing ===
STATE_NAME = "external-agents-state.json"
HOST_SUBAGENT = "host_subagent"
CORE_STAGES = ("planning", "research", "implement", "debug", "verify", "review", "verify_review")
STAGE_ALIASES = {
    "clarify": "planning", "spec": "planning", "plan": "planning", "planning": "planning",
    "research": "research",
    "implement": "implement", "debug": "implement",
    "verify": "verify_review", "review": "verify_review", "verify_review": "verify_review",
}
ERROR_CLASSES = (
    "auth_expired", "quota_exceeded", "model_not_found", "cli_flag_error",
    "timeout", "not_installed", "unknown",
)
# 内置 CLI 适配器：scan/probe/invoke 默认定义；可被 roles 配置 tools: 覆盖/扩展
BUILTIN_ADAPTERS = {
    "claude": {
        "cmd": "claude", "cmds": ["claude"],
        "version_args": ["--version"], "probe_args": ["--help"],
        "invoke_template": "claude -p", "default_model": "", "enabled": True,
        "family": "anthropic", "hint_profile": "deep", "tier": "deep",
    },
    "codex": {
        "cmd": "codex", "cmds": ["codex"],
        "version_args": ["--version"], "probe_args": ["--help"],
        "invoke_template": "codex exec", "default_model": "", "enabled": True,
        "family": "openai", "hint_profile": "light", "tier": "light",
    },
    "gemini": {
        "cmd": "gemini", "cmds": ["gemini"],
        "version_args": ["--version"], "probe_args": ["--help"],
        "invoke_template": "gemini -p", "default_model": "", "enabled": True,
        "family": "google", "hint_profile": "deep", "tier": "deep",
    },
    "opencode": {
        "cmd": "opencode", "cmds": ["opencode"],
        "version_args": ["--version"], "probe_args": ["--help"],
        "invoke_template": "opencode run", "default_model": "", "enabled": True,
        "family": "unknown", "hint_profile": "light", "tier": "light",
    },
    "agy": {
        "cmd": "agy", "cmds": ["agy"],
        "version_args": ["--version"], "probe_args": ["--help"],
        "invoke_template": "agy -p", "default_model": "", "enabled": True,
        "family": "unknown", "hint_profile": "ui", "tier": "ui",
    },
}


def state_path(home=None):
    return system_dir(home) / STATE_NAME


def roles_config_path(home=None):
    return system_dir(home) / ROLES_NAME


def now_iso():
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def now_stamp():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def normalize_stage(name):
    if not name:
        return None
    key = str(name).strip().lower().replace("-", "_")
    # also accept Chinese-ish aliases lightly
    zh = {
        "规划": "planning", "架构": "planning", "澄清": "planning", "规格": "planning",
        "调研": "research", "实现": "implement", "调试": "implement",
        "验证": "verify_review", "审查": "verify_review",
    }
    if name in zh:
        return zh[name]
    return STAGE_ALIASES.get(key) or STAGE_ALIASES.get(str(name).strip())


# ---------- minimal nested YAML (subset) ----------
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


def default_roles_config(available_tools=None):
    """按常识生成默认 4 阶段路由。available_tools: 已 verified/扫描到的工具名列表。"""
    avail = [t for t in (available_tools or []) if t]
    def pick(*names):
        for n in names:
            if n in avail:
                return n
        return avail[0] if avail else ""

    strong = pick("claude", "gemini", "codex", "opencode")
    fast = pick("codex", "opencode", "claude", "gemini")
    other_strong = pick(*[x for x in ("gemini", "claude", "codex") if x != strong]) or pick("codex", "opencode")
    # 对抗审查尽量异厂
    review_primary = other_strong if other_strong and other_strong != fast else pick("gemini", "claude", "codex")
    review_fallback = strong if strong != review_primary else pick("codex", "opencode")

    def slot(tool, model=""):
        return {"tool": tool or HOST_SUBAGENT, "model": model or ""}

    stages = {
        "planning": {"primary": slot(strong), "fallback": slot(fast if fast != strong else pick("opencode", "codex"))},
        "research": {"primary": slot(strong), "fallback": slot(fast)},
        "implement": {"primary": slot(fast), "fallback": slot(strong if strong != fast else pick("opencode", "claude"))},
        "verify_review": {"primary": slot(review_primary), "fallback": slot(review_fallback)},
    }
    domains = {}
    if "agy" in avail:
        domains["ui-交互"] = {"primary": slot("agy"), "fallback": slot(fast)}
    return {
        "version": 1,
        "stale_after_days": 30,
        "stages": stages,
        "domains": domains,
        "tools": {},
    }


ROLES_HEADER = [
    "# 外部 CLI 执行引擎的阶段路由（声明式，可手改）。system-v30。",
    "# 【两层边界】本文件=执行层（派给哪个已安装 CLI + 模型）；内容层内部角色在 agents/*.md，绝不混放。",
    "# 由 /dev-agents setup 首次生成；refresh / install / probe 绝不会覆盖；仅 setup --force 先备份再写。",
    "# model 留空 = 跟随该 CLI 默认最新模型。最终兜底 host_subagent（当前宿主子代理）。",
    "# 项目级覆盖：<项目>/.dev/config.yaml 的 routing: 小节。",
]


def _ensure_slot(obj):
    if not isinstance(obj, dict):
        return {"tool": HOST_SUBAGENT, "model": ""}
    tool = obj.get("tool") or HOST_SUBAGENT
    model = obj.get("model") if obj.get("model") is not None else ""
    return {"tool": str(tool), "model": "" if model is None else str(model)}


def normalize_roles_config(data):
    """补齐缺省字段；兼容旧版 roles: 列表格式。不写盘。"""
    if not isinstance(data, dict):
        data = {}
    out = {
        "version": int(data.get("version") or 1),
        "stale_after_days": int(data.get("stale_after_days") or 30),
        "stages": {},
        "domains": {},
        "tools": {},
    }
    stages_in = data.get("stages") if isinstance(data.get("stages"), dict) else {}
    defaults = default_roles_config([])
    for st in CORE_STAGES:
        block = stages_in.get(st) if isinstance(stages_in.get(st), dict) else {}
        prim = _ensure_slot(block.get("primary") or defaults["stages"][st]["primary"])
        fb = _ensure_slot(block.get("fallback") or defaults["stages"][st]["fallback"])
        # 若用户未配置 stages，默认都走 host_subagent（避免凭空指向未安装 CLI）
        if not stages_in:
            prim = {"tool": HOST_SUBAGENT, "model": ""}
            fb = {"tool": HOST_SUBAGENT, "model": ""}
        out["stages"][st] = {"primary": prim, "fallback": fb}
    domains_in = data.get("domains") if isinstance(data.get("domains"), dict) else {}
    for dk, dv in domains_in.items():
        if not isinstance(dv, dict):
            continue
        out["domains"][str(dk)] = {
            "primary": _ensure_slot(dv.get("primary")),
            "fallback": _ensure_slot(dv.get("fallback")),
        }
    tools_in = data.get("tools") if isinstance(data.get("tools"), dict) else {}
    for tk, tv in tools_in.items():
        if isinstance(tv, dict):
            out["tools"][str(tk)] = dict(tv)
    # preserve legacy roles list if present
    if isinstance(data.get("roles"), list):
        out["roles"] = data["roles"]
    return out


def load_roles_config_file(path):
    """读取并规范化。返回 (config, error_str_or_None)。损坏时 config 为安全默认。"""
    p = Path(path)
    if not p.exists():
        return normalize_roles_config({}), None
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as e:
        return normalize_roles_config({}), "无法读取 %s：%s" % (p, e)
    try:
        raw = load_nested_yaml(text)
    except YamlError as e:
        return normalize_roles_config({}), "配置 YAML 无效（%s）：%s" % (p, e)
    except Exception as e:
        return normalize_roles_config({}), "配置解析失败（%s）：%s" % (p, e)
    # legacy-only file: roles list without stages → keep roles, stages default host
    return normalize_roles_config(raw), None


def write_roles_config_file(path, data, force=False, backup=True):
    """写入声明式配置。已存在且 force=False 时拒绝写入，返回 (False, reason)。"""
    path = Path(path)
    if path.exists() and not force:
        return False, "已存在，拒绝覆盖：%s（需要 --force 才会备份后重写）" % path
    backup_path = None
    if path.exists() and force and backup:
        backup_path = path.with_name(path.name + ".bak." + now_stamp())
        backup_path.write_bytes(path.read_bytes())
    path.parent.mkdir(parents=True, exist_ok=True)
    norm = normalize_roles_config(data)
    # keep legacy roles when writing
    payload = {
        "version": norm["version"],
        "stale_after_days": norm["stale_after_days"],
        "external_routing": norm.get("external_routing") or {},
        "tiers": norm.get("tiers") or {},
        "stages": norm["stages"],
        "domains": norm.get("domains") or {},
        "tools": norm.get("tools") or {},
    }
    if isinstance(norm.get("roles"), list):
        payload["roles"] = norm["roles"]
    text = dump_nested_yaml(payload, ROLES_HEADER)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(str(tmp), str(path))
    return True, backup_path


def load_project_routing(project_dir):
    """读取项目 .dev/config.yaml 的 routing: 小节。失败返回 ({}, err)。"""
    if not project_dir:
        return {}, None
    p = Path(project_dir).expanduser().resolve() / ".dev" / "config.yaml"
    if not p.exists():
        return {}, None
    try:
        text = p.read_text(encoding="utf-8")
        data = load_nested_yaml(text)
    except Exception as e:
        return {}, "项目配置无效：%s（%s）" % (p, e)
    routing = data.get("routing") if isinstance(data, dict) else None
    if routing is None:
        return {}, None
    if not isinstance(routing, dict):
        return {}, "项目 routing 必须是映射：%s" % p
    return routing, None


def merge_routing(global_cfg, project_routing):
    """项目 routing 覆盖全局同名 stages/domains/tools/stale_after_days。"""
    base = normalize_roles_config(global_cfg)
    if not project_routing:
        return base
    if "stale_after_days" in project_routing:
        try:
            base["stale_after_days"] = int(project_routing["stale_after_days"])
        except Exception:
            pass
    for section in ("stages", "domains", "tools"):
        src = project_routing.get(section)
        if not isinstance(src, dict):
            continue
        if section == "tools":
            base["tools"].update({str(k): dict(v) for k, v in src.items() if isinstance(v, dict)})
            continue
        for k, v in src.items():
            if not isinstance(v, dict):
                continue
            if section == "stages":
                st = normalize_stage(k) or k
                if st not in CORE_STAGES:
                    continue
                cur = base["stages"].setdefault(st, {"primary": _ensure_slot({}), "fallback": _ensure_slot({})})
                if "primary" in v:
                    cur["primary"] = _ensure_slot(v.get("primary"))
                if "fallback" in v:
                    cur["fallback"] = _ensure_slot(v.get("fallback"))
            else:
                base["domains"][str(k)] = {
                    "primary": _ensure_slot(v.get("primary")),
                    "fallback": _ensure_slot(v.get("fallback")),
                }
    return base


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
    """内置 + 配置 tools: 合并。"""
    out = {k: dict(v) for k, v in BUILTIN_ADAPTERS.items()}
    # also include TOOLS list entries not in BUILTIN
    for name, cmds, invocation in TOOLS:
        if name not in out:
            out[name] = {
                "cmd": cmds[0], "cmds": list(cmds),
                "version_args": ["--version"], "probe_args": ["--help"],
                "invoke_template": invocation, "default_model": "", "enabled": True,
                "family": family_of(name), "tier": "unknown",
            }
        else:
            out[name].setdefault("cmds", list(cmds))
    tools = (roles_cfg or {}).get("tools") if isinstance(roles_cfg, dict) else None
    if isinstance(tools, dict):
        for name, conf in tools.items():
            if not isinstance(conf, dict):
                continue
            cur = out.get(name, {"cmd": name, "cmds": [name], "enabled": True})
            cur = dict(cur)
            for k, v in conf.items():
                cur[k] = v
            if "cmd" in conf and "cmds" not in conf:
                cur["cmds"] = [conf["cmd"]]
            out[name] = cur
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
            'tier': conf.get('tier') or '',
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
    fp = {}
    for name, entry in (scanned or {}).items():
        fp[name] = {
            "path": entry.get("path") or "",
            "version": entry.get("version") or "",
            "mtime": entry.get("mtime"),
        }
    state["fingerprint"] = fp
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


def recommend_from_scan(scanned, state=None, home=None, probe_results=None):
    """默认路由只从本机当前可用（verified）池选取；仅支持但未装/未探活的不进入默认表。"""
    verified = verified_names(state=state, home=home, probe_results=probe_results)
    return default_roles_config(verified)


def resolve_route(stage, domain=None, override=None, home=None, project_dir=None):
    """优先级：override > domain > stage > host_subagent。返回路由结果 dict。"""
    warnings = []
    st = normalize_stage(stage)
    if not st:
        return {
            "ok": False, "error": "未知阶段：%s" % stage, "tool": HOST_SUBAGENT, "model": "",
            "source": "host_subagent", "degraded": False, "require_worktree": False, "warnings": warnings,
        }
    gpath = roles_config_path(home)
    gcfg, gerr = load_roles_config_file(gpath)
    if gerr:
        warnings.append(gerr)
    proj_r, perr = load_project_routing(project_dir)
    if perr:
        warnings.append(perr)
    cfg = merge_routing(gcfg, proj_r)
    state = load_state(home)
    mark_stale_tools(state, cfg.get("stale_after_days") or 30)

    def parse_override(raw):
        if not raw:
            return None, None
        if ":" in raw:
            t, _, m = raw.partition(":")
            return t.strip(), m.strip()
        return raw.strip(), ""

    chosen_tool, chosen_model, source = None, "", "host_subagent"
    fb_tool, fb_model = HOST_SUBAGENT, ""
    if override:
        ot, om = parse_override(override)
        chosen_tool, chosen_model, source = ot, om or "", "override"
    elif domain and domain in (cfg.get("domains") or {}):
        block = cfg["domains"][domain]
        chosen_tool = block["primary"]["tool"]
        chosen_model = block["primary"].get("model") or ""
        source = "domain:%s" % domain
        fb_tool, fb_model = block["fallback"]["tool"], block["fallback"].get("model") or ""
    else:
        block = cfg["stages"][st]
        chosen_tool = block["primary"]["tool"]
        chosen_model = block["primary"].get("model") or ""
        source = "stage:%s" % st
        fb_tool, fb_model = block["fallback"]["tool"], block["fallback"].get("model") or ""

    if source.startswith("override"):
        # override still may need fallback if broken? spec: override wins; if broken, still try fallback of stage
        block = cfg["stages"][st]
        fb_tool, fb_model = block["fallback"]["tool"], block["fallback"].get("model") or ""

    def tool_usable(tool):
        if not tool or tool == HOST_SUBAGENT:
            return True, "host"
        ts = (state.get("tools") or {}).get(tool) or {}
        if ts.get("installed") is False or ts.get("status") == "not_installed":
            # also check live which
            if not shutil.which(tool) and not (ts.get("path") and os.path.exists(ts.get("path"))):
                return False, "not_installed"
        status = ts.get("status") or ""
        if status in ("failed", "degraded", "not_installed"):
            return False, status or "failed"
        # if never scanned, allow tentative use (scan may not have run)
        return True, status or "unknown"

    degraded = False
    reason = ""
    ok, why = tool_usable(chosen_tool)
    final_tool, final_model = chosen_tool, chosen_model
    if not ok:
        degraded = True
        reason = "primary %s 不可用（%s）" % (chosen_tool, why)
        ok2, why2 = tool_usable(fb_tool)
        if ok2 and fb_tool:
            final_tool, final_model = fb_tool, fb_model
            source = source + "->fallback"
            reason += "；已切 fallback=%s" % fb_tool
        else:
            final_tool, final_model = HOST_SUBAGENT, ""
            source = "host_subagent"
            reason += "；fallback 亦不可用（%s），兜底 host_subagent" % why2

    if final_tool in ("", None):
        final_tool = HOST_SUBAGENT
        final_model = ""
        source = "host_subagent"

    require_worktree = bool(st == "implement" and final_tool != HOST_SUBAGENT)
    return {
        "ok": True,
        "stage": st,
        "domain": domain or "",
        "tool": final_tool,
        "model": final_model or "",
        "source": source,
        "degraded": degraded,
        "degraded_reason": reason,
        "require_worktree": require_worktree,
        "primary": {"tool": chosen_tool, "model": chosen_model},
        "fallback": {"tool": fb_tool, "model": fb_model},
        "warnings": warnings,
        "roles_file": str(gpath),
        "state_file": str(state_path(home)),
    }


def record_outcome(home, tool, ok=True, error_msg="", model=None):
    state = load_state(home)
    tools = state.setdefault("tools", {})
    cur = dict(tools.get(tool) or {"name": tool})
    now = now_iso()
    advice = []
    if ok:
        cur["status"] = "verified"
        cur["last_ok_at"] = now
        cur.pop("degraded", None)
        cur.pop("last_error_class", None)
        cur.pop("last_error", None)
        cur.pop("circuit_until", None)
    else:
        ec = classify_error(error_msg)
        cur["last_error_class"] = ec
        cur["last_error"] = (error_msg or "")[:500]
        cur["last_probed_at"] = now
        if ec == "model_not_found":
            advice.append("建议去掉 --model，改用该 CLI 默认模型重试一次；成功后请 refresh 或将配置中 model 留空")
            cur["status"] = cur.get("status") or "degraded"
        elif ec in ("auth_expired", "quota_exceeded", "cli_flag_error"):
            cur["status"] = "degraded"
            cur["degraded"] = True
            advice.append("已标记 degraded，路由将自动切 fallback；恢复后运行 probe --tool %s" % tool)
        elif ec == "timeout":
            advice.append("建议重试一次")
            cur["status"] = "failed"
        else:
            cur["status"] = "failed"
    tools[tool] = cur
    state["tools"] = tools
    save_state(home, state)
    return {"tool": tool, "ok": ok, "status": cur.get("status"), "error_class": cur.get("last_error_class"), "advice": advice, "model": model}


def validate_configs(home=None, project_dir=None):
    errors = []
    warnings = []
    gpath = roles_config_path(home)
    if gpath.exists():
        try:
            raw = load_nested_yaml(gpath.read_text(encoding="utf-8"))
            cfg = normalize_roles_config(raw)
            for st in CORE_STAGES:
                if st not in cfg["stages"]:
                    errors.append({"file": str(gpath), "key": "stages.%s" % st, "msg": "缺少阶段"})
                else:
                    for side in ("primary", "fallback"):
                        slot = cfg["stages"][st].get(side) or {}
                        if not slot.get("tool"):
                            errors.append({"file": str(gpath), "key": "stages.%s.%s.tool" % (st, side), "msg": "tool 不能为空"})
            for name, conf in (cfg.get("tools") or {}).items():
                if not isinstance(conf, dict):
                    errors.append({"file": str(gpath), "key": "tools.%s" % name, "msg": "必须是映射"})
        except YamlError as e:
            errors.append({"file": str(gpath), "line": e.line, "key": e.key, "msg": str(e)})
        except Exception as e:
            errors.append({"file": str(gpath), "msg": str(e)})
    else:
        warnings.append({"file": str(gpath), "msg": "尚未创建；将静默走 host_subagent"})
    if project_dir:
        p = Path(project_dir).expanduser().resolve() / ".dev" / "config.yaml"
        if p.exists():
            try:
                data = load_nested_yaml(p.read_text(encoding="utf-8"))
                routing = data.get("routing") if isinstance(data, dict) else None
                if routing is not None and not isinstance(routing, dict):
                    errors.append({"file": str(p), "key": "routing", "msg": "routing 必须是映射"})
            except YamlError as e:
                errors.append({"file": str(p), "line": e.line, "key": e.key, "msg": str(e)})
            except Exception as e:
                errors.append({"file": str(p), "msg": str(e)})
    return {"ok": not errors, "errors": errors, "warnings": warnings}


def check_drift(home=None, project_dir=None, roles_cfg=None):
    """毫秒级纯本地漂移检查。无异常返回空 issues。"""
    issues = []
    gpath = roles_config_path(home)
    cfg, err = load_roles_config_file(gpath)
    if err:
        issues.append({"kind": "config_error", "msg": err})
    if roles_cfg is not None:
        cfg = normalize_roles_config(roles_cfg)
    proj_r, perr = load_project_routing(project_dir)
    if perr:
        issues.append({"kind": "config_error", "msg": perr})
    cfg = merge_routing(cfg, proj_r)
    state = load_state(home)
    scanned = scan_local(home, cfg)
    # new / changed / missing relative to state and relative to configured tools
    configured = set()
    for st in CORE_STAGES:
        block = cfg["stages"][st]
        configured.add(block["primary"]["tool"])
        configured.add(block["fallback"]["tool"])
    for d in (cfg.get("domains") or {}).values():
        configured.add(d["primary"]["tool"])
        configured.add(d["fallback"]["tool"])
    configured.discard(HOST_SUBAGENT)
    configured.discard("")

    prev_tools = state.get("tools") or {}
    for name, entry in scanned.items():
        prev = prev_tools.get(name) or {}
        if entry.get("installed") and not prev.get("installed") and not prev.get("path"):
            # brand new vs empty state: only report if state already had some tools (initialized)
            if prev_tools:
                issues.append({"kind": "new_cli", "tool": name, "msg": "发现新安装的 CLI：%s" % name})
        if entry.get("installed") and prev.get("path"):
            if prev.get("path") != entry.get("path") or prev.get("version") != entry.get("version") or prev.get("mtime") != entry.get("mtime"):
                if name in configured or prev.get("status") in ("verified", "degraded", "stale", "failed"):
                    issues.append({"kind": "version_change", "tool": name, "msg": "已配 CLI 变更：%s（版本/路径/mtime）" % name})
        if (not entry.get("installed")) and (name in configured or prev.get("installed")):
            issues.append({"kind": "missing_cli", "tool": name, "msg": "已配 CLI 消失：%s" % name})
    # also: installed now but never in state and state initialized — new_cli
    if prev_tools:
        for name, entry in scanned.items():
            if entry.get("installed") and name not in prev_tools:
                if not any(i.get("tool") == name and i.get("kind") == "new_cli" for i in issues):
                    issues.append({"kind": "new_cli", "tool": name, "msg": "发现新安装的 CLI：%s" % name})

    stale_days = cfg.get("stale_after_days") or 30
    for name, ts in prev_tools.items():
        if name not in configured and ts.get("status") not in ("verified", "degraded", "stale"):
            continue
        if ts.get("status") == "degraded" or ts.get("degraded"):
            issues.append({"kind": "degraded", "tool": name, "msg": "工具处于 degraded：%s" % name})
        elif is_stale(ts, stale_days) or ts.get("status") == "stale":
            issues.append({"kind": "stale", "tool": name, "msg": "工具超过 %d 天未成功探活/调用：%s" % (stale_days, name)})
    # dedupe by kind+tool
    seen = set()
    uniq = []
    for it in issues:
        key = (it.get("kind"), it.get("tool"), it.get("msg"))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    summary = ""
    if uniq:
        parts = []
        for it in uniq[:6]:
            parts.append(it["msg"])
        summary = "外部 CLI 执行引擎路由有更新：" + "；".join(parts)
        if len(uniq) > 6:
            summary += "等 %d 项" % len(uniq)
        summary += "。可原地 /dev-agents refresh，或跳过继续。"
    return {"issues": uniq, "summary": summary}


def status_report(home=None, project_dir=None):
    gcfg, gerr = load_roles_config_file(roles_config_path(home))
    proj_r, perr = load_project_routing(project_dir)
    cfg = merge_routing(gcfg, proj_r)
    state = load_state(home)
    mark_stale_tools(state, cfg.get("stale_after_days") or 30)
    stages = {}
    for st in CORE_STAGES:
        r = resolve_route(st, home=home, project_dir=project_dir)
        stages[st] = {
            "primary": cfg["stages"][st]["primary"],
            "fallback": cfg["stages"][st]["fallback"],
            "effective": {"tool": r["tool"], "model": r["model"], "source": r["source"], "degraded": r["degraded"]},
        }
    domains = {}
    for dk in (cfg.get("domains") or {}):
        r = resolve_route("implement", domain=dk, home=home, project_dir=project_dir)
        domains[dk] = {
            "primary": cfg["domains"][dk]["primary"],
            "fallback": cfg["domains"][dk]["fallback"],
            "effective": {"tool": r["tool"], "model": r["model"], "source": r["source"], "degraded": r["degraded"]},
        }
    tools = {}
    for name, ts in (state.get("tools") or {}).items():
        tools[name] = {
            "status": ts.get("status"), "installed": ts.get("installed"),
            "version": ts.get("version"), "path": ts.get("path"),
            "last_ok_at": ts.get("last_ok_at"), "last_error_class": ts.get("last_error_class"),
            "degraded": bool(ts.get("degraded") or ts.get("status") == "degraded"),
        }
    return {
        "roles_file": str(roles_config_path(home)),
        "state_file": str(state_path(home)),
        "warnings": [x for x in [gerr, perr] if x],
        "stages": stages,
        "domains": domains,
        "tools": tools,
        "layers": {
            "content_roles": "agents/*.md — 内部角色（内容层）",
            "supported_engines": "系统支持/认识的 CLI 引擎（注册层）；不代表本机已装或可用",
            "usable_engines": "本机当前可用 Verified（实证层）",
        },
        "supported_engines": list_supported_engines(cfg),
        "usable_engines": list_usable_engines(state=state, home=home).get("usable_engines") or [],
        "engine_status": {k: list_usable_engines(state=state, home=home).get(k) or []
                         for k in ("verified", "degraded", "stale", "failed", "not_installed")},
    }


def cmd_setup(home, project_dir=None, probe=False, force=False, dry_run=False, runner=None, as_json=False):
    roles_p = roles_config_path(home)
    scanned = scan_local(home)
    state = load_state(home)
    probe_results = []
    if probe:
        adapters = merged_adapters()
        for name, entry in scanned.items():
            if not entry.get("installed"):
                continue
            pr = probe_one(name, entry, adapters.get(name) or {}, runner=runner, dry_run=dry_run)
            probe_results.append(pr)
    update_state_from_scan(state, scanned, probe_results or None)
    save_state(home, state)
    # also refresh inventory for invoke compat (machine file, not user roles)
    inv = scan("setup")
    write_inventory(inventory_path(home if home else os.path.expanduser("~")), inv)

    recommended = recommend_from_scan(scanned, state=state, home=home, probe_results=probe_results)
    wrote = False
    backup = None
    skipped = False
    reason = ""
    if roles_p.exists() and not force:
        skipped = True
        reason = "已存在声明式配置，已保留不覆盖：%s" % roles_p
    else:
        if not dry_run:
            ok, info = write_roles_config_file(roles_p, recommended, force=force, backup=True)
            wrote = ok
            backup = str(info) if ok and info else None
            if not ok:
                reason = info
        else:
            wrote = False
            reason = "dry-run 不写入"
    result = {
        "ok": True,
        "roles_file": str(roles_p),
        "state_file": str(state_path(home)),
        "wrote_roles": wrote,
        "skipped_existing": skipped,
        "backup": backup,
        "reason": reason,
        "recommended": recommended,
        "scanned": {k: {"installed": v.get("installed"), "path": v.get("path"), "version": v.get("version")} for k, v in scanned.items()},
        "probe_results": probe_results,
        "layers": {
            "content_roles": "agents/*.md（内部角色，内容层）",
            "supported_engines": "系统支持/认识的 CLI 引擎清单（注册层，≠本机可用）",
            "usable_engines": "本机当前可用 Verified（实证层）",
        },
        "supported_engines": list_supported_engines(None),
        "usable_engines": list_usable_engines(state=state, home=home).get("usable_engines") or [],
    }
    return result


def cmd_refresh(home, project_dir=None, dry_run=False, runner=None):
    """增量更新：只写 state.json，绝不碰用户 YAML。并同步 inventory（机器清单）。"""
    roles_p = roles_config_path(home)
    # fingerprint roles file to prove unchanged
    roles_before = roles_p.read_bytes() if roles_p.exists() else None
    cfg, _ = load_roles_config_file(roles_p)
    proj_r, _ = load_project_routing(project_dir)
    cfg = merge_routing(cfg, proj_r)
    state = load_state(home)
    scanned = scan_local(home, cfg)
    adapters = merged_adapters(cfg)
    to_probe = []
    prev = state.get("tools") or {}
    for name, entry in scanned.items():
        if not entry.get("installed"):
            continue
        old = prev.get(name) or {}
        changed = (
            not old
            or old.get("path") != entry.get("path")
            or old.get("version") != entry.get("version")
            or old.get("mtime") != entry.get("mtime")
            or old.get("status") in ("degraded", "failed", "stale", "not_installed")
            or is_stale(old, cfg.get("stale_after_days") or 30)
        )
        if changed:
            to_probe.append(name)
    probe_results = []
    for name in to_probe:
        pr = probe_one(name, scanned[name], adapters.get(name) or {}, runner=runner, dry_run=dry_run)
        probe_results.append(pr)
    update_state_from_scan(state, scanned, probe_results)
    mark_stale_tools(state, cfg.get("stale_after_days") or 30)
    if not dry_run:
        save_state(home, state)
        # machine inventory sync (not user roles)
        inv = scan("refresh")
        write_inventory(inventory_path(home if home else os.path.expanduser("~")), inv)
    roles_after = roles_p.read_bytes() if roles_p.exists() else None
    assert roles_before == roles_after, "refresh 不得修改 roles YAML"
    return {
        "ok": True,
        "probed": [p["name"] for p in probe_results],
        "probe_results": probe_results,
        "state_file": str(state_path(home)),
        "roles_unchanged": True,
        "roles_file": str(roles_p),
    }


def cmd_probe(home, tool=None, all_tools=False, dry_run=False, runner=None):
    cfg, _ = load_roles_config_file(roles_config_path(home))
    scanned = scan_local(home, cfg)
    adapters = merged_adapters(cfg)
    names = []
    if all_tools:
        names = [n for n, e in scanned.items() if e.get("installed")]
    elif tool:
        names = [tool]
    else:
        return {"ok": False, "error": "需要 --tool <name> 或 --all"}
    results = []
    for name in names:
        results.append(probe_one(name, scanned.get(name), adapters.get(name) or {}, runner=runner, dry_run=dry_run))
    state = load_state(home)
    update_state_from_scan(state, scanned, results)
    if not dry_run:
        save_state(home, state)
    # prove roles untouched
    return {"ok": True, "results": results, "state_file": str(state_path(home))}

# === END system-v29 routing ===


def main(argv=None):
    ap = argparse.ArgumentParser(description="外部 CLI 执行引擎清单与阶段路由（system-v31；与 agents/*.md 内部角色分离）")
    ap.add_argument("action", choices=[
        "scan", "list", "refresh", "check",
        "probe", "setup", "resolve-route", "record-outcome",
        "validate", "status", "check-drift",
        "enable", "disable", "active-domains", "next-escalation",
        "validate-attempt", "check-liveness",
        "list-models", "recommend", "set-tier", "set-stage", "set-domain",
        "roles", "set-role", "clear-role", "family-check",
        "invoke", "show-invoke",
    ])
    ap.add_argument("--home", default=None, help="用户主目录，默认 ~（测试时可用）；也可用 DEV_SYSTEM_HOME")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出")
    ap.add_argument("--reason", default=None, help="写入清单的扫描原因，可选")
    ap.add_argument("--project", default=None, help="项目根目录（可选）")
    ap.add_argument("--project-dir", default=None, help="同 --project")
    ap.add_argument("--role", default=None, help="角色名：审查者|裁定者|蓝方|红方|裁判|架构角度|缺口角度")
    ap.add_argument("--tool", default=None, help="工具名")
    ap.add_argument("--model", default=None, help="模型名或档位")
    ap.add_argument("--note", default=None, help="备注")
    ap.add_argument("--role-a", default=None, help="family-check 的角色 A")
    ap.add_argument("--role-b", default=None, help="family-check 的角色 B")
    ap.add_argument("--prompt-file", default=None, help="invoke：提示词文件路径")
    ap.add_argument("--out", default=None, help="invoke：输出文件路径")
    ap.add_argument("--timeout", type=int, default=180, help="invoke：超时秒数，默认 180")
    ap.add_argument("--cwd", default=None, help="invoke：工作目录")
    ap.add_argument("--read-only", action="store_true", help="invoke：尽量只读/计划模式")
    ap.add_argument("--dry-run", action="store_true", help="只打印/不写入或不执行")
    ap.add_argument("--log-change", default=None, help="invoke：向 agents.jsonl 追加脱敏记录")
    ap.add_argument("--stage", default=None, help="resolve-route：阶段名或别名")
    ap.add_argument("--domain", default=None, help="resolve-route：领域标签")
    ap.add_argument("--override", default=None, help="resolve-route：tool 或 tool:model")
    ap.add_argument("--all", action="store_true", help="probe：探活全部已安装工具")
    ap.add_argument("--force", action="store_true", help="setup：强制备份后重写 roles YAML")
    ap.add_argument("--probe", action="store_true", help="setup：扫描后并行探活")
    ap.add_argument("--skill", default=None, help="resolve-route：dev-* 技能名（自动归口阶段）")
    ap.add_argument("--tier", default=None, help="档位 light|standard|deep（及别名 fast/strong）")
    ap.add_argument("--task-id", default=None, help="任务 ID（attempt 审计）")
    ap.add_argument("--attempt", type=int, default=None, help="第几次尝试（从 1 起）")
    ap.add_argument("--attempt-id", default=None, help="validate-attempt：回报中的 attempt_id")
    ap.add_argument("--latest-attempt-id", default=None, help="validate-attempt：当前最新 attempt_id")
    ap.add_argument("--outcome", default=None, help="next-escalation：could_not_run|completed_with_issues|completed")
    ap.add_argument("--max-retries", type=int, default=None, help="next-escalation：重试上限")
    ap.add_argument("--feature", default=None, help="enable/disable：dynamic_tiers|auto_escalation|drift_hints")
    ap.add_argument("--pid", default=None, help="check-liveness：进程 PID")
    ap.add_argument("--ok", action="store_true", help="record-outcome：成功")
    ap.add_argument("--error", default=None, help="record-outcome：错误信息")
    ap.add_argument("--skip-probe", action="store_true", help="set-tier/set-stage/set-domain：跳过写入前模型实测")
    ap.add_argument("--primary-tool", default=None, help="set-*：primary 工具")
    ap.add_argument("--primary-model", default=None, help="set-*：primary 模型（空串=跟随 CLI 默认）")
    ap.add_argument("--fallback-tool", default=None, help="set-*：fallback 工具")
    ap.add_argument("--fallback-model", default=None, help="set-*：fallback 模型")
    ap.add_argument("--min-tier", default=None, help="set-stage：最低档位")
    ap.add_argument("--effort", default=None, help="set-tier：effort")
    ap.add_argument("--enabled", default=None, help="set-domain：true|false")
    ap.add_argument("--delete-domain", action="store_true", help="set-domain：删除该领域")
    ap.add_argument("--prefer-cross-family", default=None, help="set-stage review：true|false")
    args = ap.parse_args(argv)
    home = args.home  # None => system_dir uses DEV_SYSTEM_HOME or ~
    if home is None and not os.environ.get("DEV_SYSTEM_HOME"):
        home = os.path.expanduser("~")
    project = args.project_dir or args.project
    _extra = _v30_main_extra(args, home, project)
    if _extra is not None:
        return _extra
    path = inventory_path(home)
    rpath = roles_path(home)
    data = read_inventory(path) if path.exists() else None

    if args.action == "setup":
        result = cmd_setup(home, project_dir=project, probe=args.probe, force=args.force,
                           dry_run=args.dry_run, as_json=args.json)
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else _fmt_setup(result))
        return 0 if result.get("ok") else 2

    if args.action == "probe":
        result = cmd_probe(home, tool=args.tool, all_tools=args.all, dry_run=args.dry_run)
        if not result.get("ok") and result.get("error"):
            print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else result["error"], file=sys.stderr)
            return 2
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else _fmt_probe(result))
        return 0

    if args.action == "resolve-route":
        if not args.stage and not args.skill:
            print("错误：resolve-route 需要 --stage 或 --skill", file=sys.stderr)
            return 2
        result = resolve_route(args.stage, domain=args.domain, override=args.override,
                               home=home, project_dir=project, skill=args.skill,
                               tier=args.tier, task_id=args.task_id, attempt=args.attempt)
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else _fmt_route(result))
        return 0 if result.get("ok") else 2

    if args.action == "record-outcome":
        if not args.tool:
            print("错误：record-outcome 需要 --tool", file=sys.stderr)
            return 2
        if not args.ok and not args.error:
            print("错误：需要 --ok 或 --error <msg>", file=sys.stderr)
            return 2
        result = record_outcome(home, args.tool, ok=bool(args.ok), error_msg=args.error or "", model=args.model)
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else _fmt_outcome(result))
        return 0

    if args.action == "validate":
        result = validate_configs(home=home, project_dir=project)
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else _fmt_validate(result))
        return 0 if result.get("ok") else 2

    if args.action == "status":
        result = status_report(home=home, project_dir=project)
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else _fmt_status(result))
        return 0

    if args.action == "check-drift":
        result = check_drift(home=home, project_dir=project)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            if result.get("summary"):
                print(result["summary"])
            # 无异常时零输出
        return 0

    if args.action in ("invoke", "show-invoke"):
        dry = args.dry_run or args.action == "show-invoke"
        tool = args.tool
        model = args.model
        if args.role:
            rd = read_roles(rpath) if Path(rpath).exists() else {"roles": []}
            role = get_role(rd, args.role)
            if not role:
                print("错误：角色未配置：%s（先 set-role）" % args.role, file=sys.stderr)
                return 2
            tool = tool or role.get("tool")
            model = model or role.get("model")
        if not tool:
            print("错误：invoke 需要 --tool 或已配置的 --role", file=sys.stderr)
            return 2
        if not args.prompt_file or not args.out:
            print("错误：invoke 需要 --prompt-file 与 --out", file=sys.stderr)
            return 2
        entry = find_tool_entry(data, tool)
        if not entry or not entry.get("path"):
            print("错误：本机找不到工具 %s（先 scan/refresh 或安装 CLI）" % tool, file=sys.stderr)
            return 127
        custom = read_custom_invoke_template(data, tool)
        try:
            code, info, err = invoke_tool(
                tool, entry["path"], args.prompt_file, args.out,
                model=model, cwd=args.cwd, timeout=args.timeout,
                read_only=args.read_only, dry_run=dry, custom_template=custom,
                as_json=args.json,
            )
        except (FileNotFoundError, ValueError) as e:
            print("错误：%s" % e, file=sys.stderr)
            return 2
        info["model"] = model
        if args.log_change and not dry:
            proj = project or os.getcwd()
            try:
                logp = append_agent_log(proj, args.log_change, info, role=args.role)
                info["agent_log"] = logp
            except Exception as e:
                info["agent_log_error"] = str(e)
        if args.json or dry:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        else:
            print("已写入：%s（退出码 %s）" % (args.out, code))
            if err:
                print(err, file=sys.stderr)
        return code

    if args.action == "roles":
        # show both legacy roles and stages if present
        cfg, err = load_roles_config_file(rpath)
        rd = {"roles": cfg.get("roles") or []}
        if args.json:
            print(json.dumps({"roles_file": str(rpath), "data": rd, "stages": cfg.get("stages"), "error": err}, ensure_ascii=False, indent=2))
        else:
            print("角色偏好：%s" % rpath)
            if err:
                print("警告：%s" % err)
            roles = rd.get("roles") or []
            if not roles:
                print("尚未配置审查角色。用 set-role 登记；阶段路由见 status。")
            for r in roles:
                print("  - %s：工具=%s；模型=%s" % (r.get("name"), r.get("tool", ""), r.get("model", "") or "未指定"))
        return 0

    if args.action == "set-role":
        print("提示：旧版 set-role（审查者/裁定者等 7 角色）已不再作为主流程引导；请改用 set-tier / set-stage / set-domain，或打开 dashboard 配置区。底层仍写入 roles: 段以兼容。", file=sys.stderr)
        if not args.role or not args.tool:
            print("错误：set-role 需要 --role 与 --tool", file=sys.stderr)
            return 2
        if args.role not in ROLE_NAMES:
            print("错误：未知角色 %s；可选：%s" % (args.role, "、".join(ROLE_NAMES)), file=sys.stderr)
            return 2
        cfg, _ = load_roles_config_file(rpath)
        roles_data = {"roles": list(cfg.get("roles") or [])}
        set_role(roles_data, args.role, args.tool, args.model, args.note)
        cfg["roles"] = roles_data["roles"]
        # preserve stages etc.; force write but only updating roles section — use internal force
        ok, info = write_roles_config_file(rpath, cfg, force=True, backup=True)
        if args.json:
            print(json.dumps({"ok": ok, "roles": cfg.get("roles"), "backup": str(info) if info else None}, ensure_ascii=False, indent=2))
        else:
            print("已写入角色 %s → 工具 %s，模型 %s" % (args.role, args.tool, args.model or "未指定"))
            print("文件：%s" % rpath)
        return 0

    if args.action == "clear-role":
        if not args.role:
            print("错误：clear-role 需要 --role", file=sys.stderr)
            return 2
        cfg, _ = load_roles_config_file(rpath)
        roles_data = {"roles": list(cfg.get("roles") or [])}
        clear_role(roles_data, args.role)
        cfg["roles"] = roles_data["roles"]
        write_roles_config_file(rpath, cfg, force=True, backup=True)
        print(json.dumps({"ok": True, "roles": cfg.get("roles")}, ensure_ascii=False, indent=2) if args.json else "已清除角色 %s" % args.role)
        return 0

    if args.action == "family-check":
        ra, rb = args.role_a or "蓝方", args.role_b or "红方"
        cfg, _ = load_roles_config_file(rpath)
        rd = {"roles": cfg.get("roles") or []}
        result = family_check(rd, ra, rb)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(result["message"])
            print("  %s：工具=%s 模型=%s 家族=%s" % (ra, result.get("tool_a"), result.get("model_a"), result.get("family_a")))
            print("  %s：工具=%s 模型=%s 家族=%s" % (rb, result.get("tool_b"), result.get("model_b"), result.get("family_b")))
        return 4 if result["same_family"] else 0

    if args.action == "check":
        reasons = check(data)
        show(path, data, reasons, args.json, "检查，不写入")
        return 3 if reasons else 0

    if args.action == "refresh":
        # v29：增量更新 state；同步机器清单；绝不碰 roles YAML
        result = cmd_refresh(home, project_dir=project, dry_run=args.dry_run)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print("已增量刷新状态：%s" % result.get("state_file"))
            print("roles 配置未改动：%s" % result.get("roles_file"))
            if result.get("probed"):
                print("重探：%s" % "、".join(result["probed"]))
            else:
                print("无需重探。")
        return 0

        # scan / list
    if data is None or args.action == "scan":
        scanned = scan_local(home)
        state = load_state(home)
        update_state_from_scan(state, scanned)
        save_state(home, state)
        data = scan(args.reason or ("清单不存在" if data is None else "scan"))
        write_inventory(path, data)
        cfg, _ = load_roles_config_file(roles_path(home))
        usable = list_usable_engines(state=state, home=home)
        supported = list_supported_engines(cfg)
        if args.json:
            payload = {
                "action": "scan",
                "inventory": data,
                "layers": {
                    "content_roles": "agents/*.md content-layer internal roles",
                    "supported_engines": "registry-layer supported CLI engines (not necessarily installed/usable)",
                    "usable_engines": "empirical-layer verified usable on this machine; default routing picks only from here",
                },
                "supported_engines": supported,
                "usable_engines": usable.get("usable_engines") or [],
                "engine_status": {k: usable.get(k) or [] for k in ("verified", "degraded", "stale", "failed", "not_installed")},
                "state_file": str(state_path(home)),
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print("【系统支持的 CLI 引擎】（注册层，不等于本机可用）")
            print("  " + (", ".join(e["name"] for e in supported) or "(无)"))
            print("【本机当前可用 Verified】（实证层；默认路由只从此池选）")
            print("  " + (", ".join(e["name"] for e in (usable.get("usable_engines") or [])) or "(无，将兜底 host_subagent)"))
            show(path, data, [], False, "已扫描并写入机器清单与状态")
        return 0
    reasons = check(data)
    show(path, data, reasons, args.json, "读取已有清单，没有重新查找")
    return 3 if reasons else 0


def _fmt_setup(r):
    lines = ["setup：%s" % r.get("roles_file")]
    if r.get("skipped_existing"):
        lines.append("保留已有配置（未覆盖）。" + (r.get("reason") or ""))
    elif r.get("wrote_roles"):
        lines.append("已写入推荐默认路由。")
        if r.get("backup"):
            lines.append("旧文件备份：%s" % r["backup"])
    else:
        lines.append(r.get("reason") or "")
    lines.append("状态文件：%s" % r.get("state_file"))
    return "\n".join(lines)


def _fmt_probe(r):
    lines = []
    for x in r.get("results") or []:
        lines.append("%s：%s %s" % (x.get("name"), "OK" if x.get("ok") else "FAIL", x.get("status")))
    return chr(10).join(lines)


def _fmt_route(r):
    if not r.get("ok"):
        return r.get("error") or "路由失败"
    if r.get("routing_enabled") is False:
        return "外部路由已关闭 → host_subagent（stage=%s skill=%s）" % (r.get("stage") or "", r.get("skill") or "")
    lines = ["阶段 %s → tool=%s model=%s（来源 %s）" % (r.get("stage"), r.get("tool"), r.get("model") or "(CLI默认)", r.get("source"))]
    if r.get("effective_tier"):
        lines.append("档位：requested=%s effective=%s" % (r.get("requested_tier") or "-", r.get("effective_tier")))
    if r.get("attempt_id"):
        lines.append("attempt_id=%s task_id=%s attempt=%s" % (r.get("attempt_id"), r.get("task_id") or "-", r.get("attempt")))
    if r.get("degraded"):
        lines.append("降级：%s" % r.get("degraded_reason"))
    if r.get("require_worktree"):
        lines.append("require_worktree: true（外部实现代理须独立 worktree）")
    for w in r.get("warnings") or []:
        lines.append("警告：%s" % w)
    return "\n".join(lines)


def _fmt_outcome(r):
    lines = ["%s → %s" % (r.get("tool"), r.get("status"))]
    for a in r.get("advice") or []:
        lines.append("建议：%s" % a)
    return "\n".join(lines)


def _fmt_validate(r):
    if r.get("ok"):
        return "配置校验通过"
    lines = ["配置校验失败："]
    for e in r.get("errors") or []:
        loc = []
        if e.get("file"):
            loc.append(e["file"])
        if e.get("line"):
            loc.append("行%d" % e["line"])
        if e.get("key"):
            loc.append(e["key"])
        lines.append("  - [%s] %s" % (" / ".join(loc), e.get("msg")))
    return "\n".join(lines)



def _config_path_hints(project_dir=None):
    """配置文件路径与入口指路（印在 status/setup/dashboard 等输出末尾）。"""
    roles = str(roles_config_path())
    lines = [
        "配置文件：%s（始终在用户主目录 ~/.dev-system/ 或 DEV_SYSTEM_HOME；与项目级/用户级安装无关）" % roles,
        "项目登记：%s/projects.yaml" % str(Path(roles).parent),
        "对话入口：/dev-agents（先真查本机 → 推荐默认套餐 → 一键确认或只改一项）",
        "可视化配置（项目级）：python3 .dev/system/scripts/dashboard.py",
        "可视化配置（用户级）：python3 ~/.dev-system/scripts/dashboard.py",
        "打开后进入「配置」区；项目级安装同样读写 ~/.dev-system/ 下的全局配置与登记表",
    ]
    if project_dir:
        lines.append("项目配置：%s/.dev/config.yaml（若存在）" % project_dir)
    return lines

def _fmt_status(r):
    lines = [
        "三层边界：内容层 agents/*.md | 注册层 supported_engines | 实证层 usable_engines(Verified)",
        "外部 CLI 执行引擎路由（非内部角色）",
        "配置：%s" % r.get("roles_file"),
        "状态：%s" % r.get("state_file"),
        "【系统支持的 CLI 引擎】%s" % (", ".join(e.get("name") for e in (r.get("supported_engines") or [])) or "(无)"),
        "【本机当前可用 Verified】%s" % (", ".join(e.get("name") for e in (r.get("usable_engines") or [])) or "(无，将兜底 host_subagent)"),
    ]
    for st, info in (r.get("stages") or {}).items():
        eff = info.get("effective") or {}
        lines.append("- %s：primary=%s / fallback=%s → 生效 %s%s" % (
            st, info["primary"].get("tool"), info["fallback"].get("tool"),
            eff.get("tool"), "（降级）" if eff.get("degraded") else ""))
    lines.extend(_config_path_hints((r or {}).get("project_dir")))
    return chr(10).join(lines)



# ===== system-v30：路由决策委托 model_router（保持本文件 CLI/清单/invoke 兼容）=====
def default_roles_config(available_tools=None):
    return _model_router.default_roles_config(available_tools, version=2)


def normalize_roles_config(data):
    return _model_router.normalize_roles_config(data)


def merge_routing(global_cfg, project_routing):
    return _model_router.merge_routing(global_cfg, project_routing)


def recommend_from_scan(scanned, state=None, home=None, probe_results=None):
    return _model_router.recommend_from_scan(scanned, state=state, home=home, probe_results=probe_results)


def resolve_route(stage=None, domain=None, override=None, home=None, project_dir=None,
                  skill=None, tier=None, task_id=None, attempt=None):
    # 兼容旧调用：resolve_route(stage, ...)
    return _model_router.resolve_route(
        stage=stage, domain=domain, override=override, home=home, project_dir=project_dir,
        skill=skill, tier=tier, task_id=task_id, attempt=attempt,
    )


def check_drift(home=None, project_dir=None, roles_cfg=None):
    return _model_router.check_drift(home=home, project_dir=project_dir, roles_cfg=roles_cfg)


def status_report(home=None, project_dir=None):
    gcfg, gerr = load_roles_config_file(roles_config_path(home))
    proj_r, perr = load_project_routing(project_dir)
    cfg = merge_routing(gcfg, proj_r)
    state = load_state(home)
    mark_stale_tools(state, cfg.get("stale_after_days") or 30)
    enabled = _model_router.is_routing_enabled(cfg, proj_r)
    stages = {}
    stage_keys = [s for s in ("planning", "research", "implement", "debug", "verify", "review", "verify_review") if s in (cfg.get("stages") or {})]
    for st in stage_keys:
        r = resolve_route(st, home=home, project_dir=project_dir)
        stages[st] = {
            "primary": cfg["stages"][st]["primary"],
            "fallback": cfg["stages"][st]["fallback"],
            "min_tier": cfg["stages"][st].get("min_tier"),
            "effective": {"tool": r.get("tool"), "model": r.get("model"), "source": r.get("source"),
                          "degraded": r.get("degraded"), "tier": r.get("effective_tier")},
        }
    domains = {}
    for dk in (cfg.get("domains") or {}):
        r = resolve_route("implement", domain=dk, home=home, project_dir=project_dir)
        domains[dk] = {
            "primary": cfg["domains"][dk]["primary"],
            "fallback": cfg["domains"][dk]["fallback"],
            "effective": {"tool": r.get("tool"), "model": r.get("model"), "source": r.get("source"), "degraded": r.get("degraded")},
        }
    tools = {}
    for name, ts in (state.get("tools") or {}).items():
        tools[name] = {
            "status": ts.get("status"), "installed": ts.get("installed"),
            "version": ts.get("version"), "path": ts.get("path"),
            "last_ok_at": ts.get("last_ok_at"), "last_error_class": ts.get("last_error_class"),
            "degraded": bool(ts.get("degraded") or ts.get("status") == "degraded"),
        }
    return {
        "roles_file": str(roles_config_path(home)),
        "state_file": str(state_path(home)),
        "routing_enabled": enabled,
        "external_routing": cfg.get("external_routing") or {},
        "tiers": cfg.get("tiers") or {},
        "warnings": [x for x in [gerr, perr] if x],
        "stages": stages,
        "domains": domains,
        "tools": tools,
        "layers": {
            "content_roles": "agents/*.md — 内部角色（内容层）",
            "supported_engines": "系统支持/认识的 CLI 引擎（注册层）；不代表本机已装或可用",
            "usable_engines": "本机当前可用 Verified（实证层）",
        },
        "supported_engines": list_supported_engines(cfg),
        "usable_engines": list_usable_engines(state=state, home=home).get("usable_engines") or [],
        "engine_status": {k: list_usable_engines(state=state, home=home).get(k) or []
                         for k in ("verified", "degraded", "stale", "failed", "not_installed")},
    }


def _v30_main_extra(args, home, project):
    """处理 v30 新增子命令；返回 exit code 或 None 表示未处理。"""
    if args.action == "enable":
        res = _model_router.set_routing_enabled(home, True, feature=args.feature, project_dir=project)
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else ("已启用：%s" % res))
        return 0
    if args.action == "disable":
        res = _model_router.set_routing_enabled(home, False, feature=args.feature, project_dir=project)
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else ("已关闭：%s" % res))
        return 0
    if args.action == "active-domains":
        gcfg, _ = load_roles_config_file(roles_config_path(home))
        proj_r, _ = load_project_routing(project)
        cfg = merge_routing(gcfg, proj_r)
        names = _model_router.active_domains(cfg)
        payload = {"domains": names}
        print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else (", ".join(names) or "(无启用领域)"))
        return 0
    if args.action == "next-escalation":
        res = _model_router.next_escalation(
            current_tier=args.tier, attempt=args.attempt or 1, outcome=args.outcome or "",
            max_retries=args.max_retries, home=home, project_dir=project,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else res.get("reason"))
        return 0
    if args.action == "validate-attempt":
        known = None
        if args.latest_attempt_id and args.task_id:
            known = {args.task_id: args.latest_attempt_id}
        res = _model_router.validate_attempt(
            task_id=args.task_id, attempt_id=args.attempt_id,
            latest_attempt_id=args.latest_attempt_id, known=known,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else res.get("reason"))
        return 0 if res.get("accepted") else 2
    if args.action == "check-liveness":
        res = _cli_engines.check_process_liveness(args.pid)
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else ("%s：%s" % (res.get("status"), res.get("reason"))))
        return 0
    if args.action == "list-models":
        info = _cli_engines.list_models(tool=args.tool, home=home)
        if args.json:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        else:
            for name, t in sorted((info.get("tools") or {}).items()):
                models = t.get("models") or []
                print("%s：%s（来源 %s，有效家族 %s）" % (
                    name, ("、".join(models) if models else "（未拉到，请用 model:\"\"）"),
                    t.get("source"), t.get("family_effective")))
                for n in t.get("notes") or []:
                    print("  - %s" % n)
            for line in _config_path_hints(project):
                print(line)
        return 0

    if args.action == "recommend":
        state = load_state(home)
        scanned = scan_local(home=home)
        models_info = _cli_engines.list_models(home=home)
        rec = _model_router.recommend_from_scan(scanned, state=state, home=home, models_info=models_info)
        if args.json:
            print(json.dumps(rec, ensure_ascii=False, indent=2))
        else:
            print("推荐默认套餐（仅预览，未写入；确认请 setup --force 或 dashboard 配置区「一键填入」后保存）：")
            for tn, block in (rec.get("tiers") or {}).items():
                p, f = block.get("primary") or {}, block.get("fallback") or {}
                print("  档位 %s：primary %s/%s ；fallback %s/%s" % (
                    tn, p.get("tool"), p.get("model") or "（默认）", f.get("tool"), f.get("model") or "（默认）"))
            for dn, block in (rec.get("domains") or {}).items():
                if block.get("enabled") is False:
                    print("  领域 %s：暂不启用（%s）" % (dn, block.get("note") or ""))
                else:
                    p = block.get("primary") or {}
                    print("  领域 %s：%s / %s" % (dn, p.get("tool"), p.get("model") or "（默认）"))
            meta = (rec.get("_recommend_meta") or {}).get("cross_family_review") or {}
            if meta:
                print("  异厂审查搭档：%s（%s）↔ %s（%s）" % (
                    meta.get("primary_tool"), meta.get("primary_family"),
                    meta.get("fallback_tool"), meta.get("fallback_family")))
            for line in _config_path_hints(project):
                print(line)
        return 0

    if args.action == "set-tier":
        if not args.tier:
            print("错误：set-tier 需要 --tier", file=sys.stderr)
            return 2
        res = _model_router.set_tier(
            home, args.tier,
            primary_tool=args.primary_tool, primary_model=args.primary_model,
            fallback_tool=args.fallback_tool, fallback_model=args.fallback_model,
            effort=args.effort, skip_probe=bool(args.skip_probe))
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else (
            "已更新档位" if res.get("ok") else "失败：%s" % res.get("errors")))
        return 0 if res.get("ok") else 2

    if args.action == "set-stage":
        if not args.stage:
            print("错误：set-stage 需要 --stage", file=sys.stderr)
            return 2
        pcf = args.prefer_cross_family
        if pcf is not None:
            pcf = str(pcf).lower() in ("1", "true", "yes", "on")
        res = _model_router.set_stage(
            home, args.stage,
            primary_tool=args.primary_tool, primary_model=args.primary_model,
            fallback_tool=args.fallback_tool, fallback_model=args.fallback_model,
            min_tier=args.min_tier, prefer_cross_family=pcf,
            skip_probe=bool(args.skip_probe))
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else (
            "已更新阶段" if res.get("ok") else "失败：%s" % res.get("errors")))
        return 0 if res.get("ok") else 2

    if args.action == "set-domain":
        if not args.domain:
            print("错误：set-domain 需要 --domain", file=sys.stderr)
            return 2
        en = args.enabled
        if en is not None:
            en = str(en).lower() in ("1", "true", "yes", "on")
        res = _model_router.set_domain(
            home, args.domain,
            primary_tool=args.primary_tool, primary_model=args.primary_model,
            fallback_tool=args.fallback_tool, fallback_model=args.fallback_model,
            enabled=en, skip_probe=bool(args.skip_probe), delete=bool(args.delete_domain))
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else (
            "已更新领域" if res.get("ok") else "失败：%s" % res.get("errors")))
        return 0 if res.get("ok") else 2

    return None




if __name__ == "__main__":
    sys.exit(main())
