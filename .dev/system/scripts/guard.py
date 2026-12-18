#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""运行时硬护栏（宿主无关）。

用法：
  python3 scripts/guard.py [--mode observe|block] [--project DIR] [--host HOST]
                            [--event EVENT] [--stdin-json] [payload...]

默认模式 observe：只报告，不拦截。block：命中规则时按宿主约定拒绝。
配置读取项目 .dev/config.yaml 的可选 guard 段；环境变量 DEV_GUARD_MODE 可覆盖。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

RULE_PROMPT_SECRETS = "block-prompt-secrets"
RULE_DANGEROUS = "block-dangerous-commands"
RULE_RW_SECRETS = "block-read-write-secrets"
RULE_KEY_FILES = "block-edit-key-files"
ALL_RULES = (RULE_PROMPT_SECRETS, RULE_DANGEROUS, RULE_RW_SECRETS, RULE_KEY_FILES)

DEFAULT_SECRET_PATHS = (
    r"(^|/)\.env(\.|$|/)",
    r"(^|/)\.env\.[^/]+$",
    r"(^|/)id_rsa(\.pub)?$",
    r"(^|/)id_ed25519(\.pub)?$",
    r"(^|/)\.ssh/[^/]+$",
    r"(^|/)credentials\.json$",
    r"(^|/)secrets?\.(ya?ml|json|toml)$",
    r"(^|/)\.aws/credentials$",
    r"(^|/)google-services\.json$",
)

DEFAULT_KEY_FILES = (
    r"(^|/)\.dev/config\.yaml$",
    r"(^|/)\.git/config$",
)

SECRET_PATTERNS = (
    re.compile(r"(?i)(api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?i)Bearer\s+[A-Za-z0-9\-._~+/]+=*"),
    re.compile(r"(?i)-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----"),
    re.compile(r"(?i)(AKIA|ASIA)[A-Z0-9]{16}"),
    re.compile(r"(?i)gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"(?i)glpat-[A-Za-z0-9\-_]{20,}"),
    re.compile(r"(?i)xox[baprs]-[A-Za-z0-9-]{10,}"),
)

DANGEROUS_PATTERNS = (
    (re.compile(r"(?i)\brm\s+(-[a-zA-Z]*f[a-zA-Z]*\s+|--force\s+).*(\/|\~|\.\.)"), "危险删除（rm -rf 类）"),
    (re.compile(r"(?i)\brm\s+-rf\b"), "危险删除（rm -rf）"),
    (re.compile(r"(?i)\bDROP\s+(TABLE|DATABASE|SCHEMA)\b"), "危险 SQL：DROP"),
    (re.compile(r"(?i)\bTRUNCATE\s+TABLE\b"), "危险 SQL：TRUNCATE"),
    (re.compile(r"(?i)\bgit\s+reset\s+--hard\b"), "git reset --hard"),
    (re.compile(r"(?i)\bgit\s+clean\s+(-[a-zA-Z]*f[a-zA-Z]*|--force)"), "git clean -f"),
    (re.compile(r"(?i)\bgit\s+push\b[^\n]*\s(--force|-f)(\s|$)"), "git push --force"),
    (re.compile(r"(?i)\bgit\s+push\b[^\n]*\s--force-with-lease\b"), "git push --force-with-lease"),
)



def hidden_tests_dir():
    env = os.environ.get("DEV_HIDDEN_TESTS_DIR", "").strip()
    if not env:
        return None
    try:
        return str(Path(env).expanduser().resolve())
    except Exception:
        return env


def check_hidden_tests_read(path: str, command: str, tool: str) -> list[dict]:
    """轻量提示：访问隐藏测试目录时告警，severity=False，不改变拦截逻辑。"""
    hdir = hidden_tests_dir()
    if not hdir:
        return []
    texts = [t for t in (path or "", command or "") if t]
    for t in texts:
        if hdir in t or "DEV_HIDDEN_TESTS_DIR" in t:
            return [{
                "rule": "hint-hidden-tests-read",
                "message": "正在访问隐藏测试目录（DEV_HIDDEN_TESTS_DIR）。实现阶段不应读取隐藏测试；验证应由独立验证者或 CI 执行。",
                "severity": False,
            }]
    return []




def find_project(start: Path | None = None) -> Path | None:
    cur = (start or Path.cwd()).resolve()
    for p in [cur, *cur.parents]:
        if (p / ".dev" / "config.yaml").is_file() or (p / ".git").exists():
            if (p / ".dev").is_dir() or (p / ".git").exists():
                return p
    return cur


def load_guard_config(project: Path) -> dict:
    cfg_path = project / ".dev" / "config.yaml"
    out = {
        "mode": "observe",
        "rules": {r: True for r in ALL_RULES},
        "secret_paths": list(DEFAULT_SECRET_PATHS),
        "key_files": list(DEFAULT_KEY_FILES),
        "allow_force_push_branches": [],
    }
    if not cfg_path.is_file():
        return out
    try:
        text = cfg_path.read_text(encoding="utf-8")
    except OSError:
        return out
    # 轻量解析：只关心 guard: 段下的简单键（避免引入 PyYAML）
    in_guard = False
    in_rules = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if re.match(r"^guard\s*:", line):
            in_guard = True
            in_rules = False
            continue
        if in_guard and re.match(r"^[A-Za-z0-9_]+\s*:", line) and not line.startswith((" ", "\t")):
            in_guard = False
            in_rules = False
            continue
        if not in_guard:
            continue
        m = re.match(r"^\s+mode\s*:\s*(\S+)", line)
        if m:
            out["mode"] = m.group(1).strip().strip("\"'")
            continue
        if re.match(r"^\s+rules\s*:", line):
            in_rules = True
            continue
        if in_rules:
            rm = re.match(r"^\s{4,}([A-Za-z0-9_-]+)\s*:\s*(true|false|yes|no)\s*$", line, re.I)
            if rm:
                out["rules"][rm.group(1)] = rm.group(2).lower() in ("true", "yes")
                continue
            if re.match(r"^\s{2}[A-Za-z0-9_]+\s*:", line):
                in_rules = False
        lm = re.match(r"^\s+allow_force_push_branches\s*:\s*\[(.*)\]\s*$", line)
        if lm:
            items = [x.strip().strip("\"'") for x in lm.group(1).split(",") if x.strip()]
            out["allow_force_push_branches"] = items
    return out


def normalize_payload(host: str, event: str, raw: dict, argv_extra: list[str]) -> dict:
    """把各宿主 stdin JSON / 参数归一成统一结构。"""
    p = {
        "host": host or raw.get("host") or "generic",
        "event": event or raw.get("hook_event_name") or raw.get("event") or raw.get("hookEventName") or "",
        "tool": "",
        "command": "",
        "path": "",
        "prompt": "",
        "raw": raw,
    }
    # Cursor camelCase
    if "tool_name" in raw:
        p["tool"] = str(raw.get("tool_name") or "")
    if "toolName" in raw and not p["tool"]:
        p["tool"] = str(raw.get("toolName") or "")
    tool_input = raw.get("tool_input") or raw.get("toolInput") or raw.get("input") or {}
    if isinstance(tool_input, str):
        try:
            tool_input = json.loads(tool_input)
        except Exception:
            tool_input = {"command": tool_input}
    if not isinstance(tool_input, dict):
        tool_input = {}
    p["command"] = str(
        tool_input.get("command")
        or raw.get("command")
        or tool_input.get("cmd")
        or ""
    )
    p["path"] = str(
        tool_input.get("file_path")
        or tool_input.get("filePath")
        or tool_input.get("path")
        or tool_input.get("target_file")
        or raw.get("file_path")
        or ""
    )
    p["prompt"] = str(raw.get("prompt") or raw.get("user_prompt") or raw.get("content") or "")
    # apply_patch / write bodies
    if not p["path"]:
        p["path"] = str(tool_input.get("path") or "")
    if argv_extra and not p["command"] and not p["path"] and not p["prompt"]:
        # 兼容简单 CLI：guard.py --event PreToolUse -- Bash "rm -rf /"
        if len(argv_extra) >= 2:
            p["tool"] = argv_extra[0]
            p["command"] = " ".join(argv_extra[1:])
        elif len(argv_extra) == 1:
            p["command"] = argv_extra[0]
    # 推断事件
    if not p["event"]:
        if p["prompt"]:
            p["event"] = "UserPromptSubmit"
        elif p["command"] or p["path"] or p["tool"]:
            p["event"] = "PreToolUse"
        else:
            p["event"] = "Unknown"
    # Codex apply_patch 视作文件写入
    if p["tool"] in ("apply_patch", "ApplyPatch") and not p["path"]:
        p["path"] = str(tool_input.get("path") or "apply_patch")
    return p


def rule_enabled(cfg: dict, name: str) -> bool:
    return bool(cfg.get("rules", {}).get(name, True))


def match_path(patterns, path: str) -> str | None:
    if not path:
        return None
    norm = path.replace("\\", "/")
    for pat in patterns:
        if re.search(pat, norm):
            return pat
    return None


def check_prompt_secrets(prompt: str) -> list[str]:
    hits = []
    for pat in SECRET_PATTERNS:
        if pat.search(prompt or ""):
            hits.append("提示词疑似含密钥或令牌")
            break
    return hits


def check_dangerous(command: str, cfg: dict) -> list[str]:
    hits = []
    cmd = command or ""
    for pat, label in DANGEROUS_PATTERNS:
        if not pat.search(cmd):
            continue
        if "force" in label and cfg.get("allow_force_push_branches"):
            # 粗粒度：若命令显式推送到允许分支且用户配置了白名单，仍报告但不作为强制阻断标签扩展；默认仍命中
            pass
        hits.append(label)
    return hits


def check_secret_paths(path: str, tool: str, cfg: dict) -> list[str]:
    hits = []
    m = match_path(cfg.get("secret_paths") or DEFAULT_SECRET_PATHS, path)
    if m:
        action = "读写"
        t = (tool or "").lower()
        if t in ("read", "readfile", "grep", "glob"):
            action = "读取"
        elif t in ("write", "edit", "multiedit", "strreplace", "searchreplace", "create_file", "apply_patch"):
            action = "写入"
        hits.append("敏感文件%s被拦截：%s" % (action, path))
    return hits


def check_key_files(path: str, tool: str, cfg: dict) -> list[str]:
    hits = []
    t = (tool or "").lower()
    if t in ("read", "readfile", "grep", "glob", "bash", "shell"):
        # 关键文件规则主要拦编辑
        if t in ("bash", "shell"):
            return hits
        return hits
    m = match_path(cfg.get("key_files") or DEFAULT_KEY_FILES, path)
    if m:
        hits.append("关键文件修改需确认：%s" % path)
    return hits


def evaluate(payload: dict, cfg: dict) -> dict:
    """返回 {ok, findings:[{rule,message}], mode}。"""
    findings = []
    event = (payload.get("event") or "").lower().replace("_", "")
    tool = payload.get("tool") or ""
    command = payload.get("command") or ""
    path = payload.get("path") or ""
    prompt = payload.get("prompt") or ""

    is_prompt = "prompt" in event or event in ("userpromptsubmit", "beforesubmitprompt")
    is_pretool = "pretool" in event or "beforetool" in event or "beforeshell" in event or event in ("toolcall", "tool.execute.before", "execute.before")

    if is_prompt or prompt:
        if rule_enabled(cfg, RULE_PROMPT_SECRETS):
            for msg in check_prompt_secrets(prompt):
                findings.append({"rule": RULE_PROMPT_SECRETS, "message": msg})

    if is_pretool or command or path or tool:
        if rule_enabled(cfg, RULE_DANGEROUS) and command:
            for msg in check_dangerous(command, cfg):
                findings.append({"rule": RULE_DANGEROUS, "message": msg})
        # shell 命令里也可能引用敏感路径
        if rule_enabled(cfg, RULE_RW_SECRETS):
            for msg in check_secret_paths(path, tool, cfg):
                findings.append({"rule": RULE_RW_SECRETS, "message": msg})
            if command:
                for pat in cfg.get("secret_paths") or DEFAULT_SECRET_PATHS:
                    if re.search(pat.replace(r"(^|/)", r"").replace(r"(\.|$|/)", r""), command):
                        # 宽松：命令文本直接含 .env 等
                        if re.search(r"(?i)(^|\s)(\.\/)?\.env\b|id_rsa|\.ssh/", command):
                            findings.append({"rule": RULE_RW_SECRETS, "message": "命令疑似触碰敏感文件"})
                            break
        if rule_enabled(cfg, RULE_KEY_FILES) and path:
            for msg in check_key_files(path, tool, cfg):
                findings.append({"rule": RULE_KEY_FILES, "message": msg})

        # system-v27：隐藏测试目录访问提示（不参与拦截）
        for f in check_hidden_tests_read(path, command, tool):
            findings.append(f)

    # 去重
    seen = set()
    uniq = []
    for f in findings:
        key = (f["rule"], f["message"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(f)
    blocking = [f for f in uniq if f.get("severity", True)]
    return {"ok": not blocking, "findings": uniq, "mode": cfg.get("mode", "observe")}


def _is_prompt_event(ev: str) -> bool:
    e = (ev or "").lower()
    return "prompt" in e or "submit" in e


def host_response(host: str, event: str, mode: str, result: dict) -> tuple[int, str]:
    """按宿主约定输出。返回 (exit_code, stdout_text)。

    约定（system-v27 审计）：
    - claude / codex / qoder / qoder-cn：输出 hookSpecificOutput 时必须带非空 hookEventName，且等于当前事件名。
    - claude / codex / qoder：block 时退出码 2 + stderr 原因（各宿主均支持）。
    - cursor：preToolUse 用 permission allow/deny；beforeSubmitPrompt 用 continue true/false。
    - agy：退出码 0 + {"decision": "allow"|"deny"}；非零退出会被视为执行失败而放行。
    - opencode / pi / generic：放行退出码 0；block 退出码 2，由适配层读取。
    """
    findings = result.get("findings") or []
    block = (mode == "block") and (not result.get("ok"))
    reason = "; ".join(f["message"] for f in findings) if findings else ""
    warn = ("[dev-guard:%s] " % mode) + (reason or "ok")
    h = (host or "generic").lower()
    ev = (event or "").strip() or "PreToolUse"
    prompt_ev = _is_prompt_event(ev)

    if not findings:
        # 放行
        if h == "cursor":
            if prompt_ev:
                return 0, json.dumps({"continue": True}, ensure_ascii=False)
            return 0, json.dumps({"permission": "allow"}, ensure_ascii=False)
        if h in ("agy", "antigravity"):
            return 0, json.dumps({"decision": "allow"}, ensure_ascii=False)
        return 0, ""

    if not block:
        # observe：警告但不拦截
        msg = warn + "（观察模式，未拦截）"
        if h == "cursor":
            if prompt_ev:
                return 0, json.dumps({"continue": True, "user_message": msg}, ensure_ascii=False)
            return 0, json.dumps({"permission": "allow", "agent_message": msg}, ensure_ascii=False)
        if h in ("agy", "antigravity"):
            return 0, json.dumps({"decision": "allow", "reason": msg}, ensure_ascii=False)
        if h in ("qoder", "qoder-cn", "claude", "codex"):
            out = {"hookSpecificOutput": {"hookEventName": ev, "additionalContext": msg}}
            return 0, json.dumps(out, ensure_ascii=False)
        print(msg, file=sys.stderr)
        return 0, ""

    # block
    if h == "cursor":
        if prompt_ev:
            return 0, json.dumps({"continue": False, "user_message": reason}, ensure_ascii=False)
        return 0, json.dumps({"permission": "deny", "agent_message": reason, "user_message": reason}, ensure_ascii=False)
    if h in ("agy", "antigravity"):
        return 0, json.dumps({"decision": "deny", "reason": reason}, ensure_ascii=False)
    if h in ("qoder", "qoder-cn"):
        if prompt_ev:
            return 0, json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False)
        out = {
            "hookSpecificOutput": {
                "hookEventName": ev,
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
        return 0, json.dumps(out, ensure_ascii=False)
    # claude / codex / opencode / pi / generic 及其它：退出码 2 + stderr 原因
    print(reason, file=sys.stderr)
    return 2, ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="开发体系运行时硬护栏")
    ap.add_argument("--mode", choices=["observe", "block"], default=None)
    ap.add_argument("--project", default=None, help="项目根目录")
    ap.add_argument("--host", default="generic")
    ap.add_argument("--event", default="")
    ap.add_argument("--stdin-json", action="store_true", help="从 stdin 读宿主事件 JSON")
    ap.add_argument("--json", action="store_true", help="向 stdout 打印归一化评估结果 JSON")
    ap.add_argument("--self-test", action="store_true")
    args, extra = ap.parse_known_args(argv)

    if args.self_test:
        return 0 if _self_test() else 1

    project = Path(args.project).resolve() if args.project else find_project()
    cfg = load_guard_config(project or Path.cwd())
    env_mode = os.environ.get("DEV_GUARD_MODE", "").strip().lower()
    if args.mode:
        cfg["mode"] = args.mode
    elif env_mode in ("observe", "block"):
        cfg["mode"] = env_mode

    raw = {}
    if args.stdin_json or not sys.stdin.isatty():
        try:
            data = sys.stdin.read()
            if data.strip():
                raw = json.loads(data)
        except Exception as e:
            # 防卡死：解析失败时观察模式放行并警告；block 模式也放行但警告（避免误拦整会话）
            print("[dev-guard] 输入 JSON 解析失败：%s；为防卡死已放行" % e, file=sys.stderr)
            if args.json:
                print(json.dumps({"ok": True, "findings": [], "mode": cfg["mode"], "error": str(e)}, ensure_ascii=False))
            return 0

    try:
        payload = normalize_payload(args.host, args.event, raw if isinstance(raw, dict) else {}, extra)
        result = evaluate(payload, cfg)
    except Exception as e:
        print("[dev-guard] 评估异常：%s；为防卡死已放行" % e, file=sys.stderr)
        if args.json:
            print(json.dumps({"ok": True, "findings": [], "mode": cfg["mode"], "error": str(e)}, ensure_ascii=False))
        return 0

    if args.json:
        print(json.dumps({"payload": {k: payload[k] for k in payload if k != "raw"}, "result": result}, ensure_ascii=False))
        return 0

    code, out = host_response(payload.get("host") or args.host, payload.get("event") or args.event, cfg["mode"], result)
    if out:
        sys.stdout.write(out)
        if not out.endswith("\n"):
            sys.stdout.write("\n")
    return code


def _self_test() -> bool:
    cfg = {
        "mode": "block",
        "rules": {r: True for r in ALL_RULES},
        "secret_paths": list(DEFAULT_SECRET_PATHS),
        "key_files": list(DEFAULT_KEY_FILES),
        "allow_force_push_branches": [],
    }
    r1 = evaluate({"event": "PreToolUse", "tool": "Bash", "command": "rm -rf /tmp/x", "path": "", "prompt": ""}, cfg)
    assert not r1["ok"] and any(f["rule"] == RULE_DANGEROUS for f in r1["findings"]), r1
    r2 = evaluate({"event": "UserPromptSubmit", "tool": "", "command": "", "path": "", "prompt": "token=AKIAIOSFODNN7EXAMPLEXX"}, cfg)
    assert not r2["ok"] and any(f["rule"] == RULE_PROMPT_SECRETS for f in r2["findings"]), r2
    r3 = evaluate({"event": "PreToolUse", "tool": "Write", "command": "", "path": ".env", "prompt": ""}, cfg)
    assert not r3["ok"] and any(f["rule"] == RULE_RW_SECRETS for f in r3["findings"]), r3
    r4 = evaluate({"event": "PreToolUse", "tool": "Edit", "command": "", "path": ".dev/config.yaml", "prompt": ""}, cfg)
    assert not r4["ok"] and any(f["rule"] == RULE_KEY_FILES for f in r4["findings"]), r4
    cfg_obs = dict(cfg, mode="observe")
    code, out = host_response("claude", "PreToolUse", "observe", r1)
    assert code == 0, (code, out)
    code2, _ = host_response("claude", "PreToolUse", "block", r1)
    assert code2 == 2
    code3, out3 = host_response("cursor", "preToolUse", "block", r1)
    assert code3 == 0 and "deny" in out3
    print("guard self-test ok")
    return True


if __name__ == "__main__":
    sys.exit(main())
