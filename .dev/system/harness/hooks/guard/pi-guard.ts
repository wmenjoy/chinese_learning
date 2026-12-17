// dev-system guard extension for Pi：tool_call 调用 scripts/guard.py
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { homedir } from "node:os";

function findGuard(): string | null {
  const here = dirname(fileURLToPath(import.meta.url));
  const cands = [
    join(here, "../../../scripts/guard.py"),
    join(here, "../../scripts/guard.py"),
  ];
  let d = here;
  for (let i = 0; i < 8; i++) {
    cands.push(join(d, ".dev/system/scripts/guard.py"));
    const parent = dirname(d);
    if (parent === d) break;
    d = parent;
  }
  cands.push(join(homedir(), ".dev-system/scripts/guard.py"));
  for (const c of cands) if (existsSync(c)) return c;
  return null;
}

export default function (pi: ExtensionAPI) {
  pi.on("tool_call", async (event) => {
    const script = findGuard();
    if (!script) return;
    const payload = {
      hook_event_name: "PreToolUse",
      tool_name: (event as any).toolName || (event as any).name || "",
      tool_input: (event as any).input || {},
    };
    const py = process.platform === "win32" ? "python" : "python3";
    const r = spawnSync(py, [script, "--stdin-json", "--host", "pi", "--event", "PreToolUse"], {
      input: JSON.stringify(payload),
      encoding: "utf-8",
      timeout: 15000,
    });
    if (r.status === 2) {
      return { block: true, reason: (r.stderr || r.stdout || "blocked by dev-guard").trim() };
    }
  });
}
