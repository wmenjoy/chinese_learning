#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""模型/引擎路由决策层（system-v31）：纯策略、零副作用优先。

职责：三级开关、6 阶段归口、light/standard/deep 分档、开放 domains、
双线容错（fallback vs auto_escalation）、attempt_id 审计。
引擎探活/扫描见 cli_engines.py。
"""
from __future__ import annotations

import copy
import hashlib
import os
import shutil
import uuid
from pathlib import Path

import cli_engines as engines

HOST_SUBAGENT = engines.HOST_SUBAGENT

# ---- 6 核心阶段（产品/研发/运维全覆盖）----
CORE_STAGES = ("planning", "research", "implement", "debug", "verify", "review")
# v29 兼容：verify_review 仍可作为阶段名解析
LEGACY_STAGES = ("planning", "research", "implement", "verify_review")

STAGE_MIN_TIER = {
    "planning": "standard",
    "research": "light",
    "implement": "light",
    "debug": "standard",
    "verify": "light",
    "review": "standard",
    "verify_review": "standard",
    "orchestration": None,  # 主会话编排，不外派
}

STAGE_ALIASES = {
    "clarify": "planning", "spec": "planning", "plan": "planning", "planning": "planning",
    "docs": "planning", "explore": "planning",
    "research": "research", "triage": "research",
    "implement": "implement", "prototype": "implement", "scaffold": "implement",
    "refactor": "implement", "deps": "implement",
    "debug": "debug", "issue": "debug",
    "verify": "verify", "release": "verify",
    "review": "review", "finish": "review",
    "verify_review": "verify_review",
}

# 全量 dev-* 技能归口（目录内技能必须 100% 命中；由测试守护）
SKILL_STAGE_MAP = {
    # planning
    "dev-explore": "planning",
    "dev-clarify": "planning",
    "dev-spec": "planning",
    "dev-plan": "planning",
    "dev-docs": "planning",
    # research
    "dev-research": "research",
    "dev-triage": "research",
    # implement
    "dev-implement": "implement",
    "dev-prototype": "implement",
    "dev-scaffold": "implement",
    "dev-refactor": "implement",
    "dev-deps": "implement",
    # debug
    "dev-debug": "debug",
    "dev-issue": "debug",
    # verify
    "dev-verify": "verify",
    "dev-release": "verify",
    # review
    "dev-review": "review",
    "dev-finish": "review",
    # orchestration（主会话，不外派）
    "dev-entry": "orchestration",
    "dev-start": "orchestration",
    "dev-continue": "orchestration",
    "dev-dispatch": "orchestration",
    "dev-router": "orchestration",
    "dev-agents": "orchestration",
    "dev-init": "orchestration",
    "dev-status": "orchestration",
    "dev-retro": "orchestration",
    "dev-archive": "orchestration",
    "dev-handoff": "orchestration",
    "dev-session": "orchestration",
    "dev-packs": "orchestration",
    "dev-import": "orchestration",
    "dev-extract": "orchestration",
    "dev-dump": "orchestration",
    "dev-learn": "orchestration",
    "dev-improve": "orchestration",
}

TIER_ORDER = ("light", "standard", "deep")
TIER_ALIASES = {
    "light": "light", "fast": "light", "low": "light",
    "standard": "standard", "medium": "standard", "mid": "standard", "normal": "standard",
    "deep": "deep", "strong": "deep", "high": "deep",
}

FEATURE_DEFAULTS = {
    "dynamic_tiers": True,
    "auto_escalation": True,
    "drift_hints": True,
}

DEFAULT_MAX_PARALLEL = 4
DEFAULT_MAX_RETRIES = 3


def normalize_tier(name, default=None):
    if name is None or name == "":
        return default
    key = str(name).strip().lower().replace("-", "_")
    return TIER_ALIASES.get(key) or TIER_ALIASES.get(str(name).strip()) or default


def tier_index(name):
    t = normalize_tier(name)
    if t not in TIER_ORDER:
        return -1
    return TIER_ORDER.index(t)


def raise_tier(name):
    t = normalize_tier(name) or "light"
    i = tier_index(t)
    if i < 0:
        return "standard"
    if i >= len(TIER_ORDER) - 1:
        return TIER_ORDER[-1]
    return TIER_ORDER[i + 1]


def apply_min_tier(requested, stage):
    req = normalize_tier(requested)
    floor = STAGE_MIN_TIER.get(stage)
    floor = normalize_tier(floor) if floor else None
    if not req and not floor:
        return None
    if not req:
        return floor
    if not floor:
        return req
    return req if tier_index(req) >= tier_index(floor) else floor


def normalize_stage(name):
    if not name:
        return None
    key = str(name).strip().lower().replace("-", "_")
    zh = {
        "规划": "planning", "架构": "planning", "澄清": "planning", "规格": "planning",
        "调研": "research", "实现": "implement", "调试": "debug",
        "验证": "verify", "审查": "review",
    }
    if name in zh:
        return zh[name]
    if key in STAGE_ALIASES:
        return STAGE_ALIASES[key]
    if key in SKILL_STAGE_MAP:
        return SKILL_STAGE_MAP[key]
    # bare skill without dev- prefix
    sk = "dev-" + key if not key.startswith("dev_") and not key.startswith("dev-") else key.replace("_", "-")
    if sk in SKILL_STAGE_MAP:
        return SKILL_STAGE_MAP[sk]
    return None


def stage_for_skill(skill):
    if not skill:
        return None
    key = str(skill).strip().lower()
    if key in SKILL_STAGE_MAP:
        return SKILL_STAGE_MAP[key]
    if not key.startswith("dev-"):
        key2 = "dev-" + key
        if key2 in SKILL_STAGE_MAP:
            return SKILL_STAGE_MAP[key2]
    return normalize_stage(skill)


def all_mapped_skills():
    return sorted(SKILL_STAGE_MAP.keys())


def _ensure_slot(obj):
    if not isinstance(obj, dict):
        return {"tool": HOST_SUBAGENT, "model": "", "effort": ""}
    tool = obj.get("tool") or HOST_SUBAGENT
    model = obj.get("model") if obj.get("model") is not None else ""
    effort = obj.get("effort") if obj.get("effort") is not None else ""
    return {"tool": str(tool), "model": "" if model is None else str(model),
            "effort": "" if effort is None else str(effort)}


def _default_external_routing(enabled=False):
    return {
        "enabled": bool(enabled),
        "max_parallel_workers": DEFAULT_MAX_PARALLEL,
        "max_retries_per_task": DEFAULT_MAX_RETRIES,
        "features": dict(FEATURE_DEFAULTS),
    }


def default_roles_config(available_tools=None, version=2):
    """按常识生成默认路由。available_tools: verified 工具名。"""
    avail = [t for t in (available_tools or []) if t]

    def pick(*names):
        for n in names:
            if n in avail:
                return n
        return avail[0] if avail else ""

    # setup 向导可用 hint_profile，但最终仍写入用户可改的 tiers/stages，不定死品牌档位
    deep = pick("claude", "gemini", "codex", "opencode")
    light = pick("codex", "opencode", "claude", "gemini")
    other_deep = pick(*[x for x in ("gemini", "claude", "codex") if x != deep]) or pick("codex", "opencode")
    review_primary = other_deep if other_deep and other_deep != light else pick("gemini", "claude", "codex")
    review_fallback = deep if deep != review_primary else pick("codex", "opencode")

    def slot(tool, model="", effort=""):
        return {"tool": tool or HOST_SUBAGENT, "model": model or "", "effort": effort or ""}

    stages = {
        "planning": {"primary": slot(deep), "fallback": slot(light if light != deep else pick("opencode", "codex")), "min_tier": "standard"},
        "research": {"primary": slot(deep), "fallback": slot(light), "min_tier": "light"},
        "implement": {"primary": slot(light), "fallback": slot(deep if deep != light else pick("opencode", "claude")), "min_tier": "light"},
        "debug": {"primary": slot(deep), "fallback": slot(light), "min_tier": "standard"},
        "verify": {"primary": slot(light), "fallback": slot(deep), "min_tier": "light"},
        "review": {"primary": slot(review_primary), "fallback": slot(review_fallback), "min_tier": "standard", "prefer_cross_family": True},
        # v29 兼容别名阶段
        "verify_review": {"primary": slot(review_primary), "fallback": slot(review_fallback), "min_tier": "standard"},
    }
    tiers = {
        "light": {"primary": slot(light), "fallback": slot(deep if deep != light else pick("opencode", "claude"))},
        "standard": {"primary": slot(deep if deep else light), "fallback": slot(light)},
        "deep": {"primary": slot(deep), "fallback": slot(other_deep if other_deep != deep else light)},
    }
    domains = {}
    if "agy" in avail:
        # 保留 v29 测试期望的键名；同时注释示例见模板
        domains["ui-交互"] = {"primary": slot("agy"), "fallback": slot(light)}
    return {
        "version": int(version),
        "stale_after_days": 30,
        "external_routing": _default_external_routing(enabled=bool(avail)),
        "tiers": tiers,
        "stages": stages,
        "domains": domains,
        "tools": {},
    }


ROLES_HEADER = [
    "# 外部 CLI 执行引擎的阶段/档位路由（声明式，可手改）。system-v31。",
    "# 【三层边界】本文件=执行层；内容层内部角色在 agents/*.md；本机可用性在 external-agents-state.json。",
    "# 由 /dev-agents setup 首次生成；refresh / install / probe 绝不会覆盖；仅 setup --force 先备份再写。",
    "# system-v31：dashboard 配置区 / set-tier|set-stage|set-domain 可改；model 严禁中文占位词。",
    "# model 留空 = 跟随该 CLI 默认最新模型。最终兜底 host_subagent。",
    "# 三级开关见 external_routing.enabled / features.* ；项目级可在 .dev/config.yaml 的 routing: 覆盖。",
]


def normalize_roles_config(data):
    """补齐缺省字段；兼容 v29（version 1 / 无 external_routing / 仅 4 阶段）。不写盘。"""
    if not isinstance(data, dict):
        data = {}
    out = {
        "version": int(data.get("version") or 1),
        "stale_after_days": int(data.get("stale_after_days") or 30),
        "external_routing": {},
        "tiers": {},
        "stages": {},
        "domains": {},
        "tools": {},
    }
    # external_routing
    er_in = data.get("external_routing") if isinstance(data.get("external_routing"), dict) else {}
    features_in = er_in.get("features") if isinstance(er_in.get("features"), dict) else {}
    features = dict(FEATURE_DEFAULTS)
    for k in FEATURE_DEFAULTS:
        if k in features_in:
            features[k] = bool(features_in[k])
    # enabled 兼容：显式字段优先；否则若已有非空 stages 配置则视为启用
    if "enabled" in er_in:
        enabled = bool(er_in.get("enabled"))
    else:
        stages_probe = data.get("stages") if isinstance(data.get("stages"), dict) else {}
        enabled = bool(stages_probe)  # v29 YAML 有 stages 即视为启用
    out["external_routing"] = {
        "enabled": enabled,
        "max_parallel_workers": int(er_in.get("max_parallel_workers") or DEFAULT_MAX_PARALLEL),
        "max_retries_per_task": int(er_in.get("max_retries_per_task") or DEFAULT_MAX_RETRIES),
        "features": features,
    }

    defaults = default_roles_config([])
    # tiers
    tiers_in = data.get("tiers") if isinstance(data.get("tiers"), dict) else {}
    for tname in TIER_ORDER:
        block = tiers_in.get(tname) if isinstance(tiers_in.get(tname), dict) else {}
        # also accept aliases as keys in file
        if not block:
            for alias, canon in TIER_ALIASES.items():
                if canon == tname and alias in tiers_in and isinstance(tiers_in.get(alias), dict):
                    block = tiers_in[alias]
                    break
        if block:
            out["tiers"][tname] = {
                "primary": _ensure_slot(block.get("primary")),
                "fallback": _ensure_slot(block.get("fallback")),
            }
        elif tiers_in:
            # tiers section exists but this tier missing -> host
            out["tiers"][tname] = {"primary": _ensure_slot({}), "fallback": _ensure_slot({})}
        else:
            out["tiers"][tname] = {
                "primary": _ensure_slot(defaults["tiers"][tname]["primary"]),
                "fallback": _ensure_slot(defaults["tiers"][tname]["fallback"]),
            }
            if not tiers_in:
                out["tiers"][tname] = {"primary": _ensure_slot({}), "fallback": _ensure_slot({})}

    stages_in = data.get("stages") if isinstance(data.get("stages"), dict) else {}
    # ensure all core + legacy verify_review
    stage_keys = list(CORE_STAGES) + ["verify_review"]
    for st in stage_keys:
        block = stages_in.get(st) if isinstance(stages_in.get(st), dict) else {}
        # v29: debug/verify/review may be missing — synthesize from implement / verify_review
        if not block:
            if st == "debug" and isinstance(stages_in.get("implement"), dict):
                block = dict(stages_in.get("implement") or {})
            elif st in ("verify", "review") and isinstance(stages_in.get("verify_review"), dict):
                block = dict(stages_in.get("verify_review") or {})
            elif st == "verify_review":
                # build from review or verify if present
                block = dict(stages_in.get("review") or stages_in.get("verify") or {})
        prim = _ensure_slot(block.get("primary") if block else None)
        fb = _ensure_slot(block.get("fallback") if block else None)
        if not stages_in:
            prim = {"tool": HOST_SUBAGENT, "model": "", "effort": ""}
            fb = {"tool": HOST_SUBAGENT, "model": "", "effort": ""}
        min_tier = normalize_tier(block.get("min_tier") if block else None) or STAGE_MIN_TIER.get(st) or "light"
        entry = {"primary": prim, "fallback": fb, "min_tier": min_tier}
        if block.get("prefer_cross_family") or st == "review":
            entry["prefer_cross_family"] = bool(block.get("prefer_cross_family")) if "prefer_cross_family" in (block or {}) else (st == "review")
        out["stages"][st] = entry

    domains_in = data.get("domains") if isinstance(data.get("domains"), dict) else {}
    for dk, dv in domains_in.items():
        if not isinstance(dv, dict):
            continue
        # skip commented-style disabled markers
        if dv.get("enabled") is False:
            continue
        out["domains"][str(dk)] = {
            "primary": _ensure_slot(dv.get("primary")),
            "fallback": _ensure_slot(dv.get("fallback")),
        }
        if dv.get("min_tier"):
            out["domains"][str(dk)]["min_tier"] = normalize_tier(dv.get("min_tier"))

    tools_in = data.get("tools") if isinstance(data.get("tools"), dict) else {}
    for tk, tv in tools_in.items():
        if isinstance(tv, dict):
            out["tools"][str(tk)] = dict(tv)
    if isinstance(data.get("roles"), list):
        out["roles"] = data["roles"]
    return out


def load_roles_config_file(path):
    p = Path(path)
    if not p.exists():
        return normalize_roles_config({}), None
    try:
        raw = engines.load_nested_yaml(p.read_text(encoding="utf-8"))
        return normalize_roles_config(raw), None
    except engines.YamlError as e:
        cfg = normalize_roles_config({})
        msg = "YAML 错误"
        if e.line:
            msg += "（第 %s 行）" % e.line
        if e.key:
            msg += " key=%s" % e.key
        msg += "：%s" % e
        return cfg, msg
    except Exception as e:
        return normalize_roles_config({}), "读取配置失败：%s" % e


def write_roles_config_file(path, cfg, header=None, force=False):
    """写入 roles YAML。若文件已存在且 force=False，拒绝覆盖，返回 skipped。"""
    p = Path(path)
    if p.exists() and not force:
        return {"wrote": False, "skipped_existing": True, "path": str(p)}
    backup = None
    if p.exists() and force:
        backup = str(p) + ".bak." + engines.now_stamp()
        Path(backup).write_bytes(p.read_bytes())
    p.parent.mkdir(parents=True, exist_ok=True)
    body = engines.dump_nested_yaml(cfg)
    hdr = list(header or ROLES_HEADER)
    text = "\n".join(hdr) + "\n" + body
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)
    return {"wrote": True, "skipped_existing": False, "path": str(p), "backup": backup}


def load_project_routing(project_dir):
    if not project_dir:
        return {}, None
    p = Path(project_dir) / ".dev" / "config.yaml"
    if not p.exists():
        return {}, None
    try:
        data = engines.load_nested_yaml(p.read_text(encoding="utf-8"))
        routing = data.get("routing") if isinstance(data, dict) else None
        if routing is None:
            return {}, None
        if not isinstance(routing, dict):
            return {}, "项目 routing 必须是映射"
        return routing, None
    except Exception as e:
        return {}, "项目配置读取失败：%s" % e


def merge_routing(base, project_routing):
    out = copy.deepcopy(base) if base else normalize_roles_config({})
    if not project_routing:
        return out
    if "stale_after_days" in project_routing:
        try:
            out["stale_after_days"] = int(project_routing["stale_after_days"])
        except Exception:
            pass
    # project-level enabled
    if "enabled" in project_routing:
        out.setdefault("external_routing", _default_external_routing())
        out["external_routing"]["enabled"] = bool(project_routing.get("enabled"))
    if isinstance(project_routing.get("external_routing"), dict):
        er = out.setdefault("external_routing", _default_external_routing())
        per = project_routing["external_routing"]
        if "enabled" in per:
            er["enabled"] = bool(per["enabled"])
        if "max_parallel_workers" in per:
            er["max_parallel_workers"] = int(per["max_parallel_workers"])
        if "max_retries_per_task" in per:
            er["max_retries_per_task"] = int(per["max_retries_per_task"])
        if isinstance(per.get("features"), dict):
            er.setdefault("features", dict(FEATURE_DEFAULTS))
            for k, v in per["features"].items():
                if k in FEATURE_DEFAULTS:
                    er["features"][k] = bool(v)
    for section in ("stages", "domains", "tiers", "tools"):
        src = project_routing.get(section)
        if not isinstance(src, dict):
            continue
        dst = out.setdefault(section, {})
        for k, v in src.items():
            if isinstance(v, dict) and isinstance(dst.get(k), dict):
                merged = dict(dst[k])
                merged.update(v)
                if "primary" in v:
                    merged["primary"] = _ensure_slot(v.get("primary"))
                if "fallback" in v:
                    merged["fallback"] = _ensure_slot(v.get("fallback"))
                dst[k] = merged
            elif isinstance(v, dict):
                entry = dict(v)
                if "primary" in v or "fallback" in v:
                    entry["primary"] = _ensure_slot(v.get("primary"))
                    entry["fallback"] = _ensure_slot(v.get("fallback"))
                dst[k] = entry
            else:
                dst[k] = v
    return normalize_roles_config(out)


def is_routing_enabled(cfg, project_routing=None):
    cfg = cfg or {}
    # project hard off
    if project_routing and project_routing.get("enabled") is False:
        return False
    if project_routing and isinstance(project_routing.get("external_routing"), dict):
        if project_routing["external_routing"].get("enabled") is False:
            return False
    er = cfg.get("external_routing") or {}
    return bool(er.get("enabled"))


def feature_enabled(cfg, name, default=True):
    er = (cfg or {}).get("external_routing") or {}
    feats = er.get("features") or {}
    if name in feats:
        return bool(feats[name])
    return bool(default)


def active_domains(cfg=None, home=None, project_dir=None):
    if cfg is None:
        gcfg, _ = load_roles_config_file(engines.roles_config_path(home))
        proj, _ = load_project_routing(project_dir)
        cfg = merge_routing(gcfg, proj)
    domains = cfg.get("domains") or {}
    return sorted([k for k, v in domains.items() if isinstance(v, dict)])


def _host_route(stage="", skill="", reason="routing_disabled", warnings=None, cfg=None):
    er = (cfg or {}).get("external_routing") or {}
    return {
        "ok": True,
        "routing_enabled": False,
        "stage": stage or "",
        "skill": skill or "",
        "domain": "",
        "tool": HOST_SUBAGENT,
        "model": "",
        "effort": "",
        "source": "host_subagent",
        "degraded": False,
        "degraded_reason": reason or "",
        "require_worktree": False,
        "tier": "",
        "requested_tier": "",
        "effective_tier": "",
        "requested_model": "",
        "effective_model": "",
        "attempt_id": "",
        "task_id": "",
        "attempt": 0,
        "max_parallel_workers": int(er.get("max_parallel_workers") or DEFAULT_MAX_PARALLEL),
        "max_retries_per_task": int(er.get("max_retries_per_task") or DEFAULT_MAX_RETRIES),
        "primary": {"tool": HOST_SUBAGENT, "model": "", "effort": ""},
        "fallback": {"tool": HOST_SUBAGENT, "model": "", "effort": ""},
        "warnings": warnings or [],
        "roles_file": "",
        "state_file": "",
    }


def _make_attempt_id(task_id, attempt):
    raw = "%s:%s:%s" % (task_id or "notask", attempt, uuid.uuid4().hex[:8])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def resolve_route(stage=None, domain=None, override=None, home=None, project_dir=None,
                  skill=None, tier=None, task_id=None, attempt=None):
    """优先级：override > domain > tier（受 min_tier 托底）> stage primary > fallback > host。"""
    warnings = []
    skill_name = (skill or "").strip()
    st = None
    if skill_name:
        st = stage_for_skill(skill_name)
        if st == "orchestration":
            return _host_route(stage="orchestration", skill=skill_name, reason="orchestration_skill",
                              warnings=["编排类技能留在主会话，不外派"])
    if stage:
        st = normalize_stage(stage) or st
    if not st:
        return {
            "ok": False, "error": "未知阶段/技能：%s" % (stage or skill), "tool": HOST_SUBAGENT,
            "model": "", "source": "host_subagent", "degraded": False, "require_worktree": False,
            "routing_enabled": False, "warnings": warnings,
        }

    gpath = engines.roles_config_path(home)
    gcfg, gerr = load_roles_config_file(gpath)
    if gerr:
        warnings.append(gerr)
    proj_r, perr = load_project_routing(project_dir)
    if perr:
        warnings.append(perr)
    cfg = merge_routing(gcfg, proj_r)

    if not is_routing_enabled(cfg, proj_r):
        route = _host_route(stage=st, skill=skill_name, reason="routing_disabled", warnings=warnings, cfg=cfg)
        route["roles_file"] = str(gpath)
        route["state_file"] = str(engines.state_path(home))
        return route

    state = engines.load_state(home)
    engines.mark_stale_tools(state, cfg.get("stale_after_days") or 30)

    er = cfg.get("external_routing") or {}
    max_parallel = int(er.get("max_parallel_workers") or DEFAULT_MAX_PARALLEL)
    max_retries = int(er.get("max_retries_per_task") or DEFAULT_MAX_RETRIES)
    use_tiers = feature_enabled(cfg, "dynamic_tiers", True)

    def parse_override(raw):
        if not raw:
            return None, None, None
        # tool:model:effort or tool:model or tool
        parts = str(raw).split(":")
        tool = parts[0].strip() if parts else ""
        model = parts[1].strip() if len(parts) > 1 else ""
        effort = parts[2].strip() if len(parts) > 2 else ""
        return tool, model, effort

    chosen = None
    source = "host_subagent"
    fb = {"tool": HOST_SUBAGENT, "model": "", "effort": ""}
    requested_tier = normalize_tier(tier)
    effective_tier = ""

    stage_block = (cfg.get("stages") or {}).get(st) or {}
    # verify_review / debug etc.
    if not stage_block and st == "verify_review":
        stage_block = (cfg.get("stages") or {}).get("review") or (cfg.get("stages") or {}).get("verify") or {}
    min_tier = normalize_tier(stage_block.get("min_tier")) or STAGE_MIN_TIER.get(st)

    if override:
        ot, om, oe = parse_override(override)
        chosen = {"tool": ot, "model": om or "", "effort": oe or ""}
        source = "override"
        fb = _ensure_slot(stage_block.get("fallback"))
    elif domain and domain in (cfg.get("domains") or {}):
        block = cfg["domains"][domain]
        chosen = _ensure_slot(block.get("primary"))
        source = "domain:%s" % domain
        fb = _ensure_slot(block.get("fallback"))
        if block.get("min_tier"):
            min_tier = normalize_tier(block.get("min_tier")) or min_tier
    elif use_tiers and (requested_tier or min_tier):
        effective_tier = apply_min_tier(requested_tier, st) if (requested_tier or min_tier) else None
        # if user asked light but stage floor is standard -> bump
        if requested_tier and min_tier and tier_index(requested_tier) < tier_index(min_tier):
            warnings.append("请求档位 %s 低于阶段 %s 的 min_tier=%s，已托底" % (requested_tier, st, min_tier))
            effective_tier = min_tier
        elif not effective_tier:
            effective_tier = min_tier or "standard"
        tier_block = (cfg.get("tiers") or {}).get(effective_tier) or {}
        # if tiers empty (all host), fall through to stage
        prim = _ensure_slot(tier_block.get("primary"))
        if prim.get("tool") and prim.get("tool") != HOST_SUBAGENT:
            chosen = prim
            source = "tier:%s" % effective_tier
            fb = _ensure_slot(tier_block.get("fallback"))
        else:
            chosen = _ensure_slot(stage_block.get("primary"))
            source = "stage:%s" % st
            fb = _ensure_slot(stage_block.get("fallback"))
            if not requested_tier:
                effective_tier = ""
    else:
        chosen = _ensure_slot(stage_block.get("primary"))
        source = "stage:%s" % st
        fb = _ensure_slot(stage_block.get("fallback"))

    if chosen is None:
        chosen = {"tool": HOST_SUBAGENT, "model": "", "effort": ""}

    def tool_usable(tool):
        if not tool or tool == HOST_SUBAGENT:
            return True, "host"
        ts = (state.get("tools") or {}).get(tool) or {}
        if ts.get("installed") is False or ts.get("status") == "not_installed":
            if not shutil.which(tool) and not (ts.get("path") and os.path.exists(ts.get("path"))):
                return False, "not_installed"
        status = ts.get("status") or ""
        if status in ("failed", "degraded", "not_installed"):
            return False, status or "failed"
        return True, status or "unknown"

    degraded = False
    reason = ""
    final = dict(chosen)
    ok, why = tool_usable(final.get("tool"))
    if not ok:
        degraded = True
        reason = "primary %s 不可用（%s）" % (final.get("tool"), why)
        ok2, why2 = tool_usable(fb.get("tool"))
        if ok2 and fb.get("tool"):
            final = dict(fb)
            source = source + "->fallback"
            reason += "；已切 fallback=%s" % fb.get("tool")
        else:
            final = {"tool": HOST_SUBAGENT, "model": "", "effort": ""}
            source = "host_subagent"
            reason += "；fallback 亦不可用（%s），兜底 host_subagent" % why2

    if not final.get("tool"):
        final = {"tool": HOST_SUBAGENT, "model": "", "effort": ""}
        source = "host_subagent"

    require_worktree = bool(st in ("implement", "debug") and final.get("tool") != HOST_SUBAGENT)
    attempt_n = int(attempt or 1)
    tid = task_id or ""
    attempt_id = _make_attempt_id(tid, attempt_n) if (tid or attempt is not None) else _make_attempt_id(st, attempt_n)

    requested_model = (chosen.get("model") if chosen else "") or ""
    effective_model = final.get("model") or ""

    return {
        "ok": True,
        "routing_enabled": True,
        "stage": st,
        "skill": skill_name,
        "domain": domain or "",
        "tool": final.get("tool"),
        "model": effective_model,
        "effort": final.get("effort") or "",
        "source": source,
        "degraded": degraded,
        "degraded_reason": reason,
        "require_worktree": require_worktree,
        "tier": effective_tier or "",
        "requested_tier": requested_tier or "",
        "effective_tier": effective_tier or "",
        "requested_model": requested_model,
        "effective_model": effective_model,
        "attempt_id": attempt_id,
        "task_id": tid,
        "attempt": attempt_n,
        "max_parallel_workers": max_parallel,
        "max_retries_per_task": max_retries,
        "primary": _ensure_slot(chosen),
        "fallback": _ensure_slot(fb),
        "warnings": warnings,
        "roles_file": str(gpath),
        "state_file": str(engines.state_path(home)),
        "prefer_cross_family": bool(stage_block.get("prefer_cross_family")),
    }


def validate_attempt(task_id, attempt_id, latest_attempt_id=None, known=None):
    """校验回报中的 (task_id, attempt_id) 是否匹配最新派发。"""
    if not attempt_id:
        return {"ok": False, "accepted": False, "reason": "缺少 attempt_id"}
    if known is not None:
        # known: dict task_id -> latest attempt_id
        latest = known.get(task_id) if isinstance(known, dict) else None
        if latest is None:
            return {"ok": True, "accepted": True, "reason": "无登记任务，宽松接受", "stale": False}
        if str(latest) != str(attempt_id):
            return {"ok": True, "accepted": False, "stale": True,
                    "reason": "陈旧 attempt：回报 %s ≠ 最新 %s" % (attempt_id, latest)}
        return {"ok": True, "accepted": True, "stale": False, "reason": "匹配"}
    if latest_attempt_id is not None and str(latest_attempt_id) != str(attempt_id):
        return {"ok": True, "accepted": False, "stale": True,
                "reason": "陈旧 attempt：回报 %s ≠ 最新 %s" % (attempt_id, latest_attempt_id)}
    return {"ok": True, "accepted": True, "stale": False, "reason": "匹配或无最新对照"}


def next_escalation(current_tier, attempt, outcome, max_retries=None, cfg=None, home=None, project_dir=None):
    """根据 outcome 计算下一步：fallback 线由 record/resolve 处理；此处处理质量升档。"""
    if cfg is None:
        gcfg, _ = load_roles_config_file(engines.roles_config_path(home))
        proj, _ = load_project_routing(project_dir)
        cfg = merge_routing(gcfg, proj)
    er = cfg.get("external_routing") or {}
    max_r = int(max_retries if max_retries is not None else er.get("max_retries_per_task") or DEFAULT_MAX_RETRIES)
    attempt_n = int(attempt or 1)
    auto = feature_enabled(cfg, "auto_escalation", True)
    out = (outcome or "").strip().lower()

    if out in ("could_not_run", "executor_error", "error"):
        return {
            "action": "fallback",
            "reason": "执行器异常，走 fallback 链路（非升档）",
            "next_tier": normalize_tier(current_tier) or "",
            "attempt": attempt_n,
            "max_retries": max_r,
            "circuit_break": False,
        }

    if out in ("completed_with_issues", "quality_failed", "tests_failed", "review_rejected"):
        if not auto:
            return {
                "action": "manual",
                "reason": "auto_escalation 已关闭，交还用户",
                "next_tier": normalize_tier(current_tier) or "",
                "attempt": attempt_n,
                "max_retries": max_r,
                "circuit_break": False,
            }
        if attempt_n >= max_r:
            return {
                "action": "circuit_break",
                "reason": "已达 max_retries_per_task=%s，熔断交还用户" % max_r,
                "next_tier": normalize_tier(current_tier) or TIER_ORDER[-1],
                "attempt": attempt_n,
                "max_retries": max_r,
                "circuit_break": True,
            }
        nxt = raise_tier(current_tier or "light")
        cur = normalize_tier(current_tier) or "light"
        if nxt == cur and cur == TIER_ORDER[-1] and attempt_n + 1 > max_r:
            return {
                "action": "circuit_break",
                "reason": "已在最高档且达到重试上限",
                "next_tier": cur,
                "attempt": attempt_n,
                "max_retries": max_r,
                "circuit_break": True,
            }
        return {
            "action": "escalate",
            "reason": "质量未达标，升档重派 %s → %s" % (cur, nxt),
            "next_tier": nxt,
            "attempt": attempt_n + 1,
            "max_retries": max_r,
            "circuit_break": False,
        }

    if out in ("completed", "success", "ok"):
        return {
            "action": "done",
            "reason": "已完成",
            "next_tier": normalize_tier(current_tier) or "",
            "attempt": attempt_n,
            "max_retries": max_r,
            "circuit_break": False,
        }

    return {
        "action": "unknown",
        "reason": "未知 outcome：%s" % outcome,
        "next_tier": normalize_tier(current_tier) or "",
        "attempt": attempt_n,
        "max_retries": max_r,
        "circuit_break": False,
    }


def set_routing_enabled(home, enabled, feature=None, project_dir=None):
    """最小化更新开关：不重写整个推荐表。project_dir 时改项目 config。"""
    if project_dir:
        p = Path(project_dir) / ".dev" / "config.yaml"
        p.parent.mkdir(parents=True, exist_ok=True)
        data = {}
        if p.exists():
            try:
                data = engines.load_nested_yaml(p.read_text(encoding="utf-8")) or {}
            except Exception:
                data = {}
        if not isinstance(data, dict):
            data = {}
        routing = data.get("routing") if isinstance(data.get("routing"), dict) else {}
        if feature:
            er = routing.get("external_routing") if isinstance(routing.get("external_routing"), dict) else {}
            feats = er.get("features") if isinstance(er.get("features"), dict) else {}
            feats[feature] = bool(enabled)
            er["features"] = feats
            routing["external_routing"] = er
        else:
            routing["enabled"] = bool(enabled)
        data["routing"] = routing
        tmp = p.with_suffix(".tmp")
        tmp.write_text(engines.dump_nested_yaml(data), encoding="utf-8")
        tmp.replace(p)
        return {"ok": True, "scope": "project", "path": str(p), "enabled": bool(enabled), "feature": feature}

    path = engines.roles_config_path(home)
    cfg, err = load_roles_config_file(path)
    if not path.exists():
        # create minimal config with switch only
        cfg = normalize_roles_config({"version": 2, "external_routing": _default_external_routing(enabled=bool(enabled))})
        if feature:
            cfg["external_routing"]["features"][feature] = bool(enabled)
        write_roles_config_file(path, cfg, force=True)
        return {"ok": True, "scope": "global", "path": str(path), "enabled": bool(enabled), "feature": feature, "created": True}

    # minimal in-place edit via normalize + rewrite ONLY if we load existing — user asked not to overwrite
    # preferences: we DO need to update the switch. Spec: enable/disable 可最小化更新开关。
    # So we rewrite file but preserve stages/domains/tools/tiers from loaded cfg.
    if feature:
        cfg.setdefault("external_routing", _default_external_routing(cfg.get("external_routing", {}).get("enabled", False)))
        cfg["external_routing"].setdefault("features", dict(FEATURE_DEFAULTS))
        cfg["external_routing"]["features"][feature] = bool(enabled)
    else:
        cfg.setdefault("external_routing", _default_external_routing(False))
        cfg["external_routing"]["enabled"] = bool(enabled)
    # force write preserving content (this is explicit enable/disable command)
    result = write_roles_config_file(path, cfg, force=True)
    result.update({"ok": True, "scope": "global", "enabled": bool(enabled), "feature": feature})
    if err:
        result["warning"] = err
    return result


def check_drift(home=None, project_dir=None, roles_cfg=None):
    """纯本地漂移检查。尊重总开关与 drift_hints。返回 issues（兼容 v29）与 items。"""
    gpath = engines.roles_config_path(home)
    if roles_cfg is None:
        roles_cfg, err = load_roles_config_file(gpath)
    else:
        err = None
    proj_r, perr = load_project_routing(project_dir)
    cfg = merge_routing(roles_cfg, proj_r)
    empty = {
        "changed": False, "summary": "", "items": [], "issues": [],
        "routing_enabled": is_routing_enabled(cfg, proj_r),
    }
    issues = []
    if err:
        issues.append({"kind": "config_error", "tool": "", "msg": err, "name": ""})
    if perr:
        issues.append({"kind": "config_error", "tool": "", "msg": perr, "name": ""})
    if not is_routing_enabled(cfg, proj_r):
        return empty
    if not feature_enabled(cfg, "drift_hints", True):
        return empty

    state = engines.load_state(home)
    scanned = engines.scan_local(home=home, roles_cfg=cfg)
    fp = state.get("fingerprint") or {}
    tools_state = state.get("tools") or {}

    # 配置中引用到的工具
    configured = set()
    for st, block in (cfg.get("stages") or {}).items():
        for slot in ("primary", "fallback"):
            tool = ((block or {}).get(slot) or {}).get("tool")
            if tool and tool != HOST_SUBAGENT:
                configured.add(tool)
    for _dk, block in (cfg.get("domains") or {}).items():
        for slot in ("primary", "fallback"):
            tool = ((block or {}).get(slot) or {}).get("tool")
            if tool and tool != HOST_SUBAGENT:
                configured.add(tool)

    for name, info in scanned.items():
        prev = fp.get(name) or {}
        ts = tools_state.get(name) or {}
        if info.get("installed") and (name not in fp) and (not ts.get("path")):
            issues.append({"kind": "new_cli", "tool": name, "name": name, "msg": "发现新安装的 CLI：%s" % name})
        elif info.get("installed") and prev:
            if (prev.get("version") and info.get("version") and prev.get("version") != info.get("version")) or (
                prev.get("mtime") and info.get("mtime") and prev.get("mtime") != info.get("mtime")
            ):
                issues.append({
                    "kind": "version_change", "tool": name, "name": name,
                    "msg": "已配 CLI 变更：%s（版本/路径/mtime）" % name,
                })
        elif (not info.get("installed")) and name in configured:
            issues.append({"kind": "missing_cli", "tool": name, "name": name, "msg": "已配 CLI 消失：%s" % name})

    for name, ts in tools_state.items():
        if ts.get("status") == "degraded" or ts.get("degraded"):
            issues.append({"kind": "degraded", "tool": name, "name": name, "msg": "工具处于 degraded：%s" % name})
        elif ts.get("status") == "stale" or engines.is_stale(ts, cfg.get("stale_after_days") or 30):
            issues.append({"kind": "stale", "tool": name, "name": name, "msg": "工具状态过期：%s" % name})

    summary = ""
    if issues:
        kinds = {}
        for it in issues:
            kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
        parts = ["%s×%d" % (k, n) for k, n in sorted(kinds.items())]
        summary = "外部引擎本地变化：%s。可运行 /dev-agents refresh 增量刷新。" % "，".join(parts)
    return {
        "changed": bool(issues),
        "summary": summary,
        "items": issues,
        "issues": issues,
        "routing_enabled": True,
        "drift_hints": True,
    }


def recommend_from_scan(scanned, state=None, home=None, probe_results=None, models_info=None):
    """只从本机真实可用工具/模型生成推荐；拉不到模型列表时 model 一律为 ""。"""
    verified = engines.verified_names(state=state, home=home, probe_results=probe_results)
    base = default_roles_config(verified, version=2)
    info = models_info
    if info is None:
        try:
            info = engines.list_models(home=home, roles_cfg=base)
        except Exception:
            info = {"tools": {}, "model_map": {}}
    tools_models = (info or {}).get("tools") or {}
    model_map = (info or {}).get("model_map") or {}

    def models_of(tool):
        return list((tools_models.get(tool) or {}).get("models") or [])

    def slot_for(tool, tier):
        if not tool:
            return {"tool": HOST_SUBAGENT, "model": "", "effort": ""}
        m = engines.pick_model_for_tier(models_of(tool), tier)
        return {"tool": tool, "model": m, "effort": ""}

    avail = [t for t in verified if t]
    def pick(*names):
        for n in names:
            if n in avail:
                return n
        return avail[0] if avail else ""

    light_t = pick("codex", "opencode", "pi", "claude", "gemini", "dsh")
    deep_t = pick("claude", "dsh", "gemini", "codex", "opencode")
    std_t = pick(deep_t, light_t) or deep_t or light_t
    other_deep = pick(*[x for x in ("gemini", "claude", "dsh", "codex") if x != deep_t]) or pick("codex", "opencode", "pi")

    base["tiers"] = {
        "light": {"primary": slot_for(light_t, "light"), "fallback": slot_for(deep_t if deep_t != light_t else pick("opencode", "claude", "pi"), "light")},
        "standard": {"primary": slot_for(std_t, "standard"), "fallback": slot_for(light_t, "standard")},
        "deep": {"primary": slot_for(deep_t, "deep"), "fallback": slot_for(other_deep if other_deep != deep_t else light_t, "deep")},
    }

    # 阶段：沿用工具挑选，模型按档位从本机列表取
    def stage_slot(tool, tier):
        return slot_for(tool, tier)

    review_primary_t = other_deep if other_deep and other_deep != light_t else pick("gemini", "claude", "dsh", "codex")
    review_fallback_t = deep_t if deep_t != review_primary_t else pick("codex", "opencode", "pi")
    # 异厂：按真实底层家族挑选审查搭档
    def eff_fam(tool):
        und = (tools_models.get(tool) or {}).get("underlying_model") or model_map.get(tool) or ""
        return engines.infer_model_family(tool=tool, model="", underlying_model=und, model_map=model_map)

    if review_primary_t and review_fallback_t and eff_fam(review_primary_t) == eff_fam(review_fallback_t) and eff_fam(review_primary_t) != "unknown":
        # 尝试换一个不同家族
        for cand in avail:
            if eff_fam(cand) != eff_fam(review_primary_t):
                review_fallback_t = cand
                break

    base["stages"] = {
        "planning": {"primary": stage_slot(deep_t, "standard"), "fallback": stage_slot(light_t if light_t != deep_t else pick("opencode", "pi", "codex"), "standard"), "min_tier": "standard"},
        "research": {"primary": stage_slot(deep_t, "light"), "fallback": stage_slot(light_t, "light"), "min_tier": "light"},
        "implement": {"primary": stage_slot(light_t, "light"), "fallback": stage_slot(deep_t if deep_t != light_t else pick("opencode", "claude"), "light"), "min_tier": "light"},
        "debug": {"primary": stage_slot(deep_t, "standard"), "fallback": stage_slot(light_t, "standard"), "min_tier": "standard"},
        "verify": {"primary": stage_slot(light_t, "light"), "fallback": stage_slot(deep_t, "light"), "min_tier": "light"},
        "review": {
            "primary": stage_slot(review_primary_t, "standard"),
            "fallback": stage_slot(review_fallback_t, "standard"),
            "min_tier": "standard",
            "prefer_cross_family": True,
        },
        "verify_review": {
            "primary": stage_slot(review_primary_t, "standard"),
            "fallback": stage_slot(review_fallback_t, "standard"),
            "min_tier": "standard",
        },
    }

    # 领域默认：无对口工具则 enabled=False 并标明暂不启用
    domains = {}
    prefs = engines.domain_tool_preferences()
    for domain, tools_pref in prefs.items():
        chosen = ""
        for t in tools_pref:
            if t in avail:
                chosen = t
                break
        if not chosen:
            domains[domain] = {
                "enabled": False,
                "primary": {"tool": HOST_SUBAGENT, "model": "", "effort": ""},
                "fallback": {"tool": HOST_SUBAGENT, "model": "", "effort": ""},
                "note": "本机暂无对口工具，暂不启用",
            }
        else:
            fb = pick(*[x for x in avail if x != chosen]) or ""
            tier = "standard" if domain in ("security", "ops-release") else "light"
            domains[domain] = {
                "enabled": True,
                "primary": slot_for(chosen, tier),
                "fallback": slot_for(fb, tier),
            }
    # 兼容旧键名：若 agy 可用保留 ui-交互
    if "agy" in avail:
        domains["ui-交互"] = {
            "enabled": True,
            "primary": slot_for("agy", "light"),
            "fallback": slot_for(light_t if light_t != "agy" else pick("opencode", "pi", "claude"), "light"),
        }
    base["domains"] = domains
    base["_recommend_meta"] = {
        "verified": avail,
        "model_map": model_map,
        "cross_family_review": {
            "primary_tool": review_primary_t,
            "primary_family": eff_fam(review_primary_t) if review_primary_t else "unknown",
            "fallback_tool": review_fallback_t,
            "fallback_family": eff_fam(review_fallback_t) if review_fallback_t else "unknown",
        },
    }
    return base


# ---- system-v31：模型名校验、局部 YAML 补丁、set-tier/stage/domain ----

def validate_slot_models(cfg):
    """校验配置中所有 model 字段；返回错误列表 [{key,msg}]。"""
    errs = []
    def check(key, model):
        ok, msg = engines.validate_model_name(model)
        if not ok:
            errs.append({"key": key, "msg": msg})
    if not isinstance(cfg, dict):
        return errs
    for tname, block in (cfg.get("tiers") or {}).items():
        if not isinstance(block, dict):
            continue
        for side in ("primary", "fallback"):
            slot = block.get(side) or {}
            if isinstance(slot, dict):
                check("tiers.%s.%s.model" % (tname, side), slot.get("model"))
    for st, block in (cfg.get("stages") or {}).items():
        if not isinstance(block, dict):
            continue
        for side in ("primary", "fallback"):
            slot = block.get(side) or {}
            if isinstance(slot, dict):
                check("stages.%s.%s.model" % (st, side), slot.get("model"))
    for dname, block in (cfg.get("domains") or {}).items():
        if not isinstance(block, dict):
            continue
        for side in ("primary", "fallback"):
            slot = block.get(side) or {}
            if isinstance(slot, dict):
                check("domains.%s.%s.model" % (dname, side), slot.get("model"))
    return errs


def cross_family_warning(primary_tool, primary_model, fallback_tool, fallback_model, model_map=None):
    """若两边真实底层家族相同且非 unknown，返回中文提醒，否则 None。"""
    fa = engines.infer_model_family(tool=primary_tool, model=primary_model, model_map=model_map)
    fb = engines.infer_model_family(tool=fallback_tool, model=fallback_model, model_map=model_map)
    if fa != "unknown" and fa == fb:
        return "异厂审查提醒：primary（%s / %s）与 fallback（%s / %s）真实底层家族同为 %s" % (
            primary_tool or "?", primary_model or "默认", fallback_tool or "?", fallback_model or "默认", fa)
    return None


def _yaml_escape_scalar(val):
    if val is None:
        return '""'
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int) and not isinstance(val, bool):
        return str(val)
    s = str(val)
    return engines._yaml_quote(s)


def patch_yaml_values(text, updates):
    """在保留注释与未知字段的前提下，按 key path 更新标量值。

    updates: list of (path, value) where path is like "external_routing.enabled"
             or "tiers.light.primary.model".
    返回 (new_text, applied_paths, missing_paths)。
    对缺失路径会在合适位置追加（尽力）；完全无法处理的列入 missing。
    """
    if not updates:
        return text, [], []
    lines = text.splitlines(keepends=True)
    # Track path stack: list of (indent, key)
    applied = []
    missing = []
    pending = {p: v for p, v in updates}

    def current_path(stack):
        return ".".join(k for _, k in stack)

    # First pass: in-place replace existing scalar keys
    stack = []
    for i, line in enumerate(lines):
        raw = line.split("\n")[0].rstrip("\r")
        # keep indent
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        body = raw.lstrip(" ")
        # list item handling simplified: "- key:" or "- key: val"
        if body.startswith("- "):
            body = body[2:]
            indent = indent + 2
        if ":" not in body:
            continue
        key, _, rest = body.partition(":")
        key = key.strip()
        rest = rest.strip()
        # pop stack to parent
        while stack and stack[-1][0] >= indent:
            stack.pop()
        if rest == "" or rest.startswith("#"):
            # nested key
            stack.append((indent, key))
            continue
        # scalar
        stack.append((indent, key))
        path = current_path(stack)
        if path in pending:
            val = pending.pop(path)
            # preserve trailing comment
            comment = ""
            if " #" in rest:
                # crude: keep original trailing comment if present after value
                pass
            # rebuild line keeping original indent and key
            prefix = line[:len(line) - len(line.lstrip(" "))]
            # detect list style on original
            stripped = raw.lstrip(" ")
            list_prefix = ""
            if stripped.startswith("- "):
                list_prefix = "- "
                # key after -
                pass
            new_val = _yaml_escape_scalar(val)
            # Keep trailing comment if any on original rest
            trail = ""
            if "#" in rest:
                # only if # not inside quotes — good enough for our configs
                idx = rest.find("#")
                trail = " " + rest[idx:]
            if list_prefix:
                lines[i] = "%s- %s: %s%s%s" % (prefix, key, new_val, trail, "\n" if line.endswith("\n") else "")
            else:
                lines[i] = "%s%s: %s%s%s" % (prefix, key, new_val, trail, "\n" if line.endswith("\n") else "")
            applied.append(path)
        stack.pop()  # scalar doesn't stay nested for children

    # Remaining pending: try append under parent section
    for path, val in list(pending.items()):
        parts = path.split(".")
        if len(parts) < 2:
            missing.append(path)
            continue
        parent = ".".join(parts[:-1])
        leaf = parts[-1]
        # find parent line
        stack = []
        parent_line = -1
        parent_indent = 0
        for i, line in enumerate(lines):
            raw = line.split("\n")[0].rstrip("\r")
            if not raw.strip() or raw.lstrip().startswith("#"):
                continue
            indent = len(raw) - len(raw.lstrip(" "))
            body = raw.lstrip(" ")
            if body.startswith("- "):
                body = body[2:]
                indent = indent + 2
            if ":" not in body:
                continue
            key, _, rest = body.partition(":")
            key = key.strip()
            rest = rest.strip()
            while stack and stack[-1][0] >= indent:
                stack.pop()
            if rest == "" or rest.startswith("#"):
                stack.append((indent, key))
                if current_path(stack) == parent:
                    parent_line = i
                    parent_indent = indent
            else:
                stack.append((indent, key))
                if current_path(stack) == parent:
                    # parent is scalar — cannot append child
                    parent_line = -2
                stack.pop()
        if parent_line < 0:
            missing.append(path)
            continue
        # find insertion point: after parent's block
        insert_at = parent_line + 1
        child_indent = parent_indent + 2
        while insert_at < len(lines):
            raw = lines[insert_at].split("\n")[0].rstrip("\r")
            if not raw.strip() or raw.lstrip().startswith("#"):
                insert_at += 1
                continue
            indent = len(raw) - len(raw.lstrip(" "))
            if indent <= parent_indent:
                break
            insert_at += 1
        new_line = "%s%s: %s\n" % (" " * child_indent, leaf, _yaml_escape_scalar(val))
        lines.insert(insert_at, new_line)
        applied.append(path)
        pending.pop(path, None)

    for path in pending:
        if path not in missing:
            missing.append(path)

    return "".join(lines), applied, missing


def atomic_write_text(path, text, backup=True):
    """备份后原子写入。返回 backup 路径或 None。"""
    p = Path(path)
    backup_path = None
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists() and backup:
        backup_path = str(p) + ".bak." + engines.now_stamp()
        Path(backup_path).write_bytes(p.read_bytes())
    tmp = p.with_name(p.name + ".tmp-%s" % os.getpid())
    tmp.write_text(text, encoding="utf-8")
    os.replace(str(tmp), str(p))
    return backup_path


def apply_roles_updates(path, updates, probe=True, home=None, skip_probe=False, runner=None):
    """对 external-agent-roles.yaml 做局部更新：先校验模型名，可选探活，再保留注释写入。

    updates: dict path->value 或 list of (path,value)
    """
    p = Path(path)
    if isinstance(updates, dict):
        upd_list = list(updates.items())
    else:
        upd_list = list(updates or [])

    if not p.exists():
        # 新建：用 dump（无旧注释可保）
        cfg = normalize_roles_config({})
        # apply updates onto cfg via path
        _apply_updates_to_cfg(cfg, upd_list)
        model_errs = validate_slot_models(cfg)
        if model_errs:
            return {"ok": False, "errors": model_errs, "wrote": False}
        text = engines.dump_nested_yaml(cfg, ROLES_HEADER)
        bak = atomic_write_text(p, text if text.endswith("\n") else text + "\n", backup=False)
        return {"ok": True, "wrote": True, "backup": bak, "applied": [u[0] for u in upd_list]}

    original = p.read_text(encoding="utf-8")
    # Build tentative cfg for validation
    try:
        raw = engines.load_nested_yaml(original)
    except Exception as e:
        return {"ok": False, "errors": [{"key": "", "msg": "YAML 解析失败：%s" % e}], "wrote": False}
    cfg = normalize_roles_config(raw)
    _apply_updates_to_cfg(cfg, upd_list)
    model_errs = validate_slot_models(cfg)
    if model_errs:
        return {"ok": False, "errors": model_errs, "wrote": False, "unchanged": True}

    # Probe non-empty models
    probe_errors = []
    if probe and not skip_probe:
        slots = _collect_tool_models(cfg)
        adapters = engines.merged_adapters(cfg)
        state = engines.load_state(home)
        for tool, model in slots:
            if not model:
                continue
            entry = ((state.get("tools") or {}).get(tool) or {})
            # synthesize entry if needed
            if not entry:
                entry = {"name": tool, "bin": tool, "path": tool}
            adapter = adapters.get(tool) or {}
            # dry-run probe is not enough — use real probe_one but allow runner inject
            try:
                res = engines.probe_one(tool, entry, adapter, runner=runner, dry_run=False)
            except Exception as e:
                res = {"ok": False, "status": "failed", "error": str(e)}
            if not res.get("ok"):
                probe_errors.append({
                    "key": "%s/%s" % (tool, model),
                    "msg": "模型实测未通过：%s（%s）；原文件未改。可传 skip_probe 跳过实测" % (
                        model, res.get("error") or res.get("status") or "fail"),
                })
        if probe_errors:
            return {"ok": False, "errors": probe_errors, "wrote": False, "unchanged": True}

    new_text, applied, missing = patch_yaml_values(original, upd_list)
    if missing:
        # fallback: rewrite whole file but keep original header comments
        header_lines = []
        for line in original.splitlines():
            if line.startswith("#") or line.strip() == "":
                header_lines.append(line)
            else:
                break
        if not header_lines:
            header_lines = list(ROLES_HEADER)
        # strip meta
        payload = {k: v for k, v in cfg.items() if not str(k).startswith("_")}
        body = engines.dump_nested_yaml(payload)
        new_text = "\n".join(header_lines).rstrip() + "\n" + body
        if not new_text.endswith("\n"):
            new_text += "\n"
        applied = [u[0] for u in upd_list]
        missing = []

    # Ensure still valid
    try:
        engines.load_nested_yaml(new_text)
    except Exception as e:
        return {"ok": False, "errors": [{"key": "", "msg": "补丁后 YAML 无效，已中止：%s" % e}], "wrote": False, "unchanged": True}

    bak = atomic_write_text(p, new_text if new_text.endswith("\n") else new_text + "\n", backup=True)
    return {"ok": True, "wrote": True, "backup": bak, "applied": applied, "missing": missing}


def _apply_updates_to_cfg(cfg, upd_list):
    for path, val in upd_list:
        parts = path.split(".")
        cur = cfg
        for i, part in enumerate(parts):
            last = i == len(parts) - 1
            if last:
                if isinstance(cur, dict):
                    # coerce bools/ints for known keys
                    if part in ("enabled", "prefer_cross_family", "dynamic_tiers", "auto_escalation", "drift_hints"):
                        if isinstance(val, str):
                            val = val.strip().lower() in ("1", "true", "yes", "on")
                        else:
                            val = bool(val)
                    elif part in ("max_parallel_workers", "max_retries_per_task", "stale_after_days"):
                        try:
                            val = int(val)
                        except Exception:
                            pass
                    cur[part] = val
            else:
                if part not in cur or not isinstance(cur.get(part), dict):
                    cur[part] = {}
                cur = cur[part]


def _collect_tool_models(cfg):
    out = []
    for section in ("tiers", "stages", "domains"):
        block = cfg.get(section) or {}
        if not isinstance(block, dict):
            continue
        for _name, sub in block.items():
            if not isinstance(sub, dict):
                continue
            for side in ("primary", "fallback"):
                slot = sub.get(side) or {}
                if isinstance(slot, dict) and slot.get("tool") and slot.get("tool") != HOST_SUBAGENT:
                    out.append((slot.get("tool"), slot.get("model") or ""))
    return out


def set_tier(home, tier, primary_tool=None, primary_model=None, fallback_tool=None,
             fallback_model=None, effort=None, skip_probe=False, runner=None):
    tier_n = normalize_tier(tier)
    if not tier_n:
        return {"ok": False, "errors": [{"key": "tier", "msg": "未知档位：%s" % tier}]}
    updates = []
    if primary_tool is not None:
        updates.append(("tiers.%s.primary.tool" % tier_n, primary_tool))
    if primary_model is not None:
        updates.append(("tiers.%s.primary.model" % tier_n, primary_model))
    if fallback_tool is not None:
        updates.append(("tiers.%s.fallback.tool" % tier_n, fallback_tool))
    if fallback_model is not None:
        updates.append(("tiers.%s.fallback.model" % tier_n, fallback_model))
    if effort is not None:
        updates.append(("tiers.%s.primary.effort" % tier_n, effort))
    path = engines.roles_config_path(home)
    return apply_roles_updates(path, updates, probe=True, home=home, skip_probe=skip_probe, runner=runner)


def set_stage(home, stage, primary_tool=None, primary_model=None, fallback_tool=None,
              fallback_model=None, min_tier=None, prefer_cross_family=None,
              skip_probe=False, runner=None):
    st = normalize_stage(stage) or stage
    if st not in list(CORE_STAGES) + ["verify_review"]:
        return {"ok": False, "errors": [{"key": "stage", "msg": "未知阶段：%s" % stage}]}
    updates = []
    if primary_tool is not None:
        updates.append(("stages.%s.primary.tool" % st, primary_tool))
    if primary_model is not None:
        updates.append(("stages.%s.primary.model" % st, primary_model))
    if fallback_tool is not None:
        updates.append(("stages.%s.fallback.tool" % st, fallback_tool))
    if fallback_model is not None:
        updates.append(("stages.%s.fallback.model" % st, fallback_model))
    if min_tier is not None:
        updates.append(("stages.%s.min_tier" % st, normalize_tier(min_tier) or min_tier))
    if prefer_cross_family is not None:
        updates.append(("stages.%s.prefer_cross_family" % st, bool(prefer_cross_family)))
    path = engines.roles_config_path(home)
    return apply_roles_updates(path, updates, probe=True, home=home, skip_probe=skip_probe, runner=runner)


def set_domain(home, domain, primary_tool=None, primary_model=None, fallback_tool=None,
               fallback_model=None, enabled=None, skip_probe=False, runner=None, delete=False):
    if not domain:
        return {"ok": False, "errors": [{"key": "domain", "msg": "领域名不能为空"}]}
    path = engines.roles_config_path(home)
    if delete:
        # delete requires structural edit — load, remove, rewrite keeping header
        if not Path(path).exists():
            return {"ok": False, "errors": [{"key": "domain", "msg": "配置文件不存在"}]}
        original = Path(path).read_text(encoding="utf-8")
        raw = engines.load_nested_yaml(original)
        cfg = normalize_roles_config(raw)
        if domain in (cfg.get("domains") or {}):
            del cfg["domains"][domain]
        header_lines = []
        for line in original.splitlines():
            if line.startswith("#") or line.strip() == "":
                header_lines.append(line)
            else:
                break
        payload = {k: v for k, v in cfg.items() if not str(k).startswith("_")}
        body = engines.dump_nested_yaml(payload)
        text = "\n".join(header_lines).rstrip() + "\n" + body + "\n"
        bak = atomic_write_text(path, text, backup=True)
        return {"ok": True, "wrote": True, "backup": bak, "deleted": domain}
    updates = []
    if enabled is not None:
        updates.append(("domains.%s.enabled" % domain, bool(enabled)))
    if primary_tool is not None:
        updates.append(("domains.%s.primary.tool" % domain, primary_tool))
    if primary_model is not None:
        updates.append(("domains.%s.primary.model" % domain, primary_model))
    if fallback_tool is not None:
        updates.append(("domains.%s.fallback.tool" % domain, fallback_tool))
    if fallback_model is not None:
        updates.append(("domains.%s.fallback.model" % domain, fallback_model))
    return apply_roles_updates(path, updates, probe=True, home=home, skip_probe=skip_probe, runner=runner)


def apply_project_config_updates(project_dir, updates=None, raw_text=None, section_values=None):
    """更新项目 .dev/config.yaml。不存在则拒绝创建。保留注释的局部更新或整段 raw。"""
    if not project_dir:
        return {"ok": False, "errors": [{"msg": "未指定项目目录"}]}
    p = Path(project_dir).expanduser().resolve() / ".dev" / "config.yaml"
    if not p.exists():
        return {"ok": False, "errors": [{"msg": "项目没有 .dev/config.yaml，配置区不擅自创建"}], "missing": True}
    original = p.read_text(encoding="utf-8")
    if raw_text is not None:
        # validate parse
        try:
            data = engines.load_nested_yaml(raw_text)
        except Exception as e:
            return {"ok": False, "errors": [{"msg": "YAML 无效：%s" % e}], "unchanged": True}
        if not isinstance(data, dict):
            return {"ok": False, "errors": [{"msg": "顶层必须是映射"}], "unchanged": True}
        # 绝不接受凭证字段
        bad = _find_secret_keys(data)
        if bad:
            return {"ok": False, "errors": [{"msg": "禁止写入疑似凭证字段：%s" % ", ".join(bad)}], "unchanged": True}
        bak = atomic_write_text(p, raw_text if raw_text.endswith("\n") else raw_text + "\n", backup=True)
        return {"ok": True, "wrote": True, "backup": bak}

    upd_list = []
    if updates:
        upd_list.extend(updates.items() if isinstance(updates, dict) else list(updates))
    if section_values:
        upd_list.extend(section_values.items() if isinstance(section_values, dict) else list(section_values))
    if not upd_list:
        return {"ok": False, "errors": [{"msg": "没有要更新的字段"}]}

    # validate by applying to parsed copy
    try:
        data = engines.load_nested_yaml(original)
    except Exception as e:
        return {"ok": False, "errors": [{"msg": "原文件 YAML 无效：%s" % e}], "unchanged": True}
    if not isinstance(data, dict):
        data = {}
    tmp = copy.deepcopy(data)
    _apply_updates_to_cfg(tmp, upd_list)
    bad = _find_secret_keys(tmp)
    if bad:
        return {"ok": False, "errors": [{"msg": "禁止写入疑似凭证字段：%s" % ", ".join(bad)}], "unchanged": True}

    new_text, applied, missing = patch_yaml_values(original, upd_list)
    if missing:
        header_lines = []
        for line in original.splitlines():
            if line.startswith("#") or line.strip() == "":
                header_lines.append(line)
            else:
                break
        body = engines.dump_nested_yaml(tmp)
        new_text = "\n".join(header_lines).rstrip() + "\n" + body + "\n"
        applied = [u[0] for u in upd_list]
    try:
        engines.load_nested_yaml(new_text)
    except Exception as e:
        return {"ok": False, "errors": [{"msg": "补丁后 YAML 无效：%s" % e}], "unchanged": True}
    bak = atomic_write_text(p, new_text if new_text.endswith("\n") else new_text + "\n", backup=True)
    return {"ok": True, "wrote": True, "backup": bak, "applied": applied}


def _find_secret_keys(obj, prefix=""):
    bad = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            path = ("%s.%s" % (prefix, k)) if prefix else str(k)
            if engines._is_secret_key(k):
                bad.append(path)
            else:
                bad.extend(_find_secret_keys(v, path))
    elif isinstance(obj, list):
        for i, it in enumerate(obj):
            bad.extend(_find_secret_keys(it, "%s[%d]" % (prefix, i)))
    return bad


def save_roles_raw(path, raw_text, home=None, skip_probe=False, runner=None):
    """保存全局 roles 的原始 YAML：校验 → 探活 → 备份 → 原子写。"""
    try:
        data = engines.load_nested_yaml(raw_text)
    except Exception as e:
        return {"ok": False, "errors": [{"msg": "YAML 无效：%s" % e}], "unchanged": True}
    cfg = normalize_roles_config(data if isinstance(data, dict) else {})
    model_errs = validate_slot_models(cfg)
    if model_errs:
        return {"ok": False, "errors": model_errs, "unchanged": True}
    if not skip_probe:
        probe_errors = []
        adapters = engines.merged_adapters(cfg)
        state = engines.load_state(home)
        for tool, model in _collect_tool_models(cfg):
            if not model:
                continue
            entry = ((state.get("tools") or {}).get(tool) or {}) or {"name": tool, "bin": tool, "path": tool}
            adapter = adapters.get(tool) or {}
            try:
                res = engines.probe_one(tool, entry, adapter, runner=runner, dry_run=False)
            except Exception as e:
                res = {"ok": False, "error": str(e)}
            if not res.get("ok"):
                probe_errors.append({"key": "%s/%s" % (tool, model), "msg": "模型实测未通过：%s" % (res.get("error") or res.get("status"))})
        if probe_errors:
            return {"ok": False, "errors": probe_errors, "unchanged": True}
    p = Path(path)
    text = raw_text if raw_text.endswith("\n") else raw_text + "\n"
    bak = atomic_write_text(p, text, backup=p.exists())
    return {"ok": True, "wrote": True, "backup": bak}
