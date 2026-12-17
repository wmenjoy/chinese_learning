#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUARD = ROOT / "scripts" / "guard.py"
sys.path.insert(0, str(ROOT / "scripts"))
import guard as G


def run_guard(host, event, payload, mode="block", project=None):
    env = os.environ.copy()
    cmd = [sys.executable, str(GUARD), "--stdin-json", "--host", host, "--event", event, "--mode", mode]
    if project:
        cmd += ["--project", str(project)]
    p = subprocess.run(cmd, input=json.dumps(payload), text=True, capture_output=True)
    return p.returncode, p.stdout, p.stderr


def test_observe_vs_block():
    payload = {"tool_name": "Bash", "tool_input": {"command": "rm -rf /tmp/x"}}
    code, out, err = run_guard("claude", "PreToolUse", payload, mode="observe")
    assert code == 0, (code, out, err)
    code2, out2, err2 = run_guard("claude", "PreToolUse", payload, mode="block")
    assert code2 == 2, (code2, out2, err2)
    assert "rm" in err2.lower() or "危险" in err2


def test_dangerous_commands():
    for cmd in [
        "rm -rf /",
        "DROP TABLE users;",
        "TRUNCATE TABLE logs",
        "git reset --hard HEAD",
        "git clean -fd",
        "git push --force origin main",
    ]:
        r = G.evaluate({"event": "PreToolUse", "tool": "Bash", "command": cmd, "path": "", "prompt": ""}, {
            "mode": "block", "rules": {x: True for x in G.ALL_RULES},
            "secret_paths": list(G.DEFAULT_SECRET_PATHS), "key_files": list(G.DEFAULT_KEY_FILES),
            "allow_force_push_branches": [],
        })
        assert not r["ok"], cmd


def test_prompt_secrets():
    r = G.evaluate({"event": "UserPromptSubmit", "tool": "", "command": "", "path": "",
                    "prompt": "my key AKIAIOSFODNN7EXAMPLEXX please"}, {
        "mode": "block", "rules": {x: True for x in G.ALL_RULES},
        "secret_paths": list(G.DEFAULT_SECRET_PATHS), "key_files": list(G.DEFAULT_KEY_FILES),
        "allow_force_push_branches": [],
    })
    assert not r["ok"]


def test_secret_file_rw():
    r = G.evaluate({"event": "PreToolUse", "tool": "Write", "command": "", "path": "apps/.env.local", "prompt": ""}, {
        "mode": "block", "rules": {x: True for x in G.ALL_RULES},
        "secret_paths": list(G.DEFAULT_SECRET_PATHS), "key_files": list(G.DEFAULT_KEY_FILES),
        "allow_force_push_branches": [],
    })
    assert not r["ok"]


def test_key_files():
    r = G.evaluate({"event": "PreToolUse", "tool": "Edit", "command": "", "path": ".dev/config.yaml", "prompt": ""}, {
        "mode": "block", "rules": {x: True for x in G.ALL_RULES},
        "secret_paths": list(G.DEFAULT_SECRET_PATHS), "key_files": list(G.DEFAULT_KEY_FILES),
        "allow_force_push_branches": [],
    })
    assert not r["ok"]


def test_host_formats():
    findings = {"ok": False, "findings": [{"rule": "block-dangerous-commands", "message": "危险删除（rm -rf）"}], "mode": "block"}
    # cursor deny json
    c, o = G.host_response("cursor", "preToolUse", "block", findings)
    assert c == 0 and json.loads(o)["permission"] == "deny"
    c, o = G.host_response("cursor", "beforeSubmitPrompt", "block", findings)
    assert json.loads(o)["continue"] is False
    c, o = G.host_response("agy", "PreToolUse", "block", findings)
    assert json.loads(o)["decision"] == "deny"
    c, o = G.host_response("qoder", "PreToolUse", "block", findings)
    assert json.loads(o)["hookSpecificOutput"]["permissionDecision"] == "deny"
    c, o = G.host_response("qoder-cn", "PreToolUse", "block", findings)
    assert json.loads(o)["hookSpecificOutput"]["permissionDecision"] == "deny"
    c, o = G.host_response("claude", "PreToolUse", "block", findings)
    assert c == 2
    c, o = G.host_response("codex", "PreToolUse", "block", findings)
    assert c == 2
    c, o = G.host_response("opencode", "PreToolUse", "block", findings)
    assert c == 2
    c, o = G.host_response("pi", "PreToolUse", "block", findings)
    assert c == 2


def test_config_mode_from_project():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / ".dev").mkdir()
        (root / ".dev" / "config.yaml").write_text(
            "layout: 单仓库\nguard:\n  mode: observe\n  rules:\n    block-dangerous-commands: true\n",
            encoding="utf-8",
        )
        cfg = G.load_guard_config(root)
        assert cfg["mode"] == "observe"
        # 不传 --mode 时，应从项目配置读到 observe，危险命令只警告不拦截
        p = subprocess.run(
            [sys.executable, str(GUARD), "--stdin-json", "--host", "claude", "--event", "PreToolUse",
             "--project", str(root)],
            input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "rm -rf x"}}),
            text=True, capture_output=True,
        )
        assert p.returncode == 0, (p.returncode, p.stdout, p.stderr)


def test_parse_failure_fail_open():
    p = subprocess.run(
        [sys.executable, str(GUARD), "--stdin-json", "--host", "claude", "--mode", "block"],
        input="{not-json",
        text=True,
        capture_output=True,
    )
    assert p.returncode == 0
    assert "解析失败" in p.stderr or "放行" in p.stderr


def test_normalize_cursor_and_codex():
    p = G.normalize_payload("cursor", "preToolUse", {
        "tool_name": "Shell",
        "tool_input": {"command": "echo hi"},
    }, [])
    assert p["tool"] == "Shell" and p["command"] == "echo hi"
    p2 = G.normalize_payload("codex", "PreToolUse", {
        "tool_name": "apply_patch",
        "tool_input": {"path": "a.py"},
    }, [])
    assert p2["tool"] == "apply_patch"


# ---------- system-v27：全部宿主 × 全部注册事件 × 放行/observe/block 的严格 schema 校验 ----------
HOOKS_DIR = ROOT / "harness" / "hooks" / "guard"
DANGER_BASH = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "rm -rf build"}}
SAFE_BASH = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls -la"}}
SECRET_PROMPT = {"hook_event_name": "UserPromptSubmit", "prompt": "token=ghp_" + "a" * 36}
SAFE_PROMPT = {"hook_event_name": "UserPromptSubmit", "prompt": "帮我看看这个函数"}

# 宿主 -> [(适配脚本, --host, 适配脚本写入的事件)]
REGISTERED = {
    "claude": [("claude-pretool.sh", "claude", "PreToolUse"), ("claude-prompt.sh", "claude", "UserPromptSubmit")],
    "codex": [("codex-pretool.sh", "codex", "PreToolUse")],
    "qoder": [("qoder-pretool.sh", "qoder", "PreToolUse"), ("qoder-prompt.sh", "qoder", "UserPromptSubmit")],
    "qoder-cn": [("qoder-pretool.sh", "qoder", "PreToolUse"), ("qoder-prompt.sh", "qoder", "UserPromptSubmit")],
    "cursor": [("cursor-pretool.sh", "cursor", "preToolUse"), ("cursor-prompt.sh", "cursor", "beforeSubmitPrompt")],
    "agy": [("agy-pretool.sh", "agy", "PreToolUse")],
    "opencode": [(None, "opencode", "PreToolUse")],
    "pi": [(None, "pi", "PreToolUse")],
    "generic": [(None, "generic", "PreToolUse")],
}
HSO_HOSTS = {"claude", "codex", "qoder", "qoder-cn"}


def _is_prompt(ev):
    e = ev.lower()
    return "prompt" in e or "submit" in e


def _check_schema(host, ev, state, mode, code, out, err):
    """state: allow / observe / block。严格校验 stdout JSON 与退出码。"""
    ctx = (host, ev, state, mode, code, out, err)
    hso = None
    data = None
    if out.strip():
        data = json.loads(out)
        assert isinstance(data, dict), ctx
        hso = data.get("hookSpecificOutput")
    if hso is not None:
        assert isinstance(hso, dict), ctx
        name = hso.get("hookEventName")
        assert isinstance(name, str) and name.strip(), ctx
        assert name == ev, ctx
    if host in HSO_HOSTS and state == "observe":
        assert hso is not None and "additionalContext" in hso, ctx
        assert code == 0, ctx
    if host in ("cursor",):
        assert data is not None, ctx
        if _is_prompt(ev):
            assert "continue" in data and isinstance(data["continue"], bool), ctx
            assert data["continue"] is (state != "block"), ctx
            assert "permission" not in data, ctx
        else:
            assert data.get("permission") in ("allow", "deny"), ctx
            assert data["permission"] == ("deny" if state == "block" else "allow"), ctx
        assert code == 0, ctx
    if host in ("agy", "antigravity"):
        assert data is not None and data.get("decision") in ("allow", "deny"), ctx
        assert data["decision"] == ("deny" if state == "block" else "allow"), ctx
        assert code == 0, ctx  # agy 非零退出视为执行失败并放行
    if host in ("qoder", "qoder-cn") and state == "block":
        if _is_prompt(ev):
            assert data.get("decision") == "block", ctx
        else:
            assert hso and hso.get("permissionDecision") == "deny", ctx
        assert code == 0, ctx
    if host in ("claude", "codex") and state == "block":
        assert code == 2 and not out.strip() and err.strip(), ctx
    if host in ("opencode", "pi", "generic"):
        assert not out.strip(), ctx
        assert code == (2 if state == "block" else 0), ctx
    if state == "allow":
        assert code == 0, ctx


def test_all_hosts_events_modes_schema():
    count = 0
    for tool, regs in REGISTERED.items():
        for script, host, ev in regs:
            if script:
                text = (HOOKS_DIR / script).read_text(encoding="utf-8")
                assert "DEV_GUARD_EVENT=%s\n" % ev in text, (script, ev)
                assert "DEV_GUARD_HOST=%s\n" % host in text, (script, host)
            prompt = _is_prompt(ev)
            bad = dict(SECRET_PROMPT if prompt else DANGER_BASH)
            good = dict(SAFE_PROMPT if prompt else SAFE_BASH)
            bad["hook_event_name"] = ev
            good["hook_event_name"] = ev
            for mode in ("observe", "block"):
                code, out, err = run_guard(host, ev, good, mode=mode)
                _check_schema(host, ev, "allow", mode, code, out, err)
                count += 1
                code, out, err = run_guard(host, ev, bad, mode=mode)
                state = "block" if mode == "block" else "observe"
                _check_schema(host, ev, state, mode, code, out, err)
                count += 1
    # 适配脚本真实调用链：经 bash 适配脚本 + stdin，事件名来自脚本
    for script, host, ev in [x for regs in REGISTERED.values() for x in regs if x[0]]:
        payload = SECRET_PROMPT if _is_prompt(ev) else DANGER_BASH
        env = os.environ.copy()
        env["DEV_GUARD_MODE"] = "observe"
        p = subprocess.run(["bash", str(HOOKS_DIR / script)], input=json.dumps(payload), text=True,
                           capture_output=True, env=env)
        _check_schema(host, ev, "observe", "observe", p.returncode, p.stdout, p.stderr)
        count += 1
    print("  schema cases:", count)


def test_hook_event_name_from_stdin_when_no_event_arg():
    # 不传 --event 时，使用 stdin 的 hook_event_name
    p = subprocess.run([sys.executable, str(GUARD), "--stdin-json", "--host", "claude", "--mode", "observe"],
                       input=json.dumps(SECRET_PROMPT), text=True, capture_output=True)
    hso = json.loads(p.stdout)["hookSpecificOutput"]
    assert hso["hookEventName"] == "UserPromptSubmit", p.stdout


def test_hidden_hint_observe_has_event_name():
    with tempfile.TemporaryDirectory() as td:
        env = os.environ.copy()
        env["DEV_HIDDEN_TESTS_DIR"] = td
        payload = {"tool_name": "Read", "tool_input": {"file_path": str(Path(td) / "case1.py")}}
        for mode in ("observe", "block"):
            p = subprocess.run([sys.executable, str(GUARD), "--stdin-json", "--host", "claude",
                                "--event", "PreToolUse", "--mode", mode],
                               input=json.dumps(payload), text=True, capture_output=True, env=env)
            assert p.returncode == 0, (p.returncode, p.stderr)
            if p.stdout.strip():
                assert json.loads(p.stdout)["hookSpecificOutput"]["hookEventName"] == "PreToolUse"


def test_install_registers_expected_events():
    import tempfile as _tf
    with _tf.TemporaryDirectory() as td:
        proj = Path(td) / "proj"
        home = Path(td) / "home"
        proj.mkdir(); home.mkdir()
        p = subprocess.run([sys.executable, str(ROOT / "scripts" / "install.py"), "--project", str(proj),
                            "--home", str(home), "--scope", "project", "--tool", "all", "--merge"],
                           capture_output=True, text=True, env={**os.environ, "HOME": str(home)})
        assert p.returncode == 0, p.stdout + p.stderr
        expect = {
            proj / ".claude" / "settings.json": {"PreToolUse": "claude-pretool.sh", "UserPromptSubmit": "claude-prompt.sh"},
            proj / ".codex" / "hooks.json": {"PreToolUse": "codex-pretool.sh"},
            proj / ".qoder" / "settings.json": {"PreToolUse": "qoder-pretool.sh", "UserPromptSubmit": "qoder-prompt.sh"},
            proj / ".cursor" / "hooks.json": {"preToolUse": "cursor-pretool.sh", "beforeSubmitPrompt": "cursor-prompt.sh"},
            proj / ".agents" / "hooks.json": {"PreToolUse": "agy-pretool.sh"},
        }
        guard_events = {"PreToolUse", "UserPromptSubmit", "preToolUse", "beforeSubmitPrompt"}
        for cfg_path, want in expect.items():
            assert cfg_path.is_file(), cfg_path
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            hooks = cfg.get("hooks", {})
            for ev, script in want.items():
                blob = json.dumps(hooks.get(ev, []))
                assert script in blob, (cfg_path, ev, blob)
            for ev, groups in hooks.items():
                blob = json.dumps(groups)
                if "guard" in blob or any(s in blob for s in ("pretool.sh", "prompt.sh")):
                    assert ev in guard_events, (cfg_path, ev)
        assert (proj / ".opencode" / "plugins" / "dev-system-guard.js").exists()
        assert (proj / ".pi" / "extensions" / "dev-system-guard.ts").exists()
        oc = (HOOKS_DIR / "opencode-guard.js").read_text(encoding="utf-8")
        pi = (HOOKS_DIR / "pi-guard.ts").read_text(encoding="utf-8")
        assert '"--host", "opencode", "--event", "PreToolUse"' in oc
        assert '"--host", "pi", "--event", "PreToolUse"' in pi


def main():
    tests = [
        test_observe_vs_block,
        test_dangerous_commands,
        test_prompt_secrets,
        test_secret_file_rw,
        test_key_files,
        test_host_formats,
        test_config_mode_from_project,
        test_parse_failure_fail_open,
        test_normalize_cursor_and_codex,
        test_all_hosts_events_modes_schema,
        test_hook_event_name_from_stdin_when_no_event_arg,
        test_hidden_hint_observe_has_event_name,
        test_install_registers_expected_events,
    ]
    failed = 0
    for t in tests:
        try:
            t()
            print("PASS", t.__name__)
        except Exception as e:
            failed += 1
            print("FAIL", t.__name__, e)
    if failed:
        print("FAILED", failed)
        return 1
    print("ALL_GUARD_TESTS_PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
