#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations
import json, os, stat, subprocess, sys, tempfile, textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "scripts" / "external_agents.py"
GUARD = ROOT / "scripts" / "guard.py"
DASH = ROOT / "scripts" / "dashboard.py"

def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)

def test_log_change():
    tmp = Path(tempfile.mkdtemp(prefix="invoke-log-"))
    home = tmp / "home"; home.mkdir()
    bin_dir = tmp / "bin"; bin_dir.mkdir()
    fake = bin_dir / "fakecli"
    fake.write_text(textwrap.dedent("""\
        #!/usr/bin/env python3
        import sys, argparse
        from pathlib import Path
        ap = argparse.ArgumentParser()
        ap.add_argument("mode", nargs="?")
        ap.add_argument("--model", default="")
        ap.add_argument("--out", required=True)
        args, _ = ap.parse_known_args()
        data = sys.stdin.read()
        Path(args.out).write_text("OK", encoding="utf-8")
        print("stdout")
    """), encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    inv = home / ".dev-system" / "external-agents.yaml"
    inv.parent.mkdir(parents=True)
    inv.write_text(textwrap.dedent(f"""\
        scanned_at: "x"
        system_version: "system-v27"
        tools:
          - name: "fakecli"
            command: "fakecli"
            path: "{fake}"
            invoke: "fakecli"
            invoke_template: "{{bin}} run --model {{model}} --out {{out}}"
    """), encoding="utf-8")
    proj = tmp / "proj"
    change = "2026-12-17-log"
    (proj / ".dev" / "changes" / change).mkdir(parents=True)
    prompt = tmp / "p.md"; prompt.write_text("hello secret-should-hash-only", encoding="utf-8")
    out = tmp / "o.md"
    r = run([sys.executable, str(EXT), "invoke", "--home", str(home), "--tool", "fakecli",
             "--model", "m1", "--prompt-file", str(prompt), "--out", str(out),
             "--project", str(proj), "--log-change", change, "--json"])
    assert r.returncode == 0, r.stderr + r.stdout
    log = proj / ".dev" / ".runtime" / "runs" / change / "agents.jsonl"
    assert log.is_file(), log
    obj = json.loads(log.read_text(encoding="utf-8").strip().splitlines()[-1])
    assert obj["tool"] == "fakecli"
    assert obj.get("prompt_hash")
    assert "hello secret" not in log.read_text(encoding="utf-8")
    print("log-change ok")

def test_guard_hidden_hint():
    import importlib.util
    spec = importlib.util.spec_from_file_location("guard", GUARD)
    g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
    tmp = Path(tempfile.mkdtemp(prefix="hid-"))
    hdir = tmp / "hidden"; hdir.mkdir()
    os.environ["DEV_HIDDEN_TESTS_DIR"] = str(hdir)
    findings = g.check_hidden_tests_read(str(hdir / "t.py"), "", "Read")
    assert findings and findings[0]["severity"] is False
    cfg = g.load_guard_config(tmp)
    ev = {"event": "PreToolUse", "tool": "Read", "path": str(hdir / "t.py"), "command": "", "prompt": ""}
    result = g.evaluate(ev, cfg)
    assert any(f.get("rule") == "hint-hidden-tests-read" for f in result["findings"])
    assert result["ok"] is True
    print("guard hint ok")

def test_dashboard_import_and_gates_box():
    import importlib.util
    spec = importlib.util.spec_from_file_location("dashboard", DASH)
    d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d)
    html = d.render_gates_box({"available": False})
    assert "未记录" in html
    html = d.render_gates_box({
        "available": True, "overall": "pass", "stale": False,
        "gates": [{"id": "build", "status": "pass"}],
        "process": {"event_count": 2, "rework_count": 1},
        "agents": {"count": 1, "timeouts": 0},
    })
    assert "完成门槛" in html and "通过" in html
    print("dashboard box ok")

def main():
    test_log_change()
    test_guard_hidden_hint()
    test_dashboard_import_and_gates_box()
    print("ALL_V27_EXTRAS_OK")

if __name__ == "__main__":
    main()
