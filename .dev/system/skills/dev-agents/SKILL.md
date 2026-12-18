---
name: dev-agents
description: 扫描、探活与配置本机外部 CLI 执行引擎的阶段路由；与 .dev/system/agents/*.md 内部角色分离，不混用。
---

## 三层边界（务必分清，绝不混用）
1. **内部角色（内容层）**：.dev/system/agents/*.md（如 researcher / architect / planner / implementer / verifier / reviewer / merger / coordinator）
   - 决定「以什么身份、原则、流程干活」——职责与视角提示词。
   - **本技能不修改 .dev/system/agents/ 目录**；也不把外部 CLI 注册信息写进内部角色文件。
2. **外部 CLI 执行引擎（执行层）**：本机已安装的 CLI（claude / codex / gemini / opencode / agy 及自定义工具）
   - 决定「把某个阶段/领域的活派给哪个已安装的 CLI + 模型来跑」。
   - 配置只落在 external-agent-roles.yaml / external-agents-state.json / 项目 routing:，**绝不进 .dev/system/agents/**。

3. **注册层 supported_engines**：系统支持/认识的 CLI 引擎清单（内置 + tools:）；不等于本机已装或可用。
4. **实证层 usable_engines（verified）**：本机探活通过的可用池；默认路由只从此池选取 primary/fallback。

下文「外部 CLI / 执行引擎」均指执行层；需要内容层角色时仍读 .dev/system/agents/*.md。

## 目标
维护声明式路由配置与机器运行态双文件，让主流程各阶段自动选对外部 CLI 与模型，并在失败时无缝降级到当前宿主子代理。

## 双文件（执行层）
- 可手改：~/.dev-system/external-agent-roles.yaml（或环境变量 DEV_SYSTEM_HOME）
  - stages：planning / research / implement / verify_review，各有 primary + fallback（tool + 可选 model）
  - domains：可选领域覆盖（如 ui-交互）
  - tools：自定义/覆盖外部 CLI 适配器（不是内部角色）
  - install / refresh / probe / 默认 setup 绝不覆盖本文件；只有 setup --force 才备份后重写
- 机器态：~/.dev-system/external-agents-state.json（指纹、探活、degraded/stale、last_ok_at）
- 项目覆盖：项目 .dev/config.yaml 的 routing: 小节（只写想覆盖的键）

## 命令（底层 <体系本体>/scripts/external_agents.py；项目级 .dev/system/scripts/，用户级 ~/.dev-system/scripts/）
1. setup：静默扫描 → 可选探活 → 生成推荐默认路由；配置已存在则保留
2. refresh：增量重扫/重探；只写 state，不碰 YAML
3. probe --tool 名 或 --all：最小只读探活
4. status / validate / check-drift / resolve-route / record-outcome
5. 旧能力仍可用：scan / list / roles / set-role / invoke（此处 roles 指审查偏好列表，不是 .dev/system/agents/*.md）

## 主流程接入
- dev-init：若全局尚无执行层路由配置，顺手 scan 并询问是否探活启用；已有则继承
- SessionStart / dev-start / dev-continue：有漂移才一行提示，可原地 refresh 或跳过
- 各阶段 Step 0：resolve-route（override > domain > stage > host_subagent）；implement 外部 CLI 强制独立 worktree
- dashboard / install --check / dev-retro：展示外部 CLI 路由健康与降级复盘

## 手改后
运行 <体系本体>/scripts/external_agents.py validate；出错会给出文件/行号/键名，主流程安全兜底到 host_subagent。


## system-v30 新增
- enable / disable [--feature dynamic_tiers|auto_escalation|drift_hints]
- active-domains / next-escalation / validate-attempt / check-liveness
- 协议：.dev/system/harness/dispatch-protocol.md

## system-v31 新增
- list-models / recommend / set-tier / set-stage / set-domain（见 scripts/external_agents.py；决策在 model_router.py，实证在 cli_engines.py）
- Dashboard 配置区：可编辑本机全局 YAML 与项目 routing；项目可「跟随全局」并恢复
- 项目登记：~/.dev-system/projects.yaml；/dev-init 成功后自动登记
- 启动 dashboard（必须同时会两种）：
  - 项目级：python3 .dev/system/scripts/dashboard.py
  - 用户级：python3 ~/.dev-system/scripts/dashboard.py
- 配置位置与安装范围无关：全局文件始终在 ~/.dev-system/（或 DEV_SYSTEM_HOME）
