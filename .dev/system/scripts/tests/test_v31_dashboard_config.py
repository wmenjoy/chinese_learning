#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""system-v31 tests."""
from __future__ import annotations
import json, os, re, shutil, socket, subprocess, sys, tempfile, time, unittest
from http.client import HTTPConnection
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import cli_engines as engines
import model_router as router
import projects_registry as pref

def _roles_text():
    emp = chr(34) + chr(34)
    lines = ['# keep-header', 'version: 2', 'stale_after_days: 30', 'external_routing:', '  enabled: true  # master',
             '  max_parallel_workers: 4', '  max_retries_per_task: 2', '  features:', '    dynamic_tiers: true',
             '    auto_escalation: true', '    drift_hints: true', 'tiers:']
    for t, prim, fb in [('light','codex','claude'),('standard','claude','codex'),('deep','claude','gemini')]:
        lines += ['  %s:' % t, '    primary:', '      tool: %s' % prim, '      model: %s' % emp, '      effort: %s' % emp,
                  '    fallback:', '      tool: %s' % fb, '      model: %s' % emp, '      effort: %s' % emp]
    lines.append('stages:')
    for st, mt, prim, fb in [('planning','standard','claude','codex'),('research','light','claude','codex'),
                             ('implement','light','codex','claude'),('debug','standard','claude','codex'),
                             ('verify','light','codex','claude'),('review','standard','gemini','claude')]:
        lines += ['  %s:' % st, '    primary:', '      tool: %s' % prim, '      model: %s' % emp, '      effort: %s' % emp,
                  '    fallback:', '      tool: %s' % fb, '      model: %s' % emp, '      effort: %s' % emp, '    min_tier: %s' % mt]
        if st == 'review':
            lines.append('    prefer_cross_family: true')
    lines += ['domains: {}', 'tools: {}']
    return chr(10).join(lines) + chr(10)

class V31CoreTest(unittest.TestCase):
    def test_adapters_and_names(self):
        self.assertIn('pi', engines.BUILTIN_ADAPTERS)
        self.assertIn('dsh', engines.BUILTIN_ADAPTERS)
        self.assertTrue(engines.validate_model_name('')[0])
        ok, _ = engines.validate_model_name('默认最高档'); self.assertFalse(ok)
        self.assertFalse(engines.validate_model_name('TBD')[0])
        self.assertEqual(engines.infer_model_family(tool='claude', underlying_model='deepseek-v4.1-flash'), 'deepseek')
        self.assertIsNotNone(router.cross_family_warning('claude','','claude','', model_map={'claude':'deepseek-v4.1-flash'}))
    def test_list_models_redacts_secrets(self):
        td=Path(tempfile.mkdtemp()); home=td/'home'; (home/'.dev-system').mkdir(parents=True)
        cfg=home/'c.json'; cfg.write_text(json.dumps({'api_key':'SECRET','model':'m1','token':'TOK'}), encoding='utf-8')
        old=engines.MODEL_CONFIG_CANDIDATES.get('opencode'); engines.MODEL_CONFIG_CANDIDATES['opencode']=[str(cfg)]
        try:
            info=engines.list_models(tool='opencode', home=str(home)); blob=json.dumps(info)
            self.assertNotIn('SECRET', blob); self.assertNotIn('TOK', blob)
            self.assertEqual(info['tools']['opencode']['models'], ['m1'])
        finally:
            if old is not None: engines.MODEL_CONFIG_CANDIDATES['opencode']=old
    def test_recommend_domains(self):
        mi={'tools':{'claude':{'models':['claude-haiku'],'underlying_model':'claude-haiku'},'codex':{'models':['gpt-mini'],'underlying_model':'gpt-mini'}},'model_map':{'claude':'claude-haiku','codex':'gpt-mini'}}
        st={'tools':{'claude':{'status':'verified','installed':True},'codex':{'status':'verified','installed':True}}}
        rec=router.recommend_from_scan([], state=st, models_info=mi)
        for d in ('product-ui','security','ops-release','docs','image-gen'):
            self.assertIn(d, rec['domains'])
    def test_set_tier_bak_comments(self):
        td=Path(tempfile.mkdtemp()); home=td/'home'; roles=home/'.dev-system'/'external-agent-roles.yaml'; roles.parent.mkdir(parents=True)
        roles.write_text(_roles_text(), encoding='utf-8'); before=roles.read_text(encoding='utf-8')
        bad=router.set_tier(str(home), 'light', primary_model='默认最高档', skip_probe=True)
        self.assertFalse(bad.get('ok')); self.assertEqual(roles.read_text(encoding='utf-8'), before)
        ok=router.set_tier(str(home), 'light', primary_model='gpt-mini', skip_probe=True)
        self.assertTrue(ok.get('ok'), ok); new=roles.read_text(encoding='utf-8')
        self.assertIn('# keep-header', new); self.assertIn('# master', new); self.assertIn('gpt-mini', new)
        self.assertTrue(any(roles.parent.glob('external-agent-roles.yaml.bak.*')))
    def test_project_level_register_creates_dev_system_not_body(self):
        td=Path(tempfile.mkdtemp()); home=td/'home'; project=td/'proj'; (project/'.dev'/'system'/'scripts').mkdir(parents=True)
        for name in ('projects_registry.py','cli_engines.py','dashboard.py','dashboard_config.py','_dashboard_config.js','changes.py','model_router.py'):
            s=SCRIPTS/name
            if s.exists(): shutil.copy2(s, project/'.dev'/'system'/'scripts'/name)
        (project/'.dev'/'config.yaml').write_text('version: 1'+chr(10), encoding='utf-8')
        self.assertFalse((home/'.dev-system').exists())
        res=pref.register_project(project, home=str(home)); self.assertTrue(res.get('ok'), res)
        self.assertTrue((home/'.dev-system'/'projects.yaml').exists())
        self.assertFalse((home/'.dev-system'/'scripts').exists()); self.assertFalse((home/'.dev-system'/'skills').exists())
        out=router.apply_roles_updates(engines.roles_config_path(str(home)), [('external_routing.enabled', True)], skip_probe=True, home=str(home))
        self.assertTrue(out.get('ok'), out); self.assertTrue(Path(engines.roles_config_path(str(home))).exists())
        self.assertFalse((home/'.dev-system'/'skills').exists())
    def test_setup_does_not_overwrite(self):
        td=Path(tempfile.mkdtemp()); home=td/'home'; roles=home/'.dev-system'/'external-agent-roles.yaml'; roles.parent.mkdir(parents=True)
        roles.write_text('# user'+chr(10)+'version: 2'+chr(10)+'external_routing:'+chr(10)+'  enabled: false'+chr(10), encoding='utf-8')
        before=roles.read_bytes()
        env={**os.environ, 'HOME':str(home), 'DEV_SYSTEM_HOME':str(home/'.dev-system')}
        r=subprocess.run([sys.executable,str(SCRIPTS/'external_agents.py'),'setup','--home',str(home),'--json'], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr+r.stdout); self.assertEqual(roles.read_bytes(), before)

class V31DashboardHttpTest(unittest.TestCase):
    def setUp(self):
        self.td=Path(tempfile.mkdtemp()); self.home=self.td/'home'; self.project=self.td/'proj'
        (self.project/'.dev').mkdir(parents=True)
        (self.project/'.dev'/'config.yaml').write_text('# proj-config'+chr(10)+'version: 1'+chr(10)+'execution:'+chr(10)+'  silent: false'+chr(10), encoding='utf-8')
        (self.home/'.dev-system').mkdir(parents=True)
        (self.home/'.dev-system'/'external-agent-roles.yaml').write_text('# g'+chr(10)+_roles_text(), encoding='utf-8')
        pref.register_project(self.project, home=str(self.home))
        (self.td/'empty').mkdir(exist_ok=True)
    def _start(self, project):
        env=os.environ.copy(); env['HOME']=str(self.home); env['DEV_SYSTEM_HOME']=str(self.home/'.dev-system')
        s=socket.socket(); s.bind(('127.0.0.1',0)); port=s.getsockname()[1]; s.close()
        args=[sys.executable,str(SCRIPTS/'dashboard.py'),'--port',str(port),'--refresh','60','--home',str(self.home)]
        cwd=str(project) if project else str(self.td/'empty')
        if project: args += ['--project', str(project)]
        proc=subprocess.Popen(args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        key=None
        for _ in range(80):
            time.sleep(0.1)
            if proc.poll() is not None: self.fail('exited: '+(proc.stdout.read() if proc.stdout else ''))
            try:
                c=HTTPConnection('127.0.0.1', port, timeout=1); c.request('GET', '/'); resp=c.getresponse(); loc=resp.getheader('Location') or ''; c.close()
                if resp.status in (200,302) and '/p/' in loc: key=loc.rstrip('/').split('/')[-1]; break
            except Exception:
                pass
        self.assertIsNotNone(key); return proc, port, key
    def test_http_config_security_save_routing(self):
        proc, port, key = self._start(self.project)
        try:
            c=HTTPConnection('127.0.0.1', port, timeout=5); c.request('GET', '/p/%s/config'%key); resp=c.getresponse(); body=resp.read().decode(); c.close()
            self.assertEqual(resp.status,200); self.assertIn('__CSRF__', body)
            m=re.search(r'window\.__CSRF__\s*=\s*"([^"]+)"', body); self.assertTrue(m); token=m.group(1)
            payload=json.dumps({'updates':{'stale_after_days':14},'skip_probe':True})
            c=HTTPConnection('127.0.0.1', port, timeout=5); c.request('POST','/p/%s/api/save-roles'%key, body=payload, headers={'Content-Type':'application/json','Origin':'http://127.0.0.1:%d'%port}); r=c.getresponse(); r.read(); c.close(); self.assertEqual(r.status,403)
            c=HTTPConnection('127.0.0.1', port, timeout=5); c.request('POST','/p/%s/api/save-roles'%key, body=payload, headers={'Content-Type':'application/json','Origin':'http://evil.example','X-Dev-Dashboard-Token':token}); r=c.getresponse(); r.read(); c.close(); self.assertEqual(r.status,403)
            c=HTTPConnection('127.0.0.1', port, timeout=5); c.request('POST','/p/%s/api/save-roles'%key, body=payload, headers={'Content-Type':'application/json','Origin':'http://127.0.0.1:%d'%port,'X-Dev-Dashboard-Token':token}); r=c.getresponse(); data=json.loads(r.read().decode()); c.close(); self.assertEqual(r.status,200,data); self.assertTrue(data.get('ok'), data)
            roles=(self.home/'.dev-system'/'external-agent-roles.yaml').read_text(encoding='utf-8'); self.assertIn('# g', roles); self.assertTrue(any((self.home/'.dev-system').glob('*.bak.*')))
            c=HTTPConnection('127.0.0.1', port, timeout=5); c.request('POST','/p/%s/'%key, body='{}', headers={'Content-Type':'application/json','Origin':'http://127.0.0.1:%d'%port,'X-Dev-Dashboard-Token':token}); r=c.getresponse(); r.read(); c.close(); self.assertEqual(r.status,405)
            c=HTTPConnection('127.0.0.1', port, timeout=5); c.request('POST','/p/%s/api/save-project-routing'%key, body=json.dumps({'set':{'enabled':False}}), headers={'Content-Type':'application/json','Origin':'http://127.0.0.1:%d'%port,'X-Dev-Dashboard-Token':token}); r=c.getresponse(); data=json.loads(r.read().decode()); c.close(); self.assertTrue(data.get('ok'), data)
            cfg=(self.project/'.dev'/'config.yaml').read_text(encoding='utf-8'); self.assertIn('routing:', cfg); self.assertIn('# proj-config', cfg)
            c=HTTPConnection('127.0.0.1', port, timeout=5); c.request('POST','/p/%s/api/save-project-routing'%key, body=json.dumps({'clear_keys':['enabled']}), headers={'Content-Type':'application/json','Origin':'http://127.0.0.1:%d'%port,'X-Dev-Dashboard-Token':token}); r=c.getresponse(); data=json.loads(r.read().decode()); c.close(); self.assertTrue(data.get('ok'), data)
        finally:
            proc.terminate(); proc.wait(timeout=5)
    def test_global_only_mode(self):
        proc, port, key = self._start(None)
        try:
            self.assertEqual(key, 'global')
            c=HTTPConnection('127.0.0.1', port, timeout=5); c.request('GET','/p/global/'); r=c.getresponse(); body=r.read().decode(); c.close(); self.assertEqual(r.status,200); self.assertIn('仅本机全局配置', body)
            c=HTTPConnection('127.0.0.1', port, timeout=5); c.request('GET','/p/global/config'); r=c.getresponse(); body=r.read().decode(); c.close(); self.assertEqual(r.status,200); self.assertIn('不是已初始化的项目', body)
        finally:
            proc.terminate(); proc.wait(timeout=5)

    def test_project_level_dashboard_reads_global_and_switcher(self):
        # Simulate project-level install: scripts under <project>/.dev/system/scripts/
        # HOME has no pre-created ~/.dev-system body; only config/registry may be created.
        td = Path(tempfile.mkdtemp()); home = td / 'home'; project = td / 'proj'
        other = td / 'other'
        scripts = project / '.dev' / 'system' / 'scripts'
        scripts.mkdir(parents=True)
        for name in ('projects_registry.py', 'cli_engines.py', 'dashboard.py', 'dashboard_config.py',
                     '_dashboard_config.js', 'changes.py', 'model_router.py', 'external_agents.py'):
            s = SCRIPTS / name
            if s.exists():
                shutil.copy2(s, scripts / name)
        (project / '.dev' / 'config.yaml').write_text('# p1' + chr(10) + 'version: 1' + chr(10), encoding='utf-8')
        (other / '.dev').mkdir(parents=True)
        (other / '.dev' / 'config.yaml').write_text('# p2' + chr(10) + 'version: 1' + chr(10), encoding='utf-8')
        self.assertFalse((home / '.dev-system').exists())
        # Register from project-level scripts
        env = {**os.environ, 'HOME': str(home), 'DEV_SYSTEM_HOME': str(home / '.dev-system')}
        r = subprocess.run([sys.executable, str(scripts / 'dashboard.py'), '--register-project', str(project),
                            '--home', str(home)], capture_output=True, text=True, env=env, cwd=str(project))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertTrue((home / '.dev-system' / 'projects.yaml').exists())
        self.assertFalse((home / '.dev-system' / 'scripts').exists())
        self.assertFalse((home / '.dev-system' / 'skills').exists())
        pref.register_project(other, home=str(home))
        # Save global roles via router into ~/.dev-system
        roles = home / '.dev-system' / 'external-agent-roles.yaml'
        roles.write_text('# g' + chr(10) + _roles_text(), encoding='utf-8')
        # Start dashboard from project-level scripts path
        s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
        args = [sys.executable, str(scripts / 'dashboard.py'), '--port', str(port), '--refresh', '60',
                '--home', str(home), '--project', str(project)]
        proc = subprocess.Popen(args, cwd=str(project), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        key = None
        try:
            for _ in range(80):
                time.sleep(0.1)
                if proc.poll() is not None:
                    self.fail('exited: ' + (proc.stdout.read() if proc.stdout else ''))
                try:
                    c = HTTPConnection('127.0.0.1', port, timeout=1); c.request('GET', '/'); resp = c.getresponse()
                    loc = resp.getheader('Location') or ''; c.close()
                    if resp.status in (200, 302) and '/p/' in loc:
                        key = loc.rstrip('/').split('/')[-1]; break
                except Exception:
                    pass
            self.assertIsNotNone(key)
            c = HTTPConnection('127.0.0.1', port, timeout=5); c.request('GET', '/p/%s/config' % key)
            resp = c.getresponse(); body = resp.read().decode(); c.close()
            self.assertEqual(resp.status, 200)
            self.assertIn('external-agent-roles.yaml', body)
            self.assertIn('projects.yaml', body)
            # Switcher should list the other registered project
            c = HTTPConnection('127.0.0.1', port, timeout=5); c.request('GET', '/p/%s/' % key)
            resp = c.getresponse(); body = resp.read().decode(); c.close()
            self.assertEqual(resp.status, 200)
            self.assertIn('/p/', body)
            self.assertFalse((home / '.dev-system' / 'scripts').exists())
            self.assertFalse((home / '.dev-system' / 'skills').exists())
        finally:
            proc.terminate(); proc.wait(timeout=5)


if __name__ == '__main__':
    unittest.main()
