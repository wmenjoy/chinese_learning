#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gates.py：覆盖率解析、范围、事件、指纹、隐藏测试脱敏、status、prune。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GATES = ROOT / "scripts" / "gates.py"
sys.path.insert(0, str(ROOT / "scripts"))
import gates as G  # noqa: E402


def run(args, cwd=None, env=None):
    e = os.environ.copy()
    if env:
        e.update(env)
    return subprocess.run(
        [sys.executable, str(GATES)] + args,
        cwd=cwd, env=e, capture_output=True, text=True,
    )


def git_init(repo: Path):
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True, capture_output=True)


def write(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_parsers():
    go = "mode: set\npkg/a.go:10.1,12.2 2 1\npkg/a.go:13.1,13.8 1 0\n"
    m = G.parse_go_coverprofile(go)
    assert m["pkg/a.go"][10] == 1
    assert m["pkg/a.go"][13] == 0

    lcov = "TN:\nSF:src/app.ts\nDA:5,2\nDA:6,0\nend_of_record\n"
    m = G.parse_lcov(lcov)
    assert m["src/app.ts"][5] == 2
    assert m["src/app.ts"][6] == 0

    cob = """<?xml version="1.0"?>
<coverage>
  <packages>
    <package name="demo">
      <classes>
        <class filename="demo/x.py" name="x">
          <lines>
            <line number="3" hits="1"/>
            <line number="4" hits="0"/>
          </lines>
        </class>
      </classes>
    </package>
  </packages>
</coverage>
"""
    m = G.parse_cobertura(cob)
    assert any(4 in lines and lines[4] == 0 for lines in m.values())
    tmp = Path(tempfile.mkdtemp())
    gp = tmp / "c.out"
    gp.write_text(go, encoding="utf-8")
    assert G.detect_coverage_format(gp) == "go"
    lp = tmp / "lcov.info"
    lp.write_text(lcov, encoding="utf-8")
    assert G.detect_coverage_format(lp) == "lcov"
    cp = tmp / "coverage.xml"
    cp.write_text(cob, encoding="utf-8")
    assert G.detect_coverage_format(cp) == "cobertura"
    print("parsers ok")


def test_coverage_intersection_and_exclude():
    changed = {"pkg/a.go": {10, 11, 13}, "pkg/a_test.go": {1, 2}, "vendor/x.go": {1}}
    cov = {"pkg/a.go": {10: 1, 11: 0, 13: 1}}
    r = G.compute_changed_line_coverage(
        changed, cov, Path("/tmp"),
        exclude_patterns=list(G.DEFAULT_EXCLUDE),
        threshold=0.8,
    )
    assert r["total"] == 3
    assert r["covered"] == 2
    assert r["status"] == G.STATUS_FAIL
    r3 = G.compute_changed_line_coverage(
        {"vendor/x.go": {1}}, {}, Path("/tmp"),
        exclude_patterns=list(G.DEFAULT_EXCLUDE), threshold=0.8,
    )
    assert r3["status"] == G.STATUS_NA
    print("coverage intersection ok")


def test_scope_and_status_flow():
    tmp = Path(tempfile.mkdtemp(prefix="gates-e2e-"))
    repo = tmp / "repo"
    repo.mkdir()
    git_init(repo)
    write(repo / "main.go", "package main\nfunc main() {}\n")
    write(repo / ".gitignore", ".dev/.runtime/\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    ch = repo / ".dev" / "changes" / "2026-12-17-demo"
    write(ch / "state.yaml", "change: demo\nlevel: 中等\nphase: 验证\nstatus: 进行中\n")
    write(ch / "tasks.md", "# 任务\n- [ ] 1.1 改主文件；依赖：无；文件：main.go；验证：go test\n")
    write(repo / ".dev" / "config.yaml", """version: 1
quality_gates:
  commands:
    build: "true"
    lint: "true"
    test: "true"
  coverage:
    enabled: false
  scope:
    enabled: true
  hidden_tests:
    enabled: false
observability:
  events: on
""")
    write(repo / "main.go", "package main\nfunc main() { println(1) }\n")
    write(repo / "extra.go", "package main\n")
    r = run(["scope", "--change", "2026-12-17-demo", "--json"], cwd=repo)
    assert r.returncode in (0, 1), r.stderr
    data = json.loads(r.stdout)
    assert "extra.go" in data["unplanned_files"]
    assert data["status"] == G.STATUS_WARN

    r = run(["event", "--change", "2026-12-17-demo", "--phase", "验证", "--event", "enter", "--force"], cwd=repo)
    assert r.returncode == 0, r.stderr + r.stdout
    time.sleep(0.05)
    r = run(["event", "--change", "2026-12-17-demo", "--phase", "验证", "--event", "exit", "--result", "pass", "--force"], cwd=repo)
    assert r.returncode == 0
    r = run(["event", "--change", "2026-12-17-demo", "--phase", "实现", "--event", "rework", "--force", "--reason", "覆盖率"], cwd=repo)
    assert r.returncode == 0

    r = run(["run", "--change", "2026-12-17-demo", "--stage", "verify", "--json"], cwd=repo)
    assert r.returncode in (0, 1, 3), r.stderr + r.stdout
    metrics = json.loads(r.stdout)
    assert (repo / ".dev" / ".runtime" / "runs" / "2026-12-17-demo" / "metrics-latest.json").is_file()

    r = run(["status", "--change", "2026-12-17-demo", "--json"], cwd=repo)
    assert r.returncode == 0, r.stderr
    st = json.loads(r.stdout)
    assert st["process"]["rework_count"] >= 1
    assert st["gates"]

    r = run(["prune", "--keep", "0", "--dry-run", "--json"], cwd=repo)
    assert r.returncode == 0
    pr = json.loads(r.stdout)
    assert pr["count"] >= 1
    print("scope/status/run/prune ok")


def test_hidden_redaction():
    tmp = Path(tempfile.mkdtemp(prefix="gates-hid-"))
    repo = tmp / "repo"
    repo.mkdir()
    git_init(repo)
    write(repo / "a.txt", "x\n")
    write(repo / ".gitignore", ".dev/.runtime/\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "i"], cwd=repo, check=True, capture_output=True)
    ch = repo / ".dev" / "changes" / "2026-12-17-h"
    write(ch / "state.yaml", "change: h\nlevel: 复杂\nphase: 验证\nstatus: 进行中\n")
    write(ch / "tasks.md", "- [ ] 1.1 x；文件：a.txt；验证：true\n")
    hid = tmp / "hidden"
    hid.mkdir()
    write(hid / "secret_test.py", "assert False  # SECRET_VALUE_SHOULD_NOT_LEAK\n")
    write(repo / ".dev" / "config.yaml", """version: 1
quality_gates:
  commands:
    test: "true"
  hidden_tests:
    enabled: true
    command: "printf 'FAIL: case-9\\nSECRET_VALUE_SHOULD_NOT_LEAK\\n'; exit 1"
""")
    r = run(["run", "--change", "2026-12-17-h", "--json"], cwd=repo, env={"DEV_HIDDEN_TESTS_DIR": str(hid)})
    data = json.loads(r.stdout)
    ht = [g for g in data["gates"] if g["id"] == "hidden_tests"][0]
    assert ht["status"] == G.STATUS_FAIL
    assert "case-9" in (ht.get("failed_ids") or [])
    blob = json.dumps(data)
    assert "SECRET_VALUE_SHOULD_NOT_LEAK" not in blob
    log = Path(ht["log"]).read_text(encoding="utf-8")
    assert "SECRET_VALUE_SHOULD_NOT_LEAK" not in log
    print("hidden redaction ok")


def test_fingerprint_stale():
    tmp = Path(tempfile.mkdtemp(prefix="gates-stale-"))
    repo = tmp / "repo"
    repo.mkdir()
    git_init(repo)
    write(repo / "a.txt", "1\n")
    write(repo / ".gitignore", ".dev/.runtime/\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "i"], cwd=repo, check=True, capture_output=True)
    ch = repo / ".dev" / "changes" / "2026-12-17-s"
    write(ch / "state.yaml", "change: s\nlevel: 中等\nphase: 验证\nstatus: 进行中\n")
    write(ch / "tasks.md", "- [ ] 1.1 x；文件：a.txt；验证：true\n")
    write(repo / ".dev" / "config.yaml", """version: 1
quality_gates:
  commands:
    test: "true"
""")
    r = run(["run", "--change", "2026-12-17-s", "--json"], cwd=repo)
    assert r.returncode in (0, 1, 3)
    write(repo / "a.txt", "2\n")
    r = run(["status", "--change", "2026-12-17-s", "--json"], cwd=repo)
    st = json.loads(r.stdout)
    assert st["evidence_stale"] is True
    assert st["overall"] == G.STATUS_STALE
    print("stale ok")


def main():
    assert GATES.is_file()
    test_parsers()
    test_coverage_intersection_and_exclude()
    test_scope_and_status_flow()
    test_hidden_redaction()
    test_fingerprint_stale()
    print("ALL_GATES_TESTS_OK")


if __name__ == "__main__":
    main()
