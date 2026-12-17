#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dashboard config page helpers for system-v31 (not a separate UI service)."""
from __future__ import annotations

import copy
import html
import json
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import cli_engines as engines
import model_router as router
try:
    import projects_registry as PREF
except Exception:
    PREF = None


def esc(s):
    return html.escape(s or "", quote=True)


def new_csrf_token():
    return secrets.token_urlsafe(24)


def _parse_project(project):
    if project is None:
        return {}
    p = Path(project).resolve() / ".dev" / "config.yaml"
    if not p.exists():
        return {}
    try:
        data = engines.load_nested_yaml(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def build_config_payload(project, home=None, serve_state=None):
    roles_path = str(engines.roles_config_path(home))
    rp = Path(roles_path)
    roles_text, roles_err = "", None
    if rp.exists():
        try:
            roles_text = rp.read_text(encoding="utf-8")
        except Exception as e:
            roles_err = str(e)
    if rp.exists():
        cfg, cfg_err = router.load_roles_config_file(roles_path)
    else:
        cfg, cfg_err = router.normalize_roles_config({}), None
    if project is None:
        proj_path = ""
        proj_text, proj_err = None, "当前为仅本机全局配置模式（不是已初始化的项目）。"
    else:
        proj_path = str(Path(project).resolve() / ".dev" / "config.yaml")
        pp = Path(proj_path)
        proj_text, proj_err = None, None
        if pp.exists():
            try:
                proj_text = pp.read_text(encoding="utf-8")
            except Exception as e:
                proj_text, proj_err = "", str(e)
    try:
        models_info = engines.list_models(home=home, roles_cfg=cfg)
    except Exception as e:
        models_info = {"tools": {}, "model_map": {}, "notes": [str(e)]}
    try:
        import external_agents as ea
        status = ea.status_report(home=home, project_dir=str(project) if project is not None else None)
    except Exception as e:
        status = {"warnings": [str(e)]}
    safe_tools = {}
    for name, conf in (cfg.get("tools") or {}).items():
        if isinstance(conf, dict):
            safe_tools[name] = {k: v for k, v in conf.items() if not engines._is_secret_key(k)}
    cfg_safe = copy.deepcopy(cfg)
    cfg_safe["tools"] = safe_tools
    cfg_safe.pop("_recommend_meta", None)
    projects = []
    if PREF is not None:
        try:
            projects = PREF.list_projects(home=home)
            for _it in projects:
                try:
                    import hashlib as _hl
                    _it['key'] = _hl.sha256(str(Path(_it.get('path') or '').resolve()).encode('utf-8')).hexdigest()[:12]
                except Exception:
                    _it['key'] = ''
        except Exception:
            projects = []
    project_mode = project is not None and (Path(project) / ".dev").is_dir()
    project_routing = {}
    if project_mode:
        try:
            project_routing, _ = router.load_project_routing(project)
        except Exception:
            project_routing = {}
    return {
        "roles_path": roles_path,
        "roles_exists": rp.exists(),
        "roles_text": roles_text,
        "roles_error": cfg_err or roles_err,
        "roles": cfg_safe,
        "project_config_path": proj_path,
        "project_config_exists": proj_text is not None,
        "project_config_text": proj_text or "",
        "project_config_error": proj_err,
        "project_config_note": (
            "不是已初始化的项目；仅可编辑本机全局配置与登记表。"
            if project is None
            else (None if proj_text is not None else "项目没有 .dev/config.yaml，配置区不擅自创建。")
        ),
        "project_parsed": _parse_project(project),
        "models": models_info,
        "status": {
            "routing_enabled": status.get("routing_enabled"),
            "supported_engines": status.get("supported_engines") or [],
            "usable_engines": status.get("usable_engines") or [],
            "tools": status.get("tools") or {},
            "warnings": status.get("warnings") or [],
        },
        "project_mode": project_mode,
        "project_routing": project_routing,
        "projects": projects,
        "project": str(Path(project).resolve()) if project is not None else None,
        "hints": [
            "本机全局配置对所有项目生效：" + roles_path,
            "对话入口：/dev-agents",
            "state.yaml 与 external-agents-state.json 不可在此编辑",
        ],
    }


CONFIG_CSS = (
    ".cfg-wrap{max-width:1100px}.cfg-card{background:#fff;border:1px solid #d6dbe4;border-radius:8px;"
    "padding:14px 16px;margin:14px 0}.cfg-card h3{margin:0 0 8px;font-size:16px}"
    ".cfg-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}"
    "label.f{display:block;font-size:12px;color:#556;margin-bottom:2px}"
    "input[type=text],input[type=number],select,textarea{width:100%;box-sizing:border-box;padding:6px 8px;"
    "border:1px solid #cfd6e6;border-radius:4px;font-size:13px}"
    "textarea{min-height:160px;font-family:ui-monospace,Menlo,Consolas,monospace}"
    ".row{margin:8px 0}.btn{display:inline-block;background:#1f2a44;color:#fff;border:0;border-radius:4px;"
    "padding:7px 12px;font-size:13px;cursor:pointer;margin:4px 6px 4px 0}.btn.sec{background:#5a6a8a}"
    ".btn.warn{background:#a13}.btn:disabled{opacity:.5}"
    ".banner{padding:8px 12px;border-radius:6px;margin:10px 0;font-size:13px}"
    ".banner.ok{background:#e5f6e5;color:#1d5e1d}.banner.err{background:#fde2e1;color:#8a1c13}"
    ".banner.info{background:#e8eefc;color:#1f2a44}.muted{color:#778;font-size:12px}"
    ".same-fam{color:#8a1c13;font-size:12px}table.cfg{width:100%;border-collapse:collapse;font-size:13px}"
    "table.cfg th,table.cfg td{border:1px solid #e3e8f2;padding:6px 8px;text-align:left;vertical-align:top}"
)


def _config_js():
    return Path(__file__).with_name("_dashboard_config.js").read_text(encoding="utf-8")


def render_config_page(project, project_key, csrf_token, home=None, port=None, serve_state=None):
    data = build_config_payload(project, home=home, serve_state=serve_state)
    payload_js = json.dumps(json.dumps(data, ensure_ascii=False), ensure_ascii=False)
    base = "/p/%s/" % project_key
    api = base + "api/"
    try:
        js = _config_js()
    except Exception:
        js = "document.getElementById('app').textContent='配置脚本缺失';"
    parts = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>开发体系 · 配置</title>",
        "<style>body{font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;margin:0;background:#f6f7f9;color:#222;line-height:1.55}"
        "header{background:#1f2a44;color:#fff;padding:18px 28px}header h1{margin:0 0 4px;font-size:22px}"
        "header p{margin:2px 0;font-size:13px;color:#cfd6e6}"
        "nav{background:#fff;border-bottom:1px solid #ddd;padding:8px 28px;position:sticky;top:0}"
        "nav a{margin-right:16px;color:#1f2a44;text-decoration:none;font-size:14px}"
        "main{padding:16px 28px 40px}code{background:#eef1f6;padding:0 3px;border-radius:3px}" + CONFIG_CSS + "</style></head><body>",
        "<header><h1>配置</h1>",
        "<p>%s ｜ 只监听本机 127.0.0.1 ｜ 保存前自动备份</p>" % (
            "模式：仅本机全局配置（不是已初始化的项目）" if project is None else ("项目：" + esc(str(project)))
        ),
        "<p>在现有 dashboard 服务内编辑；看板/记忆等其它区域仍只读。</p></header>",
        '<nav><a href="%s">返回看板</a><a href="#global">本机全局</a><a href="#project">当前项目</a><a href="#models">本机模型</a></nav>' % esc(base),
        '<main class="cfg-wrap"><div id="banner"></div>',
        '<p class="muted">保存生成 .bak 备份；非法值拒绝写入。不编辑 state.yaml / external-agents-state.json。</p>',
        '<div id="app">加载中…</div></main><script>',
        "window.__CFG__ = JSON.parse(%s);" % payload_js,
        "window.__CSRF__ = %s;" % json.dumps(csrf_token),
        "window.__API__ = %s;" % json.dumps(api),
        "window.__BASE__ = %s;" % json.dumps(base),
        js,
        "</script></body></html>",
    ]
    return chr(10).join(parts)


def _json_response(handler, code, obj):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    if handler.command != "HEAD":
        handler.wfile.write(data)


def _read_json_body(handler, max_bytes=2000000):
    length = int(handler.headers.get("Content-Length") or 0)
    if length <= 0 or length > max_bytes:
        return None, "请求体过大或为空"
    raw = handler.rfile.read(length)
    try:
        return json.loads(raw.decode("utf-8")), None
    except Exception as e:
        return None, "JSON 无效：%s" % e


def origin_ok(handler, port):
    origin = (handler.headers.get("Origin") or "").strip()
    if not origin:
        return True
    allowed = {"http://127.0.0.1:%s" % port, "http://localhost:%s" % port}
    return origin in allowed


def token_ok(handler, csrf_token):
    got = (handler.headers.get("X-Dev-Dashboard-Token") or "").strip()
    return bool(csrf_token) and secrets.compare_digest(got, csrf_token)


def _header_preserve_dump(original_text, data):
    header_lines = []
    for line in original_text.splitlines():
        if line.startswith("#") or line.strip() == "":
            header_lines.append(line)
        else:
            break
    body = engines.dump_nested_yaml(data)
    return chr(10).join(header_lines).rstrip() + chr(10) + body + chr(10)


def handle_config_api(handler, project, action, csrf_token, port, home=None, serve_state=None):
    if not handler._host_ok():
        _json_response(handler, 403, {"ok": False, "error": "只接受 127.0.0.1 / localhost"})
        return True
    if not origin_ok(handler, port):
        _json_response(handler, 403, {"ok": False, "error": "跨站 Origin 被拒绝"})
        return True
    if not token_ok(handler, csrf_token):
        _json_response(handler, 403, {"ok": False, "error": "缺少或错误的 X-Dev-Dashboard-Token"})
        return True
    body, err = _read_json_body(handler)
    if err:
        _json_response(handler, 400, {"ok": False, "error": err})
        return True
    body = body or {}

    def refresh():
        return build_config_payload(project, home=home, serve_state=serve_state)

    if action == "scan":
        try:
            cfg, _ = router.load_roles_config_file(engines.roles_config_path(home))
            scanned = engines.scan_local(home=home, roles_cfg=cfg)
            state = engines.update_state_from_scan(engines.load_state(home), scanned, None)
            engines.save_state(home, state)
            _json_response(handler, 200, {"ok": True, "data": refresh()})
        except Exception as e:
            _json_response(handler, 500, {"ok": False, "error": str(e)})
        return True

    if action == "probe":
        tool = body.get("tool")
        if not tool:
            _json_response(handler, 400, {"ok": False, "error": "需要 tool"})
            return True
        try:
            import external_agents as ea
            result = ea.cmd_probe(home, tool=tool, all_tools=False, dry_run=False)
            _json_response(handler, 200, {"ok": True, "result": result, "data": refresh()})
        except Exception as e:
            _json_response(handler, 500, {"ok": False, "error": str(e)})
        return True

    if action == "recommend":
        try:
            state = engines.load_state(home)
            scanned = engines.scan_local(home=home)
            models_info = engines.list_models(home=home)
            rec = router.recommend_from_scan(scanned, state=state, home=home, models_info=models_info)
            rec = {k: v for k, v in rec.items() if not str(k).startswith("_")}
            _json_response(handler, 200, {"ok": True, "recommend": rec})
        except Exception as e:
            _json_response(handler, 500, {"ok": False, "error": str(e)})
        return True

    if action == "save-roles":
        engines.system_dir(home).mkdir(parents=True, exist_ok=True)
        updates = body.get("updates") or {}
        domains = body.get("domains")
        tools = body.get("tools")
        skip_probe = bool(body.get("skip_probe"))
        path = engines.roles_config_path(home)
        upd_list = list(updates.items()) if isinstance(updates, dict) else []
        res = router.apply_roles_updates(path, upd_list, probe=True, home=home, skip_probe=skip_probe)
        if not res.get("ok"):
            _json_response(handler, 400, res)
            return True
        if domains is not None or tools is not None:
            original = Path(path).read_text(encoding="utf-8")
            raw = engines.load_nested_yaml(original)
            cfg = router.normalize_roles_config(raw)
            if domains is not None:
                if not isinstance(domains, dict):
                    _json_response(handler, 400, {"ok": False, "errors": [{"msg": "domains 必须是对象"}]})
                    return True
                cfg["domains"] = domains
            if tools is not None:
                if not isinstance(tools, dict):
                    _json_response(handler, 400, {"ok": False, "errors": [{"msg": "tools 必须是对象"}]})
                    return True
                if router._find_secret_keys(tools):
                    _json_response(handler, 400, {"ok": False, "errors": [{"msg": "tools 含疑似凭证字段"}]})
                    return True
                cfg["tools"] = tools
            model_errs = router.validate_slot_models(cfg)
            if model_errs:
                _json_response(handler, 400, {"ok": False, "errors": model_errs})
                return True
            payload = {k: v for k, v in cfg.items() if not str(k).startswith("_")}
            text = _header_preserve_dump(original, payload)
            res["backup"] = router.atomic_write_text(path, text, backup=True)
        res["data"] = refresh()
        _json_response(handler, 200, res)
        return True

    if action == "save-roles-raw":
        engines.system_dir(home).mkdir(parents=True, exist_ok=True)
        text = body.get("text")
        if text is None:
            _json_response(handler, 400, {"ok": False, "error": "需要 text"})
            return True
        res = router.save_roles_raw(engines.roles_config_path(home), text, home=home,
                                    skip_probe=bool(body.get("skip_probe")))
        if res.get("ok"):
            res["data"] = refresh()
            _json_response(handler, 200, res)
        else:
            _json_response(handler, 400, res)
        return True

    if action == "save-project":
        if project is None or not (Path(project) / ".dev").is_dir():
            _json_response(handler, 400, {"ok": False, "error": "当前不是已初始化项目，无法保存项目配置"})
            return True
        updates = body.get("updates") or {}
        key_files = body.get("key_files")
        packs = body.get("packs")
        scalar_updates = {k: v for k, v in updates.items() if k not in ("guard.key_files", "packs")}
        res = router.apply_project_config_updates(project, updates=scalar_updates)
        if not res.get("ok"):
            _json_response(handler, 400, res)
            return True
        if key_files is not None or packs is not None:
            p = Path(project).resolve() / ".dev" / "config.yaml"
            original = p.read_text(encoding="utf-8")
            data = engines.load_nested_yaml(original)
            if not isinstance(data, dict):
                data = {}
            if key_files is not None:
                data.setdefault("guard", {})
                if not isinstance(data.get("guard"), dict):
                    data["guard"] = {}
                data["guard"]["key_files"] = list(key_files)
            if packs is not None:
                data["packs"] = list(packs)
            if router._find_secret_keys(data):
                _json_response(handler, 400, {"ok": False, "errors": [{"msg": "含疑似凭证字段"}]})
                return True
            text = _header_preserve_dump(original, data)
            res["backup"] = router.atomic_write_text(p, text, backup=True)
        res["data"] = refresh()
        _json_response(handler, 200, res)
        return True

    if action == "save-project-raw":
        if project is None or not (Path(project) / ".dev").is_dir():
            _json_response(handler, 400, {"ok": False, "error": "当前不是已初始化项目，无法保存项目配置"})
            return True
        text = body.get("text")
        if text is None:
            _json_response(handler, 400, {"ok": False, "error": "需要 text"})
            return True
        res = router.apply_project_config_updates(project, raw_text=text)
        if res.get("ok"):
            res["data"] = refresh()
            _json_response(handler, 200, res)
        else:
            _json_response(handler, 400, res)
        return True

    if action == "list-projects":
        items = PREF.list_projects(home=home) if PREF else []
        _json_response(handler, 200, {"ok": True, "projects": items, "data": refresh()})
        return True

    if action == "unregister-project":
        if PREF is None:
            _json_response(handler, 500, {"ok": False, "error": "登记模块不可用"})
            return True
        path = body.get("path")
        if not path:
            _json_response(handler, 400, {"ok": False, "error": "需要 path"})
            return True
        res = PREF.unregister_project(path, home=home)
        _json_response(handler, 200, {"ok": True, "result": res, "data": refresh()})
        return True

    if action == "save-project-routing":
        if project is None or not (Path(project) / ".dev").is_dir():
            _json_response(handler, 400, {"ok": False, "error": "当前不是已初始化项目"})
            return True
        extra_roots = []
        if serve_state:
            if serve_state.get("initial") is not None:
                extra_roots.append(serve_state["initial"])
            for v in (serve_state.get("allowed") or {}).values():
                if v is not None:
                    extra_roots.append(v)
        if PREF is not None and not PREF.is_allowed_project(project, home=home, extra_roots=extra_roots):
            _json_response(handler, 403, {"ok": False, "error": "项目不在允许列表"})
            return True
        pth = Path(project).resolve() / ".dev" / "config.yaml"
        if not pth.exists():
            _json_response(handler, 400, {"ok": False, "errors": [{"msg": "没有 .dev/config.yaml，不擅自创建"}], "missing": True})
            return True
        original = pth.read_text(encoding="utf-8")
        try:
            data = engines.load_nested_yaml(original)
        except Exception as e:
            _json_response(handler, 400, {"ok": False, "errors": [{"msg": str(e)}]})
            return True
        if not isinstance(data, dict):
            data = {}
        routing = copy.deepcopy(data.get("routing") if isinstance(data.get("routing"), dict) else {})
        for k in body.get("clear_keys") or []:
            _delete_path(routing, str(k))
        sets = body.get("set") or {}
        if isinstance(sets, dict):
            for k, v in sets.items():
                _set_path(routing, str(k), v)
        if body.get("routing") is not None:
            if not isinstance(body.get("routing"), dict):
                _json_response(handler, 400, {"ok": False, "errors": [{"msg": "routing 必须是对象"}]})
                return True
            routing = body.get("routing")
        if routing:
            data["routing"] = routing
        else:
            data.pop("routing", None)
        if router._find_secret_keys(data):
            _json_response(handler, 400, {"ok": False, "errors": [{"msg": "含疑似凭证字段"}]})
            return True
        text2 = _header_preserve_dump(original, data)
        bak = router.atomic_write_text(pth, text2, backup=True)
        _json_response(handler, 200, {"ok": True, "backup": bak, "data": refresh()})
        return True

    _json_response(handler, 404, {"ok": False, "error": "未知 API：%s" % action})
    return True



def _set_path(obj, path, value):
    parts = str(path).split(".")
    cur = obj
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        if last:
            if part in ("enabled", "prefer_cross_family", "dynamic_tiers", "auto_escalation", "drift_hints"):
                if isinstance(value, str):
                    value = value.strip().lower() in ("1", "true", "yes", "on")
            cur[part] = value
        else:
            if part not in cur or not isinstance(cur.get(part), dict):
                cur[part] = {}
            cur = cur[part]

def _delete_path(obj, path):
    parts = str(path).split(".")
    cur = obj
    for i, part in enumerate(parts):
        if not isinstance(cur, dict) or part not in cur:
            return False
        if i == len(parts) - 1:
            del cur[part]
            return True
        cur = cur[part]
    return False
