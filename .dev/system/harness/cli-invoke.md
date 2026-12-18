# 外部编码 CLI 统一调用（system-v26）

对抗审计、外部审查、多模型核对时，**禁止**凭记忆拼接各家 CLI 参数。一律走：

```bash
python3 <体系>/scripts/external_agents.py invoke \
  --role 红方 \
  --prompt-file /path/to/prompt.md \
  --out /path/to/out.md \
  [--model <模型>] [--timeout 180] [--cwd <目录>] [--read-only] [--dry-run]
```

或 `--tool claude|codex|opencode|pi|agy|gemini|qoder|qoder-cn|deepseek`。

## 原则
1. **先** `external_agents.py scan` / `refresh`，确认本机清单里有路径。
2. **角色**用 `set-role` 配好工具与模型；`invoke --role` 自动带上。
3. **看命令**：`show-invoke` 或 `invoke --dry-run` 打印 argv 数组；确认后再去掉 dry-run。
4. **超时**：默认 180 秒，超时退出码 124，不卡死会话。
5. **安全**：`subprocess` 使用参数列表、`shell=False`；自定义模板只允许占位符替换，不拼进 shell 字符串。

## 自定义 invoke_template
在 `~/.dev-system/external-agents.yaml` 对应工具下增加：

```yaml
  - name: mycli
    path: "/usr/local/bin/mycli"
    invoke_template: "{bin} exec --model {model} --prompt-file {prompt_file} --out {out}"
```

支持占位符：`{bin}` `{model}` `{prompt_file}` `{out}` `{cwd}` `{permission_mode}` `{qoder_permission_mode}` `{agy_mode}` `{claude_permission_args}` `{qoder_permission_args}` `{agy_mode_args}`（后三个单独成一个参数时展开为参数列表）。也可用 JSON 风格的列表写入（若你用其它工具生成清单）。默认内置模板见脚本内 `INVOKE_TEMPLATES`。`{model}` 为空时，`--model`/`-m` 及其值会自动省略。

## 扫描的命令名
- 扫描在 PATH 中按候选顺序查找：`qoder` 依次找 `qoder`、`qodercli`；`qoder-cn` 依次找 `qodercn`、`qoderclicn`。
- **Qoder CN 是独立 CLI**（命令 `qodercn`，Usage 显示 `qoderclicn`），不会回退或共用国际版 `qoder`。旧清单里若把 `qoder-cn` 记成了 `qoder`，`invoke` 会忽略该条目，改按 `qodercn`/`qoderclicn` 查找；建议运行 `refresh` 更新清单。

## 复用各 CLI 的本机配置
- **默认复用各 CLI 的本机用户配置与环境变量**：`invoke` 调用外部 CLI 时完整继承当前进程的环境变量（`HOME`、`PATH`、`XDG_CONFIG_HOME`、代理、API Key 等），不清空、不裁剪。
- 内置模板不传会隔离或覆盖用户配置的开关（如 `--config-dir`、`--settings`、`--setting-sources`、`--strict-mcp-config`、`--mcp-config`），让 `qodercn`（读 `~/.qoder-cn/`）、`agy`、`claude`、`codex`、`opencode` 等自动读取本机已配好的登录态、模型、MCP 和权限配置。
- **未传 `--model` 时沿用工具自身默认模型**：只有通过 `set-role --model` 或 `invoke --model` 显式指定时才传 `--model`。
- **非只读时不覆盖工具自身权限模式**：`qoder-cn` 的 `--permission-mode`、`agy` 的 `--mode`、`claude` 的 `--permission-mode` 只在显式传了 `--read-only`（只读审查）时才附加只读保护值；否则省略，沿用用户在该工具里配好的默认权限/执行模式。

## 内置默认模板（节选，按用户实测 `-h` 核实）
提示词统一从 stdin 喂入。下表中的 `--model <模型>` 只在显式指定模型时出现。

| 工具 | 默认 argv（未传 `--read-only`） | 显式 `--read-only` 时附加 |
| --- | --- | --- |
| `qoder-cn` | `qodercn -p --no-session-persistence --output-format text [--model <模型>]` | `--permission-mode default` |
| `agy` | `agy -p --output-format text [--model <模型>]` | `--mode plan` |
| `claude` | `claude -p --output-format text [--model <模型>]` | `--permission-mode plan` |

- Qoder CN 的 `--permission-mode` 可选 `default`、`accept_edits`、`bypass_permissions`、`dont_ask`、`auto`（下划线，没有 `plan`）。`--no-session-persistence` 只与 `--print` 配合，调用后不在磁盘留下会话。
- agy 的 `--mode` 可选 `accept-edits`、`auto`、`plan`（连字符）。
- 只读场景（审查、红方、裁判等）调用时加 `--read-only`。

## 与对抗审计
完整版 / 精简版调用蓝方、红方、裁判时：**强制优先**本脚本 `invoke`。细节见 `.dev/system/skills/dev-review/SKILL.md`。

## 调用日志（system-v27）

`external_agents.py invoke --log-change <变更>` 会向 `.dev/.runtime/runs/<变更>/agents.jsonl` 追加脱敏记录：

- 记录：角色、工具、模型、耗时、退出码、是否超时、输出字节数、提示词文件哈希、同族提醒/降级。
- **不记录**：环境变量、API Key、提示词全文。
- 对抗审计等外部调用应当加 `--log-change`，便于 `gates.py status` 与 dashboard 汇总。
