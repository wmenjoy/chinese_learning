#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "runner.py"
AGENTS = ROOT / "external_agents.py"


def run(args, check=True):
    p = subprocess.run([sys.executable, *args], capture_output=True, text=True)
    if check and p.returncode not in (0, 3, 4):
        raise AssertionError("cmd %s -> %s\n%s\n%s" % (args, p.returncode, p.stdout, p.stderr))
    return p


def make_change(tmp, with_tasks=True, with_approvals=True):
    d = Path(tmp) / ".dev" / "changes" / "2026-12-17-demo"
    (d / "handoff").mkdir(parents=True)
    (Path(tmp) / ".dev" / ".runtime").mkdir(parents=True, exist_ok=True)
    approvals = """
approvals:
  - what: 需求与设计
    by: 用户
  - what: 计划
    by: 用户
""" if with_approvals else "approvals: []\n"
    (d / "state.yaml").write_text(
        "change: demo\nphase: 已确认\nstatus: 进行中\nnext: 实现\n"
        + approvals
        + "handoff:\n  status: ready\n  to: manager\n  file: handoff/to-manager.md\n  seq: 1\n",
        encoding="utf-8",
    )
    (d / "handoff" / "to-manager.md").write_text("# handoff\n", encoding="utf-8")
    (d / "proposal.md").write_text("p\n", encoding="utf-8")
    (d / "design.md").write_text("d\n", encoding="utf-8")
    if with_tasks:
        (d / "tasks.md").write_text("t\n", encoding="utf-8")
    (Path(tmp) / ".dev" / ".runtime" / "current-change").write_text("2026-12-17-demo\n", encoding="utf-8")
    return d


def test_validate_ok():
    with tempfile.TemporaryDirectory() as tmp:
        make_change(tmp)
        p = run([str(RUNNER), "validate-handoff", "--project", tmp])
        assert p.returncode == 0, p.stdout + p.stderr
        assert "通过" in p.stdout


def test_validate_missing_tasks():
    with tempfile.TemporaryDirectory() as tmp:
        make_change(tmp, with_tasks=False)
        p = run([str(RUNNER), "validate-handoff", "--project", tmp], check=False)
        assert p.returncode == 3
        assert "tasks.md" in p.stdout


def test_run_dry_run():
    with tempfile.TemporaryDirectory() as tmp:
        make_change(tmp)
        p = run([str(RUNNER), "run", "--dry-run", "--tool", "claude", "--project", tmp])
        assert p.returncode == 0
        assert "继续 demo 的执行管理" in p.stdout


def test_family_check():
    with tempfile.TemporaryDirectory() as home:
        run([str(AGENTS), "set-role", "--home", home, "--role", "蓝方", "--tool", "claude", "--model", "sonnet"])
        run([str(AGENTS), "set-role", "--home", home, "--role", "红方", "--tool", "codex", "--model", "gpt"])
        p = run([str(AGENTS), "family-check", "--home", home, "--role-a", "蓝方", "--role-b", "红方"])
        assert p.returncode == 0
        run([str(AGENTS), "set-role", "--home", home, "--role", "红方", "--tool", "claude", "--model", "opus"])
        p = run([str(AGENTS), "family-check", "--home", home, "--role-a", "蓝方", "--role-b", "红方"], check=False)
        assert p.returncode == 4


def main():
    test_validate_ok()
    test_validate_missing_tasks()
    test_run_dry_run()
    test_family_check()
    print("ALL_TESTS_PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
