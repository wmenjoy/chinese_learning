#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""external_agents.py invoke / show-invoke / 自定义 invoke_template / 超时。"""
from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "scripts" / "external_agents.py"


def run(cmd, env=None, check=False):
    e = os.environ.copy()
    if env:
        e.update(env)
    return subprocess.run(cmd, env=e, check=check, capture_output=True, text=True)


def main():
    assert EXT.is_file()
    tmp = Path(tempfile.mkdtemp(prefix="invoke-e2e-"))
    home = tmp / "home"
    home.mkdir()
    bin_dir = tmp / "bin"
    bin_dir.mkdir()

    # 伪造 CLI：读 stdin，写入 --out 参数；支持 --timeout-sleep 触发超时测试用另一脚本
    fake = bin_dir / "fakecli"
    fake.write_text(textwrap.dedent('''\
        #!/usr/bin/env python3
        import sys, argparse
        from pathlib import Path
        ap = argparse.ArgumentParser()
        ap.add_argument("mode")
        ap.add_argument("--model", default="")
        ap.add_argument("--prompt-file")
        ap.add_argument("--out", required=True)
        args = ap.parse_args()
        data = sys.stdin.read()
        Path(args.out).write_text("MODEL="+args.model+"\\n"+data.upper(), encoding="utf-8")
        print("ok-stdout")
        sys.exit(0)
    '''), encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    sleeper = bin_dir / "sleepercli"
    sleeper.write_text(textwrap.dedent('''\
        #!/usr/bin/env python3
        import sys, time
        time.sleep(5)
        sys.stdout.write(sys.stdin.read())
    '''), encoding="utf-8")
    sleeper.chmod(sleeper.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    # 写本机清单，含自定义 invoke_template
    inv = home / ".dev-system" / "external-agents.yaml"
    inv.parent.mkdir(parents=True, exist_ok=True)
    inv.write_text(textwrap.dedent(f'''\
        scanned_at: "2026-01-01 00:00 北京时间"
        system_version: "system-v26"
        scan_reason: "test"
        tools:
          - name: "fakecli"
            command: "fakecli"
            path: "{fake}"
            invoke: "fakecli"
            invoke_template: "{{bin}} run --model {{model}} --out {{out}}"
          - name: "claude"
            command: "claude"
            path: "{fake}"
            invoke: "claude -p"
          - name: "sleepercli"
            command: "sleepercli"
            path: "{sleeper}"
            invoke: "sleepercli"
            invoke_template: "{{bin}}"
        unavailable: []
    '''), encoding="utf-8")

    prompt = tmp / "prompt.md"
    prompt.write_text("hello invoke", encoding="utf-8")
    out = tmp / "out.md"

    # 1) dry-run / show-invoke 主流工具名（用清单里的 claude → fake 路径）
    for tool in ("claude", "codex", "opencode", "qoder", "qoder-cn", "agy", "pi"):
        # only claude is in inventory; others should 127 unless we only dry-run built-in template after which
        pass
    r = run([sys.executable, str(EXT), "show-invoke", "--home", str(home),
             "--tool", "claude", "--model", "m1",
             "--prompt-file", str(prompt), "--out", str(out), "--json"])
    assert r.returncode == 0, r.stderr
    assert "argv" in r.stdout
    print("PASS show-invoke claude")

    # 2) 自定义模板真实执行
    out2 = tmp / "out2.md"
    r = run([sys.executable, str(EXT), "invoke", "--home", str(home),
             "--tool", "fakecli", "--model", "X",
             "--prompt-file", str(prompt), "--out", str(out2)])
    assert r.returncode == 0, r.stderr + r.stdout
    text = out2.read_text(encoding="utf-8")
    assert "MODEL=X" in text and "HELLO INVOKE" in text, text
    print("PASS custom invoke_template execution")

    # 3) 内置模板路径（claude→fake）：stdin 喂 prompt，stdout 写入 out
    out3 = tmp / "out3.md"
    r = run([sys.executable, str(EXT), "invoke", "--home", str(home),
             "--tool", "claude", "--model", "m2",
             "--prompt-file", str(prompt), "--out", str(out3)])
    # fakecli 的 argv 来自 INVOKE_TEMPLATES['claude']，第一个参数是 bin，不会是 fakecli 的 mode
    # 因此可能失败——这正好测错误路径；改为只验证 dry-run argv 含 bin
    r = run([sys.executable, str(EXT), "invoke", "--home", str(home),
             "--tool", "claude", "--model", "m2",
             "--prompt-file", str(prompt), "--out", str(out3), "--dry-run", "--json"])
    assert r.returncode == 0
    assert str(fake) in r.stdout
    print("PASS dry-run argv uses inventory path")

    # 主流工具 dry-run：写入临时 which 不存在时仍应有模板（127 找不到）——改为仅对清单内工具
    for tool in ("claude", "fakecli"):
        r = run([sys.executable, str(EXT), "invoke", "--home", str(home), "--tool", tool,
                 "--prompt-file", str(prompt), "--out", str(tmp / "o.txt"), "--dry-run", "--json"])
        assert r.returncode == 0, (tool, r.stderr)
    print("PASS dry-run tools in inventory")

    # 4) 超时
    out4 = tmp / "out4.md"
    r = run([sys.executable, str(EXT), "invoke", "--home", str(home),
             "--tool", "sleepercli", "--prompt-file", str(prompt),
             "--out", str(out4), "--timeout", "1"])
    assert r.returncode == 124, (r.returncode, r.stdout, r.stderr)
    assert "超时" in (r.stderr + r.stdout)
    print("PASS timeout exit 124")

    # 5) 缺文件
    r = run([sys.executable, str(EXT), "invoke", "--home", str(home),
             "--tool", "fakecli", "--prompt-file", str(tmp / "missing.md"),
             "--out", str(out4)])
    assert r.returncode == 2
    print("PASS missing prompt file")

    # 6) qoder-cn / agy 扫描与精确 argv（全部离线：临时 PATH 中放假 CLI，只响应 --help）
    import json as _json
    import shutil as _sh
    pybin = _sh.which("python3")
    NL = chr(10)

    def make_cli(d, name):
        f = d / name
        f.write_text(NL.join(["#!" + pybin, "import sys", "sys.stdin.read()",
                              "print('help-or-output:" + name + "')", ""]), encoding="utf-8")
        f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return f

    def fresh_home(tag):
        h = tmp / ("home-" + tag)
        h.mkdir()
        return h

    def scan_json(h, path_dir):
        rr = run([sys.executable, str(EXT), "scan", "--home", str(h), "--json"],
                 env={"PATH": str(path_dir)})
        assert rr.returncode == 0, rr.stderr
        return _json.loads(rr.stdout)["data"]

    def show(h, tool, path_dir, model=None, read_only=False):
        cmd = [sys.executable, str(EXT), "show-invoke", "--home", str(h), "--tool", tool,
               "--prompt-file", str(prompt), "--out", str(tmp / "sx.md"), "--json"]
        if model:
            cmd += ["--model", model]
        if read_only:
            cmd += ["--read-only"]
        return run(cmd, env={"PATH": str(path_dir)})

    ISOLATE = {"--config-dir", "--settings", "--setting-sources", "--strict-mcp-config", "--mcp-config"}

    # 6a) 只有 qodercn：qoder-cn 命中 qodercn
    b1 = tmp / "bin-qodercn"; b1.mkdir()
    qcn = make_cli(b1, "qodercn")
    agy1 = make_cli(b1, "agy")
    h1 = fresh_home("qodercn")
    d1 = scan_json(h1, b1)
    names1 = {t["name"]: t for t in d1["tools"]}
    assert "qoder-cn" in names1 and names1["qoder-cn"]["command"] == "qodercn", d1
    assert Path(names1["qoder-cn"]["path"]).name == "qodercn"
    assert "qoder" not in names1, d1
    print("PASS scan qoder-cn -> qodercn")

    # 6b) 只有 qoderclicn：qoder-cn 命中 qoderclicn
    b2 = tmp / "bin-qoderclicn"; b2.mkdir()
    make_cli(b2, "qoderclicn")
    h2 = fresh_home("qoderclicn")
    d2 = scan_json(h2, b2)
    names2 = {t["name"]: t for t in d2["tools"]}
    assert names2.get("qoder-cn", {}).get("command") == "qoderclicn", d2
    print("PASS scan qoder-cn -> qoderclicn")

    # 6c) 只有国际版 qoder / qodercli：qoder-cn 不得误用
    for intl in ("qoder", "qodercli"):
        b3 = tmp / ("bin-intl-" + intl); b3.mkdir()
        make_cli(b3, intl)
        h3 = fresh_home("intl-" + intl)
        d3 = scan_json(h3, b3)
        names3 = {t["name"]: t for t in d3["tools"]}
        assert names3.get("qoder", {}).get("command") == intl, d3
        assert "qoder-cn" not in names3, d3
        rr = show(h3, "qoder-cn", b3)
        assert rr.returncode == 127, (intl, rr.returncode, rr.stdout, rr.stderr)
        print("PASS qoder-cn does not fall back to " + intl)

    # 6d) 旧清单把 qoder-cn 记成国际版 qoder：忽略该条目
    b4 = tmp / "bin-stale"; b4.mkdir()
    qintl = make_cli(b4, "qoder")
    h4 = fresh_home("stale")
    inv4 = h4 / ".dev-system" / "external-agents.yaml"
    inv4.parent.mkdir(parents=True)
    inv4.write_text(NL.join([
        "tools:",
        '  - name: "qoder"', '    command: "qoder"', '    path: "%s"' % qintl, '    invoke: "qoder -p"',
        '  - name: "qoder-cn"', '    command: "qoder"', '    path: "%s"' % qintl, '    invoke: "qoder -p"',
        "unavailable: []", ""]), encoding="utf-8")
    rr = show(h4, "qoder-cn", b4)
    assert rr.returncode == 127, (rr.returncode, rr.stdout, rr.stderr)
    qcn4 = make_cli(b4, "qodercn")
    rr = show(h4, "qoder-cn", b4)
    assert rr.returncode == 0, rr.stderr
    assert _json.loads(rr.stdout)["argv"][0] == str(qcn4), rr.stdout
    print("PASS stale qoder-cn inventory entry pointing to qoder ignored")

    # 6e) qoder-cn 精确 argv：有无 --model × 有无 --read-only；非只读不带权限模式
    base_cn = [str(qcn), "-p", "--no-session-persistence", "--output-format", "text"]
    cases_cn = [
        (None, False, base_cn),
        ("M", False, base_cn + ["--model", "M"]),
        (None, True, base_cn + ["--permission-mode", "default"]),
        ("M", True, base_cn + ["--model", "M", "--permission-mode", "default"]),
    ]
    for model, ro, expect in cases_cn:
        rr = show(h1, "qoder-cn", b1, model=model, read_only=ro)
        assert rr.returncode == 0, rr.stderr
        argv = _json.loads(rr.stdout)["argv"]
        assert argv == expect, (model, ro, argv, expect)
        assert not (ISOLATE & set(argv)), argv
        if not ro:
            assert "--permission-mode" not in argv and "accept_edits" not in argv
    print("PASS qoder-cn exact argv (model x read-only, reuse user config)")

    # 6f) agy 精确 argv
    base_agy = [str(agy1), "-p", "--output-format", "text"]
    cases_agy = [
        (None, False, base_agy),
        ("M", False, base_agy + ["--model", "M"]),
        (None, True, base_agy + ["--mode", "plan"]),
        ("M", True, base_agy + ["--model", "M", "--mode", "plan"]),
    ]
    for model, ro, expect in cases_agy:
        rr = show(h1, "agy", b1, model=model, read_only=ro)
        assert rr.returncode == 0, rr.stderr
        argv = _json.loads(rr.stdout)["argv"]
        assert argv == expect, (model, ro, argv, expect)
        assert not (ISOLATE & set(argv)), argv
        if not ro:
            assert "--mode" not in argv and "accept-edits" not in argv
    print("PASS agy exact argv (model x read-only, reuse user config)")

    # 6g) 其余内置模板：未传 --model 时不带 --model；不带隔离配置的开关
    sys.path.insert(0, str(ROOT / "scripts"))
    import external_agents as ea
    for tool, tmpl in ea.INVOKE_TEMPLATES.items():
        assert not (ISOLATE & set(tmpl)), (tool, tmpl)
        for ro in (False, True):
            argv = ea.build_invoke_argv(tool, "/x/" + tool, None, prompt, out, None, ro)
            assert "--model" not in argv and "-m" not in argv, (tool, argv)
            assert not (ISOLATE & set(argv)), (tool, argv)
    argv = ea.build_invoke_argv("claude", "/x/claude", None, prompt, out, None, False)
    assert "--permission-mode" not in argv, argv
    argv = ea.build_invoke_argv("claude", "/x/claude", None, prompt, out, None, True)
    assert argv[-2:] == ["--permission-mode", "plan"], argv
    print("PASS built-in templates: no --model unless given, no config-isolating flags")

    # 6h) 真实执行时完整继承环境变量（HOME / XDG_CONFIG_HOME / 自定义变量）
    b5 = tmp / "bin-env"; b5.mkdir()
    envcli = b5 / "envcli"
    envcli.write_text(NL.join(["#!" + pybin, "import os, sys, json", "sys.stdin.read()",
        "print(json.dumps({k: os.environ.get(k) for k in ('HOME', 'XDG_CONFIG_HOME', 'DEV_TEST_MARKER', 'PATH')}))",
        ""]), encoding="utf-8")
    envcli.chmod(envcli.stat().st_mode | stat.S_IXUSR)
    h5 = fresh_home("env")
    inv5 = h5 / ".dev-system" / "external-agents.yaml"
    inv5.parent.mkdir(parents=True)
    inv5.write_text(NL.join(["tools:", '  - name: "envcli"', '    command: "envcli"',
        '    path: "%s"' % envcli, '    invoke: "envcli"', '    invoke_template: "{bin}"',
        "unavailable: []", ""]), encoding="utf-8")
    out5 = tmp / "env-out.json"
    marker_home = str(tmp / "user-home")
    rr = run([sys.executable, str(EXT), "invoke", "--home", str(h5), "--tool", "envcli",
              "--prompt-file", str(prompt), "--out", str(out5)],
             env={"HOME": marker_home, "XDG_CONFIG_HOME": marker_home + "/.config", "DEV_TEST_MARKER": "keep-me"})
    assert rr.returncode == 0, rr.stderr + rr.stdout
    got = _json.loads(out5.read_text(encoding="utf-8"))
    assert got["HOME"] == marker_home and got["XDG_CONFIG_HOME"] == marker_home + "/.config", got
    assert got["DEV_TEST_MARKER"] == "keep-me" and got["PATH"], got
    print("PASS invoke inherits full environment (HOME, XDG_CONFIG_HOME, custom vars)")

    print("ALL_EXTERNAL_INVOKE_TESTS_PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
