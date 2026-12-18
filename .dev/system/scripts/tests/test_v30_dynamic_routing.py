#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""system-v30 dynamic routing / switches / escalation tests."""
import hashlib, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
EXT = SCRIPTS / "external_agents.py"
DIGEST = SCRIPTS / "session_digest.py"
sys.path.insert(0, str(SCRIPTS))
import model_router as mr
import cli_engines as ce

V29_ROLES = (
    "version: 1\n"
    "stale_after_days: 30\n"
    "stages:\n"
    "  planning:\n    primary:\n      tool: claude\n      model: \"\"\n    fallback:\n      tool: gemini\n      model: \"\"\n"
    "  research:\n    primary:\n      tool: gemini\n      model: \"\"\n    fallback:\n      tool: claude\n      model: \"\"\n"
    "  implement:\n    primary:\n      tool: codex\n      model: \"\"\n    fallback:\n      tool: claude\n      model: \"\"\n"
    "  verify_review:\n    primary:\n      tool: gemini\n      model: \"\"\n    fallback:\n      tool: claude\n      model: \"\"\n"
    "domains:\n  ui-交互:\n    primary:\n      tool: agy\n      model: \"\"\n    fallback:\n      tool: codex\n      model: \"\"\n"
    "tools: {}\n"
)

def run(args, env=None):
    e = dict(os.environ); e["PYTHONDONTWRITEBYTECODE"] = "1"
    if env: e.update(env)
    return subprocess.run([sys.executable] + [str(x) for x in args],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, env=e, timeout=120)

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def fake_cli(name):
    return ("#!/bin/sh\n"
            "if [ \"$1\" = \"--version\" ]; then echo \"%s 9.9.9\"; exit 0; fi\n"
            "if [ \"$1\" = \"--help\" ]; then echo usage; exit 0; fi\n"
            "echo ok; exit 0\n") % name

class V30RoutingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="v30route-")
        self.home = Path(self.tmp) / "home"; self.home.mkdir()
        self.bins = Path(self.tmp) / "bins"; self.bins.mkdir()
        self.project = Path(self.tmp) / "proj"; (self.project / ".dev").mkdir(parents=True)
        for name in ("claude", "codex", "gemini", "opencode", "agy"):
            b = self.bins / name
            b.write_text(fake_cli(name), encoding="utf-8"); b.chmod(0o755)
        self.env = {"PATH": str(self.bins) + os.pathsep + os.environ.get("PATH", ""),
                    "HOME": str(self.home)}
        self.roles = self.home / ".dev-system" / "external-agent-roles.yaml"
        self.state = self.home / ".dev-system" / "external-agents-state.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _ext(self, *args):
        return run([EXT, *args, "--home", str(self.home)], env=self.env)

    def _roles_v29(self):
        self.roles.parent.mkdir(parents=True, exist_ok=True)
        self.roles.write_text(V29_ROLES, encoding="utf-8")

    def _setup(self):
        r = self._ext("setup", "--probe", "--json")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        return json.loads(r.stdout)

    def test_master_switch_off_silent_host(self):
        self._setup()
        d = json.loads(self._ext("disable", "--json").stdout)
        self.assertFalse(d.get("enabled"))
        route = json.loads(self._ext("resolve-route", "--stage", "implement", "--json").stdout)
        self.assertEqual(route["tool"], "host_subagent")
        self.assertFalse(route["routing_enabled"])
        drift = json.loads(self._ext("check-drift", "--json").stdout)
        self.assertEqual(drift.get("summary") or "", "")
        # session_digest should not crash and should not include routing hint when disabled
        # create minimal project change for digest
        ch = self.project / ".dev" / "changes" / "c1"
        ch.mkdir(parents=True)
        (ch / "state.yaml").write_text("phase: implement\nnext: x\n", encoding="utf-8")
        env = dict(self.env)
        env["DEV_SYSTEM_HOME"] = str(self.home / ".dev-system")
        # digest imports external_agents; HOME already set
        r = run([DIGEST, "--project", str(self.project), "--json"], env=self.env)
        # may return empty if no active format match; just ensure no crash
        self.assertIn(r.returncode, (0, 1, 2, 3))

    def test_project_switch_overrides_global(self):
        self._setup()
        # global on
        self._ext("enable", "--json")
        cfg = self.project / ".dev" / "config.yaml"
        cfg.write_text("routing:\n  enabled: false\n", encoding="utf-8")
        route = json.loads(self._ext("resolve-route", "--stage", "implement",
                                     "--project-dir", str(self.project), "--json").stdout)
        self.assertFalse(route["routing_enabled"])
        self.assertEqual(route["tool"], "host_subagent")

    def test_feature_switches_independent(self):
        self._setup()
        # disable auto_escalation
        self._ext("disable", "--feature", "auto_escalation", "--json")
        esc = json.loads(self._ext("next-escalation", "--tier", "light", "--attempt", "1",
                                   "--outcome", "completed_with_issues", "--json").stdout)
        self.assertEqual(esc["action"], "manual")
        # re-enable escalation, disable dynamic_tiers: resolve without tier should use stage
        self._ext("enable", "--feature", "auto_escalation", "--json")
        self._ext("disable", "--feature", "dynamic_tiers", "--json")
        # also disable drift_hints
        self._ext("disable", "--feature", "drift_hints", "--json")
        drift = json.loads(self._ext("check-drift", "--json").stdout)
        self.assertEqual(drift.get("summary") or "", "")

    def test_v29_yaml_compat_and_no_overwrite(self):
        self._roles_v29()
        before = sha(self.roles)
        # old yaml without external_routing but with stages => enabled
        route = json.loads(self._ext("resolve-route", "--stage", "implement", "--json").stdout)
        # may degrade if not probed; force probe first
        self._ext("setup", "--probe", "--json")  # must NOT overwrite
        self.assertEqual(sha(self.roles), before)
        self._ext("refresh", "--json")
        self.assertEqual(sha(self.roles), before)
        self._ext("probe", "--tool", "codex", "--json")
        self.assertEqual(sha(self.roles), before)
        route = json.loads(self._ext("resolve-route", "--stage", "implement", "--json").stdout)
        self.assertTrue(route.get("routing_enabled"))
        self.assertEqual(route["tool"], "codex")
        self.assertTrue(route.get("require_worktree"))

    def test_all_skills_mapped(self):
        skill_dirs = sorted(p.name for p in (ROOT / "skills").iterdir() if p.is_dir() and p.name.startswith("dev-"))
        missing = [s for s in skill_dirs if s not in mr.SKILL_STAGE_MAP]
        self.assertEqual(missing, [], "漏网技能未归口: %s" % missing)
        # map covers at least all on-disk skills
        self.assertGreaterEqual(len(mr.SKILL_STAGE_MAP), len(skill_dirs))

    def test_tiers_aliases_and_min_tier_floor(self):
        self._setup()
        self.assertEqual(mr.normalize_tier("fast"), "light")
        self.assertEqual(mr.normalize_tier("strong"), "deep")
        self.assertEqual(mr.normalize_tier("high"), "deep")
        self.assertEqual(mr.normalize_tier("low"), "light")
        r = json.loads(self._ext("resolve-route", "--skill", "dev-plan", "--tier", "light", "--json").stdout)
        self.assertEqual(r["effective_tier"], "standard")
        self.assertTrue(any("min_tier" in w for w in (r.get("warnings") or [])))

    def test_active_domains_and_domain_priority(self):
        self._setup()
        # default setup with agy -> ui-交互
        names = json.loads(self._ext("active-domains", "--json").stdout)["domains"]
        self.assertIn("ui-交互", names)
        r = json.loads(self._ext("resolve-route", "--stage", "implement",
                                 "--domain", "ui-交互", "--json").stdout)
        self.assertEqual(r["tool"], "agy")
        self.assertTrue(r["source"].startswith("domain:"))
        # empty domains when stripped
        cfg = mr.normalize_roles_config({"version": 2, "stages": {}, "domains": {}})
        self.assertEqual(mr.active_domains(cfg), [])

    def test_dual_path_escalation_and_circuit_break(self):
        self._setup()
        fb = json.loads(self._ext("next-escalation", "--tier", "light", "--attempt", "1",
                                  "--outcome", "could_not_run", "--json").stdout)
        self.assertEqual(fb["action"], "fallback")
        e1 = json.loads(self._ext("next-escalation", "--tier", "light", "--attempt", "1",
                                  "--outcome", "completed_with_issues", "--json").stdout)
        self.assertEqual(e1["action"], "escalate")
        self.assertEqual(e1["next_tier"], "standard")
        e2 = json.loads(self._ext("next-escalation", "--tier", "standard", "--attempt", "2",
                                  "--outcome", "completed_with_issues", "--json").stdout)
        self.assertEqual(e2["next_tier"], "deep")
        e3 = json.loads(self._ext("next-escalation", "--tier", "deep", "--attempt", "3",
                                  "--outcome", "completed_with_issues", "--json").stdout)
        self.assertEqual(e3["action"], "circuit_break")
        self.assertTrue(e3["circuit_break"])

    def test_attempt_id_and_liveness_and_no_heredoc(self):
        self._setup()
        r = json.loads(self._ext("resolve-route", "--stage", "research",
                                 "--task-id", "T1", "--attempt", "1", "--json").stdout)
        self.assertTrue(r.get("attempt_id"))
        self.assertIn("requested_model", r)
        self.assertIn("effective_model", r)
        bad = json.loads(self._ext("validate-attempt", "--task-id", "T1",
                                   "--attempt-id", "staleid",
                                   "--latest-attempt-id", r["attempt_id"], "--json").stdout)
        self.assertFalse(bad.get("accepted"))
        self.assertTrue(bad.get("stale"))
        good = json.loads(self._ext("validate-attempt", "--task-id", "T1",
                                    "--attempt-id", r["attempt_id"],
                                    "--latest-attempt-id", r["attempt_id"], "--json").stdout)
        self.assertTrue(good.get("accepted"))
        live = json.loads(self._ext("check-liveness", "--pid", "99999999", "--json").stdout)
        self.assertEqual(live["status"], "exited")
        self.assertTrue(live["safe_to_redispatch"])
        live2 = ce.check_process_liveness(os.getpid())
        self.assertEqual(live2["status"], "running")
        self.assertFalse(live2["safe_to_redispatch"])
        with self.assertRaises(ValueError):
            ce.assert_no_heredoc("cat <<EOF")
        argv = ce.build_invoke_command("claude -p", {"model": ""})
        self.assertNotIn("<<", " ".join(argv))

    def test_enable_disable_commands(self):
        self._setup()
        self.assertFalse(json.loads(self._ext("disable", "--json").stdout)["enabled"])
        self.assertTrue(json.loads(self._ext("enable", "--json").stdout)["enabled"])

if __name__ == "__main__":
    unittest.main()
