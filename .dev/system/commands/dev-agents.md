---
description: 外部 CLI 执行引擎路由（扫描/探活/配置/刷新/状态）；与 .dev/system/agents/*.md 内部角色分离
---
# /dev-agents

- 什么时候用：首次启用外部 CLI 阶段路由、换 CLI/模型、配置过期或降级、想手改后校验
- 调用技能：dev-agents
- 触发方式：用户明确要求，或主流程提示后原地办理
- 参数：setup / refresh / probe / status / validate；也可直接改 YAML

## 三层边界
- **内部角色**（.dev/system/agents/*.md）= 内容层：身份/原则/流程提示词。本命令不改它们。
- **外部 CLI 执行引擎**（external-agent-roles.yaml 的 stages/domains/tools）= 执行层：把活派给哪个已安装 CLI + 模型。

详见 .dev/system/skills/dev-agents/SKILL.md。常用：

    # <体系本体>/scripts/ ：项目级 .dev/system/scripts/ ；用户级 ~/.dev-system/scripts/
    python3 <体系本体>/scripts/external_agents.py setup [--probe] [--force]
    python3 <体系本体>/scripts/external_agents.py refresh
    python3 <体系本体>/scripts/external_agents.py probe --all
    python3 <体系本体>/scripts/external_agents.py status --json
    python3 <体系本体>/scripts/external_agents.py validate
    python3 <体系本体>/scripts/external_agents.py list-models
    python3 <体系本体>/scripts/external_agents.py recommend
    python3 <体系本体>/scripts/external_agents.py resolve-route --stage implement --domain ui-交互 --json

Dashboard（配置区）：
    项目级：python3 .dev/system/scripts/dashboard.py
    用户级：python3 ~/.dev-system/scripts/dashboard.py
全局配置与 projects.yaml 始终在 ~/.dev-system/（或 DEV_SYSTEM_HOME），与安装范围无关。

硬保护：install / refresh / probe / 默认 setup 绝不覆盖 external-agent-roles.yaml。

3. **注册层 supported_engines**：系统支持/认识的 CLI 引擎清单（内置 + tools:）；不等于本机已装或可用。
4. **实证层 usable_engines（verified）**：本机探活通过的可用池；默认路由只从此池选取 primary/fallback。


## system-v30 新增
- enable / disable [--feature dynamic_tiers|auto_escalation|drift_hints]
- active-domains / next-escalation / validate-attempt / check-liveness
- 协议：.dev/system/harness/dispatch-protocol.md

## system-v31 新增
- list-models / recommend / set-tier / set-stage / set-domain
- dashboard 配置区；projects.yaml 多项目；项目级与用户级安装双路径指路
