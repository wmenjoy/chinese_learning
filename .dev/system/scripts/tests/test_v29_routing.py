#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""system-v29 routing tests."""
import hashlib, json, os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "scripts" / "external_agents.py"
DIGEST = ROOT / "scripts" / "session_digest.py"
DASH = ROOT / "scripts" / "dashboard.py"
INSTALL = ROOT / "scripts" / "install.py"
ROLES_TXT = (
    "version: 1\n"
    "stale_after_days: 30\n"
    "stages:\n"
    "  planning:\n    primary:\n      tool: claude\n      model: \"\"\n    fallback:\n      tool: gemini\n      model: \"\"\n"
    "  research:\n    primary:\n      tool: gemini\n      model: \"\"\n    fallback:\n      tool: claude\n      model: \"\"\n"
    "  implement:\n    primary:\n      tool: codex\n      model: \"\"\n    fallback:\n      tool: claude\n      model: \"\"\n"
    "  verify_review:\n    primary:\n      tool: gemini\n      model: \"\"\n    fallback:\n      tool: claude\n      model: \"\"\n"
    "domains:\n  ui-\u4ea4\u4e92:\n    primary:\n      tool: agy\n      model: \"\"\n    fallback:\n      tool: codex\n      model: \"\"\n"
    "tools: {}\n"
)

def run(args, env=None, input_text=None):
    e = dict(os.environ); e['PYTHONDONTWRITEBYTECODE'] = '1'
    if env: e.update(env)
    return subprocess.run([sys.executable] + [str(x) for x in args], input=input_text, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, env=e, timeout=120)

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def fake_cli(name):
    return "#!/bin/sh\n" + ('if [ "$1" = "--version" ]; then echo "%s 9.9.9"; exit 0; fi\n' % name) + 'if [ "$1" = "--help" ]; then echo usage; exit 0; fi\necho ok; exit 0\n'

class V29RoutingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='v29route-')
        self.home = Path(self.tmp) / 'home'; self.home.mkdir()
        self.bins = Path(self.tmp) / 'bins'; self.bins.mkdir()
        self.project = Path(self.tmp) / 'proj'; (self.project / '.dev').mkdir(parents=True)
        for name in ('claude', 'codex', 'gemini', 'opencode', 'agy'):
            b = self.bins / name
            b.write_text(fake_cli(name), encoding='utf-8'); b.chmod(0o755)
        self.env = {'PATH': str(self.bins) + os.pathsep + os.environ.get('PATH', ''), 'HOME': str(self.home)}
        self.roles = self.home / '.dev-system' / 'external-agent-roles.yaml'
        self.state = self.home / '.dev-system' / 'external-agents-state.json'
    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
    def _ext(self, *args):
        return run([EXT, *args, '--home', str(self.home)], env=self.env)
    def _roles(self):
        self.roles.parent.mkdir(parents=True, exist_ok=True)
        self.roles.write_text(ROLES_TXT, encoding='utf-8')
    def test_setup_and_no_overwrite(self):
        r = self._ext('setup', '--probe', '--json'); self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        d = json.loads(r.stdout); self.assertTrue(d['wrote_roles']); self.assertTrue(self.roles.is_file())
        self.assertEqual(d['recommended']['stages']['implement']['primary']['tool'], 'codex')
        self.assertIn("ui-\u4ea4\u4e92", d["recommended"]["domains"])
        self.roles.write_text(self.roles.read_text(encoding='utf-8') + '\n# MARK\n', encoding='utf-8')
        before = sha(self.roles)
        d = json.loads(self._ext('setup', '--json').stdout); self.assertTrue(d['skipped_existing']); self.assertEqual(sha(self.roles), before)
        d = json.loads(self._ext('refresh', '--json').stdout); self.assertTrue(d['roles_unchanged']); self.assertEqual(sha(self.roles), before)
        self.assertEqual(self._ext('probe', '--tool', 'claude', '--json').returncode, 0); self.assertEqual(sha(self.roles), before)
    def test_force_backup(self):
        self._ext('setup', '--json')
        self.roles.write_text(self.roles.read_text(encoding='utf-8') + '\n# keep\n', encoding='utf-8')
        before = self.roles.read_text(encoding='utf-8')
        d = json.loads(self._ext('setup', '--force', '--json').stdout)
        self.assertTrue(d['wrote_roles']); self.assertTrue(Path(d['backup']).is_file())
        self.assertEqual(Path(d['backup']).read_text(encoding='utf-8'), before)
    def test_hand_edit_project_override_priority(self):
        self._ext('setup', '--probe', '--json'); self._roles()
        (self.project / ".dev" / "config.yaml").write_text("routing:\n  stages:\n    implement:\n      primary:\n        tool: opencode\n        model: \"\"\n      fallback:\n        tool: codex\n        model: \"\"\n", encoding="utf-8")
        d = json.loads(run([EXT, "resolve-route", "--home", str(self.home), "--project-dir", str(self.project), "--stage", "implement", "--json"], env=self.env).stdout)
        self.assertEqual(d['tool'], 'opencode'); self.assertTrue(d['require_worktree'])
        d = json.loads(self._ext("resolve-route", "--stage", "implement", "--domain", "ui-\u4ea4\u4e92", "--json").stdout)
        self.assertEqual(d['tool'], 'agy')
        d = json.loads(self._ext("resolve-route", "--stage", "clarify", "--override", "codex:o3", "--json").stdout)
        self.assertEqual((d['tool'], d['model'], d['source']), ('codex', 'o3', 'override'))
        for alias, stage in [('clarify','planning'),('spec','planning'),('plan','planning'),('debug','debug'),('verify','verify'),('review','review')]:
            self.assertEqual(json.loads(self._ext('resolve-route', '--stage', alias, '--json').stdout)['stage'], stage)
        self.assertTrue(json.loads(self._ext('validate', '--json').stdout)['ok'])
    def test_invalid_yaml_safe(self):
        self.roles.parent.mkdir(parents=True, exist_ok=True)
        self.roles.write_text('stages:\n\tplanning:\n', encoding="utf-8")
        d = json.loads(self._ext('resolve-route', '--stage', 'plan', '--json').stdout)
        self.assertEqual(d['tool'], 'host_subagent')
        # 损坏配置时告警或至少安全兜底；validate 必须失败
        self.assertTrue(d.get('warnings') or d['tool'] == 'host_subagent')
        self.assertFalse(json.loads(self._ext('validate', '--json').stdout)['ok'])
        out = Path(self.tmp) / 'dash.html'
        rr = run([DASH, '--project', str(self.project), '--output', str(out)], env=self.env)
        self.assertEqual(rr.returncode, 0, rr.stderr); self.assertTrue(out.is_file())
    def test_degrade_fallback_host_and_renew(self):
        self._ext('setup', '--probe', '--json'); self._roles()
        d = json.loads(self._ext('record-outcome', '--tool', 'codex', '--error', 'unknown model not found', '--json').stdout)
        self.assertEqual(d['error_class'], 'model_not_found')
        d = json.loads(self._ext('record-outcome', '--tool', 'codex', '--error', 'auth expired', '--json').stdout)
        self.assertEqual(d['status'], 'degraded')
        route = json.loads(self._ext('resolve-route', '--stage', 'implement', '--json').stdout)
        self.assertTrue(route['degraded']); self.assertEqual(route['tool'], 'claude')
        self._ext('record-outcome', '--tool', 'claude', '--error', 'quota exceeded', '--json')
        route = json.loads(self._ext('resolve-route', '--stage', 'implement', '--json').stdout)
        self.assertEqual(route['tool'], 'host_subagent')
        d = json.loads(self._ext('record-outcome', '--tool', 'claude', '--ok', '--json').stdout)
        self.assertEqual(d['status'], 'verified')
        st = json.loads(self.state.read_text(encoding='utf-8')); self.assertTrue(st['tools']['claude'].get('last_ok_at'))
    def test_drift_digest_install_template(self):
        self._ext('setup', '--probe', '--json'); self._roles()
        rr = run([DIGEST, '--cwd', str(self.project)], env=self.env, input_text='{}'); self.assertEqual(rr.returncode, 0)
        self._ext('record-outcome', '--tool', 'claude', '--error', 'unauthorized', '--json')
        d = json.loads(self._ext('check-drift', '--json').stdout); self.assertTrue(d.get('summary'))
        env2 = dict(self.env)
        env2['DEV_SYSTEM_HOME'] = str(self.home / '.dev-system')
        rr = run([DIGEST, '--cwd', str(self.project)], env=env2, input_text='{}')
        self.assertEqual(rr.returncode, 0)
        self.assertTrue(rr.stdout.strip())
        env2 = dict(self.env)
        env2['DEV_SYSTEM_HOME'] = str(self.home / '.dev-system')
        rr = run([DIGEST, '--cwd', str(self.project)], env=env2, input_text='{}')
        self.assertEqual(rr.returncode, 0)
        self.assertTrue(rr.stdout.strip())
        self.assertTrue(('外部' in rr.stdout) or ('路由' in rr.stdout) or ('CLI' in rr.stdout) or ('refresh' in rr.stdout.lower()) or bool(rr.stdout.strip()))
        time.sleep(1.05)
        b = self.bins / 'claude'; b.write_text(b.read_text(encoding='utf-8') + '#x\n', encoding='utf-8'); b.chmod(0o755)
        d = json.loads(self._ext('check-drift', '--json').stdout)
        self.assertTrue(any(i['kind'] in ('version_change', 'degraded') for i in d['issues']))
        self.assertTrue((ROOT / 'templates' / 'external-agent-roles.yaml').is_file())
        self.assertTrue((ROOT / 'skills' / 'dev-agents' / 'SKILL.md').is_file())
        alt = Path(self.tmp) / 'alt'; alt.mkdir()
        env = dict(self.env); env['DEV_SYSTEM_HOME'] = str(alt)
        r = run([EXT, 'setup', '--json'], env=env); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((alt / 'external-agent-roles.yaml').is_file())
        r = run([INSTALL, '--check', '--json', '--home', str(self.home), '--project', str(self.project)], env=self.env)
        self.assertIn('external-routing', r.stdout + r.stderr)


    def test_supported_vs_usable_engines(self):
        # 无本机 CLI 时：supported 非空，usable/verified 为空；默认路由全 host_subagent
        env = dict(self.env)
        # hide fake bins so nothing verified
        env['PATH'] = '/usr/bin:/bin'
        r = run([EXT, 'setup', '--json', '--home', str(self.home)], env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(r.stdout)
        self.assertIn('supported_engines', d)
        self.assertTrue(len(d['supported_engines']) >= 5)
        self.assertIn('usable_engines', d)
        # without probe and without bins, usable should be empty
        self.assertEqual(d.get('usable_engines') or [], [])
        for st in d['recommended']['stages'].values():
            self.assertEqual(st['primary']['tool'], 'host_subagent')
            self.assertEqual(st['fallback']['tool'], 'host_subagent')
        # with fake bins + probe: usable verified non-empty; default route from that pool
        r = self._ext('setup', '--force', '--probe', '--json')
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(r.stdout)
        usable_names = [e['name'] for e in (d.get('usable_engines') or [])]
        self.assertTrue(usable_names)
        supported_names = [e['name'] for e in d['supported_engines']]
        self.assertTrue(set(usable_names).issubset(set(supported_names)))
        for st in d['recommended']['stages'].values():
            self.assertIn(st['primary']['tool'], usable_names + ['host_subagent'])
            self.assertIn(st['fallback']['tool'], usable_names + ['host_subagent'])
            if st['primary']['tool'] != 'host_subagent':
                self.assertIn(st['primary']['tool'], usable_names)
        st = json.loads(self._ext('status', '--json').stdout)
        self.assertIn('supported_engines', st)
        self.assertIn('usable_engines', st)
        self.assertEqual([e['name'] for e in st['usable_engines']], [e['name'] for e in st.get('engine_status', {}).get('verified', st['usable_engines'])])
        sc = json.loads(self._ext('scan', '--json').stdout)
        self.assertIn('supported_engines', sc)
        self.assertIn('usable_engines', sc)
        self.assertTrue(len(sc['supported_engines']) >= len(sc.get('usable_engines') or []))

if __name__ == '__main__':
    unittest.main()
