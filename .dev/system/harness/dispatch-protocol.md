# 调度协议（Dispatch Protocol）— system-v30 唯一真相源

> 所有跨阶段外部引擎路由、分档、容错与活性安全规则只维护于此。
> 各 dev-* 技能 Step 0 仅保留 2 行薄门禁，并指向本文件与 scripts/external_agents.py resolve-route。

## 1. 三层架构边界（严禁混写）

| 层 | 位置 | 含义 |
|---|---|---|
| 内容层 | .dev/system/agents/*.md | 内部角色：职责与视角 |
| 注册层 | external-agent-roles.yaml 的内置适配器 + tools: | 系统支持的 CLI 引擎 |
| 实证层 | external-agents-state.json | 本机 verified 可用引擎；默认路由只从此池选 |

## 2. 三级开关

1. 总开关 external_routing.enabled（新模板默认 false；/dev-agents enable|disable）
   - false → 全流程静默 host_subagent，零探测、零提示
   - 老 v29 YAML 无该字段但已有 stages → 视为已启用（向后兼容）
2. 分功能开关 features.dynamic_tiers / auto_escalation / drift_hints
3. 项目级 .dev/config.yaml → routing.enabled: false 可关单项目；单次可用 --override

install / refresh / probe / 默认 setup 绝不覆盖已有 YAML；仅 setup --force 先备份再写。

## 3. Orca 式职责三分流

- 本工作区只读搜索/调研 → 宿主自己的 subagent（即使并行）
- 跨引擎、独立 worktree 写代码、异厂对抗审查 → 外部 CLI（resolve-route）
- 只交接不回传 → 纯 handoff，不走路由

## 4. Prompt Cache 铁律

主会话（Manager）不中途换模型。只在独立派发边界按档位选工具/模型。

## 5. 6 阶段全技能归口 + light / standard / deep

| 阶段 | min_tier | 技能 |
|---|---|---|
| planning | standard | explore, clarify, spec, plan, docs |
| research | light | research, triage |
| implement | light（外部须 worktree） | implement, prototype, scaffold, refactor, deps |
| debug | standard | debug, issue |
| verify | light | verify, release |
| review | standard（prefer 异厂） | review, finish |
| orchestration | — | entry/start/continue/dispatch/router/agents/init/status/retro/archive/handoff/session/packs/import/extract/dump/learn/improve（不外派） |

档位别名：fast/low→light；medium→standard；strong/high→deep。
优先级：override > domain > tier(受 min_tier 托底) > stage primary > fallback > host_subagent。

## 6. 开放 domains + 配置反推

不写死枚举。dev-plan 切任务时先跑：

    scripts/external_agents.py active-domains

仅当返回非空时，才从中选匹配的 domain 标签；未配置则零噪音。

## 7. 双线容错（Orca 语义）

| outcome | 含义 | 动作 |
|---|---|---|
| could_not_run | 鉴权/额度/超时/参数/模型下线 | fallback（model_not_found 先去 --model 重试一次） |
| completed_with_issues | 跑完但测试不过/审查打回 | auto_escalation：light→standard→deep，受 max_retries_per_task（默认 3）熔断 |
| completed | 成功 | 结束 |

next-escalation / record-outcome 分离两条线，禁止混用。

## 8. 活性安全与 attempt 审计

- 超时/失联时先 check-liveness --pid：仅 exited 可安全重派；running / unverifiable / lost 禁止双写
- 每次派发带 task_id + attempt_id；回报用 validate-attempt 过滤陈旧尝试
- 报告同时记录 requested_model 与 effective_model
- 单批并行上限默认 4；多行参数禁止 heredoc（<< / <<<），改用临时文件

## 9. 技能层 2 行薄门禁（示例）

Step 0：归口阶段 implement｜min_tier light｜外部写代码须独立 worktree。
派发前：scripts/external_agents.py resolve-route --skill dev-implement [--tier ...]；完整协议见 .dev/system/harness/dispatch-protocol.md。
