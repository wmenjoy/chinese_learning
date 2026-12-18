#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""system-v27 补充的四项增强的测试：动态恢复线索、记忆体积体检、只读钩子体检。只用标准库。"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "scripts" / "install.py"
DASH = ROOT / "scripts" / "dashboard.py"
DIGEST = ROOT / "scripts" / "session_digest.py"
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")


def run(cmd, stdin=None, cwd=None, env=None, timeout=120):
    return subprocess.run(cmd, input=stdin, capture_output=True, text=True, cwd=cwd,
                          env=env or ENV, timeout=timeout)


def snapshot_tree(root):
    out = {}
    for p in sorted(Path(root).rglob("*")):
        if p.is_symlink():
            out[str(p)] = "link:" + os.readlink(str(p))
        elif p.is_file():
            out[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
        else:
            out[str(p)] = "dir"
    return out


def make_change(project, name, phase="实现", status="进行中", nxt="跑测试", context=False, auto=False):
    d = project / ".dev" / "changes" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "state.yaml").write_text("phase: %s\nstatus: %s\nnext: %s\n" % (phase, status, nxt), encoding="utf-8")
    if context:
        (d / "context.md").write_text("转储\n", encoding="utf-8")
    if auto:
        (d / "context-auto.md").write_text("快照\n", encoding="utf-8")
    return d


class DigestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v27-digest-"))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.proj = self.tmp / "proj"
        self.proj.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.proj, check=True)
        r = run([sys.executable, str(INSTALL), "--tool", "claude,codex,agy,opencode,pi",
                 "--project", str(self.proj), "--home", str(self.home)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        (self.proj / ".dev").mkdir(exist_ok=True)
        self.hook = self.proj / ".claude" / "hooks" / "dev-system-session-start.py"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def hook_out(self, payload, hook=None, cwd=None):
        r = run([sys.executable, str(hook or self.hook)], stdin=payload, cwd=str(cwd or self.proj))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_no_active_change_no_extra_text(self):
        base = self.hook_out('{"source":"startup"}')
        self.assertNotIn("恢复线索", base)
        make_change(self.proj, "2026-12-01-done", status="已完成")
        (self.proj / ".dev" / "changes" / "archive").mkdir()
        make_change(self.proj, "archive/2026-11-01-old")
        self.assertEqual(self.hook_out('{"source":"compact"}'), base)
        # 没有 state.yaml 的目录不算进行中的变更
        (self.proj / ".dev" / "changes" / "nostate").mkdir()
        self.assertEqual(self.hook_out(""), base)

    def test_active_compact_details(self):
        base = self.hook_out('{"source":"startup"}')
        make_change(self.proj, "2026-12-17-login", phase="实现", nxt="跑登录测试", context=True, auto=True)
        out = self.hook_out('{"source":"compact","cwd":"%s"}' % self.proj)
        self.assertTrue(out.startswith(base))
        self.assertIn("上下文刚被压缩", out)
        self.assertIn("2026-12-17-login", out)
        self.assertIn("阶段 实现", out)
        self.assertIn("下一步：跑登录测试", out)
        self.assertIn(".dev/changes/2026-12-17-login/context.md", out)
        self.assertIn(".dev/changes/2026-12-17-login/context-auto.md", out)
        self.assertRegex(out, r"context\.md（更新 \d{4}-\d{2}-\d{2} \d{2}:\d{2}）")
        self.assertIn("以上仅为恢复线索，以实际文件和 git 状态为准。", out)
        resume = self.hook_out('{"source":"resume"}')
        self.assertIn("恢复的会话", resume)
        self.assertNotIn("上下文刚被压缩", resume)

    def test_placeholders_filtered(self):
        make_change(self.proj, "c-ph", phase="<路由 | 澄清>", nxt="TODO")
        make_change(self.proj, "c-ph2", phase="计划", nxt="<下一步要做的事>")
        make_change(self.proj, "c-ph3", phase="验证", nxt="待填写")
        out = self.hook_out("{}")
        self.assertIn("变更 c-ph\n", out)
        self.assertNotIn("<路由", out)
        self.assertNotIn("TODO", out)
        self.assertNotIn("<下一步", out)
        self.assertNotIn("待填写", out)
        self.assertIn("变更 c-ph3：阶段 验证\n", out)

    def test_size_cap_and_more(self):
        for i in range(6):
            make_change(self.proj, "c%d" % i, nxt="下一步内容" * 30, context=True, auto=True)
        r = run([sys.executable, str(DIGEST)], stdin='{"source":"compact"}', cwd=str(self.proj))
        self.assertEqual(r.returncode, 0)
        d = r.stdout
        self.assertLessEqual(len(d), 1200)
        self.assertLessEqual(len(d.splitlines()), 16)
        self.assertIn("另有 3 个进行中的变更", d)
        self.assertTrue(d.rstrip().endswith("以上仅为恢复线索，以实际文件和 git 状态为准。"))

    def test_invalid_stdin(self):
        make_change(self.proj, "c1")
        for payload in ("", "not json", "[1,2]", '{"source": 5}'):
            out = self.hook_out(payload)
            self.assertIn("变更 c1", out)
            self.assertNotIn("上下文刚被压缩", out)

    def test_subdir_and_dev_link(self):
        make_change(self.proj, "c1")
        sub = self.proj / "a" / "b"
        sub.mkdir(parents=True)
        self.assertIn("变更 c1", self.hook_out("{}", cwd=sub))
        code = self.tmp / "code"
        code.mkdir()
        (code / ".dev-link.yaml").write_text("planning: %s\nlocal_dev: 无\n" % self.proj, encoding="utf-8")
        self.assertIn("变更 c1", self.hook_out("{}", cwd=code))

    def test_copy_install_and_user_scope(self):
        make_change(self.proj, "c1")
        cp = self.tmp / "cp"
        cp.mkdir()
        r = run([sys.executable, str(INSTALL), "--tool", "claude", "--copy", "--project", str(cp), "--home", str(self.home)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        shutil.copytree(self.proj / ".dev" / "changes", cp / ".dev" / "changes")
        self.assertFalse((cp / ".claude" / "hooks" / "dev-system-session-start.py").is_symlink())
        self.assertIn("变更 c1", self.hook_out("{}", hook=cp / ".claude" / "hooks" / "dev-system-session-start.py", cwd=cp))
        uh = self.tmp / "uh"
        up = self.tmp / "up"
        uh.mkdir(); up.mkdir()
        r = run([sys.executable, str(INSTALL), "--tool", "claude", "--scope", "user", "--copy",
                 "--project", str(up), "--home", str(uh)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        shutil.copytree(self.proj / ".dev" / "changes", up / ".dev" / "changes")
        env = dict(ENV, HOME=str(uh))
        r = run([sys.executable, str(uh / ".claude" / "hooks" / "dev-system-session-start.py")],
                stdin='{"source":"resume"}', cwd=str(up), env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("变更 c1", r.stdout)

    def test_agy_json_format(self):
        hook = self.proj / ".agents" / "hooks" / "dev-system-session-start.py"
        base = json.loads(self.hook_out("{}", hook=hook))
        make_change(self.proj, "c1", auto=True)
        data = json.loads(self.hook_out('{"source":"compact"}', hook=hook))
        msg = data["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertTrue(msg.startswith(base["injectSteps"][0]["systemMessage"]["systemMessage"]))
        self.assertIn("上下文刚被压缩", msg)
        self.assertIn("context-auto.md", msg)

    def test_js_plugins_include_digest(self):
        js = (self.proj / ".opencode" / "plugins" / "dev-system-session-start.js").read_text(encoding="utf-8")
        ts = (self.proj / ".pi" / "extensions" / "dev-system-session-start.ts").read_text(encoding="utf-8")
        self.assertIn("sessionOutput()", js)
        self.assertIn("session_digest.py", js)
        self.assertIn("sessionOutput()", ts)
        node = shutil.which("node")
        if node:
            r = run([node, "--check", str(self.proj / ".opencode" / "plugins" / "dev-system-session-start.js")])
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_readonly(self):
        make_change(self.proj, "c1", context=True)
        before = snapshot_tree(self.proj)
        self.hook_out('{"source":"compact"}')
        self.assertEqual(snapshot_tree(self.proj), before)


class DashboardSizeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v27-dash-"))
        dev = self.tmp / ".dev"
        (dev / "knowledge" / "api").mkdir(parents=True)
        (dev / "knowledge" / "guides").mkdir(parents=True)
        (dev / "README.md").write_text("# 地图\n" + "一行说明\n" * 20, encoding="utf-8")
        (dev / "knowledge" / "api" / "index.md").write_text("# 索引\n- a\n", encoding="utf-8")
        (dev / "knowledge" / "guides" / "index.md").write_text("# 思考清单\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def page(self):
        out = self.tmp / "page.html"
        r = run([sys.executable, str(DASH), "--static", "--project", str(self.tmp), "--output", str(out)])
        self.assertEqual(r.returncode, 0, r.stderr)
        return out.read_text(encoding="utf-8")

    def test_normal_not_flagged(self):
        s = self.page()
        self.assertIn("记忆文件体积", s)
        self.assertNotIn("体积偏大", s)
        self.assertIn(".dev/README.md", s)
        self.assertRegex(s, r"\d+ 行 ｜ 约 \d+ token")

    def test_oversized_flagged(self):
        (self.tmp / ".dev" / "README.md").write_text("# 地图\n" + "一行说明\n" * 250, encoding="utf-8")
        (self.tmp / ".dev" / "knowledge" / "api" / "big.md").write_text("# 大\n" + "约定内容\n" * 320, encoding="utf-8")
        (self.tmp / ".dev" / "knowledge" / "guides" / "tokens.md").write_text("# t\n" + "中文内容" * 1000 + "\n", encoding="utf-8")
        before = snapshot_tree(self.tmp / ".dev")
        s = self.page()
        self.assertIn("体积偏大，建议拆分或改为索引", s)
        for name in (".dev/README.md", ".dev/knowledge/api/big.md", ".dev/knowledge/guides/tokens.md"):
            row = [ln for ln in s.splitlines() if "<td>%s</td>" % name in ln]
            self.assertEqual(len(row), 1, name)
            self.assertIn("体积偏大", row[0])
        row = [ln for ln in s.splitlines() if "<td>.dev/knowledge/api/index.md</td>" in ln][0]
        self.assertNotIn("体积偏大", row)
        after = snapshot_tree(self.tmp / ".dev")
        after.pop(str(self.tmp / "page.html"), None)
        self.assertEqual({k: v for k, v in after.items() if not k.endswith("page.html")}, before)


class CheckHooksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v27-check-"))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.proj = self.tmp / "proj"
        self.proj.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.proj, check=True)
        r = run([sys.executable, str(INSTALL), "--tool", "all", "--project", str(self.proj), "--home", str(self.home)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def check(self, *extra):
        return run([sys.executable, str(INSTALL), "--check", "--project", str(self.proj),
                    "--home", str(self.home)] + list(extra))

    def test_healthy_passes_readonly(self):
        before = snapshot_tree(self.tmp)
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("FAIL 0", r.stdout)
        self.assertEqual(snapshot_tree(self.tmp), before)
        r = self.check("--doctor", "--json", "--tool", "claude")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["tools"][0]["status"], "PASS")

    def test_broken_json_fails_readonly(self):
        (self.proj / ".claude" / "settings.json").write_text("{bad", encoding="utf-8")
        before = snapshot_tree(self.tmp)
        r = self.check("--tool", "claude")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("无法解析为 JSON", r.stdout)
        self.assertEqual(snapshot_tree(self.tmp), before)

    def test_missing_script_fails(self):
        (self.proj / ".codex" / "hooks" / "dev-system-session-start.py").unlink()
        r = self.check("--tool", "codex")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("脚本不存在", r.stdout)

    def test_invalid_guard_output_fails(self):
        p = self.proj / ".qoder" / "hooks" / "qoder-pretool.sh"
        p.unlink()
        p.write_text('#!/usr/bin/env bash\necho \'{"hookSpecificOutput": {"additionalContext": "x"}}\'\n', encoding="utf-8")
        p.chmod(0o755)
        r = self.check("--tool", "qoder")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("hookEventName", r.stdout)

    def test_invalid_session_output_fails(self):
        p = self.proj / ".agents" / "hooks" / "dev-system-session-start.py"
        p.unlink()
        p.write_text("not python\n", encoding="utf-8")
        r = self.check("--tool", "agy")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("[FAIL] agy", r.stdout)

    def test_cursor_output(self):
        r = self.check("--tool", "cursor")
        self.assertEqual(r.returncode, 0, r.stdout)
        p = self.proj / ".cursor" / "hooks" / "cursor-prompt.sh"
        p.unlink()
        p.write_text('#!/usr/bin/env bash\necho \'{"continue": "yes"}\'\n', encoding="utf-8")
        r = self.check("--tool", "cursor")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("continue", r.stdout)

    def test_user_scope_copy(self):
        uh = self.tmp / "uh"
        up = self.tmp / "up"
        uh.mkdir(); up.mkdir()
        r = run([sys.executable, str(INSTALL), "--tool", "all", "--scope", "user", "--copy",
                 "--project", str(up), "--home", str(uh)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        before = snapshot_tree(self.tmp)
        r = run([sys.executable, str(INSTALL), "--doctor", "--scope", "user", "--project", str(up), "--home", str(uh)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(snapshot_tree(self.tmp), before)

    def test_nothing_installed(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        eh = self.tmp / "eh"
        eh.mkdir()
        r = run([sys.executable, str(INSTALL), "--check", "--project", str(empty), "--home", str(eh)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("没有发现已安装的工具钩子", r.stdout)

    def test_install_still_requires_tool(self):
        r = run([sys.executable, str(INSTALL), "--project", str(self.proj), "--home", str(self.home)])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--tool", r.stderr)


# ---------------------------------------------------------------------------
# system-v27 补充：澄清确认后默认交接、分派门禁、管理者轮换
# ---------------------------------------------------------------------------
RUNNER = ROOT / "scripts" / "runner.py"


def make_handoff_change(project, stage=None, phase="规格", status="进行中", approvals=None,
                        handoff_text="# 交接包\n", write_file=True, inline=False):
    d = project / ".dev" / "changes" / "2026-12-17-demo"
    (d / "handoff").mkdir(parents=True, exist_ok=True)
    lines = ["change: demo", "phase: %s" % phase, "status: %s" % status, "next: 起草规格"]
    if approvals is None:
        lines.append("approvals: []")
    else:
        lines.append("approvals:")
        for a in approvals:
            lines += ["  - what: %s" % a, "    by: 用户"]
    if inline and stage:
        lines.append("handoff: {status: ready, stage: %s, to: manager, file: handoff/to-manager.md, seq: 1}" % stage)
    else:
        lines += ["handoff:", "  status: ready", "  to: manager", "  file: handoff/to-manager.md", "  seq: 1"]
        if stage:
            lines.append("  stage: %s" % stage)
    (d / "state.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if write_file:
        (d / "handoff" / "to-manager.md").write_text(handoff_text, encoding="utf-8")
    (d / "proposal.md").write_text("p\n", encoding="utf-8")
    return d


class HandoffStageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v27-handoff-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def runner(self, *args):
        return run([sys.executable, str(RUNNER), *args, "--project", str(self.tmp)])

    def test_after_clarify_pass_with_requirement_approval(self):
        for word in ("需求确认", "澄清确认", "clarify", "requirements", "提案"):
            shutil.rmtree(self.tmp / ".dev", ignore_errors=True)
            make_handoff_change(self.tmp, "after-clarify", approvals=[word])
            p = self.runner("validate-handoff")
            self.assertEqual(p.returncode, 0, word + p.stdout + p.stderr)
            self.assertIn("继续 demo 的管理", p.stdout)

    def test_after_clarify_inline_mapping(self):
        make_handoff_change(self.tmp, "after-clarify", approvals=["需求确认"], inline=True)
        p = self.runner("validate-handoff")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_after_clarify_fail_without_approval(self):
        # phase 为“澄清”本身不算确认记录
        make_handoff_change(self.tmp, "after-clarify", phase="澄清", approvals=None)
        p = self.runner("validate-handoff")
        self.assertEqual(p.returncode, 3, p.stdout)
        self.assertIn("需求/澄清确认", p.stdout)

    def test_after_clarify_does_not_require_tasks(self):
        d = make_handoff_change(self.tmp, "after-clarify", approvals=["需求确认"])
        self.assertFalse((d / "tasks.md").exists())
        self.assertEqual(self.runner("validate-handoff").returncode, 0)

    def test_after_clarify_missing_file_fails(self):
        make_handoff_change(self.tmp, "after-clarify", approvals=["需求确认"], write_file=False)
        self.assertEqual(self.runner("validate-handoff").returncode, 3)

    def test_after_clarify_run_not_blocked_by_planning_phase(self):
        make_handoff_change(self.tmp, "after-clarify", phase="规格", approvals=["需求确认"])
        p = self.runner("run", "--dry-run", "--tool", "claude")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("继续 demo 的管理", p.stdout)

    def test_after_plan_and_omitted_stage_backward_compatible(self):
        for stage in (None, "after-plan"):
            shutil.rmtree(self.tmp / ".dev", ignore_errors=True)
            d = make_handoff_change(self.tmp, stage, phase="已确认", approvals=["需求与设计", "计划"])
            (d / "design.md").write_text("d\n", encoding="utf-8")
            (d / "tasks.md").write_text("t\n", encoding="utf-8")
            p = self.runner("validate-handoff")
            self.assertEqual(p.returncode, 0, str(stage) + p.stdout)
            self.assertIn("继续 demo 的执行管理", p.stdout)
            # 缺 tasks.md 仍失败
            (d / "tasks.md").unlink()
            self.assertEqual(self.runner("validate-handoff").returncode, 3)

    def test_after_plan_without_plan_approval_fails(self):
        d = make_handoff_change(self.tmp, "after-plan", phase="已确认", approvals=["需求确认"])
        (d / "tasks.md").write_text("t\n", encoding="utf-8")
        p = self.runner("validate-handoff")
        self.assertEqual(p.returncode, 3)
        self.assertIn("计划", p.stdout)

    def test_planning_phase_gate_kept_for_legacy(self):
        d = make_handoff_change(self.tmp, None, phase="待确认", approvals=["计划"])
        (d / "tasks.md").write_text("t\n", encoding="utf-8")
        self.assertEqual(self.runner("run", "--dry-run", "--tool", "claude").returncode, 4)

    def test_rotation_pass_on_active_phase(self):
        make_handoff_change(self.tmp, "manager-rotation", phase="实现", approvals=None)
        p = self.runner("validate-handoff")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("继续 demo 的管理", p.stdout)
        p = self.runner("next-prompt", "--json")
        self.assertIn("继续 demo 的管理", json.loads(p.stdout)["prompt"])

    def test_rotation_fail_on_missing_or_empty_file(self):
        make_handoff_change(self.tmp, "manager-rotation", phase="实现", write_file=False)
        self.assertEqual(self.runner("validate-handoff").returncode, 3)
        make_handoff_change(self.tmp, "manager-rotation", phase="实现", handoff_text="   \n")
        p = self.runner("validate-handoff")
        self.assertEqual(p.returncode, 3)
        self.assertIn("为空", p.stdout)

    def test_rotation_fail_on_finished(self):
        for kw in ({"status": "已归档"}, {"phase": "已完成"}, {"status": "已完成"}):
            shutil.rmtree(self.tmp / ".dev", ignore_errors=True)
            make_handoff_change(self.tmp, "manager-rotation", **kw)
            p = self.runner("validate-handoff", "--change", "2026-12-17-demo")
            self.assertEqual(p.returncode, 3, str(kw) + p.stdout)


class DigestHandoffRotationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v27-digest2-"))
        self.proj = self.tmp / "proj"
        (self.proj / ".dev" / "changes").mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def digest(self, payload):
        r = run([sys.executable, str(DIGEST)], stdin=payload, cwd=str(self.proj))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_no_active_change_no_output_even_with_signals(self):
        big = self.tmp / "t.jsonl"
        big.write_bytes(b"x" * 400 * 1024)
        self.assertEqual(self.digest(json.dumps({"source": "compact", "transcript_path": str(big)})), "")

    def test_pending_handoff_hint(self):
        make_handoff_change(self.proj, "after-clarify", approvals=["需求确认"])
        out = self.digest('{"source":"startup"}')
        self.assertIn("待接手交接包：stage=after-clarify，文件=.dev/changes/2026-12-17-demo/handoff/to-manager.md", out)
        self.assertNotIn("上下文压缩，建议", out)

    def test_no_hint_when_handoff_accepted(self):
        d = make_handoff_change(self.proj, "after-clarify", approvals=["需求确认"])
        st = d / "state.yaml"
        st.write_text(st.read_text(encoding="utf-8").replace("status: ready", "status: accepted"), encoding="utf-8")
        self.assertNotIn("待接手交接包", self.digest("{}"))

    def test_compact_rotation_suggestion(self):
        make_change(self.proj, "c1")
        out = self.digest('{"source":"compact"}')
        self.assertIn("已发生上下文压缩，建议在当前阶段/任务边界做一次管理者交接", out)
        self.assertNotIn("建议在当前阶段/任务边界", self.digest('{"source":"resume"}'))

    def test_transcript_threshold(self):
        make_change(self.proj, "c1")
        big = self.tmp / "big.jsonl"
        big.write_bytes(b"x" * 320 * 1024)
        small = self.tmp / "small.jsonl"
        small.write_bytes(b"x" * 100 * 1024)
        out = self.digest(json.dumps({"transcript_path": str(big)}))
        self.assertIn("会话日志约 320 KB（达到阈值 300 KB）", out)
        self.assertIn("管理者交接", out)
        self.assertNotIn("会话日志约", self.digest(json.dumps({"transcript_path": str(small)})))
        self.assertNotIn("会话日志约", self.digest(json.dumps({"transcript_path": str(self.tmp / "missing")})))

    def test_custom_threshold(self):
        make_change(self.proj, "c1")
        (self.proj / ".dev" / "config.yaml").write_text(
            "layout: 单仓库\nsessions:\n  split: auto\n  rotate_transcript_kb: 50\n", encoding="utf-8")
        mid = self.tmp / "mid.jsonl"
        mid.write_bytes(b"x" * 100 * 1024)
        out = self.digest(json.dumps({"transcript_path": str(mid)}))
        self.assertIn("达到阈值 50 KB", out)
        (self.proj / ".dev" / "config.yaml").write_text(
            "sessions:\n  rotate_transcript_kb: 1000\n", encoding="utf-8")
        big = self.tmp / "big.jsonl"
        big.write_bytes(b"x" * 320 * 1024)
        self.assertNotIn("会话日志约", self.digest(json.dumps({"transcript_path": str(big)})))

    def test_size_cap_with_all_signals(self):
        for i in range(6):
            make_handoff_change_named(self.proj, "c%d" % i)
        big = self.tmp / "big.jsonl"
        big.write_bytes(b"x" * 900 * 1024)
        out = self.digest(json.dumps({"source": "compact", "transcript_path": str(big)}))
        self.assertLessEqual(len(out), 1200)
        self.assertLessEqual(len(out.splitlines()), 16)
        self.assertTrue(out.rstrip().endswith("以上仅为恢复线索，以实际文件和 git 状态为准。"))

    def test_readonly(self):
        make_handoff_change(self.proj, "manager-rotation")
        before = snapshot_tree(self.proj)
        self.digest('{"source":"compact"}')
        self.assertEqual(snapshot_tree(self.proj), before)


def make_handoff_change_named(project, name):
    d = project / ".dev" / "changes" / name
    (d / "handoff").mkdir(parents=True, exist_ok=True)
    (d / "state.yaml").write_text(
        "phase: 实现\nstatus: 进行中\nnext: 下一步内容下一步内容下一步内容\n"
        "handoff:\n  status: ready\n  stage: manager-rotation\n  file: handoff/to-manager.md\n",
        encoding="utf-8")
    (d / "context.md").write_text("x", encoding="utf-8")
    (d / "context-auto.md").write_text("x", encoding="utf-8")
    return d


class CommandMirrorTest(unittest.TestCase):
    CMDS = ("clarify", "plan", "implement", "spec", "verify", "review", "handoff")

    def test_frontmatter_intact(self):
        for c in self.CMDS:
            t = (ROOT / "commands" / ("dev-%s.md" % c)).read_text(encoding="utf-8")
            self.assertTrue(t.startswith("---\ndescription: "), c)
            self.assertIn("\n---\n# /dev-%s\n" % c, t, c)
            self.assertIn("本文件是命令入口。", t, c)

    def test_gates_present_in_skills_and_commands(self):
        expect = {
            "clarify": "澄清确认后交接（system-v27",
            "plan": "0. 管理者分派检查（开始前，system-v27）",
            "implement": "0. 管理者分派门禁（开始前必查）",
            "spec": "0. 管理者分派检查（开始前，system-v27）",
            "verify": "管理者分派检查（开始前，system-v27）",
            "review": "0. 管理者分派检查（开始前，system-v27）",
            "handoff": "manager-rotation",
        }
        for c, s in expect.items():
            self.assertIn(s, (ROOT / "skills" / ("dev-%s" % c) / "SKILL.md").read_text(encoding="utf-8"), c)
            self.assertIn(s, (ROOT / "commands" / ("dev-%s.md" % c)).read_text(encoding="utf-8"), c)
        plan_cmd = (ROOT / "commands" / "dev-plan.md").read_text(encoding="utf-8")
        self.assertIn("after-plan", plan_cmd)
        self.assertIn("execution.default", plan_cmd)


if __name__ == "__main__":
    unittest.main(verbosity=2)


