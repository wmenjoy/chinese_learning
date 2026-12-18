#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本机已初始化项目登记（system-v31）。

只记录项目名、绝对路径、登记/最近打开时间；绝不存放项目配置内容。
位置始终是用户主目录 ~/.dev-system/projects.yaml（或 DEV_SYSTEM_HOME），与体系是项目级还是用户级安装无关。
save 时按需创建 ~/.dev-system/，但绝不把体系本体安装进去。
文件：~/.dev-system/projects.yaml（可用 DEV_SYSTEM_HOME 覆写）。
"""
from __future__ import annotations

import datetime
import os
import re
from pathlib import Path

try:
    import cli_engines as engines
except Exception:
    engines = None

PROJECTS_NAME = "projects.yaml"


def system_dir(home=None):
    if home is not None:
        return Path(home).expanduser() / ".dev-system"
    env = os.environ.get("DEV_SYSTEM_HOME")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".dev-system"


def projects_path(home=None):
    return system_dir(home) / PROJECTS_NAME


def now_iso():
    return datetime.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


def _load_yaml(text):
    if engines is not None:
        return engines.load_nested_yaml(text)
    # minimal fallback
    data = {"projects": []}
    return data


def _dump_yaml(data):
    header = [
        "# 本机已初始化项目登记（system-v31）。",
        "# 只记项目名、绝对路径、时间；项目配置仍在各项目 .dev/config.yaml，绝不搬到这里。",
    ]
    if engines is not None:
        body = engines.dump_nested_yaml({"version": data.get("version", 1), "projects": data.get("projects") or []})
        return chr(10).join(header) + chr(10) + body + chr(10)
    # extremely small fallback writer
    lines = list(header) + ["version: 1", "projects:"]
    for it in data.get("projects") or []:
        lines.append("- name: %s" % (it.get("name") or ""))
        lines.append("  path: %s" % (it.get("path") or ""))
        if it.get("registered_at"):
            lines.append("  registered_at: %s" % it["registered_at"])
        if it.get("last_opened_at"):
            lines.append("  last_opened_at: %s" % it["last_opened_at"])
    return chr(10).join(lines) + chr(10)


def load_projects(home=None):
    p = projects_path(home)
    if not p.exists():
        return {"version": 1, "projects": []}
    try:
        raw = _load_yaml(p.read_text(encoding="utf-8"))
    except Exception:
        return {"version": 1, "projects": []}
    projects = []
    if isinstance(raw, dict) and isinstance(raw.get("projects"), list):
        for it in raw["projects"]:
            if not isinstance(it, dict):
                continue
            path = str(it.get("path") or "").strip()
            if not path:
                continue
            name = str(it.get("name") or Path(path).name)
            projects.append({
                "name": name,
                "path": str(Path(path).expanduser().resolve()) if path else "",
                "registered_at": str(it.get("registered_at") or ""),
                "last_opened_at": str(it.get("last_opened_at") or ""),
            })
    return {"version": int((raw or {}).get("version") or 1) if isinstance(raw, dict) else 1, "projects": projects}


def save_projects(data, home=None):
    p = projects_path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = _dump_yaml(data if isinstance(data, dict) else {"version": 1, "projects": []})
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os = __import__("os")
    os.replace(str(tmp), str(p))
    return str(p)


def list_projects(home=None, annotate=True):
    data = load_projects(home)
    out = []
    for it in data.get("projects") or []:
        row = dict(it)
        path = Path(row.get("path") or "")
        exists = path.is_dir()
        has_dev = exists and (path / ".dev").is_dir()
        row["exists"] = exists
        row["has_dev"] = has_dev
        if annotate:
            if not exists:
                row["status"] = "路径不存在"
            elif not has_dev:
                row["status"] = "缺少 .dev/"
            else:
                row["status"] = "可用"
        out.append(row)
    return out


def register_project(project_dir, home=None, name=None, touch_opened=True):
    """登记或刷新一个已初始化项目。要求目录存在且含 .dev/。"""
    root = Path(project_dir).expanduser().resolve()
    if not root.is_dir():
        return {"ok": False, "error": "目录不存在：%s" % root}
    if not (root / ".dev").is_dir():
        return {"ok": False, "error": "不是已初始化项目（缺少 .dev/）：%s" % root}
    data = load_projects(home)
    projects = data.get("projects") or []
    path_s = str(root)
    now = now_iso()
    found = None
    for it in projects:
        if it.get("path") == path_s:
            found = it
            break
    if found is None:
        found = {
            "name": name or root.name,
            "path": path_s,
            "registered_at": now,
            "last_opened_at": now if touch_opened else "",
        }
        projects.append(found)
    else:
        if name:
            found["name"] = name
        if not found.get("registered_at"):
            found["registered_at"] = now
        if touch_opened:
            found["last_opened_at"] = now
    data["projects"] = projects
    data["version"] = 1
    save_projects(data, home=home)
    return {"ok": True, "project": found, "path": str(projects_path(home))}


def unregister_project(project_dir=None, path=None, home=None):
    target = str(Path(project_dir or path).expanduser().resolve())
    data = load_projects(home)
    before = len(data.get("projects") or [])
    data["projects"] = [it for it in (data.get("projects") or []) if it.get("path") != target]
    save_projects(data, home=home)
    return {"ok": True, "removed": before - len(data["projects"]), "path": target}


def is_allowed_project(project_dir, home=None, extra_roots=None):
    """当前启动项目或已登记且含 .dev/ 的项目才允许。"""
    try:
        root = Path(project_dir).expanduser().resolve()
    except Exception:
        return False
    if not root.is_dir() or not (root / ".dev").is_dir():
        return False
    path_s = str(root)
    for x in (extra_roots or []):
        try:
            if str(Path(x).expanduser().resolve()) == path_s:
                return True
        except Exception:
            pass
    for it in list_projects(home=home, annotate=False):
        if it.get("path") == path_s and it.get("has_dev"):
            return True
    # list_projects annotate False may not set has_dev - check again
    for it in load_projects(home).get("projects") or []:
        if it.get("path") == path_s and (Path(path_s) / ".dev").is_dir():
            return True
    return False

