#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""system-v30：系统化交接防坑（P0–P2）测试。只用标准库。"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
RUNNER = SCRIPTS / "runner.py"
sys.path.insert(0, str(SCRIPTS))
import handoff_checks as hc  # noqa: E402


def run(args, check=False):
    return subprocess.run(
        [sys.executable, *args],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )


def tick_wrap(name):
    t = chr(96)
    return t + name + t


def make_project(tmp, stage="after-clarify", approvals=None, handoff_text=None, seq=1):
    proj = Path(tmp)
    d = proj / ".dev" / "changes" / "2026-12-17-demo"
    (d / "handoff").mkdir(parents=True, exist_ok=True)
    (proj / ".dev" / ".runtime").mkdir(parents=True, exist_ok=True)
    if approvals is None:
        approvals = ["需求确认"]
    lines = [
        "change: demo",
        "phase: 规格",
        "status: 进行中",
        "next: 起草规格",
        "approvals:",
    ]
    for a in approvals:
        lines += ["  - what: %s" % a, "    by: 用户"]
    lines += [
        "handoff:",
        "  status: ready",
        "  to: manager",
        "  file: handoff/to-manager.md",
        "  seq: %d" % seq,
        "  stage: %s" % stage,
    ]
    (d / "state.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if handoff_text is None:
        handoff_text = "# 交接包\n"
    (d / "handoff" / "to-manager.md").write_text(handoff_text, encoding="utf-8")
    (d / "proposal.md").write_text("p\n", encoding="utf-8")
    (d / "progress.md").write_text("progress\n", encoding="utf-8")
    (d / "context.md").write_text("context\n", encoding="utf-8")
    (proj / ".dev" / ".runtime" / "current-change").write_text(
        "2026-12-17-demo\n", encoding="utf-8"
    )
    return proj, d


def filled_handoff(extra_required=None, with_git=None, bloated=False):
    t = chr(96)
    lines = [
        "---",
        "change: demo",
        "stage: after-clarify",
        "from: 澄清会话",
        "to: 管理会话",
        "written_at: 2026-12-17 18:00 北京时间",
        "---",
        "",
        "# 交接包：交给管理会话",
        "",
        "## 必读（按顺序）",
        "1. " + t + "state.yaml" + t,
        "2. " + t + "proposal.md" + t,
        "3. " + t + "specs/" + t + "（如有）",
        "4. " + t + "design.md" + t + "（如有）",
        "5. " + t + "tasks.md" + t + "（如有；after-clarify 时通常还没有）",
        "6. " + t + "progress.md" + t,
        "7. " + t + "context.md" + t,
    ]
    if extra_required:
        lines.append("8. " + t + extra_required + t)
    lines += [
        "",
        "## 在途工作",
        "- 已派出、尚未收回汇报的子代理：无",
        "- 未合入的任务分支与 worktree：无",
        "",
        "## 交接时 git 快照",
    ]
    if with_git:
        lines += [
            "branch: %s" % with_git.get("branch", "main"),
            "head: %s" % with_git.get("head", "abc"),
            "dirty: %s" % ("true" if with_git.get("dirty") else "false"),
            "worktrees:",
            "  - （无额外 worktree）",
        ]
    else:
        lines += [
            "branch: main",
            "head: deadbeef",
            "dirty: false",
            "worktrees:",
            "  - （无额外 worktree）",
        ]
    lines += [
        "",
        "## 下一步",
        "- 分派 dev-planner 起草规格",
        "",
        "## 启动语（半自动降级时给用户）",
        "新开一个会话，输入：继续 demo 的管理",
    ]
    if bloated:
        lines += ["padding %d" % i for i in range(160)]
    return "\n".join(lines) + "\n"


class PlaceholderAndReadsTest(unittest.TestCase):
    def test_reject_placeholders(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = filled_handoff().replace("demo", "<变更名>", 1)
            # ensure placeholder in body
            text = text + "\nTODO 还没写\n待填写\n"
            proj, d = make_project(tmp, handoff_text=text)
            p = run([str(RUNNER), "validate-handoff", "--project", str(proj), "--json"])
            self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
            data = json.loads(p.stdout)
            self.assertFalse(data["ok"])
            joined = " ".join(data["errors"])
            self.assertTrue(
                "占位符" in joined or "TODO" in joined or "待填写" in joined, joined
            )

    def test_required_reads_respect_optional(self):
        with tempfile.TemporaryDirectory() as tmp:
            # missing design.md/tasks.md/specs is ok for after-clarify (如有)
            proj, d = make_project(tmp, handoff_text=filled_handoff())
            p = run([str(RUNNER), "validate-handoff", "--project", str(proj)])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_required_reads_hard_error_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = filled_handoff(extra_required="missing-must.md")
            proj, d = make_project(tmp, handoff_text=text)
            p = run([str(RUNNER), "validate-handoff", "--project", str(proj), "--json"])
            self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
            self.assertIn("missing-must.md", p.stdout)

    def test_legacy_minimal_handoff_still_passes(self):
        """既有极简交接包无「必读」小节，不应被路径检查误杀。"""
        with tempfile.TemporaryDirectory() as tmp:
            proj, d = make_project(tmp, handoff_text="# 交接包\n")
            p = run([str(RUNNER), "validate-handoff", "--project", str(proj)])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


class SeqAndSizeTest(unittest.TestCase):
    def test_seq_must_exceed_archived(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, d = make_project(tmp, handoff_text=filled_handoff(), seq=2)
            (d / "handoff" / "to-manager-2.md").write_text("old\n", encoding="utf-8")
            p = run([str(RUNNER), "validate-handoff", "--project", str(proj), "--json"])
            self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
            self.assertIn("seq", p.stdout)

    def test_seq_ok_when_greater(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, d = make_project(tmp, handoff_text=filled_handoff(), seq=3)
            (d / "handoff" / "to-manager-1.md").write_text("old\n", encoding="utf-8")
            (d / "handoff" / "to-manager-2.md").write_text("old2\n", encoding="utf-8")
            p = run([str(RUNNER), "validate-handoff", "--project", str(proj)])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_bloat_warning_nonblocking(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, d = make_project(tmp, handoff_text=filled_handoff(bloated=True))
            p = run([str(RUNNER), "validate-handoff", "--project", str(proj), "--json"])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            data = json.loads(p.stdout)
            self.assertTrue(data["ok"])
            self.assertTrue(
                any("150" in w for w in data.get("warnings") or []),
                data.get("warnings"),
            )


class GitSnapshotTest(unittest.TestCase):
    def _git_proj(self, tmp):
        proj = Path(tmp) / "repo"
        proj.mkdir()
        subprocess.check_call(["git", "init"], cwd=str(proj), stdout=subprocess.DEVNULL)
        subprocess.check_call(
            ["git", "config", "user.email", "t@example.com"], cwd=str(proj)
        )
        subprocess.check_call(
            ["git", "config", "user.name", "t"], cwd=str(proj)
        )
        (proj / "f.txt").write_text("x\n", encoding="utf-8")
        subprocess.check_call(["git", "add", "f.txt"], cwd=str(proj))
        subprocess.check_call(
            ["git", "commit", "-m", "init"],
            cwd=str(proj),
            stdout=subprocess.DEVNULL,
        )
        # rename branch to main if needed
        subprocess.call(
            ["git", "branch", "-M", "main"],
            cwd=str(proj),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        head = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=str(proj), text=True
        ).strip()
        branch = subprocess.check_output(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=str(proj), text=True
        ).strip()
        return proj, branch, head

    def test_git_snapshot_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, branch, head = self._git_proj(tmp)
            # need .dev so find_project works from proj
            (proj / ".dev").mkdir()
            p = run([str(RUNNER), "git-snapshot", "--project", str(proj), "--json"])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            data = json.loads(p.stdout)
            self.assertIsNotNone(data["snapshot"])
            self.assertEqual(data["snapshot"]["branch"], branch)
            self.assertTrue(head.startswith(data["snapshot"]["head"]) or data["snapshot"]["head"].startswith(head[:4]))

    def test_validate_warns_on_git_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, branch, head = self._git_proj(tmp)
            text = filled_handoff(with_git={"branch": "other-branch", "head": "0000000", "dirty": False})
            # plant change under this git repo
            d = proj / ".dev" / "changes" / "2026-12-17-demo"
            (d / "handoff").mkdir(parents=True)
            (proj / ".dev" / ".runtime").mkdir(parents=True, exist_ok=True)
            (d / "state.yaml").write_text(
                "change: demo\nphase: 规格\nstatus: 进行中\n"
                "approvals:\n  - what: 需求确认\n    by: 用户\n"
                "handoff:\n  status: ready\n  stage: after-clarify\n"
                "  file: handoff/to-manager.md\n  seq: 1\n",
                encoding="utf-8",
            )
            (d / "handoff" / "to-manager.md").write_text(text, encoding="utf-8")
            (d / "proposal.md").write_text("p\n", encoding="utf-8")
            (d / "progress.md").write_text("p\n", encoding="utf-8")
            (d / "context.md").write_text("c\n", encoding="utf-8")
            (proj / ".dev" / ".runtime" / "current-change").write_text(
                "2026-12-17-demo\n", encoding="utf-8"
            )
            p = run([str(RUNNER), "validate-handoff", "--project", str(proj), "--json"])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            data = json.loads(p.stdout)
            warns = " ".join(data.get("warnings") or [])
            self.assertTrue("分支" in warns or "HEAD" in warns, warns)

    
    def test_validate_clean_when_git_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, branch, head = self._git_proj(tmp)
            d = proj / ".dev" / "changes" / "2026-12-17-demo"
            (d / "handoff").mkdir(parents=True)
            (proj / ".dev" / ".runtime").mkdir(parents=True, exist_ok=True)
            (d / "state.yaml").write_text(
                "change: demo\nphase: 规格\nstatus: 进行中\n"
                "approvals:\n  - what: 需求确认\n    by: 用户\n"
                "handoff:\n  status: ready\n  stage: after-clarify\n"
                "  file: handoff/to-manager.md\n  seq: 1\n",
                encoding="utf-8",
            )
            for name in ("proposal.md", "progress.md", "context.md"):
                (d / name).write_text("x\n", encoding="utf-8")
            (proj / ".dev" / ".runtime" / "current-change").write_text(
                "2026-12-17-demo\n", encoding="utf-8"
            )
            snap = hc.collect_git_snapshot(proj)
            text = filled_handoff(
                with_git={
                    "branch": snap["branch"],
                    "head": snap["head"],
                    "dirty": bool(snap.get("dirty")),
                }
            )
            # omit worktrees list to avoid comparing placeholder vs live main worktree
            text = text.replace("worktrees:\n  - （无额外 worktree）\n", "worktrees:\n")
            (d / "handoff" / "to-manager.md").write_text(text, encoding="utf-8")
            p = run([str(RUNNER), "validate-handoff", "--project", str(proj), "--json"])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            data = json.loads(p.stdout)
            warns = data.get("warnings") or []
            self.assertFalse(any("不一致" in w for w in warns), warns)


class ArchiveHandoffTest(unittest.TestCase):
    def test_archive_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, d = make_project(tmp, handoff_text="# old handoff\n", seq=1)
            p = run([str(RUNNER), "archive-handoff", "--project", str(proj), "--json"])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            data = json.loads(p.stdout)
            self.assertTrue(data["ok"])
            self.assertTrue((d / "handoff" / "to-manager-1.md").is_file())
            self.assertFalse((d / "handoff" / "to-manager.md").exists())
            st = (d / "state.yaml").read_text(encoding="utf-8")
            self.assertIn("seq: 2", st)


class DocsAndFrontmatterTest(unittest.TestCase):
    CMDS = ("dev-continue", "dev-clarify", "dev-handoff")

    def test_command_frontmatter_intact(self):
        expected = {
            "dev-continue": "接着上次没做完的变更",
            "dev-clarify": "需求不清、有多种方案、需要讨论设计",
            "dev-handoff": "把工作交给另一个会话、工具或同事",
        }
        for name in self.CMDS:
            path = ROOT / "commands" / ("%s.md" % name)
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\n"), name)
            self.assertIn("description: %s" % expected[name], text.splitlines()[1], name)
            # preamble markers
            self.assertIn("# /%s" % name, text)
            self.assertIn("调用技能：%s" % name.replace("dev-", "dev-") if False else "调用技能：%s" % name, text)

    def test_dev_continue_takeover_receipt(self):
        skill = (ROOT / "skills/dev-continue/SKILL.md").read_text(encoding="utf-8")
        cmd = (ROOT / "commands/dev-continue.md").read_text(encoding="utf-8")
        for label, text in (("skill", skill), ("cmd", cmd)):
            self.assertIn("接手回执", text, label)
            self.assertIn("无条件", text, label)
            self.assertIn("validate-handoff", text, label)
            self.assertIn("accepted", text, label)
            self.assertNotIn("且用户要进入或继续执行管理", text, label)

    def test_template_has_inflight_and_git(self):
        text = (ROOT / "templates/handoff-to-manager.md").read_text(encoding="utf-8")
        self.assertIn("## 在途工作", text)
        self.assertIn("## 交接时 git 快照", text)
        self.assertIn("context.md", text)

    def test_version_files(self):
        self.assertEqual((ROOT / "VERSION").read_text(encoding="utf-8").strip(), "system-v31")
        self.assertTrue((ROOT / "DISCUSSION-v31.md").is_file())
        self.assertTrue((ROOT / "DISCUSSION-v30.md").is_file())
        self.assertTrue((ROOT / "v31-overview.html").is_file())
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertTrue(readme.startswith("# system-v31"))


class UnitHelpersTest(unittest.TestCase):
    def test_find_placeholders_unit(self):
        self.assertEqual(hc.find_placeholders("# ok\n"), [])
        hits = hc.find_placeholders("继续 <变更名> 的管理\nTODO\n待填写\nTBD\n")
        self.assertTrue(any("变更名" in h for h in hits))
        self.assertTrue(any("TODO" in h for h in hits))
        self.assertTrue(any("待填写" in h for h in hits))
        self.assertTrue(any("TBD" in h for h in hits))


if __name__ == "__main__":
    unittest.main()
