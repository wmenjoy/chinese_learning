#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
开发体系安装脚本（只用 Python 3 标准库，3.8 及以上）。

用法见 INSTALL.md 第 2 节。默认不覆盖已有文件；冲突只报告。

安装后把体系版本和每个已安装文件的校验值写入清单文件：
项目级 .dev/system/.install-manifest.json，用户级 ~/.dev-system/.install-manifest.json。
再次运行时，如果清单存在，按升级规则处理（见 INSTALL.md 第 3.6 节）。
"""
import argparse
import hashlib
import filecmp
import shutil
import json
import os
import re
import shlex
import sys
from pathlib import Path

SYSTEM_ROOT = Path(__file__).resolve().parent.parent
TOOLS = ["claude", "codex", "opencode", "pi", "agy", "deepseek", "qoder", "qoder-cn", "cursor"]
BEGIN = "<!-- dev-system:entry:begin -->"
END = "<!-- dev-system:entry:end -->"
HOOK_MARK = "dev-system-session-start"
GUARD_MARK = "dev-system-guard"
PRECOMPACT_TOOLS = {"claude", "codex", "qoder", "qoder-cn"}
GUARD_COMMAND_TOOLS = {"claude", "codex", "qoder", "qoder-cn", "cursor", "agy"}
REL_DIRS = "templates|rules|checklists|harness|commands|agents|skills"
MANIFEST_NAME = ".install-manifest.json"
# 安装到体系本体后，要改写内部路径的目录（AI 会读取的正文）。INSTALL.md 等说明文档描述的是源目录结构，不改写。
BODY_DIRS = {"skills", "commands", "agents", "rules", "checklists", "harness", "templates"}
SHARED_SKILL_TOOLS = {"codex", "opencode", "pi", "agy", "deepseek", "cursor"}
LINK_COMMAND_TOOLS = {"claude", "opencode", "qoder", "qoder-cn"}
# v11：角色文件格式与本体 agents/ 一致（frontmatter 含 name 和 description）的工具，角色用软连接
LINK_AGENT_TOOLS = {"claude", "qoder", "qoder-cn", "agy"}


def sha(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def system_version():
    p = SYSTEM_ROOT / "VERSION"
    return read(p).strip() if p.is_file() else "未知"


def read(p):
    return Path(p).read_text(encoding="utf-8")


def session_text():
    t = read(SYSTEM_ROOT / "harness" / "session-start.md")
    parts = t.split("\n---\n", 1)
    return (parts[1] if len(parts) == 2 else t).strip() + "\n"


def entry_snippet():
    t = read(SYSTEM_ROOT / "templates" / "dev" / "entry-snippet.md")
    t = re.sub(r"^\s*<!--.*?-->\s*\n", "", t, count=1, flags=re.S)
    return t.strip() + "\n"


def rewrite_paths(text, root_ref):
    """把正文中相对体系根目录的路径改成安装后的实际位置。

    只改写前面不是字母、数字、下划线、. / ~ $ @ - 的 templates/ 等目录名，因此
    .agents/skills/、.qoder/rules/、src/templates/ 这类带前缀的路径不会被改写。
    已经带 .dev/system/ 前缀的路径前面是 /，也不会重复改写。
    """
    pat = re.compile(r"(?<![\w./~$@-])(" + REL_DIRS + r")/")
    text = pat.sub(lambda m: root_ref + "/" + m.group(1) + "/", text)
    # 原文说明“路径相对于本体系根目录”，改写后路径已是安装后的位置。
    text = text.replace("路径相对于本体系根目录（", "路径已写成安装后的实际位置，原文中相对本体系根目录（")
    text = text.replace("- 路径相对于本体系根目录。", "- 路径已写成安装后的实际位置（原文相对于本体系根目录）。")
    return text


def body_bytes(p, root_ref):
    """体系本体文件安装后的内容：正文目录下的 Markdown 改写内部路径，其余原样。"""
    data = p.read_bytes()
    relp = p.relative_to(SYSTEM_ROOT)
    if p.suffix == ".md" and len(relp.parts) > 1 and relp.parts[0] in BODY_DIRS:
        data = rewrite_paths(data.decode("utf-8"), root_ref).encode("utf-8")
    return data


def split_frontmatter(text):
    m = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
    if not m:
        return "", text
    return m.group(1), text[m.end():]


def yaml_str(s):
    return json.dumps(s, ensure_ascii=False)


def role_meta(path):
    """返回（标题，描述，去掉 frontmatter 的正文，原文）。

    v11 起本体 agents/ 的角色文件带 frontmatter（name、description）。描述优先取 frontmatter 中的
    description；没有时按标题和职责生成，与旧版本相同。正文不含 frontmatter，供 Codex 和 OpenCode 生成文件使用。
    """
    raw = read(path)
    fm, text = split_frontmatter(raw)
    m = re.search(r"^#\s*角色[:：]\s*(.+)$", text, re.M)
    title = m.group(1).strip() if m else path.stem
    duty = ""
    m2 = re.search(r"^##\s*职责\s*\n+(.+)$", text, re.M)
    if m2:
        duty = m2.group(1).strip()
    desc = ("开发体系角色：%s。%s" % (title, duty)).strip()
    if fm:
        m3 = re.search(r"^description:\s*(.*)$", fm, re.M)
        if m3:
            v = m3.group(1).strip()
            if v.startswith('"'):
                try:
                    v = json.loads(v)
                except ValueError:
                    v = v.strip('"')
            elif v.startswith("'") and v.endswith("'"):
                v = v[1:-1].replace("''", "'")
            if v:
                desc = v
    return title, desc, text, raw


class Plan:
    def __init__(self, args):
        self.args = args
        self.items = []   # dict(path, content, kind, tool, mode)
        self.notes = []

    def add(self, path, content, kind, tool, mode="file"):
        self.items.append(dict(path=Path(path), content=content, kind=kind, tool=tool, mode=mode))

    def add_link(self, path, target, kind, tool, fallback, is_dir):
        """软连接项。target 是体系本体中的目标；fallback 是不能创建软连接时复制的内容。"""
        self.items.append(dict(path=Path(path), content=None, kind=kind, tool=tool, mode="link",
                               target=Path(target), fallback=fallback, is_dir=is_dir))


def system_files():
    out = []
    for p in sorted(SYSTEM_ROOT.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and p.name != MANIFEST_NAME:
            out.append(p)
    return out


def tool_layout(tool, scope, project, home):
    """返回该工具在该范围下的落点。路径来源见 SOURCES.md。"""
    P = scope == "project"
    L = {}
    if tool == "claude":
        base = project / ".claude" if P else home / ".claude"
        L.update(skills=base / "skills", commands=base / "commands", agents=base / "agents",
                 agents_fmt="md", hook="claude", hook_cfg=base / "settings.json",
                 hook_dir=base / "hooks", entry=None)
    elif tool == "codex":
        ch = Path(os.environ.get("CODEX_HOME") or (home / ".codex"))
        L.update(skills=(project / ".agents" / "skills") if P else home / ".agents" / "skills",
                 commands=None, agents=(project / ".codex" / "agents") if P else ch / "agents",
                 agents_fmt="toml", hook="codex",
                 hook_cfg=(project / ".codex" / "hooks.json") if P else ch / "hooks.json",
                 hook_dir=(project / ".codex" / "hooks") if P else ch / "hooks", entry=None)
    elif tool == "opencode":
        base = project / ".opencode" if P else home / ".config" / "opencode"
        L.update(skills=base / "skills", commands=base / "commands", agents=base / "agents",
                 agents_fmt="opencode", hook="opencode", hook_cfg=None,
                 hook_dir=base / "plugins", entry=None)
    elif tool == "pi":
        base = project / ".pi" if P else home / ".pi" / "agent"
        L.update(skills=base / "skills", commands=base / "prompts", agents=None,
                 agents_fmt=None, hook="pi", hook_cfg=None, hook_dir=base / "extensions", entry=None)
    elif tool == "agy":
        L.update(skills=(project / ".agents" / "skills") if P else home / ".gemini" / "config" / "skills",
                 commands=None,
                 agents=(project / ".agents" / "agents") if P else home / ".gemini" / "config" / "agents",
                 agents_fmt="md", hook="agy",
                 hook_cfg=(project / ".agents" / "hooks.json") if P else home / ".gemini" / "config" / "hooks.json",
                 hook_dir=(project / ".agents" / "hooks") if P else home / ".gemini" / "config" / "hooks",
                 entry=None)
    elif tool == "deepseek":
        dh = Path(os.environ.get("DSH_HOME") or (home / ".dsh"))
        L.update(skills=(project / ".dsh" / "skills") if P else dh / "skills",
                 commands=None, agents=None, agents_fmt=None, hook=None, hook_cfg=None, hook_dir=None,
                 entry=None)
    elif tool == "qoder":
        base = project / ".qoder" if P else home / ".qoder"
        L.update(skills=base / "skills", commands=base / "commands", agents=base / "agents",
                 agents_fmt="md", hook="qoder", hook_cfg=base / "settings.json",
                 hook_dir=base / "hooks", entry=None)
    elif tool == "qoder-cn":
        # 项目级与国际版共用 .qoder/；用户级落到 ~/.qoder-cn/
        base = project / ".qoder" if P else home / ".qoder-cn"
        L.update(skills=base / "skills", commands=base / "commands", agents=base / "agents",
                 agents_fmt="md", hook="qoder", hook_cfg=base / "settings.json",
                 hook_dir=base / "hooks", entry=None)
    elif tool == "cursor":
        base = project / ".cursor" if P else home / ".cursor"
        L.update(skills=(project / ".agents" / "skills") if P else home / ".agents" / "skills",
                 commands=None, agents=None, agents_fmt=None, hook="cursor",
                 hook_cfg=base / "hooks.json", hook_dir=base / "hooks", entry=None)
    return L


def skill_dir(tool, scope, project, home):
    """v10：技能位置。共用 .agents/skills 的工具放在一起，Claude Code 和 Qoder 用各自目录。"""
    P = scope == "project"
    if tool in SHARED_SKILL_TOOLS:
        return (project / ".agents" / "skills") if P else home / ".agents" / "skills"
    if tool == "claude":
        return (project / ".claude" / "skills") if P else home / ".claude" / "skills"
    if tool == "qoder":
        return (project / ".qoder" / "skills") if P else home / ".qoder" / "skills"
    if tool == "qoder-cn":
        return (project / ".qoder" / "skills") if P else home / ".qoder-cn" / "skills"
    raise ValueError(tool)


def entry_candidates(tool, scope, project, home):
    P = scope == "project"
    if tool == "claude":
        if P:
            return [project / "CLAUDE.md", project / ".claude" / "CLAUDE.md", project / "AGENTS.md"], project / "CLAUDE.md"
        return [home / ".claude" / "CLAUDE.md"], home / ".claude" / "CLAUDE.md"
    if tool == "codex":
        if P:
            return [project / "AGENTS.md"], project / "AGENTS.md"
        ch = Path(os.environ.get("CODEX_HOME") or (home / ".codex"))
        return [ch / "AGENTS.override.md", ch / "AGENTS.md"], ch / "AGENTS.md"
    if tool == "opencode":
        if P:
            return [project / "AGENTS.md"], project / "AGENTS.md"
        return [home / ".config" / "opencode" / "AGENTS.md"], home / ".config" / "opencode" / "AGENTS.md"
    if tool == "pi":
        if P:
            return [project / "AGENTS.md", project / "CLAUDE.md"], project / "AGENTS.md"
        a = home / ".pi" / "agent"
        return [a / "AGENTS.override.md", a / "AGENTS.md", a / "CLAUDE.md"], a / "AGENTS.md"
    if tool == "agy":
        if P:
            return [project / "AGENTS.md", project / "GEMINI.md"], project / "AGENTS.md"
        g = home / ".gemini"
        return [g / "AGENTS.md", g / "GEMINI.md", g / "config" / "AGENTS.md", g / "config" / "GEMINI.md"], g / "AGENTS.md"
    if tool == "deepseek":
        if P:
            return [project / "AGENTS.md", project / "CLAUDE.md"], project / "AGENTS.md"
        dh = Path(os.environ.get("DSH_HOME") or (home / ".dsh"))
        ah = Path(os.environ.get("DSH_AGENTS_HOME") or (home / ".agents"))
        return [dh / "AGENTS.md", ah / "AGENTS.md"], dh / "AGENTS.md"
    if tool == "qoder":
        if P:
            return [project / "AGENTS.md"], project / "AGENTS.md"
        return [home / ".qoder" / "AGENTS.md"], home / ".qoder" / "AGENTS.md"
    if tool == "qoder-cn":
        if P:
            return [project / "AGENTS.md"], project / "AGENTS.md"
        return [home / ".qoder-cn" / "AGENTS.md"], home / ".qoder-cn" / "AGENTS.md"
    if tool == "cursor":
        if P:
            return [project / "AGENTS.md", project / ".cursor" / "AGENTS.md"], project / "AGENTS.md"
        return [home / ".cursor" / "AGENTS.md"], home / ".cursor" / "AGENTS.md"
    return [], None


SESSION_READER_PY = r"""
def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def session_text():
    # 本脚本的唯一副本在 <体系本体>/harness/hooks/ 下；经软连接调用时 realpath 指向那里。
    here = os.path.realpath(__file__)
    cands = [os.path.join(os.path.dirname(os.path.dirname(here)), "session-start.md")]
    # 退回复制时脚本在工具目录里：向上找项目的 .dev/system，再找 ~/.dev-system。
    d = os.path.dirname(here)
    while True:
        cands.append(os.path.join(d, ".dev", "system", "harness", "session-start.md"))
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    cands.append(os.path.join(os.path.expanduser("~"), ".dev-system", "harness", "session-start.md"))
    for c in cands:
        t = _read(c)
        if t is not None:
            parts = t.split("\n---\n", 1)
            return (parts[1] if len(parts) == 2 else t).strip() + "\n"
    return ""
"""


SESSION_DIGEST_PY = '\ndef _read_stdin():\n    # 非阻塞读取钩子 JSON（source、cwd 等）；标准输入是终端、为空或迟迟不关闭时返回空串。\n    try:\n        if sys.stdin is None or sys.stdin.isatty():\n            return ""\n    except Exception:\n        return ""\n    try:\n        import select\n        fd = sys.stdin.fileno()\n        chunks = []\n        while sum(len(c) for c in chunks) < (1 << 20):\n            ready, _, _ = select.select([fd], [], [], 0.5)\n            if not ready:\n                break\n            b = os.read(fd, 65536)\n            if not b:\n                break\n            chunks.append(b)\n        return b"".join(chunks).decode("utf-8", "replace")\n    except Exception:\n        try:\n            return sys.stdin.read()\n        except Exception:\n            return ""\n\n\ndef digest_script():\n    # 与 session_text() 相同的定位方式：本体 harness/hooks 的上两级是本体根目录。\n    here = os.path.realpath(__file__)\n    cands = [os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(here))), "scripts", "session_digest.py")]\n    d = os.path.dirname(here)\n    while True:\n        cands.append(os.path.join(d, ".dev", "system", "scripts", "session_digest.py"))\n        parent = os.path.dirname(d)\n        if parent == d:\n            break\n        d = parent\n    cands.append(os.path.join(os.path.expanduser("~"), ".dev-system", "scripts", "session_digest.py"))\n    for c in cands:\n        if os.path.isfile(c):\n            return c\n    return None\n\n\ndef recovery_digest(raw):\n    # system-v27 补充：有进行中的变更时追加恢复线索；没有时返回空串。失败一律忽略。\n    try:\n        script = digest_script()\n        if not script:\n            return ""\n        import subprocess\n        env = dict(os.environ)\n        env["PYTHONDONTWRITEBYTECODE"] = "1"\n        r = subprocess.run([sys.executable, script], input=raw or "{}", stdout=subprocess.PIPE,\n                           stderr=subprocess.DEVNULL, timeout=10, env=env, cwd=os.getcwd(),\n                           universal_newlines=True)\n        if r.returncode == 0:\n            return r.stdout\n    except Exception:\n        pass\n    return ""\n\n\n'


def hook_script(fmt, text=None):
    """会话开始脚本：运行时读取体系本体中的 harness/session-start.md，不把文字写死在脚本里。"""
    if fmt == "agy":
        emit = ('    out = {"injectSteps": [{"systemMessage": {"systemMessage": TEXT}}]}\n'
                '    sys.stdout.write(json.dumps(out, ensure_ascii=False))\n')
    else:
        emit = '    sys.stdout.write(TEXT)\n'
    return ("#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\n"
            "# " + HOOK_MARK + "：会话开始时读取体系本体 harness/session-start.md 中分隔线之后的文字并输出；有进行中的变更时追加 scripts/session_digest.py 的恢复线索。由 scripts/install.py 生成。\n"
            "import json\nimport os\nimport sys\n" + SESSION_READER_PY + SESSION_DIGEST_PY + "\n\ndef main():\n"
            "    raw = _read_stdin()\n"
            "    TEXT = session_text()\n"
            "    EXTRA = recovery_digest(raw)\n"
            "    if EXTRA:\n        TEXT = (TEXT if TEXT.endswith('\\n') or not TEXT else TEXT + '\\n') + EXTRA\n"
            + emit +
            "\n\nif __name__ == \"__main__\":\n    main()\n")


def hook_command(script_path, scope):
    py = "python" if os.name == "nt" else "python3"
    if scope == "project":
        return py + ' "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/' + script_path + '"'
    return py + " " + shlex.quote(str(script_path))


def hook_entry(kind, cmd):
    h = {"type": "command", "command": cmd}
    if kind == "agy":
        return h  # SessionStart 的处理程序直接列在事件下
    return {"hooks": [h]}


# v13：有 PreCompact 命令钩子的工具。压缩前由钩子运行 sessions.py snapshot，把当前会话只读提取成项目内的自动快照。


def snapshot_command(script_path, scope, tool):
    return hook_command(script_path, scope) + " snapshot --tool " + tool


JS_DIGEST = '\n// system-v27 补充：有进行中的变更时，在固定引导之后追加 scripts/session_digest.py 的恢复线索；失败时忽略。\nimport { spawnSync as digestSpawnSync } from "node:child_process"\n\nfunction recoveryDigest(): string {\n  try {\n    const here = realpathSync(fileURLToPath(import.meta.url))\n    const cands = [join(dirname(dirname(dirname(here))), "scripts", "session_digest.py")]\n    let d = dirname(here)\n    while (true) {\n      cands.push(join(d, ".dev", "system", "scripts", "session_digest.py"))\n      const parent = dirname(d)\n      if (parent === d) break\n      d = parent\n    }\n    cands.push(join(homedir(), ".dev-system", "scripts", "session_digest.py"))\n    const script = cands.find((c) => existsSync(c))\n    if (!script) return ""\n    const py = process.platform === "win32" ? "python" : "python3"\n    const env = Object.assign({}, process.env, { PYTHONDONTWRITEBYTECODE: "1" })\n    const r = digestSpawnSync(py, [script], { input: "{}", encoding: "utf-8", timeout: 10000, env })\n    return r.status === 0 && r.stdout ? r.stdout : ""\n  } catch {\n    return ""\n  }\n}\n\nfunction sessionOutput(): string {\n  const base = sessionText()\n  const extra = recoveryDigest()\n  if (!extra) return base\n  return (base.endsWith("\\\\n") || !base ? base : base + "\\\\n") + extra\n}\n'


def js_string(s):
    return json.dumps(s, ensure_ascii=False)


JS_READER = r"""import { readFileSync, existsSync } from "node:fs"
import { dirname, join, resolve } from "node:path"
import { homedir } from "node:os"
import { fileURLToPath } from "node:url"

function sessionText() {
  // 本文件的唯一副本在 <体系本体>/harness/hooks/ 下；经软连接加载时 realpath 指向那里。
  const here = realpath(fileURLToPath(import.meta.url))
  const cands = [join(dirname(dirname(here)), "session-start.md")]
  let d = dirname(here)
  while (true) {
    cands.push(join(d, ".dev", "system", "harness", "session-start.md"))
    const parent = dirname(d)
    if (parent === d) break
    d = parent
  }
  cands.push(join(homedir(), ".dev-system", "harness", "session-start.md"))
  for (const c of cands) {
    if (!existsSync(c)) continue
    const t = readFileSync(c, "utf-8")
    const i = t.indexOf("\n---\n")
    return (i >= 0 ? t.slice(i + 5) : t).trim() + "\\n"
  }
  return ""
}
"""


def _plain_js(src):
    for a, b in ((": string | null", ""), ("tool: string", "tool"), ("id: string | undefined", "id"),
                 ("file: string | undefined", "file"), ("extra?: Record<string, unknown>", "extra")):
        src = src.replace(a, b)
    return src


SNAPSHOT_JS = r"""
// v13：压缩前把当前会话只读提取成项目内的自动快照 context-auto.md（调用本体 scripts/sessions.py snapshot）。
// 失败时忽略，不影响压缩。
import { spawnSync } from "node:child_process"
import { existsSync as snapExists } from "node:fs"

function sessionsScript(): string | null {
  const here = realpathSync(fileURLToPath(import.meta.url))
  const cands = [join(dirname(dirname(dirname(here))), "scripts", "sessions.py")]
  let d = dirname(here)
  while (true) {
    cands.push(join(d, ".dev", "system", "scripts", "sessions.py"))
    const parent = dirname(d)
    if (parent === d) break
    d = parent
  }
  cands.push(join(homedir(), ".dev-system", "scripts", "sessions.py"))
  for (const c of cands) if (snapExists(c)) return c
  return null
}

function snapshotSession(tool: string, id: string | undefined, file: string | undefined, extra?: Record<string, unknown>) {
  try {
    const script = sessionsScript()
    if (!script) return
    const args = [script, "snapshot", "--tool", tool]
    if (id) args.push("--id", id)
    if (file) args.push("--transcript", file)
    const py = globalThis.process?.platform === "win32" ? "python" : "python3"
    spawnSync(py, args, { input: JSON.stringify(extra || {}), stdio: ["pipe", "ignore", "ignore"], timeout: 30000 })
  } catch {
    // 忽略
  }
}
"""


SNAPSHOT_JS_PLAIN = _plain_js(SNAPSHOT_JS)


def opencode_plugin(text=None):
    return ("// " + HOOK_MARK + "：在模型请求前把体系本体 harness/session-start.md 中的会话开始引导加入系统提示。由 scripts/install.py 生成。\n"
            "// 面向 OpenCode v2 插件 API（ctx.session.hook(\"context\")）。OpenCode v1 的插件 API 不同，见 INSTALL.md。\n"
            "import { Plugin } from \"@opencode/plugin\"\n"
            "import { realpathSync } from \"node:fs\"\n"
            + JS_READER.replace("realpath(", "realpathSync(") + _plain_js(JS_DIGEST).replace("): string", ")") +
            "\nexport default Plugin.define({\n  id: \"dev-system-session-start\",\n"
            "  async setup(ctx) {\n    await ctx.session.hook(\"context\", (event) => {\n"
            "      event.system.push({ type: \"text\", text: sessionOutput() })\n    })\n"
            "    await ctx.session.hook(\"compaction\", (event) => {\n"
            "      snapshotSession(\"opencode\", event.sessionID, undefined)\n    })\n  },\n})\n"
            + SNAPSHOT_JS_PLAIN)


def pi_extension(text=None):
    return ("// " + HOOK_MARK + "：每个会话第一次开始一轮对话时注入体系本体 harness/session-start.md 中的会话开始引导。由 scripts/install.py 生成。\n"
            'import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";\n'
            "import { realpathSync } from \"node:fs\";\n"
            + JS_READER.replace("realpath(", "realpathSync(").replace("function sessionText()", "function sessionText(): string") +
            JS_DIGEST.replace("process.platform", "(globalThis as any).process?.platform").replace("process.env", "((globalThis as any).process?.env ?? {})") +
            "\nexport default function (pi: ExtensionAPI) {\n  let injected = false;\n\n"
            '  pi.on("session_start", async () => {\n    injected = false;\n  });\n\n'
            '  pi.on("before_agent_start", async () => {\n    if (injected) return;\n    injected = true;\n'
            "    return {\n      message: { customType: \"dev-system-session-start\", content: sessionOutput(), display: false },\n    };\n  });\n"
            "  // v13：压缩前（session_before_compact）把当前会话只读提取成项目内的自动快照。不取消、不改变压缩。\n"
            "  pi.on(\"session_before_compact\", async (event, ctx) => {\n"
            "    let id: string | undefined;\n    let file: string | undefined;\n"
            "    try { id = ctx.sessionManager.getSessionId(); file = ctx.sessionManager.getSessionFile() ?? undefined; } catch {}\n"
            "    snapshotSession(\"pi\", id, file, { cwd: ctx.cwd, reason: event.reason });\n"
            "  });\n}\n"
            + SNAPSHOT_JS.replace("globalThis.process", "(globalThis as any).process"))


SESSION_FILES = {
    "std": HOOK_MARK + ".py",
    "agy": HOOK_MARK + "-agy.py",
    "opencode": HOOK_MARK + ".js",
    "pi": HOOK_MARK + ".ts",
}


def session_file_bytes(which):
    if which == "std":
        return hook_script("claude").encode("utf-8")
    if which == "agy":
        return hook_script("agy").encode("utf-8")
    if which == "opencode":
        return opencode_plugin().encode("utf-8")
    return pi_extension().encode("utf-8")


def build(args):
    plan = Plan(args)
    project = Path(args.project).resolve()
    home = Path(args.home).expanduser().resolve() if args.home else Path.home()
    scope = args.scope
    tools = TOOLS if "all" in args.tool else list(dict.fromkeys(args.tool))

    if scope == "project":
        sysdir = project / ".dev" / "system"
        root_ref = ".dev/system"
    else:
        sysdir = home / ".dev-system"
        # 用户级本体服务该用户的所有项目，路径不能写成某个项目的 .dev/system。
        # 主目录是真实的 ~ 时写 ~/.dev-system，AI 和 shell 都能展开；--home 指定了别的目录时写绝对路径。
        root_ref = "~/.dev-system" if home == Path.home().resolve() else str(sysdir)

    # 1. 体系本体
    for p in system_files():
        rel = p.relative_to(SYSTEM_ROOT)
        plan.add(sysdir / rel, body_bytes(p, root_ref), "体系文件", "all")

    stext = rewrite_paths(session_text(), root_ref)
    hooks_root = sysdir / "harness" / "hooks"
    if not args.no_hooks:
        need = set()
        for tool in tools:
            k = tool_layout(tool, scope, project, home)["hook"]
            if k in ("claude", "codex", "qoder"):
                need.add("std")
            elif k in ("agy", "opencode", "pi"):
                need.add(k)
            # cursor：无 SessionStart 命令钩子，仅安装 guard 适配与 hooks.json
        for w in sorted(need):
            plan.add(hooks_root / SESSION_FILES[w], session_file_bytes(w), "体系文件", "all")
    entries_done = set()
    for tool in tools:
        L = tool_layout(tool, scope, project, home)
        # 2. 技能：每个技能目录一个软连接，指向体系本体中的技能目录
        if not args.no_skills:
            sd_root = skill_dir(tool, scope, project, home)
            for sd in sorted((SYSTEM_ROOT / "skills").iterdir()):
                if not (sd / "SKILL.md").is_file():
                    continue
                fb = {}
                for p in sorted(sd.rglob("*")):
                    if p.is_file():
                        fb[p.relative_to(sd).as_posix()] = body_bytes(p, root_ref)
                plan.add_link(sd_root / sd.name, sysdir / "skills" / sd.name, "技能", tool, fb, is_dir=True)
        # 3. 命令
        if L["commands"] is not None and not args.no_commands:
            for c in sorted((SYSTEM_ROOT / "commands").glob("*.md")):
                text = read(c)
                if tool in LINK_COMMAND_TOOLS:
                    # 格式与本体一致，软连接到体系本体中已改写路径的命令文件
                    plan.add_link(L["commands"] / c.name, sysdir / "commands" / c.name, "命令", tool,
                                  {"": body_bytes(c, root_ref)}, is_dir=False)
                    continue
                # Pi：提示词模板格式不同，生成文件
                if c.name == "COMMANDS.md":
                    out = rewrite_paths(text, root_ref)
                else:
                    fm, body = split_frontmatter(text)
                    body = rewrite_paths(body, root_ref)
                    desc = ""
                    m = re.search(r"^description:\s*(.*)$", fm, re.M)
                    if m:
                        desc = m.group(1).strip()
                    out = "---\ndescription: %s\nargument-hint: \"[请求内容]\"\n---\n\n命令参数：$@\n\n%s" % (yaml_str(desc), body)
                plan.add(L["commands"] / c.name, out, "命令", tool)
        elif L["commands"] is None:
            inv = {"codex": "$<技能名> 或 /skills 选择", "agy": "/<技能名>", "deepseek": "/<技能名>",
                   "cursor": "Agent 技能或 AGENTS.md 引导"}.get(tool, "技能名")
            plan.notes.append("%s：不安装命令文件，直接用技能调用（%s）。" % (tool, inv))
        # 4. 角色
        if L["agents"] is not None and not args.no_agents:
            for a in sorted((SYSTEM_ROOT / "agents").glob("*.md")):
                title, desc, text, raw = role_meta(a)
                text = text.lstrip("\n")
                text = rewrite_paths(text, root_ref)
                name = "dev-" + a.stem
                if tool in LINK_AGENT_TOOLS:
                    # 本体角色文件已带 name 和 description，直接软连接到本体中已改写路径的原文
                    plan.add_link(L["agents"] / (name + ".md"), sysdir / "agents" / a.name, "角色", tool,
                                  {"": body_bytes(a, root_ref)}, is_dir=False)
                    continue
                if L["agents_fmt"] == "toml":
                    body = text.replace('"""', '\\"\\"\\"')
                    out = "name = %s\ndescription = %s\ndeveloper_instructions = '''\n%s'''\n" % (
                        json.dumps(name), json.dumps(desc, ensure_ascii=False), body)
                    plan.add(L["agents"] / (name + ".toml"), out, "角色", tool)
                elif L["agents_fmt"] == "opencode":
                    out = "---\ndescription: %s\nmode: subagent\n---\n\n%s" % (yaml_str(desc), text)
                    plan.add(L["agents"] / (name + ".md"), out, "角色", tool)
                else:
                    out = "---\nname: %s\ndescription: %s\n---\n\n%s" % (name, yaml_str(desc), text)
                    plan.add(L["agents"] / (name + ".md"), out, "角色", tool)
        elif L["agents"] is None:
            plan.notes.append("%s：没有查到角色定义文件的目录，角色定义保留在 %s/agents/，由主会话按需读取。" % (tool, root_ref))
        # 5. 会话开始 + 可选硬护栏（system-v25）
        if not args.no_hooks and L["hook"]:
            k = L["hook"]
            guard_on = getattr(args, "with_guards", True)
            if k in ("claude", "codex", "qoder", "agy"):
                sp = L["hook_dir"] / (HOOK_MARK + ".py")
                w = "agy" if k == "agy" else "std"
                plan.add_link(sp, hooks_root / SESSION_FILES[w], "会话开始脚本", tool,
                              {"": session_file_bytes(w)}, is_dir=False)
                if scope == "project":
                    rel = sp.relative_to(project).as_posix()
                    cmd = hook_command(rel, scope)
                else:
                    cmd = hook_command(sp, scope)
                info = {"kind": k, "entry": hook_entry(k, cmd)}
                if tool in PRECOMPACT_TOOLS or (tool == "qoder-cn"):
                    if scope == "project":
                        spath = (sysdir / "scripts" / "sessions.py").relative_to(project).as_posix()
                    else:
                        spath = sysdir / "scripts" / "sessions.py"
                    info["precompact"] = hook_entry(k, snapshot_command(spath, scope, tool if tool != "qoder-cn" else "qoder"))
                if guard_on and tool in GUARD_COMMAND_TOOLS:
                    info["guard"] = True
                    # 链接薄适配脚本到工具 hooks 目录
                    adapter = {
                        "claude": ("claude-pretool.sh", "claude-prompt.sh"),
                        "codex": ("codex-pretool.sh", None),
                        "qoder": ("qoder-pretool.sh", "qoder-prompt.sh"),
                        "qoder-cn": ("qoder-pretool.sh", "qoder-prompt.sh"),
                        "agy": ("agy-pretool.sh", None),
                    }.get(tool if tool != "qoder-cn" else "qoder-cn", ("claude-pretool.sh", None))
                    # qoder-cn shares qoder adapters
                    if tool == "qoder-cn":
                        adapter = ("qoder-pretool.sh", "qoder-prompt.sh")
                    pre_a, prompt_a = adapter if tool != "agy" else ("agy-pretool.sh", None)
                    if tool == "agy":
                        pre_a, prompt_a = "agy-pretool.sh", None
                    elif tool == "claude":
                        pre_a, prompt_a = "claude-pretool.sh", "claude-prompt.sh"
                    elif tool == "codex":
                        pre_a, prompt_a = "codex-pretool.sh", None
                    elif tool in ("qoder", "qoder-cn"):
                        pre_a, prompt_a = "qoder-pretool.sh", "qoder-prompt.sh"
                    # 适配脚本会 exec 同目录的 run-command.sh，后者再 source common.sh；
                    # 软连接时 BASH_SOURCE 指向工具 hooks 目录，所以两个辅助脚本也要放在这里。
                    for aname in (pre_a, prompt_a, "run-command.sh", "common.sh"):
                        if not aname:
                            continue
                        src = SYSTEM_ROOT / "harness" / "hooks" / "guard" / aname
                        if src.is_file():
                            plan.add_link(L["hook_dir"] / aname, sysdir / "harness" / "hooks" / "guard" / aname,
                                          "护栏适配", tool, {"": src.read_bytes()}, is_dir=False)
                    info["guard_pretool"] = pre_a
                    info["guard_prompt"] = prompt_a
                plan.add(L["hook_cfg"], info, "会话开始钩子配置", tool, mode="hooks")
            elif k == "cursor":
                # Cursor：hooks.json version=1，小驼峰事件；无 SessionStart 命令脚本
                if guard_on:
                    for aname in ("cursor-pretool.sh", "cursor-prompt.sh", "run-command.sh", "common.sh"):
                        src = SYSTEM_ROOT / "harness" / "hooks" / "guard" / aname
                        if src.is_file():
                            plan.add_link(L["hook_dir"] / aname, sysdir / "harness" / "hooks" / "guard" / aname,
                                          "护栏适配", tool, {"": src.read_bytes()}, is_dir=False)
                    info = {"kind": "cursor", "guard": True,
                            "guard_pretool": "cursor-pretool.sh", "guard_prompt": "cursor-prompt.sh"}
                    plan.add(L["hook_cfg"], info, "Cursor 护栏钩子配置", tool, mode="hooks")
                plan.notes.append("cursor：会话开始引导依赖 AGENTS.md / 规则；hooks.json 仅登记护栏（preToolUse / beforeSubmitPrompt）。")
            elif k == "opencode":
                plan.add_link(L["hook_dir"] / (HOOK_MARK + ".js"), hooks_root / SESSION_FILES["opencode"], "会话开始插件", tool,
                              {"": session_file_bytes("opencode")}, is_dir=False)
                if guard_on:
                    src = SYSTEM_ROOT / "harness" / "hooks" / "guard" / "opencode-guard.js"
                    if src.is_file():
                        plan.add_link(L["hook_dir"] / "dev-system-guard.js", sysdir / "harness" / "hooks" / "guard" / "opencode-guard.js",
                                      "护栏插件", tool, {"": src.read_bytes()}, is_dir=False)
            elif k == "pi":
                plan.add_link(L["hook_dir"] / (HOOK_MARK + ".ts"), hooks_root / SESSION_FILES["pi"], "会话开始扩展", tool,
                              {"": session_file_bytes("pi")}, is_dir=False)
                if guard_on:
                    src = SYSTEM_ROOT / "harness" / "hooks" / "guard" / "pi-guard.ts"
                    if src.is_file():
                        plan.add_link(L["hook_dir"] / "dev-system-guard.ts", sysdir / "harness" / "hooks" / "guard" / "pi-guard.ts",
                                      "护栏扩展", tool, {"": src.read_bytes()}, is_dir=False)
        elif not L["hook"]:
            plan.notes.append("%s：没有接入自动注入，会话开始时手动调用 /dev-start（或 /dev-start 技能）。" % tool)
        # 5b. 可选 git 护栏（默认不装）
        if getattr(args, "with_git_hooks", False) and scope == "project" and tool == tools[0]:
            git_dir = project / ".git" / "hooks"
            # git 钩子以复制方式写入 .git/hooks/，需要同目录的 common.sh
            for aname, dest in (("git-pre-commit.sh", "pre-commit"), ("git-pre-push.sh", "pre-push"),
                                ("common.sh", "common.sh")):
                src = SYSTEM_ROOT / "harness" / "hooks" / "guard" / aname
                if src.is_file():
                    plan.add(git_dir / dest, src.read_text(encoding="utf-8"), "git 护栏", tool)
        # 6. 入口引导段
        if not args.no_entry:
            cands, default = entry_candidates(tool, scope, project, home)
            if args.entry_file:
                target = Path(args.entry_file)
                if not target.is_absolute():
                    target = project / target
            else:
                target = default
                for c in cands:
                    if c.exists():
                        target = c
                        break
                if tool == "claude" and scope == "project" and target.name == "AGENTS.md" \
                        and not (project / "CLAUDE.md").exists():
                    plan.notes.append("claude：项目没有 CLAUDE.md，引导段写入已有的 AGENTS.md。Claude Code v2.1.277 起在没有 CLAUDE.md 时读取 AGENTS.md；更早版本请改用 --entry-file CLAUDE.md。")
            if target not in entries_done:
                entries_done.add(target)
                plan.add(target, "", "入口引导段", tool, mode="entry")
    return plan, tools, sysdir


def strip_jsonc(s):
    out = []
    i = 0
    instr = False
    while i < len(s):
        c = s[i]
        if instr:
            out.append(c)
            if c == "\\" and i + 1 < len(s):
                out.append(s[i + 1]); i += 2; continue
            if c == '"':
                instr = False
            i += 1; continue
        if c == '"':
            instr = True; out.append(c); i += 1; continue
        if s.startswith("//", i):
            j = s.find("\n", i); i = len(s) if j < 0 else j; continue
        if s.startswith("/*", i):
            j = s.find("*/", i + 2); i = len(s) if j < 0 else j + 2; continue
        out.append(c); i += 1
    t = "".join(out)
    return re.sub(r",(\s*[}\]])", r"\1", t)


def load_json(path):
    raw = path.read_text(encoding="utf-8")
    if not raw.strip():
        return {}, raw
    try:
        return json.loads(raw), raw
    except ValueError:
        return json.loads(strip_jsonc(raw)), raw


def hooks_contains(cfg, cmd):
    try:
        for grp in cfg.get("hooks", {}).get("SessionStart", []):
            if isinstance(grp, dict) and grp.get("command") == cmd:
                return True
            for h in (grp.get("hooks", []) if isinstance(grp, dict) else []):
                if isinstance(h, dict) and h.get("command") == cmd:
                    return True
    except AttributeError:
        pass
    return False


def entry_block():
    return BEGIN + "\n" + entry_snippet() + END + "\n"



LINK_MODES = ("link",)


def lexists(p):
    return os.path.lexists(str(p))


def link_target_rel(p, target):
    return os.path.relpath(str(target), str(p.parent)).replace(os.sep, "/")


def points_to(p, target):
    """p 是软连接且解析后指向 target。"""
    try:
        cur = os.readlink(str(p))
    except OSError:
        return False
    a = os.path.normpath(os.path.join(str(p.parent), cur))
    return a == os.path.normpath(str(target))


def tree_files(d):
    """真实目录下的全部文件（相对路径 -> sha256）；遇到内部软连接返回 None。"""
    out = {}
    for root, dirs, fnames in os.walk(str(d)):
        for n in dirs + fnames:
            fp = Path(root) / n
            if fp.is_symlink():
                return None
        for n in fnames:
            fp = Path(root) / n
            out[fp.relative_to(d).as_posix()] = sha(fp.read_bytes())
    return out


def make_symlink(p, target_rel, is_dir):
    p.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(target_rel, str(p), target_is_directory=is_dir)


def write_fallback(p, it):
    if it["is_dir"]:
        for rp, data in it["fallback"].items():
            q = p / rp
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_bytes(data)
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(it["fallback"][""])


def remove_any(p):
    if p.is_symlink() or p.is_file():
        p.unlink()
    elif p.is_dir():
        shutil.rmtree(str(p))


def fallback_matches(p, it):
    if it["is_dir"]:
        if not p.is_dir() or p.is_symlink():
            return False
        cur = tree_files(p)
        return cur is not None and cur == {k: sha(v) for k, v in it["fallback"].items()}
    return p.is_file() and not p.is_symlink() and p.read_bytes() == it["fallback"][""]


def previous_copy_state(p, it, rk, old_files):
    """判断 p 处的真实文件/目录是否是上次安装的副本，以及是否被本地修改。
    返回 'unchanged'、'modified' 或 None（不在上次清单中）。"""
    if it["is_dir"]:
        prefix = rk + "/"
        recs = {k[len(prefix):]: v for k, v in old_files.items() if k.startswith(prefix)}
        if not recs or not p.is_dir() or p.is_symlink():
            return None
        cur = tree_files(p)
        if cur is None:
            return "modified"
        if set(cur) != set(recs):
            return "modified"
        return "unchanged" if all(cur[k] == recs[k].get("sha256") for k in cur) else "modified"
    if rk not in old_files or not p.is_file() or p.is_symlink():
        return None
    return "unchanged" if sha(p.read_bytes()) == old_files[rk].get("sha256") else "modified"


def forget_copy_records(rk, it, new_files):
    if it["is_dir"]:
        for k in [k for k in new_files if k.startswith(rk + "/")]:
            new_files.pop(k, None)
    else:
        new_files.pop(rk, None)


# ---------------------------------------------------------------- 只读钩子体检（system-v27 补充）

CHECK_TIMEOUT = 20


CHECK_HOME = None


def _check_env():
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    # 适配脚本用 $HOME/.dev-system 定位 guard.py；体检指定了 --home 时让试运行看到同一个主目录。
    if CHECK_HOME:
        env["HOME"] = str(CHECK_HOME)
    return env


def _run_hook(cmd, cwd, payload):
    import subprocess
    try:
        r = subprocess.run(cmd, shell=True, cwd=str(cwd), input=json.dumps(payload, ensure_ascii=False),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=CHECK_TIMEOUT,
                           env=_check_env(), universal_newlines=True)
        return r.returncode, r.stdout, r.stderr, None
    except Exception as e:
        return None, "", "", str(e)


def _entry_commands(cfg, event):
    out = []
    try:
        arr = (cfg.get("hooks") or {}).get(event, [])
    except AttributeError:
        return out
    if not isinstance(arr, list):
        return out
    for grp in arr:
        if not isinstance(grp, dict):
            continue
        if isinstance(grp.get("command"), str):
            out.append(grp["command"])
        for h in grp.get("hooks", []) if isinstance(grp.get("hooks"), list) else []:
            if isinstance(h, dict) and isinstance(h.get("command"), str):
                out.append(h["command"])
    return out


_PATH_RE = re.compile(r"""(?:"([^"]+)"|'([^']+)'|(\S+))""")


def _command_script(cmd, project):
    """从钩子命令中取出被调用的脚本路径。返回（路径或 None，是否经解释器调用）。"""
    s = cmd.replace('"$(git rev-parse --show-toplevel 2>/dev/null || pwd)/', '"' + str(project) + "/")
    toks = [a or b or c for a, b, c in _PATH_RE.findall(s)]
    if not toks:
        return None, False
    interp = False
    cand = None
    for i, t in enumerate(toks):
        base = os.path.basename(t)
        if i == 0 and (re.match(r"^(python[0-9.]*|bash|sh|zsh)$", base) or base in ("env",)):
            interp = True
            continue
        if interp and t.startswith("-"):
            continue
        cand = t
        break
    if cand is None:
        return None, interp
    cand = os.path.expanduser(os.path.expandvars(cand))
    p = Path(cand)
    if not p.is_absolute():
        p = Path(project) / p
    return p, interp


def _script_problem(p, interp):
    if p.is_symlink() and not p.exists():
        return "软连接已断开：%s -> %s" % (p, os.readlink(str(p)))
    if not p.exists():
        return "脚本不存在：%s" % p
    if not p.is_file():
        return "不是文件：%s" % p
    if not os.access(str(p), os.R_OK):
        return "脚本不可读：%s" % p
    if not interp and not os.access(str(p), os.X_OK):
        return "脚本被直接调用但不可执行：%s" % p
    return None


def _locate_guard(script):
    """按适配脚本的定位规则找 scripts/guard.py（只读）。"""
    try:
        here = Path(script).resolve().parent
    except Exception:
        return None
    cands = [here.parent.parent.parent / "scripts" / "guard.py", here.parent.parent / "scripts" / "guard.py"]
    d = here
    while True:
        cands.append(d / ".dev" / "system" / "scripts" / "guard.py")
        if d.parent == d:
            break
        d = d.parent
    cands.append(Path(CHECK_HOME or os.path.expanduser("~")) / ".dev-system" / "scripts" / "guard.py")
    for c in cands:
        if c.is_file():
            return c
    return None


def _validate_guard_output(tool, event, code, out):
    """返回问题说明；None 表示符合该宿主的输出约定。"""
    text = (out or "").strip()
    data = None
    if text:
        try:
            data = json.loads(text)
        except ValueError:
            return "输出不是合法 JSON：%s" % short_text(text)
        if not isinstance(data, dict):
            return "输出 JSON 顶层不是对象"
    ev_prompt = "prompt" in event.lower() or "submit" in event.lower()
    if tool == "cursor":
        if code != 0:
            return "退出码 %s，Cursor 约定退出码 0 并用 JSON 表示放行或拒绝" % code
        if data is None:
            return "Cursor 需要 JSON 输出，实际为空"
        if ev_prompt:
            if not isinstance(data.get("continue"), bool):
                return "缺少布尔字段 continue"
        elif data.get("permission") not in ("allow", "deny"):
            return "缺少 permission（allow/deny）"
        return None
    if tool == "agy":
        if code != 0:
            return "退出码 %s，Antigravity CLI 会把非零退出视为执行失败" % code
        if data is None or data.get("decision") not in ("allow", "deny", "block"):
            return "缺少 decision（allow/deny）"
        return None
    # claude / codex / qoder / qoder-cn
    if code not in (0, 2):
        return "退出码 %s，预期 0（放行）或 2（拒绝）" % code
    if data is not None and "hookSpecificOutput" in data:
        hso = data.get("hookSpecificOutput")
        if not isinstance(hso, dict) or not hso.get("hookEventName"):
            return "hookSpecificOutput 缺少必填字段 hookEventName"
        if hso.get("hookEventName") != event:
            return "hookEventName 为 %s，与事件 %s 不一致" % (hso.get("hookEventName"), event)
    return None


def short_text(s, n=120):
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[:n] + "…"


def _guard_payloads(tool, event):
    prompt = "prompt" in event.lower() or "submit" in event.lower()
    if prompt:
        safe = {"hook_event_name": event, "prompt": "查看项目说明"}
        risky = {"hook_event_name": event, "prompt": "token=AKIAIOSFODNN7EXAMPLEXX"}
    else:
        safe = {"hook_event_name": event, "tool_name": "Bash", "tool_input": {"command": "echo dev-system-check"}}
        risky = {"hook_event_name": event, "tool_name": "Bash", "tool_input": {"command": "rm -rf /tmp/dev-system-check-not-executed"}}
    return safe, risky


def _check_guard_cmd(tool, event, cmd, project, cwd, res):
    label = "%s 护栏" % event
    script, interp = _command_script(cmd, project)
    if script is None:
        res["fail"].append("%s：无法从命令中识别脚本路径：%s" % (label, short_text(cmd)))
        return
    prob = _script_problem(script, interp)
    if prob:
        res["fail"].append("%s：%s" % (label, prob))
        return
    guard = _locate_guard(script)
    if guard is None:
        res["fail"].append("%s：适配脚本找不到 scripts/guard.py，护栏不会生效" % label)
        return
    safe, risky = _guard_payloads(tool, event)
    for kind, payload in (("安全命令", safe), ("观察模式命中规则", risky)):
        code, out, err, exc = _run_hook(cmd, cwd, payload)
        if exc:
            res["fail"].append("%s：运行失败：%s" % (label, exc))
            return
        if "hookSpecificOutput is missing" in (err or "") or "Hook JSON output validation failed" in (err or ""):
            res["fail"].append("%s：宿主报告输出校验失败" % label)
            return
        if kind == "安全命令" and code not in (0,):
            res["fail"].append("%s：安全命令试运行退出码 %s：%s" % (label, code, short_text(err)))
            return
        prob = _validate_guard_output(tool, event, code, out)
        if prob:
            res["fail"].append("%s（%s）：%s" % (label, kind, prob))
            return
    res["ok"].append("%s：脚本存在，试运行输出符合 %s 的约定" % (label, tool))


def _check_session_cmd(tool, cmd, project, cwd, res):
    label = "SessionStart"
    script, interp = _command_script(cmd, project)
    if script is None:
        res["fail"].append("%s：无法从命令中识别脚本路径：%s" % (label, short_text(cmd)))
        return
    prob = _script_problem(script, interp)
    if prob:
        res["fail"].append("%s：%s" % (label, prob))
        return
    code, out, err, exc = _run_hook(cmd, cwd, {"hook_event_name": "SessionStart", "source": "startup", "cwd": str(cwd)})
    if exc:
        res["fail"].append("%s：运行失败：%s" % (label, exc))
        return
    if code != 0:
        res["fail"].append("%s：试运行退出码 %s：%s" % (label, code, short_text(err)))
        return
    if tool == "agy":
        try:
            data = json.loads(out)
            msg = data["injectSteps"][0]["systemMessage"]["systemMessage"]
        except Exception:
            res["fail"].append("%s：输出不符合 Antigravity CLI 的 injectSteps JSON 格式：%s" % (label, short_text(out)))
            return
        if not isinstance(msg, str) or not msg.strip():
            res["fail"].append("%s：injectSteps 中的引导文字为空" % label)
            return
    else:
        if not out.strip():
            res["fail"].append("%s：试运行没有输出会话开始引导" % label)
            return
        if out.lstrip().startswith("{"):
            try:
                json.loads(out)
            except ValueError:
                res["fail"].append("%s：输出以 { 开头但不是合法 JSON" % label)
                return
    note = ""
    if "恢复线索" in out:
        note = "；已附带进行中变更的恢复线索"
    res["ok"].append("%s：脚本存在，试运行退出码 0，输出格式正确%s" % (label, note))


def _manifest_tools(sysdir):
    p = sysdir / MANIFEST_NAME
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    tools = data.get("tools") if isinstance(data, dict) else None
    return [t for t in tools if isinstance(t, str)] if isinstance(tools, list) else None


def check_hooks(args):
    project = Path(args.target or args.project).resolve()
    home = Path(args.home).expanduser().resolve() if args.home else Path.home()
    scope = args.scope
    sysdir = project / ".dev" / "system" if scope == "project" else home / ".dev-system"
    base = project if scope == "project" else home
    global CHECK_HOME
    CHECK_HOME = home
    results = []
    if args.tool:
        tools = TOOLS if "all" in args.tool else list(dict.fromkeys(args.tool))
        chosen = "命令行指定"
    else:
        mt = _manifest_tools(sysdir) or []
        found = []
        for t in TOOLS:
            L = tool_layout(t, scope, project, home)
            present = t in mt
            if L.get("hook_cfg") and Path(L["hook_cfg"]).exists():
                present = True
            if L.get("hook") in ("opencode", "pi") and L.get("hook_dir") and (L["hook_dir"] / (HOOK_MARK + (".js" if L["hook"] == "opencode" else ".ts"))).exists():
                present = True
            if present:
                found.append(t)
        tools = found
        chosen = "按安装清单和已有钩子配置自动选择"
    rerun = "python3 %s --tool <工具> --scope %s" % ("scripts/install.py", scope)
    for tool in tools:
        res = {"tool": tool, "ok": [], "warn": [], "fail": [], "notes": []}
        L = tool_layout(tool, scope, project, home)
        k = L.get("hook")
        cwd = project if scope == "project" else (project if (project / ".git").exists() else home)
        if not k:
            res["notes"].append("该工具没有接入钩子，无需检查")
            results.append(res)
            continue
        if k in ("opencode", "pi"):
            ext = ".js" if k == "opencode" else ".ts"
            f = L["hook_dir"] / (HOOK_MARK + ext)
            if not f.exists():
                res["fail"].append("会话开始%s不存在：%s" % ("插件" if k == "opencode" else "扩展", f))
            elif not os.access(str(f), os.R_OK):
                res["fail"].append("会话开始文件不可读：%s" % f)
            else:
                try:
                    txt = f.read_text(encoding="utf-8")
                except Exception as e:
                    txt = ""
                    res["fail"].append("读取失败：%s" % e)
                if txt and HOOK_MARK not in txt:
                    res["warn"].append("%s 不含本体系标记，可能不是本体系安装的文件" % f)
                elif txt:
                    res["ok"].append("会话开始%s存在：%s" % ("插件" if k == "opencode" else "扩展", f))
                g = L["hook_dir"] / ("dev-system-guard" + ext)
                if g.exists():
                    res["ok"].append("护栏%s存在：%s" % ("插件" if k == "opencode" else "扩展", g))
            results.append(res)
            continue
        cfg_path = Path(L["hook_cfg"])
        if not cfg_path.exists():
            res["fail"].append("钩子配置文件不存在：%s" % cfg_path)
            results.append(res)
            continue
        try:
            cfg, raw = load_json(cfg_path)
        except Exception as e:
            res["fail"].append("钩子配置文件无法解析为 JSON：%s（%s）" % (cfg_path, e))
            results.append(res)
            continue
        if not isinstance(cfg, dict):
            res["fail"].append("钩子配置文件顶层不是对象：%s" % cfg_path)
            results.append(res)
            continue
        res["ok"].append("钩子配置文件存在且是合法 JSON：%s" % cfg_path)
        managed = 0
        if k == "cursor":
            for ev in ("preToolUse", "beforeSubmitPrompt"):
                cmds = [c for c in _entry_commands(cfg, ev) if GUARD_MARK in c or "cursor-" in c]
                if not cmds:
                    res["warn"].append("%s：没有登记本体系护栏钩子" % ev)
                for c in cmds:
                    managed += 1
                    _check_guard_cmd("cursor", ev, c, base, cwd, res)
        else:
            ss = [c for c in _entry_commands(cfg, "SessionStart") if HOOK_MARK in c]
            if not ss:
                res["fail"].append("SessionStart：没有登记本体系的会话开始钩子")
            for c in ss:
                managed += 1
                _check_session_cmd(tool, c, base, cwd, res)
            pre = [c for c in _entry_commands(cfg, "PreCompact") if "sessions.py" in c and "snapshot" in c]
            for c in pre:
                managed += 1
                script, interp = _command_script(c, base)
                prob = _script_problem(script, interp) if script else "无法识别脚本路径"
                if prob:
                    res["fail"].append("PreCompact：%s" % prob)
                else:
                    res["ok"].append("PreCompact：快照脚本存在：%s" % script)
            if tool in PRECOMPACT_TOOLS and not pre:
                res["warn"].append("PreCompact：没有登记压缩前自动快照钩子")
            for ev in ("PreToolUse", "UserPromptSubmit"):
                cmds = [c for c in _entry_commands(cfg, ev) if GUARD_MARK in c or "-pretool.sh" in c or "-prompt.sh" in c]
                if not cmds and ev == "PreToolUse":
                    res["warn"].append("PreToolUse：没有登记本体系护栏钩子")
                for c in cmds:
                    managed += 1
                    _check_guard_cmd(tool, ev, c, base, cwd, res)
        if managed == 0 and not res["fail"]:
            res["warn"].append("配置文件中没有本体系的钩子")
        results.append(res)

    for res in results:
        res["status"] = "FAIL" if res["fail"] else ("WARN" if res["warn"] else "PASS")
        if res["fail"]:
            res["hint"] = "重新运行安装或升级：%s；若提示配置已存在，加 --merge。" % rerun.replace("<工具>", res["tool"])

    # system-v29：外部代理路由配置有效性（只读，不修改）
    routing_res = {"tool": "external-routing", "ok": [], "warn": [], "fail": [], "notes": []}
    try:
        ext_script = sysdir / "scripts" / "external_agents.py"
        if ext_script.is_file():
            import subprocess
            proc = subprocess.run([sys.executable, str(ext_script), "validate", "--home", str(home),
                                   "--project-dir", str(project), "--json"],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=CHECK_TIMEOUT,
                                  env=_check_env(), universal_newlines=True)
            payload = {}
            try:
                payload = json.loads(proc.stdout or "{}")
            except Exception:
                payload = {}
            roles_p = home / ".dev-system" / "external-agent-roles.yaml"
            if not roles_p.exists():
                routing_res["notes"].append("尚未配置 external-agent-roles.yaml（将静默走宿主子代理）")
            elif payload.get("ok"):
                routing_res["ok"].append("外部代理路由配置校验通过：%s" % roles_p)
            else:
                for e in payload.get("errors") or []:
                    routing_res["fail"].append("路由配置：%s" % e.get("msg"))
            proc2 = subprocess.run([sys.executable, str(ext_script), "check-drift", "--home", str(home),
                                    "--project-dir", str(project), "--json"],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=CHECK_TIMEOUT,
                                   env=_check_env(), universal_newlines=True)
            try:
                drift = json.loads(proc2.stdout or "{}")
            except Exception:
                drift = {}
            if drift.get("summary"):
                routing_res["warn"].append(drift["summary"])
            else:
                routing_res["ok"].append("外部代理路由无本地漂移")
        else:
            routing_res["notes"].append("未找到 external_agents.py，跳过路由检查")
    except Exception as e:
        routing_res["warn"].append("外部代理路由检查异常：%s" % e)
    results.append(routing_res)
    for res in results:
        if "status" not in res:
            res["status"] = "FAIL" if res["fail"] else ("WARN" if res["warn"] else "PASS")
            if res["fail"]:
                res["hint"] = "检查 scripts/external_agents.py validate / refresh"

    failed = any(r["status"] == "FAIL" for r in results)
    if args.json:
        print(json.dumps({"scope": scope, "project": str(project), "home": str(home), "selected_by": chosen,
                          "tools": results, "result": "FAIL" if failed else "OK"}, ensure_ascii=False, indent=2))
    else:
        print("钩子体检（只读，不修改任何文件）：范围 %s，%s" % (scope, chosen))
        print("项目：%s ｜ 用户主目录：%s" % (project, home))
        hook_results = [r for r in results if r.get("tool") != "external-routing"]
        if not hook_results:
            print("没有发现已安装的工具钩子（没有安装清单，也没有钩子配置）。无需处理；如需安装，运行 scripts/install.py --tool <工具>。")
        for r in results:
            print("\n[%s] %s" % (r["status"], r["tool"]))
            for m in r["ok"]:
                print("  - 通过：%s" % m)
            for m in r["notes"]:
                print("  - 说明：%s" % m)
            for m in r["warn"]:
                print("  - 注意：%s" % m)
            for m in r["fail"]:
                print("  - 失败：%s" % m)
            if r.get("hint"):
                print("  - 建议：%s" % r["hint"])
        if results:
            n = {s: sum(1 for r in results if r["status"] == s) for s in ("PASS", "WARN", "FAIL")}
            print("\n合计：PASS %d，WARN %d，FAIL %d" % (n["PASS"], n["WARN"], n["FAIL"]))
    return 1 if failed else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="把开发体系安装到 Claude Code、Codex、OpenCode、Pi、Antigravity CLI、DeepSeek Harness、Qoder、Qoder CN、Cursor。")
    ap.add_argument("--tool", action="append", required=False,
                    help="工具：%s，或 all。可重复，也可用逗号分隔。" % "|".join(TOOLS))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--scope", choices=["project", "user"], default="project", help="安装范围，默认 project")
    g.add_argument("--user", action="store_true", help="等同 --scope user")
    g.add_argument("--project-scope", action="store_true", help="等同 --scope project")
    ap.add_argument("--project", default=".", help="项目根目录，默认当前目录")
    ap.add_argument("--home", default=None, help="用户主目录，默认 ~（测试时可用）")
    ap.add_argument("--dry-run", action="store_true", help="只列出将写入的文件和位置，不写入")
    ap.add_argument("--force", action="store_true", help="覆盖内容不同的已有文件（入口文件和钩子配置除外）")
    ap.add_argument("--merge", action="store_true", help="钩子配置文件已存在时，把本体系的 SessionStart 钩子追加进去，保留原有内容")
    ap.add_argument("--entry-file", default=None, help="指定写入引导段的入口文件")
    ap.add_argument("--copy", action="store_true", help="不用软连接，改为复制技能（和可链接的命令、角色）；用于不支持软连接的环境")
    ap.add_argument("--no-skills", action="store_true")
    ap.add_argument("--no-commands", action="store_true")
    ap.add_argument("--no-agents", action="store_true")
    ap.add_argument("--no-hooks", action="store_true")
    ap.add_argument("--no-entry", action="store_true")
    ap.add_argument("--with-guards", action="store_true", default=True, help="安装运行时硬护栏适配（默认开启，观察模式由项目 config 控制）")
    ap.add_argument("--no-guards", action="store_true", help="不安装硬护栏钩子适配")
    ap.add_argument("--with-git-hooks", action="store_true", help="可选：安装 git pre-commit/pre-push 护栏（默认不装）")
    ap.add_argument("--check", "--doctor", dest="check", action="store_true",
                    help="只读体检：检查已安装的钩子配置、脚本和试运行输出，不写入任何文件；--doctor 是同义写法")
    ap.add_argument("--target", default=None, help="项目根目录，等同 --project（给出时优先）")
    ap.add_argument("--json", action="store_true", help="配合 --check：以 JSON 输出体检结果")
    args = ap.parse_args(argv)
    args.tool = args.tool or []
    if not args.tool and not args.check:
        ap.error("需要 --tool（安装时必须指定工具；只读体检 --check 可以不指定）")
    if args.json and not args.check:
        ap.error("--json 只用于 --check")
    if getattr(args, "no_guards", False):
        args.with_guards = False
    if args.user:
        args.scope = "user"
    tools = []
    for t in args.tool:
        tools += [x.strip() for x in t.split(",") if x.strip()]
    bad = [t for t in tools if t not in TOOLS + ["all"]]
    if bad:
        ap.error("未知工具：%s" % ", ".join(bad))
    args.tool = tools
    if args.check:
        return check_hooks(args)

    plan, tools, sysdir = build(args)
    base_dir = Path(args.project).resolve() if args.scope == "project" else \
        (Path(args.home).expanduser().resolve() if args.home else Path.home())

    def rel(p):
        p = Path(p)
        try:
            return p.relative_to(base_dir).as_posix()
        except ValueError:
            return p.as_posix()

    manifest_path = sysdir / MANIFEST_NAME
    manifest = None
    manifest_bad = None
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
                raise ValueError("格式不对")
        except Exception as e:
            manifest, manifest_bad = None, str(e)
    upgrade = manifest is not None
    old_files = dict(manifest.get("files", {})) if upgrade else {}
    old_entries = dict(manifest.get("entries", {})) if upgrade else {}
    old_links = dict(manifest.get("links", {})) if upgrade else {}
    new_files = dict(old_files)
    new_entries = dict(old_entries)
    new_links = dict(old_links)
    link_fallback_used = []
    symlink_failed = set()
    legacy = (not upgrade) and sysdir.is_dir() and any(sysdir.iterdir())

    results = {k: [] for k in ["create", "link", "copy_fallback", "same", "append", "merge", "update", "overwrite",
                               "remove", "keep_removed", "conflict", "legacy_conflict", "error"]}
    seen = {}
    planned = set()
    planned_links = {}
    link_items = []
    for it in plan.items:
        p = it["path"]
        key = str(p)
        if it["mode"] == "link":
            if key in planned_links:
                planned_links[key]["tools"].add(it["tool"])
                continue
            planned_links[key] = {"it": it, "tools": {it["tool"]}}
            link_items.append(it)
            continue
        if it["mode"] == "file":
            content = it["content"] if isinstance(it["content"], bytes) else it["content"].encode("utf-8")
            if key in seen:
                continue
            seen[key] = True
            rk = rel(p)
            planned.add(rk)
            rec = {"sha256": sha(content), "kind": it["kind"], "tool": it["tool"]}
            if lexists(p) and p.is_symlink() and not p.exists():
                results["conflict"].append((it, "已有断开的软连接，未改动"))
                continue
            if p.exists():
                if p.is_file() and p.read_bytes() == content:
                    results["same"].append((it, "内容相同"))
                    new_files[rk] = rec
                elif upgrade and rk in old_files and p.is_file() and sha(p.read_bytes()) == old_files[rk].get("sha256"):
                    results["update"].append((it, "安装后没有本地修改，更新为新版本"))
                    if not args.dry_run:
                        p.write_bytes(content)
                    new_files[rk] = rec
                elif args.force and p.is_file():
                    why = "本地修改过，--force 换成新版本" if (upgrade and rk in old_files) else "内容不同，--force 覆盖"
                    results["overwrite"].append((it, why))
                    if not args.dry_run:
                        p.write_bytes(content)
                    new_files[rk] = rec
                elif upgrade and rk in old_files:
                    results["conflict"].append((it, "安装后被本地修改过，未覆盖；保留本地修改则不处理，换成新版本加 --force"))
                elif upgrade:
                    results["conflict"].append((it, "已存在且内容不同，不在上次安装清单中，未改动；需要时加 --force 覆盖"))
                elif legacy:
                    results["legacy_conflict"].append((it, "已存在且内容不同；旧安装没有清单，无法判断是否本地修改，需要时加 --force 覆盖"))
                else:
                    results["conflict"].append((it, "已存在且内容不同；需要时加 --force 覆盖"))
            else:
                results["create"].append((it, ""))
                if not args.dry_run:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(content)
                new_files[rk] = rec
        elif it["mode"] == "entry":
            block = entry_block()
            rk = rel(p)
            planned.add(rk)
            erec = {"sha256": sha(block), "tool": it["tool"]}
            if p.exists():
                old = p.read_text(encoding="utf-8")
                if BEGIN in old and END in old and old.index(BEGIN) < old.index(END):
                    s0 = old.index(BEGIN)
                    e0 = old.index(END) + len(END)
                    cur = old[s0:e0]
                    if cur + "\n" == block or cur == block.rstrip("\n"):
                        results["same"].append((it, "引导段已存在"))
                        new_entries[rk] = erec
                    elif upgrade and rk in old_entries and sha(cur + "\n") == old_entries[rk].get("sha256"):
                        results["update"].append((it, "引导段安装后没有本地修改，替换为新版本引导段，入口文件其他内容不变"))
                        if not args.dry_run:
                            tail = old[e0:]
                            if tail.startswith("\n"):
                                tail = tail[1:]
                            p.write_text(old[:s0] + block + tail, encoding="utf-8")
                        new_entries[rk] = erec
                    elif upgrade and rk in old_entries:
                        results["conflict"].append((it, "引导段安装后被本地修改过，未改动；请人工核对"))
                    elif upgrade:
                        results["conflict"].append((it, "已有引导段但内容不同，不在上次安装清单中，未改动；请人工核对"))
                    else:
                        why = "已有引导段但内容不同，未改动；请人工核对"
                        if legacy:
                            why = "已有引导段但内容不同，未改动；旧安装没有清单，无法判断是否本地修改，请人工核对"
                        results["conflict"].append((it, why))
                elif "## 开发体系" in old and ".dev/README.md" in old:
                    results["same"].append((it, "已有指向 .dev/README.md 的开发体系段（可能由 /dev-init 写入），未重复追加"))
                else:
                    results["append"].append((it, "在文件末尾追加引导段，原内容不变"))
                    if not args.dry_run:
                        sep = "" if old.endswith("\n\n") else ("\n" if old.endswith("\n") else "\n\n")
                        with p.open("a", encoding="utf-8") as f:
                            f.write(sep + block)
                    new_entries[rk] = erec
            else:
                results["create"].append((it, "新建并写入引导段"))
                if not args.dry_run:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(block, encoding="utf-8")
                new_entries[rk] = erec
        elif it["mode"] == "hooks":
            info = it["content"]
            kind = info.get("kind") or "claude"
            entry = info.get("entry")
            cmd = None
            if entry:
                cmd = entry.get("command") or (entry.get("hooks") or [{}])[0].get("command")
            pre = info.get("precompact")
            pre_cmd = (pre.get("command") or pre["hooks"][0]["command"]) if pre else None

            def _has(cfg, event, c):
                if not c:
                    return False
                try:
                    for grp in cfg.get("hooks", {}).get(event, []):
                        if isinstance(grp, dict) and grp.get("command") == c:
                            return True
                        for h in (grp.get("hooks", []) if isinstance(grp, dict) else []):
                            if isinstance(h, dict) and h.get("command") == c:
                                return True
                except AttributeError:
                    pass
                return False

            def _append(cfg, event, entry_obj):
                hooks = cfg.setdefault("hooks", {})
                if not isinstance(hooks, dict):
                    return "hooks 不是对象"
                arr = hooks.setdefault(event, [])
                if not isinstance(arr, list):
                    return "hooks.%s 不是数组" % event
                arr.append(entry_obj)
                return None

            def _guard_cmd(script_name):
                if not script_name:
                    return None
                # 项目级：相对项目根；用户级：绝对路径在链接目标侧，这里用 hook_dir 相对写法由适配脚本自定位 guard.py
                if args.scope == "project":
                    # 钩子目录因工具而异，统一写成 python3 调用适配脚本（适配脚本再找 guard.py）
                    # 适配脚本已链到各工具 hook_dir
                    hd = None
                    # 从计划项路径反推 hook 配置旁的 hooks 目录
                    if p.name in ("settings.json", "hooks.json"):
                        hd = p.parent / "hooks"
                    if hd is None:
                        return None
                    rel_script = (hd / script_name)
                    try:
                        rel_s = rel_script.relative_to(Path(args.project).resolve()).as_posix()
                    except Exception:
                        rel_s = str(rel_script)
                    return 'bash "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/%s"' % rel_s
                return "bash %s" % shlex.quote(str((p.parent / "hooks" / script_name)))

            def _ensure_guards(cfg):
                if not info.get("guard"):
                    return False
                changed = False
                if kind == "cursor":
                    cfg.setdefault("version", 1)
                    pretool = _guard_cmd(info.get("guard_pretool"))
                    prompt = _guard_cmd(info.get("guard_prompt"))
                    if pretool and not _has(cfg, "preToolUse", pretool):
                        cfg.setdefault("hooks", {}).setdefault("preToolUse", []).append({"command": pretool, "matcher": "Shell|Write|Delete|Task"})
                        changed = True
                    if prompt and not _has(cfg, "beforeSubmitPrompt", prompt):
                        cfg.setdefault("hooks", {}).setdefault("beforeSubmitPrompt", []).append({"command": prompt})
                        changed = True
                    return changed
                # Claude / Codex / Qoder / Antigravity：PascalCase
                pretool = _guard_cmd(info.get("guard_pretool"))
                prompt = _guard_cmd(info.get("guard_prompt"))
                if pretool and not _has(cfg, "PreToolUse", pretool):
                    grp = {"matcher": "Bash|Write|Edit|MultiEdit|NotebookEdit|apply_patch|Shell", "hooks": [{"type": "command", "command": pretool}]}
                    if kind == "agy":
                        grp = {"matcher": "run_command|write_to_file|replace_file_content", "hooks": [{"type": "command", "command": pretool}]}
                    cfg.setdefault("hooks", {}).setdefault("PreToolUse", []).append(grp)
                    changed = True
                if prompt and not _has(cfg, "UserPromptSubmit", prompt):
                    grp = {"hooks": [{"type": "command", "command": prompt}]}
                    cfg.setdefault("hooks", {}).setdefault("UserPromptSubmit", []).append(grp)
                    changed = True
                return changed

            if p.exists():
                try:
                    cfg, raw = load_json(p)
                except Exception as e:
                    results["error"].append((it, "无法解析为 JSON：%s" % e))
                    continue
                if not isinstance(cfg, dict):
                    results["error"].append((it, "顶层不是对象"))
                    continue
                if kind == "cursor":
                    if not args.merge and cfg.get("hooks") and not info.get("guard"):
                        results["conflict"].append((it, "配置文件已存在；加 --merge 追加本体系钩子"))
                        continue
                    changed = _ensure_guards(cfg)
                    if changed:
                        results["merge"].append((it, "登记 Cursor 护栏钩子（preToolUse / beforeSubmitPrompt）"))
                        if not args.dry_run:
                            p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    else:
                        results["same"].append((it, "Cursor 护栏钩子已配置"))
                    continue
                has_ss = bool(cmd) and hooks_contains(cfg, cmd)
                has_pre = bool(pre) and _has(cfg, "PreCompact", pre_cmd)
                guard_needed = bool(info.get("guard"))
                if has_ss and (not pre or has_pre) and not guard_needed:
                    results["same"].append((it, "钩子已配置"))
                    continue
                if has_ss:
                    if "//" in raw or "/*" in raw:
                        results["conflict"].append((it, "配置文件含注释，合并会丢失注释，未改动；请手动核对钩子"))
                        continue
                    msgs = []
                    if pre and not has_pre:
                        err = _append(cfg, "PreCompact", pre)
                        if err:
                            results["error"].append((it, err)); continue
                        msgs.append("PreCompact")
                    if _ensure_guards(cfg):
                        msgs.append("护栏")
                    if msgs:
                        results["merge"].append((it, "追加 " + "、".join(msgs) + "，原有内容保留"))
                        if not args.dry_run:
                            p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    else:
                        results["same"].append((it, "钩子已配置"))
                    continue
                if not args.merge:
                    results["conflict"].append((it, "配置文件已存在；加 --merge 追加本体系钩子，原有内容保留"))
                    continue
                if "//" in raw or "/*" in raw:
                    results["conflict"].append((it, "配置文件含注释，合并会丢失注释，未改动；请手动加入钩子"))
                    continue
                if entry:
                    err = _append(cfg, "SessionStart", entry)
                    if err:
                        results["error"].append((it, err)); continue
                if pre and not has_pre:
                    err = _append(cfg, "PreCompact", pre)
                    if err:
                        results["error"].append((it, err)); continue
                _ensure_guards(cfg)
                results["merge"].append((it, "追加 SessionStart/护栏钩子"))
                if not args.dry_run:
                    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            else:
                if kind == "cursor":
                    cfg = {"version": 1, "hooks": {}}
                    _ensure_guards(cfg)
                else:
                    cfg = {"hooks": {}}
                    if entry:
                        cfg["hooks"]["SessionStart"] = [entry]
                    if pre:
                        cfg["hooks"]["PreCompact"] = [pre]
                    _ensure_guards(cfg)
                results["create"].append((it, ""))
                if not args.dry_run:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


    # 软连接（--copy 时改为复制）：技能目录、格式一致的命令、Claude Code/Qoder/Antigravity CLI 的角色、会话开始脚本/插件/扩展
    planned_link_keys = set()
    for it in link_items:
        p = it["path"]
        rk = rel(p)
        planned_link_keys.add(rk)
        tools_here = sorted(planned_links[str(p)]["tools"])
        target_rel = link_target_rel(p, it["target"])
        lrec = {"type": "symlink", "target": target_rel, "kind": it["kind"], "tools": tools_here}
        crec = {"type": "copy", "kind": it["kind"], "tools": tools_here}
        if it["is_dir"]:
            crec["files"] = {k: sha(v) for k, v in it["fallback"].items()}
        else:
            crec["sha256"] = sha(it["fallback"][""])
        want_copy = args.copy
        desc = "软连接 -> %s" % target_rel

        def place(it=it, p=p, target_rel=target_rel, want_copy=want_copy):
            """在 p 处放置软连接；失败或 --copy 时复制。返回 'symlink' 或 'copy'。"""
            if not want_copy and str(p.parent) not in symlink_failed:
                if not args.dry_run:
                    try:
                        make_symlink(p, target_rel, it["is_dir"])
                        return "symlink"
                    except (OSError, NotImplementedError) as e:
                        symlink_failed.add(str(p.parent))
                        link_fallback_used.append("%s：无法创建软连接（%s），该目录下改为复制" % (rel(p.parent), e))
                else:
                    return "symlink"
            if not args.dry_run:
                write_fallback(p, it)
            return "copy"

        def record(kind_done, lrec=lrec, crec=crec, rk=rk):
            new_links[rk] = lrec if kind_done == "symlink" else crec

        if p.is_symlink():
            if points_to(p, it["target"]):
                if not args.copy:
                    results["same"].append((it, "软连接已存在且指向正确"))
                    record("symlink")
                else:
                    results["update"].append((it, "--copy：把软连接换成复制"))
                    if not args.dry_run:
                        p.unlink()
                    record(place())
            elif args.force:
                results["overwrite"].append((it, "软连接指向别处（%s），--force 替换" % os.readlink(str(p))))
                if not args.dry_run:
                    p.unlink()
                record(place())
            else:
                results["conflict"].append((it, "已有软连接指向别处：%s，未改动；需要时加 --force 替换" % os.readlink(str(p))))
                if rk not in old_links:
                    new_links.pop(rk, None)
            continue

        if not lexists(p):
            if want_copy:
                results["create"].append((it, "复制（--copy）"))
            kind_done = place()
            if not want_copy:
                if kind_done == "symlink":
                    results["link"].append((it, desc))
                else:
                    results["copy_fallback"].append((it, "软连接失败，已复制"))
            record(kind_done)
            continue

        # 已有真实文件或目录
        if args.copy and fallback_matches(p, it):
            results["same"].append((it, "复制内容相同"))
            record("copy")
            continue
        prev = previous_copy_state(p, it, rk, old_files) if upgrade else None
        was_copy = upgrade and rk in old_links and old_links[rk].get("type") == "copy"
        if was_copy:
            if it["is_dir"]:
                cur = tree_files(p) if p.is_dir() else None
                prev = "unchanged" if cur is not None and cur == old_links[rk].get("files") else "modified"
            else:
                prev = "unchanged" if p.is_file() and sha(p.read_bytes()) == old_links[rk].get("sha256") else "modified"
        if prev == "unchanged":
            if args.copy:
                results["update"].append((it, "上次安装的副本没有本地修改，更新为新版本副本"))
                if not args.dry_run:
                    remove_any(p)
                record(place())
            else:
                results["update"].append((it, "上次安装的副本没有本地修改，替换为" + desc))
                if not args.dry_run:
                    remove_any(p)
                kind_done = place()
                if kind_done == "copy" and not args.copy:
                    results["copy_fallback"].append((it, "软连接失败，已复制"))
                record(kind_done)
            forget_copy_records(rk, it, new_files)
            continue
        if args.force:
            results["overwrite"].append((it, "已有同名真实%s，--force 替换为%s" % ("目录" if it["is_dir"] else "文件", "复制" if args.copy else "软连接")))
            if not args.dry_run:
                remove_any(p)
            record(place())
            forget_copy_records(rk, it, new_files)
            continue
        if prev == "modified":
            why = "上次安装的副本被本地修改过，未替换为软连接；放弃本地修改可加 --force"
        elif upgrade:
            why = "已有同名真实%s，不是本体系上次安装的内容，未改动；需要时加 --force 替换" % ("目录" if it["is_dir"] else "文件")
        elif legacy:
            why = "已有同名真实%s；旧安装没有清单，无法判断是否本地修改，未改动" % ("目录" if it["is_dir"] else "文件")
        else:
            why = "已有同名真实%s，不是本体系安装的内容，未改动；需要时加 --force 替换" % ("目录" if it["is_dir"] else "文件")
        results["conflict"].append((it, why))

    # 新版本中删除的文件：只处理上次安装记录过、并且属于本次指定工具的文件
    disabled = set()
    if args.no_skills:
        disabled.add("技能")
    if args.no_commands:
        disabled.add("命令")
    if args.no_agents:
        disabled.add("角色")
    if args.no_hooks:
        disabled.update(["会话开始脚本", "会话开始插件", "会话开始扩展"])
    if upgrade:
        for rk, rec in sorted(old_files.items()):
            if rk in planned:
                continue
            tool = rec.get("tool", "all")
            if tool != "all" and tool not in tools:
                continue
            if rec.get("kind") in disabled:
                continue
            fp = Path(rk) if Path(rk).is_absolute() else base_dir / rk
            it = dict(path=fp, kind=rec.get("kind", ""), tool=tool)
            # 上次安装的副本文件，位于这次改为软连接的位置之下：由软连接处理决定，不在这里删除
            if any(rk == lk or rk.startswith(lk + "/") for lk in planned_link_keys):
                # 冲突而保留下来的真实副本（目录或文件）继续保留旧记录，下次仍按“本地修改过”报告
                if not any(lexists(Path(lk) if Path(lk).is_absolute() else base_dir / lk) and
                           not (Path(lk) if Path(lk).is_absolute() else base_dir / lk).is_symlink()
                           for lk in planned_link_keys if rk == lk or rk.startswith(lk + "/")):
                    new_files.pop(rk, None)
                continue
            if not lexists(fp):
                new_files.pop(rk, None)
                continue
            if fp.is_file() and not fp.is_symlink() and sha(fp.read_bytes()) == rec.get("sha256"):
                results["remove"].append((it, "新版本已删除此文件，安装后没有本地修改，移除"))
                if not args.dry_run:
                    fp.unlink()
                new_files.pop(rk, None)
            else:
                results["keep_removed"].append((it, "新版本已删除此文件，但安装后被本地修改过，保留"))
        # 新版本中删除的软连接位置（例如删除了某个技能）
        for rk, lrec in sorted(old_links.items()):
            if rk in planned_link_keys:
                continue
            ltools = lrec.get("tools", [])
            if ltools and not (set(ltools) & set(tools)):
                continue
            if lrec.get("kind") in disabled:
                continue
            fp = Path(rk) if Path(rk).is_absolute() else base_dir / rk
            it = dict(path=fp, kind=lrec.get("kind", ""), tool=",".join(ltools))
            if not lexists(fp):
                new_links.pop(rk, None)
                continue
            if fp.is_symlink():
                results["remove"].append((it, "新版本已删除，移除软连接"))
                if not args.dry_run:
                    fp.unlink()
                new_links.pop(rk, None)
            elif lrec.get("type") == "copy":
                if lrec.get("kind") and fp.is_dir():
                    cur = tree_files(fp)
                    unchanged = cur is not None and cur == lrec.get("files")
                else:
                    unchanged = fp.is_file() and sha(fp.read_bytes()) == lrec.get("sha256")
                if unchanged:
                    results["remove"].append((it, "新版本已删除，副本没有本地修改，移除"))
                    if not args.dry_run:
                        remove_any(fp)
                    new_links.pop(rk, None)
                else:
                    results["keep_removed"].append((it, "新版本已删除，但副本被本地修改过，保留"))
            else:
                results["keep_removed"].append((it, "新版本已删除，但此处已被换成真实文件或目录，保留"))

    # v15：体系脚本加上可执行权限。安装时按字节写入，默认没有可执行位。
    # 只处理 scripts/ 下以 shebang 开头、内容与本次体系一致的文件；被本地修改而列为冲突的脚本不改权限。
    exec_fixed = []
    scripts_dir = sysdir / "scripts"
    if scripts_dir.is_dir():
        for sp in sorted(scripts_dir.iterdir()):
            if not sp.is_file() or sp.is_symlink():
                continue
            try:
                data = sp.read_bytes()
            except OSError:
                continue
            if not data.startswith(b"#!"):
                continue
            rk = rel(sp)
            rec = new_files.get(rk)
            if rec is None or rec.get("sha256") != sha(data):
                continue
            mode = sp.stat().st_mode
            # 有读权限的身份才加对应的执行权限
            want = mode | ((mode & 0o444) >> 2)
            if want == mode:
                continue
            exec_fixed.append(rk)
            if not args.dry_run:
                try:
                    os.chmod(str(sp), want)
                except OSError:
                    pass

    # v25：体系本体中的护栏 shell 脚本（含被 exec 的 run-command.sh）补上可执行权限
    guard_dir = sysdir / "harness" / "hooks" / "guard"
    if guard_dir.is_dir():
        for sp in sorted(guard_dir.glob("*.sh")):
            if sp.is_symlink() or not sp.is_file():
                continue
            try:
                sdata = sp.read_bytes()
            except OSError:
                continue
            srec = new_files.get(rel(sp))
            if srec is None or srec.get("sha256") != sha(sdata):
                continue
            smode = sp.stat().st_mode
            swant = smode | ((smode & 0o444) >> 2)
            if swant == smode:
                continue
            exec_fixed.append(rel(sp))
            if not args.dry_run:
                try:
                    os.chmod(str(sp), swant)
                except OSError:
                    pass
    # 复制模式（--copy 或不支持软连接）下，工具 hooks 目录里的护栏适配脚本同样补可执行权限
    for sp in sorted(set(it["path"] for it in plan.items if it.get("kind") == "护栏适配")):
        sp = Path(sp)
        if sp.is_symlink() or not sp.is_file() or sp.suffix != ".sh":
            continue
        try:
            sdata = sp.read_bytes()
        except OSError:
            continue
        srec = new_links.get(rel(sp)) or {}
        if srec.get("sha256") != sha(sdata):
            continue
        smode = sp.stat().st_mode
        swant = smode | ((smode & 0o444) >> 2)
        if swant == smode:
            continue
        exec_fixed.append(rel(sp))
        if not args.dry_run:
            try:
                os.chmod(str(sp), swant)
            except OSError:
                pass

    # v25：git pre-commit / pre-push 护栏必须可执行，否则 git 会忽略。
    # 只处理 .git/hooks/ 下内容与本次体系一致的护栏文件。
    git_root = Path(args.project).resolve()
    for gp in ((git_root / ".git" / "hooks" / "pre-commit", git_root / ".git" / "hooks" / "pre-push",
                git_root / ".git" / "hooks" / "common.sh")
               if args.scope == "project" else ()):
        if not gp.is_file() or gp.is_symlink():
            continue
        try:
            gdata = gp.read_bytes()
        except OSError:
            continue
        grec = new_files.get(rel(gp))
        if grec is None or grec.get("kind") != "git 护栏" or grec.get("sha256") != sha(gdata):
            continue
        gmode = gp.stat().st_mode
        gwant = gmode | ((gmode & 0o444) >> 2)
        if gwant == gmode:
            continue
        exec_fixed.append(rel(gp))
        if not args.dry_run:
            try:
                os.chmod(str(gp), gwant)
            except OSError:
                pass

    # 写清单
    manifest_state = ""
    if not args.dry_run:
        out = {
            "manifest_version": 2,
            "system_version": system_version(),
            "scope": args.scope,
            "tools": sorted(set((manifest or {}).get("tools", [])) | set(tools)) if upgrade else sorted(tools),
            "files": {k: new_files[k] for k in sorted(new_files)},
            "entries": {k: new_entries[k] for k in sorted(new_entries)},
            "links": {k: new_links[k] for k in sorted(new_links)},
            "link_mode": "copy" if args.copy else "symlink",
        }
        text = json.dumps(out, ensure_ascii=False, indent=2) + "\n"
        if not manifest_path.exists() or manifest_path.read_text(encoding="utf-8") != text:
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.write_text(text, encoding="utf-8")
            manifest_state = "已更新" if upgrade else "已写入"
        else:
            manifest_state = "不变"

    labels = {"create": "将新建" if args.dry_run else "已新建", "same": "已是最新，跳过",
              "link": "将新建软连接" if args.dry_run else "已新建软连接",
              "copy_fallback": "软连接失败，改为复制",
              "append": "将追加" if args.dry_run else "已追加", "merge": "将合并" if args.dry_run else "已合并",
              "update": "将更新（升级）" if args.dry_run else "已更新（升级）",
              "overwrite": "将覆盖" if args.dry_run else "已覆盖",
              "remove": "将移除（新版本已删除）" if args.dry_run else "已移除（新版本已删除）",
              "keep_removed": "新版本已删除，但本地修改过，保留",
              "conflict": "冲突，未改动", "legacy_conflict": "冲突，未改动", "error": "错误，未改动"}
    print("%s安装：工具 %s，范围 %s" % ("[dry-run] " if args.dry_run else "", ", ".join(tools), args.scope))
    print("体系版本：%s" % system_version())
    if upgrade:
        print("上次安装版本：%s（按清单 %s 升级处理）" % (manifest.get("system_version", "未知"), rel(manifest_path)))
    elif manifest_bad:
        print("清单 %s 无法读取（%s），按没有清单处理。" % (rel(manifest_path), manifest_bad))
    elif legacy:
        print("检测到旧安装：%s 已存在，但没有清单 %s。按旧逻辑处理：内容相同跳过，内容不同报告冲突。本次安装后会写入清单，之后升级按清单处理。"
              % (rel(sysdir), MANIFEST_NAME))
    print("体系本体位置：%s" % sysdir)
    base = Path(args.project).resolve() if args.scope == "project" else None

    def show(p):
        try:
            return str(p.relative_to(base)) if base else str(p)
        except ValueError:
            return str(p)

    for k in ["create", "link", "copy_fallback", "append", "merge", "update", "overwrite", "remove", "keep_removed", "same",
              "conflict", "legacy_conflict", "error"]:
        rows = results[k]
        if not rows:
            continue
        if k == "same" and not args.dry_run:
            print("\n%s：%d 个文件" % (labels[k], len(rows)))
            continue
        print("\n%s（%d）：" % (labels[k], len(rows)))
        groups = {}
        for it, why in rows:
            groups.setdefault((it["kind"], it["tool"]), []).append((it["path"], why))
        for (kind, tool), lst in groups.items():
            if len(lst) > 6 and k in ("create", "same"):
                dirs = sorted({str(Path(show(x[0])).parent) for x in lst})
                print("  - [%s/%s] %d 个文件，位于：%s" % (kind, tool, len(lst), "；".join(dirs[:8]) + (" …" if len(dirs) > 8 else "")))
            else:
                for path, why in lst:
                    print("  - [%s/%s] %s%s" % (kind, tool, show(path), ("（%s）" % why) if why else ""))
    if plan.notes or link_fallback_used:
        print("\n说明：")
        for n in dict.fromkeys(plan.notes + link_fallback_used):
            print("  - " + n)
    if exec_fixed:
        print("\n%s可执行权限的脚本（%d）：%s" % ("将加上" if args.dry_run else "已加上", len(exec_fixed), "、".join(exec_fixed)))
    print("\n安装方式：%s" % ("复制（--copy）" if args.copy else "软连接，失败时退回复制"))
    if manifest_state:
        print("\n安装清单 %s：%s" % (rel(manifest_path), manifest_state))
    elif args.dry_run:
        print("\n安装清单 %s：dry-run 不写入" % rel(manifest_path))
    # v29：安装或升级后增量刷新外部代理状态与机器清单。
    # 硬保护：绝不覆写 ~/.dev-system/external-agent-roles.yaml 与项目 .dev/config.yaml。
    # 失败不影响安装结果。dry-run 不写入。
    ext_script = sysdir / "scripts" / "external_agents.py"
    ext_home = Path(args.home).expanduser() if args.home else Path.home()
    ext_dir = ext_home / ".dev-system"
    ext_inv = ext_dir / "external-agents.yaml"
    ext_roles = ext_dir / "external-agent-roles.yaml"
    roles_before = ext_roles.read_bytes() if ext_roles.is_file() else None
    if args.dry_run:
        print("\n本机外部代理状态：dry-run 不扫描、不写入（也不会改 %s）" % ext_roles)
    elif ext_script.is_file():
        try:
            import subprocess
            proc = subprocess.run([sys.executable, str(ext_script), "refresh", "--home", str(ext_home)],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
            roles_after = ext_roles.read_bytes() if ext_roles.is_file() else None
            if roles_before != roles_after:
                print("\n警告：检测到 external-agent-roles.yaml 在刷新中被改动（不应发生）")
            if proc.returncode == 0:
                print("\n本机外部代理状态已增量刷新（roles 配置未覆盖）：%s" % (ext_dir / "external-agents-state.json"))
                print("机器清单：%s" % ext_inv)
            else:
                print("\n本机外部代理刷新失败，不影响安装；以后可手动运行 scripts/external_agents.py refresh")
        except Exception:
            print("\n本机外部代理刷新失败，不影响安装；以后可手动运行 scripts/external_agents.py refresh")
    print("\n初始化 .dev/ 目录不由本脚本完成：安装后在项目中执行 /dev-init（没有命令时使用 dev-init 技能）。")
    return 1 if (results["conflict"] or results["legacy_conflict"] or results["error"]) else 0

if __name__ == "__main__":
    sys.exit(main())
