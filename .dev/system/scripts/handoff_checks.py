#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""system-v28：交接包只读校验与归档辅助。干净室标准库实现，供 runner.py 调用。"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path


def strip_fenced_blocks(text):
    return re.sub(r"```.*?```", "", text or "", flags=re.S)


def find_placeholders(text):
    """找出交接包中残留的模板占位符。返回命中说明列表。"""
    body = strip_fenced_blocks(text)
    hits = []
    patterns = [
        (r"<变更目录名或变更名>", "模板占位符 <变更目录名或变更名>"),
        (r"<变更名>", "模板占位符 <变更名>"),
        (
            r"<after-clarify\s*\|\s*after-plan\s*\|\s*manager-rotation>",
            "模板占位符 <after-clarify | after-plan | manager-rotation>",
        ),
        (r"<澄清会话\s*\|\s*管理会话>", "模板占位符 <澄清会话 | 管理会话>"),
        (r"<YYYY-MM-DD[^>\n]*>", "模板占位符 <YYYY-MM-DD …>"),
        (r"<时间>", "模板占位符 <时间>"),
        (r"(?<![\w/])TODO(?![\w/])", "残留 TODO"),
        (r"待填写", "残留 待填写"),
        (r"(?<![\w/])TBD(?![\w/])", "残留 TBD"),
    ]
    for pat, label in patterns:
        if re.search(pat, body):
            hits.append(label)
    seen = set()
    out = []
    for h in hits:
        if h not in seen:
            seen.add(h)
            out.append(h)
    return out


def parse_required_reads(text):
    """解析交接包 ## 必读 小节中的反引号路径，返回 [(raw, optional, line)]。"""
    if not text:
        return []
    m = re.search(r"^##\s*必读[^\n]*\n(.*?)(?=^##\s|\Z)", text, re.M | re.S)
    if not m:
        return []
    section = m.group(1)
    items = []
    tick = chr(96)
    pat = re.compile(tick + r"([^" + tick + r"]+)" + tick)
    for line in section.splitlines():
        for mm in pat.finditer(line):
            raw = mm.group(1).strip()
            optional = ("（如有）" in line) or ("(如有)" in line) or (
                "如有" in line and "通常还没有" in line
            )
            items.append((raw, optional, line))
    return items


def list_archived_seqs(change_dir):
    """列出 handoff/to-manager-<N>.md 的 N（正整数），升序。"""
    hd = Path(change_dir) / "handoff"
    if not hd.is_dir():
        return []
    seqs = []
    for pth in hd.iterdir():
        m = re.fullmatch(r"to-manager-(\d+)\.md", pth.name)
        if m and pth.is_file():
            seqs.append(int(m.group(1)))
    return sorted(seqs)


def collect_git_snapshot(project):
    """只读收集 git 快照。非 git 仓库返回 None。"""
    project = Path(project)
    try:
        r = subprocess.run(
            ["git", "-C", str(project), "rev-parse", "--is-inside-work-tree"],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0 or "true" not in (r.stdout or "").lower():
        return None

    def _git(*args):
        try:
            p = subprocess.run(
                ["git", "-C", str(project), *args],
                capture_output=True, text=True, timeout=15,
            )
            return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
        except (OSError, subprocess.TimeoutExpired) as e:
            return 1, "", str(e)

    code, branch, _ = _git("rev-parse", "--abbrev-ref", "HEAD")
    if code != 0:
        branch = ""
    code, head, _ = _git("rev-parse", "--short", "HEAD")
    if code != 0:
        head = ""
    code, status_out, _ = _git("status", "--porcelain")
    dirty = bool(status_out.strip()) if code == 0 else None
    code, wt_out, _ = _git("worktree", "list", "--porcelain")
    worktrees = []
    if code == 0 and wt_out:
        cur_wt = {}
        for line in wt_out.splitlines():
            if line.startswith("worktree "):
                if cur_wt:
                    worktrees.append(cur_wt)
                cur_wt = {"path": line[len("worktree "):].strip()}
            elif line.startswith("HEAD "):
                cur_wt["head"] = line[len("HEAD "):].strip()[:12]
            elif line.startswith("branch "):
                cur_wt["branch"] = line[len("branch "):].strip().replace("refs/heads/", "")
            elif line == "detached":
                cur_wt["detached"] = True
        if cur_wt:
            worktrees.append(cur_wt)
    else:
        code2, wt2, _ = _git("worktree", "list")
        if code2 == 0:
            for line in wt2.splitlines():
                if line.strip():
                    worktrees.append({"raw": line.strip()})
    return {"branch": branch, "head": head, "dirty": dirty, "worktrees": worktrees}


def format_git_snapshot_markdown(snap):
    if not snap:
        return "（当前目录不是 git 仓库，跳过）\n"
    lines = [
        "branch: %s" % snap.get("branch", ""),
        "head: %s" % snap.get("head", ""),
        "dirty: %s" % ("true" if snap.get("dirty") else "false"),
        "worktrees:",
    ]
    wts = snap.get("worktrees") or []
    if not wts:
        lines.append("  - （无额外 worktree）")
    else:
        for w in wts:
            if "raw" in w:
                lines.append("  - %s" % w["raw"])
            else:
                bits = [w.get("path", "")]
                if w.get("branch"):
                    bits.append("branch=%s" % w["branch"])
                if w.get("head"):
                    bits.append("head=%s" % w["head"])
                if w.get("detached"):
                    bits.append("detached")
                lines.append("  - " + " ".join(x for x in bits if x))
    return "\n".join(lines) + "\n"


def parse_recorded_git_snapshot(text, handoff_dict=None):
    """从交接包 ## 交接时 git 快照 或 handoff 字段读取已记录快照。无则返回 None。"""
    recorded = {}
    h = handoff_dict or {}
    for key in ("branch", "head", "dirty", "worktrees"):
        if key in h and h.get(key) not in (None, ""):
            recorded[key] = h.get(key)
    if text:
        m = re.search(
            r"^##\s*交接时\s*git\s*快照[^\n]*\n(.*?)(?=^##\s|\Z)",
            text, re.M | re.S | re.I,
        )
        if m:
            block = m.group(1)
            bm = re.search(r"^\s*branch\s*:\s*(\S+)", block, re.M)
            if bm:
                recorded["branch"] = bm.group(1).strip()
            hm = re.search(r"^\s*head\s*:\s*(\S+)", block, re.M)
            if hm:
                recorded["head"] = hm.group(1).strip()
            dm = re.search(r"^\s*dirty\s*:\s*(\S+)", block, re.M)
            if dm:
                val = dm.group(1).strip().lower()
                recorded["dirty"] = val in ("true", "yes", "1", "脏", "有")
            wm = re.search(r"^\s*worktrees\s*:\s*(.*)$", block, re.M)
            if wm:
                rest = wm.group(1).strip()
                wlist = []
                if rest and rest not in ("[]", "无", "（无）", "(无)"):
                    wlist.append(rest)
                after = block[wm.end():]
                for line in after.splitlines():
                    if re.match(r"^\s*-\s+", line):
                        wlist.append(re.sub(r"^\s*-\s+", "", line).strip())
                    elif line.strip() and not line[0].isspace() and not line.strip().startswith("#"):
                        break
                recorded["worktrees"] = wlist
    return recorded or None


def reconcile_git_snapshot(recorded, live):
    """比较记录与现场，返回警告列表（非阻塞）。"""
    warnings = []
    if not recorded or not live:
        return warnings
    rb = str(recorded.get("branch") or "").strip()
    lb = str(live.get("branch") or "").strip()
    if rb and lb and rb != lb:
        warnings.append("git 分支不一致：交接记录 %s，当前 %s" % (rb, lb))
    rh = str(recorded.get("head") or "").strip()
    lh = str(live.get("head") or "").strip()
    if rh and lh and not (lh.startswith(rh) or rh.startswith(lh)):
        warnings.append("git HEAD 不一致：交接记录 %s，当前 %s" % (rh, lh))
    if "dirty" in recorded and live.get("dirty") is not None:
        rd = recorded.get("dirty")
        if isinstance(rd, str):
            rd = rd.strip().lower() in ("true", "yes", "1", "脏", "有")
        ld = bool(live.get("dirty"))
        if bool(rd) != ld:
            warnings.append(
                "git 工作区脏状态不一致：交接记录 dirty=%s，当前 dirty=%s" % (rd, ld)
            )
    rw = recorded.get("worktrees")
    lw = live.get("worktrees")
    if isinstance(rw, list) and lw is not None:
        def _norm_list(items):
            out = []
            for it in items:
                if isinstance(it, dict):
                    out.append(str(it.get("path") or it.get("raw") or it))
                else:
                    out.append(str(it))
            skip = ("无", "（无）", "(无)", "（无额外 worktree）", "(无额外 worktree)", "无额外 worktree")
            cleaned = []
            for x in out:
                s = re.sub(r"^[-*\s]+", "", str(x)).strip()
                if not s or s in skip:
                    continue
                cleaned.append(s)
            return sorted(cleaned)
        rn = _norm_list(rw)
        ln = _norm_list(lw if isinstance(lw, list) else [])
        # 记录侧只有占位（无额外）时不做比较；两边都有具体路径才比
        if rn and ln and rn != ln:
            warnings.append("git worktree 列表不一致：交接记录 %s，当前 %s" % (rn, ln))
    return warnings


def project_from_change_dir(change_dir):
    cand = Path(change_dir).resolve()
    project = None
    for pth in [cand, *cand.parents]:
        if (pth / ".dev" / "changes").is_dir():
            return pth
        if (pth / ".git").exists() and project is None:
            project = pth
    return project or (cand.parents[2] if len(cand.parents) >= 2 else cand)


def enrich_handoff_validation(change_dir, stage, handoff_dict, errors, details):
    """占位符 / 必读路径 / seq / 体积警告 / git 快照对账。只读。"""
    details.setdefault("warnings", [])
    details.setdefault("checks", [])
    h = handoff_dict or {}
    rel = h.get("file") or "handoff/to-manager.md"
    path = Path(change_dir) / rel
    text = ""
    if path.is_file():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""

    if text.strip():
        ph = find_placeholders(text)
        details["placeholders"] = ph
        for label in ph:
            errors.append("交接包残留未填写内容：%s" % label)

    stage = (stage or "").strip().lower()
    items = parse_required_reads(text)
    details["required_reads"] = []
    for raw, optional, _line in items:
        rel_path = raw.rstrip("/")
        target = Path(change_dir) / rel_path
        if stage == "after-clarify" and rel_path in ("design.md", "tasks.md", "specs"):
            optional = True
        exists = target.exists()
        details["required_reads"].append({"path": raw, "exists": exists, "optional": optional})
        if not exists and not optional:
            errors.append("必读路径不存在：%s" % raw)

    seq_raw = h.get("seq")
    archived = list_archived_seqs(change_dir)
    details["archived_seqs"] = archived
    if seq_raw is not None and str(seq_raw).strip() != "":
        try:
            seq = int(str(seq_raw).strip())
            details["seq"] = seq
            if seq < 1:
                errors.append("handoff.seq 必须是正整数（当前：%s）" % seq_raw)
            elif archived and seq <= max(archived):
                errors.append(
                    "handoff.seq=%s 未大于已归档交接包最大序号 %s（存在 to-manager-%s.md）"
                    % (seq, max(archived), max(archived))
                )
        except ValueError:
            errors.append("handoff.seq 不是整数（当前：%s）" % seq_raw)

    if text:
        nlines = len(text.splitlines())
        details["handoff_lines"] = nlines
        if nlines > 150:
            details["warnings"].append(
                "交接包超过 150 行（当前 %d 行），可能复制了全文，请保持导航索引定位" % nlines
            )

    recorded = parse_recorded_git_snapshot(text, h)
    details["recorded_git"] = recorded
    if recorded:
        project = project_from_change_dir(change_dir)
        live = collect_git_snapshot(project)
        details["live_git"] = live
        for w in reconcile_git_snapshot(recorded, live):
            details["warnings"].append(w)


def archive_existing_handoff(change_dir, handoff_dict=None, state_path=None, update_state=True):
    """把现有 handoff/to-manager.md 归档为 to-manager-<seq>.md，并递增 seq。"""
    change_dir = Path(change_dir)
    hd = change_dir / "handoff"
    src = hd / "to-manager.md"
    details = {"change": change_dir.name}
    if not src.is_file():
        return False, "没有可归档的 handoff/to-manager.md", details
    h = handoff_dict or {}
    try:
        cur_seq = int(str(h.get("seq") or "1").strip())
    except ValueError:
        cur_seq = 1
    if cur_seq < 1:
        cur_seq = 1
    archived = list_archived_seqs(change_dir)
    use_seq = cur_seq
    dest = hd / ("to-manager-%d.md" % use_seq)
    if dest.exists() or (archived and use_seq in archived):
        use_seq = (max(archived) if archived else cur_seq) + 1
        dest = hd / ("to-manager-%d.md" % use_seq)
    hd.mkdir(parents=True, exist_ok=True)
    src.replace(dest)
    next_seq = use_seq + 1
    details.update({"archived_as": dest.name, "archived_seq": use_seq, "next_seq": next_seq})
    if update_state:
        sp = Path(state_path) if state_path else (change_dir / "state.yaml")
        try:
            raw = sp.read_text(encoding="utf-8")
        except OSError:
            raw = ""
        if re.search(r"^(\s*seq\s*:)", raw, re.M):
            raw2 = re.sub(r"^(\s*seq\s*:)\s*.*$", r"\1 %d" % next_seq, raw, count=1, flags=re.M)
        elif re.search(r"^handoff\s*:\s*\{[^}]*\}", raw, re.M):
            def _bump_inline(m):
                body = m.group(0)
                if re.search(r"\bseq\s*:", body):
                    body = re.sub(r"(\bseq\s*:)\s*[^,}]+", r"\1 %d" % next_seq, body)
                else:
                    body = body.rstrip("}") + ", seq: %d}" % next_seq
                return body
            raw2 = re.sub(r"^handoff\s*:\s*\{[^}]*\}", _bump_inline, raw, count=1, flags=re.M)
        elif re.search(r"^handoff\s*:", raw, re.M):
            raw2 = raw
            if not re.search(r"^\s+seq\s*:", raw, re.M):
                raw2 = re.sub(
                    r"^(handoff\s*:\s*\n)",
                    r"\1  seq: %d\n" % next_seq,
                    raw, count=1, flags=re.M,
                )
        else:
            raw2 = raw.rstrip() + "\nhandoff:\n  seq: %d\n" % next_seq
        try:
            sp.write_text(raw2, encoding="utf-8")
            details["state_updated"] = True
        except OSError as e:
            details["state_updated"] = False
            details["state_error"] = str(e)
    return True, "已归档为 handoff/%s，下一 seq=%d" % (dest.name, next_seq), details

