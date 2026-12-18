#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
终端自动接力器（system-v24；system-v28 增强交接校验）。

在会话外读取变更状态：交接就绪时校验交接包，再给出下一任会话的启动语，
或在支持时拉起全新 CLI 会话。对话宿主做不到全自动时，只输出最短启动语。

用法：
    runner.py validate-handoff [--change 名] [--project 目录]
    runner.py next-prompt [--change 名] [--project 目录]
    runner.py status [--change 名] [--project 目录]
    runner.py run [--change 名] [--project 目录] [--tool claude|codex|…] [--dry-run]
                  [--print-only]   # 只打印启动命令，不执行
    选项：--json
退出码：0 成功；2 参数或状态错误；3 交接校验失败；4 需要用户确认（不自动继续）
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# 可选复用 changes.py 的解析能力
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

try:
    import changes as changes_mod  # type: ignore
except Exception:
    changes_mod = None

try:
    import handoff_checks as handoff_checks  # type: ignore
except Exception:
    handoff_checks = None

REQUIRED_APPROVAL_KEYS = ("设计", "计划", "design", "plan", "规划", "规划总结")
MANAGER_PROMPT = "继续 {change} 的执行管理"
# system-v27：澄清确认后交接与管理者轮换使用的启动语；after-plan 或没写 stage 时保持上面的旧启动语。
MANAGER_PROMPT_V27 = "继续 {change} 的管理"
HANDOFF_STAGES = ("after-clarify", "after-plan", "manager-rotation")
CLARIFY_APPROVAL_KEYS = ("澄清", "需求", "clarify", "requirement", "提案", "proposal")
DEFAULT_WAIT_EXTERNAL_SEC = 180
DEFAULT_WAIT_TOTAL_SEC = 300


def now_text():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M") + " 北京时间"


def find_project(start=None):
    p = Path(start or os.getcwd()).resolve()
    for cand in [p, *p.parents]:
        if (cand / ".dev").is_dir():
            return cand
    return p


def changes_dir(project):
    return Path(project) / ".dev" / "changes"


def _scalar(v):
    if v in ("true", "True"):
        return True
    if v in ("false", "False"):
        return False
    if len(v) >= 2 and ((v[0] == v[-1] == '"') or (v[0] == v[-1] == "'")):
        return v[1:-1]
    return v


def read_yaml_simple(path):
    """读取本体系写出的简单 YAML（键值、列表、一层到两层嵌套）。不依赖 PyYAML。"""
    try:
        raw_text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return None

    root = {}
    # stack of (content_indent_threshold, container)
    # content_indent_threshold: lines with indent > threshold belong to this container
    stack = [(-1, root)]
    pending = None  # (map, key, key_indent) waiting to become list or nested map

    def peek():
        return stack[-1][1]

    def pop_to(indent):
        nonlocal pending
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        if pending is not None and indent <= pending[2]:
            pending = None

    for raw in raw_text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        line = raw.strip()
        pop_to(indent)
        cur = peek()

        if line.startswith("- "):
            item = line[2:].strip()
            if pending is not None:
                m, key, ki = pending
                m[key] = []
                stack.append((ki, m[key]))
                pending = None
                cur = peek()
            if not isinstance(cur, list):
                continue
            if ":" in item:
                k, _, v = item.partition(":")
                obj = {k.strip(): _scalar(v.strip())}
                cur.append(obj)
                stack.append((indent, obj))
            else:
                cur.append(_scalar(item))
            continue

        if ":" in line:
            k, _, v = line.partition(":")
            k, v = k.strip(), v.strip()
            if isinstance(cur, list):
                continue
            if pending is not None and indent > pending[2]:
                # nested map under pending key
                m, key, ki = pending
                if m.get(key) == {} or key not in m:
                    m[key] = {}
                stack.append((ki, m[key]))
                pending = None
                cur = peek()
            if v == "[]":
                cur[k] = []
                pending = None
            elif v == "" or v in ("|", ">"):
                cur[k] = {}
                pending = (cur, k, indent)
            else:
                cur[k] = _scalar(v)
                pending = None
    return root


def approvals_blob(state, change_dir):
    """把 approvals 与 state 原文拼成可检索文本，避免解析器漏项。"""
    parts = []
    ap = (state or {}).get("approvals")
    if ap:
        import json as _json
        try:
            parts.append(_json.dumps(ap, ensure_ascii=False))
        except TypeError:
            parts.append(str(ap))
    try:
        parts.append((change_dir / "state.yaml").read_text(encoding="utf-8"))
    except OSError:
        pass
    return "\n".join(parts)


def write_hint(msg):
    sys.stderr.write(msg.rstrip() + "\n")


def resolve_change(project, change_name=None):
    """返回 (变更目录 Path, state dict 或 None, 错误信息)。"""
    root = changes_dir(project)
    if not root.is_dir():
        return None, None, "没有 .dev/changes/ 目录"
    if change_name:
        # 精确或去日期前缀匹配
        exact = root / change_name
        if exact.is_dir():
            st = read_yaml_simple(exact / "state.yaml")
            return exact, st, None
        matches = [p for p in root.iterdir() if p.is_dir() and (
            p.name == change_name or p.name.endswith("-" + change_name))]
        # 排除 archive
        matches = [p for p in matches if p.name != "archive"]
        if len(matches) == 1:
            st = read_yaml_simple(matches[0] / "state.yaml")
            return matches[0], st, None
        if not matches:
            return None, None, "找不到变更：%s" % change_name
        return None, None, "变更名匹配到多个目录：%s" % ", ".join(p.name for p in matches)

    # 当前变更记录
    runtime = Path(project) / ".dev" / ".runtime" / "current-change"
    if runtime.is_file():
        name = runtime.read_text(encoding="utf-8").strip()
        if name:
            return resolve_change(project, name)

    active = []
    for p in sorted(root.iterdir()):
        if not p.is_dir() or p.name == "archive":
            continue
        st = read_yaml_simple(p / "state.yaml")
        if not st:
            continue
        status = str(st.get("status", ""))
        if status in ("已完成", "已归档"):
            continue
        active.append((p, st))
    if len(active) == 1:
        return active[0][0], active[0][1], None
    if not active:
        return None, None, "没有进行中的变更"
    return None, None, "有多个进行中的变更，请用 --change 指定：%s" % ", ".join(
        p.name for p, _ in active)


def handoff_info(state):
    h = state.get("handoff") if isinstance(state, dict) else None
    if isinstance(h, str) and h.strip().startswith("{"):
        # 行内写法 handoff: {status: ready, stage: after-clarify, ...}
        obj = {}
        for part in h.strip().strip("{}").split(","):
            k, sep, v = part.partition(":")
            if sep:
                obj[k.strip()] = v.strip().strip("'\"")
        return obj
    if not isinstance(h, dict):
        return None
    return h


def handoff_stage(state):
    """返回规范化的 handoff.stage；没写时返回 ""（按 after-plan 处理）。"""
    h = handoff_info(state) or {}
    s = h.get("stage", "")
    return str(s).strip().lower() if s is not None else ""


def approvals_section_text(state, change_dir):
    """只取 state.yaml 的 approvals 段，避免 phase 等其他字段里的词被误当成确认记录。"""
    try:
        text = (change_dir / "state.yaml").read_text(encoding="utf-8")
    except OSError:
        text = ""
    out = []
    inside = False
    for line in text.splitlines():
        if not inside:
            if re.match(r"^approvals\s*:", line):
                inside = True
                out.append(line)
            continue
        if line.strip() and not line[0].isspace() and not line.lstrip().startswith("-"):
            break
        out.append(line)
    ap = (state or {}).get("approvals")
    if ap:
        try:
            out.append(json.dumps(ap, ensure_ascii=False))
        except TypeError:
            out.append(str(ap))
    return "\n".join(out)


def _is_finished(state, change_dir):
    status = str((state or {}).get("status", ""))
    phase = str((state or {}).get("phase", ""))
    if status in ("已完成", "已归档") or phase in ("已完成", "已归档"):
        return True
    return "archive" in Path(change_dir).parts


def validate_handoff(change_dir, state):
    """返回 (ok: bool, errors: list[str], details: dict)。按 handoff.stage 区分校验规则。"""
    stage = handoff_stage(state)
    if stage == "after-clarify":
        ok, errors, details = _validate_after_clarify(change_dir, state)
    elif stage == "manager-rotation":
        ok, errors, details = _validate_rotation(change_dir, state)
    else:
        ok, errors, details = _validate_after_plan(change_dir, state)
        details["stage"] = stage or "after-plan"
        if stage and stage not in HANDOFF_STAGES:
            details.setdefault("warnings", []).append("未知的 handoff.stage：%s，按 after-plan 校验" % stage)
    # system-v28：占位符 / 必读路径 / seq / 体积 / git 快照对账
    if handoff_checks is not None:
        handoff_checks.enrich_handoff_validation(
            change_dir,
            stage or details.get("stage") or "",
            handoff_info(state) or {},
            errors,
            details,
        )
    return (not errors), errors, details


def _validate_after_clarify(change_dir, state):
    errors = []
    details = {"change": change_dir.name, "stage": "after-clarify", "checks": []}
    h = handoff_info(state) or {}
    status = str(h.get("status", ""))
    details["handoff_status"] = status
    if status != "ready":
        errors.append("handoff.status 不是 ready（当前：%s）" % (status or "空"))
    rel = h.get("file") or "handoff/to-manager.md"
    path = change_dir / rel
    details["handoff_file"] = str(path)
    exists = path.is_file()
    details["checks"].append({"file": rel, "exists": exists})
    if not exists:
        errors.append("交接包不存在：%s" % rel)
    elif not path.read_text(encoding="utf-8", errors="replace").strip():
        errors.append("交接包为空：%s" % rel)
    if _is_finished(state, change_dir):
        errors.append("变更已完成或已归档，不需要交接")
    details["phase"] = str(state.get("phase", ""))
    sec = approvals_section_text(state, change_dir)
    low = sec.lower()
    if not any(k in low for k in CLARIFY_APPROVAL_KEYS):
        errors.append("approvals 中未见需求/澄清确认记录（澄清确认后交接要求先记下用户确认）")
    return (not errors), errors, details


def _validate_rotation(change_dir, state):
    errors = []
    details = {"change": change_dir.name, "stage": "manager-rotation", "checks": []}
    h = handoff_info(state) or {}
    status = str(h.get("status", ""))
    details["handoff_status"] = status
    if status != "ready":
        errors.append("handoff.status 不是 ready（当前：%s）" % (status or "空"))
    rel = h.get("file") or "handoff/to-manager.md"
    path = change_dir / rel
    details["handoff_file"] = str(path)
    exists = path.is_file()
    details["checks"].append({"file": rel, "exists": exists})
    if not exists:
        errors.append("交接包不存在：%s" % rel)
    elif not path.read_text(encoding="utf-8", errors="replace").strip():
        errors.append("交接包为空：%s" % rel)
    phase = str(state.get("phase", ""))
    details["phase"] = phase
    if _is_finished(state, change_dir):
        errors.append("变更已完成或已归档，不能做管理者轮换")
    if not phase.strip():
        errors.append("state.yaml 没有 phase，无法确认变更仍在进行中")
    return (not errors), errors, details


def _validate_after_plan(change_dir, state):
    """返回 (ok: bool, errors: list[str], details: dict)。"""
    errors = []
    details = {"change": change_dir.name if change_dir else None, "checks": []}
    if state is None:
        return False, ["无法读取 state.yaml"], details
    h = handoff_info(state)
    if not h:
        return False, ["state.yaml 没有 handoff 字段"], details
    status = str(h.get("status", ""))
    details["handoff_status"] = status
    if status != "ready":
        errors.append("handoff.status 不是 ready（当前：%s）" % (status or "空"))
    rel = h.get("file") or "handoff/to-manager.md"
    path = change_dir / rel
    details["handoff_file"] = str(path)
    if not path.is_file():
        errors.append("交接包不存在：%s" % rel)
        details["checks"].append({"file": rel, "exists": False})
    else:
        details["checks"].append({"file": rel, "exists": True})
        text = path.read_text(encoding="utf-8")
        # 从交接包提取必读路径
        for m in re.finditer(r"(?:^|\s)((?:state|proposal|design|tasks|progress)\.ya?ml|specs/|proposal\.md|design\.md|tasks\.md|progress\.md)", text, re.M):
            pass
        # 校验核心文件存在
        for name in ("state.yaml", "proposal.md", "design.md", "tasks.md"):
            p = change_dir / name
            ok = p.is_file()
            details["checks"].append({"file": name, "exists": ok})
            if not ok:
                # design.md 在中等级可能没有；复杂级应当有。缺 tasks 或 proposal 才硬失败
                if name in ("tasks.md", "proposal.md", "state.yaml"):
                    errors.append("缺少必需文件：%s" % name)
                else:
                    details.setdefault("warnings", []).append("缺少 %s（中等级可能没有设计稿）" % name)

    phase = str(state.get("phase", ""))
    details["phase"] = phase
    # 进入执行管理时，phase 应是已确认或实现
    if phase and phase not in ("已确认", "实现", "待确认"):
        # 待确认也可以，但 handoff ready 通常在已确认之后
        details.setdefault("warnings", []).append("phase 为 %s，请确认是否已到执行管理" % phase)

    approvals = state.get("approvals") or []
    if not isinstance(approvals, list):
        # 解析器若把列表误读成映射，仍用原文检索
        approvals = [] if not approvals else [approvals]
    details["approvals_count"] = len(approvals) if isinstance(approvals, list) else 0
    blob = approvals_blob(state, change_dir)
    # system-v27：handoff.stage 的取值（如 after-plan）不能被当成计划确认记录
    blob = "\n".join(l for l in blob.splitlines() if not re.match(r"^\s*stage\s*:", l))
    blob = re.sub(r"(\bhandoff\s*:\s*\{[^}]*?)\bstage\s*:\s*[^,}]+", r"\1", blob)
    has_plan = any(k in blob for k in ("计划", "plan", "规划", "规划总结"))
    has_design_or_req = any(k in blob for k in ("设计", "design", "需求", "规格", "proposal", "提案"))
    has_approvals_section = ("approvals:" in blob) or (isinstance(approvals, list) and len(approvals) > 0)
    if not has_plan:
        errors.append("approvals 中未见计划/规划确认记录")
    if not has_design_or_req and (change_dir / "design.md").is_file():
        errors.append("存在 design.md，但 approvals 中未见设计或需求确认记录")
    if not has_approvals_section:
        errors.append("approvals 为空，不能开始执行管理")

    # handoff 文件中声明的路径存在性
    if path.is_file():
        for m in re.finditer(r"`([^`]+)`|\.dev/changes/[^\s\)\]\"']+|/[\w./\-]+\.(?:md|yaml|yml)", path.read_text(encoding="utf-8")):
            pass

    ok = not errors
    return ok, errors, details


def next_prompt(change_dir, state):
    name = change_dir.name
    # 优先用不带日期的变更名若 state 有 change 字段
    short = state.get("change") if isinstance(state, dict) else None
    label = short or name
    if handoff_stage(state) in ("after-clarify", "manager-rotation"):
        return MANAGER_PROMPT_V27.format(change=label)
    return MANAGER_PROMPT.format(change=label)


def decision_brief_stub(change_dir, state, reason):
    lines = [
        "# 需要用户确认",
        "",
        "- 时间：%s" % now_text(),
        "- 变更：%s" % change_dir.name,
        "- 原因：%s" % reason,
        "- 当前阶段：%s" % state.get("phase", ""),
        "- 下一步：%s" % state.get("next", ""),
        "",
        "## 一页简报应包含",
        "- 改动摘要",
        "- 风险",
        "- 回滚方式",
        "- 待拍板项与建议",
        "",
        "详情见变更目录与 harness/manager.md「暂停时的一页简报」。",
    ]
    return "\n".join(lines)


def tool_invocation(tool, prompt, project):
    """返回可执行的命令列表（argv）。"""
    mapping = {
        "claude": ["claude", "-p", prompt],
        "codex": ["codex", "exec", prompt],
        "opencode": ["opencode", "run", prompt],
        "pi": ["pi", "--print", prompt],
        "agy": ["agy", "-p", prompt],
        "qoder": ["qoder", "-p", prompt],
        "deepseek": ["dsh", "headless", prompt],
        "dsh": ["dsh", "headless", prompt],
    }
    if tool not in mapping:
        return None
    return mapping[tool]


def cmd_validate(args):
    project = find_project(args.project)
    change_dir, state, err = resolve_change(project, args.change)
    if err:
        out = {"ok": False, "error": err}
        print(json.dumps(out, ensure_ascii=False, indent=2) if args.json else "错误：%s" % err)
        return 2
    ok, errors, details = validate_handoff(change_dir, state)
    if args.json:
        print(json.dumps({"ok": ok, "errors": errors, "warnings": details.get("warnings") or [], "details": details}, ensure_ascii=False, indent=2))
    else:
        print("变更：%s" % change_dir.name)
        print("交接校验：%s" % ("通过" if ok else "失败"))
        for e in errors:
            print("  - %s" % e)
        for w in details.get("warnings") or []:
            print("  警告：%s" % w)
        if ok:
            print("启动语：%s" % next_prompt(change_dir, state))
    return 0 if ok else 3


def cmd_next_prompt(args):
    project = find_project(args.project)
    change_dir, state, err = resolve_change(project, args.change)
    if err:
        print(json.dumps({"error": err}, ensure_ascii=False) if args.json else "错误：%s" % err)
        return 2
    ok, errors, details = validate_handoff(change_dir, state)
    prompt = next_prompt(change_dir, state)
    if args.json:
        print(json.dumps({"ok": ok, "prompt": prompt, "errors": errors, "details": details},
                         ensure_ascii=False, indent=2))
    else:
        if not ok:
            print("交接校验未通过，仍给出启动语供人工检查：")
            for e in errors:
                print("  - %s" % e)
        print(prompt)
    return 0 if ok else 3


def cmd_status(args):
    project = find_project(args.project)
    change_dir, state, err = resolve_change(project, args.change)
    if err:
        print(json.dumps({"error": err}, ensure_ascii=False) if args.json else "错误：%s" % err)
        return 2
    h = handoff_info(state) or {}
    info = {
        "project": str(project),
        "change": change_dir.name,
        "phase": state.get("phase"),
        "status": state.get("status"),
        "next": state.get("next"),
        "handoff": h,
        "wait_defaults": {
            "external_review_sec": DEFAULT_WAIT_EXTERNAL_SEC,
            "external_total_sec": DEFAULT_WAIT_TOTAL_SEC,
        },
    }
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        print("项目：%s" % project)
        print("变更：%s" % change_dir.name)
        print("阶段：%s；状态：%s" % (state.get("phase"), state.get("status")))
        print("下一步：%s" % state.get("next"))
        print("交接：%s" % (h or "无"))
    return 0


def cmd_run(args):
    project = find_project(args.project)
    change_dir, state, err = resolve_change(project, args.change)
    if err:
        print(json.dumps({"error": err}, ensure_ascii=False) if args.json else "错误：%s" % err)
        return 2

    # 需要用户确认的门禁
    phase = str(state.get("phase", ""))
    stage = handoff_stage(state)
    h = handoff_info(state) or {}
    # system-v27：澄清确认后交接的接手方本来就要在规格、计划阶段工作；管理者轮换也可能发生在规划阶段。
    early_ok = stage in ("after-clarify", "manager-rotation") and str(h.get("status", "")) == "ready"
    if phase in ("澄清", "规格", "计划", "待确认", "路由") and not early_ok:
        brief = decision_brief_stub(change_dir, state, "尚未完成规划确认，不能自动进入执行管理")
        if args.json:
            print(json.dumps({"ok": False, "gate": "user_confirm", "brief": brief}, ensure_ascii=False, indent=2))
        else:
            print(brief)
        return 4

    ok, errors, details = validate_handoff(change_dir, state)
    if not ok:
        if args.json:
            print(json.dumps({"ok": False, "errors": errors, "details": details}, ensure_ascii=False, indent=2))
        else:
            print("交接校验失败，不启动会话：")
            for e in errors:
                print("  - %s" % e)
        return 3

    prompt = next_prompt(change_dir, state)
    tool = args.tool or _detect_tool()
    argv = tool_invocation(tool, prompt, project)
    if argv is None:
        msg = "不支持的工具：%s；可用：claude、codex、opencode、pi、agy、qoder、dsh" % tool
        print(json.dumps({"error": msg}, ensure_ascii=False) if args.json else "错误：%s" % msg)
        return 2

    payload = {"ok": True, "tool": tool, "cwd": str(project), "argv": argv, "prompt": prompt, "dry_run": bool(args.dry_run or args.print_only)}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("将启动：%s" % " ".join(argv))
        print("工作目录：%s" % project)
        print("启动语：%s" % prompt)

    if args.dry_run or args.print_only:
        return 0

    # 真正执行：需要本机已安装对应 CLI
    if shutil.which(argv[0]) is None:
        print("错误：找不到命令 %s；请安装或改用 --print-only" % argv[0])
        return 2
    try:
        p = subprocess.run(argv, cwd=str(project))
        return p.returncode
    except OSError as e:
        print("错误：无法启动：%s" % e)
        return 2


def _detect_tool():
    for name in ("claude", "codex", "opencode", "pi", "agy", "qoder", "dsh"):
        if shutil.which(name):
            return "deepseek" if name == "dsh" else name
    return "claude"



def cmd_git_snapshot(args):
    project = find_project(args.project)
    if handoff_checks is None:
        msg = "handoff_checks 模块不可用"
        print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False) if args.json else "错误：%s" % msg)
        return 2
    snap = handoff_checks.collect_git_snapshot(project)
    if args.json:
        print(json.dumps({"project": str(project), "snapshot": snap}, ensure_ascii=False, indent=2))
    else:
        print("项目：%s" % project)
        if snap is None:
            print("不是 git 仓库（或 git 不可用），无快照")
            return 0
        print("## 交接时 git 快照")
        print(handoff_checks.format_git_snapshot_markdown(snap).rstrip())
    return 0


def cmd_archive_handoff(args):
    project = find_project(args.project)
    change_dir, state, err = resolve_change(project, args.change)
    if err:
        out = {"ok": False, "error": err}
        print(json.dumps(out, ensure_ascii=False, indent=2) if args.json else "错误：%s" % err)
        return 2
    if handoff_checks is None:
        msg = "handoff_checks 模块不可用"
        print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False) if args.json else "错误：%s" % msg)
        return 2
    ok, msg, details = handoff_checks.archive_existing_handoff(
        change_dir,
        handoff_info(state) or {},
        change_dir / "state.yaml",
        update_state=not args.no_update_state,
    )
    if args.json:
        print(json.dumps({"ok": ok, "message": msg, "details": details}, ensure_ascii=False, indent=2))
    else:
        print("变更：%s" % change_dir.name)
        print(msg if ok else ("错误：" + msg))
        if ok:
            print("归档为：%s" % details.get("archived_as"))
            print("下一 seq：%s" % details.get("next_seq"))
    return 0 if ok else 3

def main(argv=None):
    ap = argparse.ArgumentParser(description="终端自动接力器（system-v24）")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project", default=None, help="项目根目录，默认从当前目录向上查找 .dev/")
    common.add_argument("--change", default=None, help="变更名或目录名")
    common.add_argument("--json", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("validate-handoff", parents=[common], help="强校验交接包")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("next-prompt", parents=[common], help="输出下一任 Manager 启动语")
    p.set_defaults(func=cmd_next_prompt)

    p = sub.add_parser("status", parents=[common], help="显示变更与交接状态")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("run", parents=[common], help="校验通过后拉起全新 CLI 会话（或 dry-run）")
    p.add_argument("--tool", default=None, help="claude|codex|opencode|pi|agy|qoder|dsh")
    p.add_argument("--dry-run", action="store_true", help="只校验并打印，不执行")
    p.add_argument("--print-only", action="store_true", help="同 --dry-run")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("git-snapshot", parents=[common], help="只读打印当前项目的 git 快照（供写入交接包）")
    p.set_defaults(func=cmd_git_snapshot)

    p = sub.add_parser("archive-handoff", parents=[common], help="将现有 handoff/to-manager.md 归档为 to-manager-<seq>.md")
    p.add_argument("--no-update-state", action="store_true", help="只归档文件，不改 state.yaml 的 seq")
    p.set_defaults(func=cmd_archive_handoff)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
