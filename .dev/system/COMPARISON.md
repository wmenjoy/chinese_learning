# 与 Trellis、Superpowers、OpenSpec、mattpocock/skills 的对比（system-v4）

源仓库提交：OpenSpec 3a36996，superpowers 522986d，Trellis f089cb3，mattpocock/skills 665a2d0。下面的路径都相对于 /workspace/fused-skill/src/。

## 1. 技能拆分与长度

| | 技能数量与长度（行） | 正文是否自包含 |
|---|---|---|
| OpenSpec | skills/ 下 13 个；除入口 openspec（68 行）外，101 到 524 行 | 是。每个技能写完整步骤、输出格式和 Guardrails，例如 skills/openspec-apply-change/SKILL.md 有选择变更、读状态、读上下文文件、逐任务循环、暂停条件、完成与暂停时的输出格式、Guardrails |
| Superpowers | skills/ 下 15 个；65 到 399 行 | 基本是。步骤和约束写在正文；少数技能把细节放到同目录文件，例如 subagent-driven-development 引用 implementer-prompt.md、task-reviewer-prompt.md 和 references/ 下的文件，systematic-debugging 引用 root-cause-tracing.md 等 |
| Trellis | 分发给用户的 trellis-* 技能 41 到 356 行 | 多数是。trellis-before-dev（51 行）、trellis-check（111 行）把步骤和清单写在正文；阶段细节另在 .trellis/workflow.md（709 行），命令用脚本按步骤取出 |
| mattpocock/skills | 多数 7 到 170 行；implement 17 行，prototype 26 行，research 12 行 | 多数是；短技能因为职责本身很小。部分技能引用同目录文件，如 tdd 的 tests.md、domain-modeling 的 ADR-FORMAT.md |
| system-v3 | 26 个；14 到 42 行 | 否。多数步骤写成“按 rules/xx 第 n 节执行”，约束在共享 rules/ |
| system-v4 | 26 个；32 到 260 行 | 是。每个技能正文末尾附上它适用的规则和清单原文 |

## 2. 命令

- OpenSpec：斜杠命令由 src/core/command-generation/ 生成，每个工具一个适配器（adapters/ 下 30 多个），决定文件位置和格式。命令正文就是工作流本身，例如 propose 命令模板（src/core/templates/workflows/propose.ts 中的 getOpsxProposeCommandTemplate）包含规划边界、输入、步骤。skills/ 下的技能由同一批模板生成（skills/README.md 说明不要手工修改）。命令不是“去读某个技能”，而是直接带着流程。
- Trellis：packages/cli/src/templates/common/commands/ 下有 start.md、continue.md、finish-work.md，分别 59、56、66 行，本身就是步骤：运行 get_context.py，按任务状态和文件是否存在判断处于哪一步，再加载该步骤的细节。部分平台把同样内容作为技能提供（.agents/skills/trellis-start 等）。
- Superpowers：没有命令目录，靠 SessionStart 钩子注入 using-superpowers，由它要求先检查适用技能。
- mattpocock/skills：没有命令文件，用技能名调用；ask-matt 是路由。
- system-v3：只有 commands/COMMANDS.md 一张表，命令文件只是示例，内容是“读取并执行技能”。
- system-v4：commands/ 下每个命令一个文件，包含调用的技能、使用时机、参数说明，并完整包含该技能正文。

## 3. Harness

- Superpowers：hooks/hooks.json 在 SessionStart（startup、clear、compact）运行 hooks/session-start，把 using-superpowers 全文注入。using-superpowers 开头有 SUBAGENT-STOP：被分派的子代理忽略它。平台差异放在 using-superpowers/references/<平台>-tools.md。进度记录在计划工作区的 progress.md（账本），恢复时以账本和 git log 为准。
- Trellis：会话开始钩子 packages/cli/src/templates/shared-hooks/session-start.py 注入结构化上下文；每轮用户消息时 inject-workflow-state.py 按当前任务状态注入 .trellis/workflow.md 中对应的 [workflow-state:...] 提醒；分派子代理前 inject-subagent-context.py 按任务目录中的 implement.jsonl / check.jsonl 注入规格和调研文件，以及 prd.md、design.md、implement.md。任务状态在 .trellis/tasks/<任务>/task.json，由 scripts/task.py 管理；会话记录在 .trellis/workspace/<开发者>/。平台适配在 packages/cli/src/templates/<平台>/。
- OpenSpec：没有会话钩子。上下文通过命令行注入：openspec instructions 返回项目 context、rules、模板和依赖文件（openspec/specs/context-injection/spec.md）；状态由 openspec status --json 给出文件是否存在和依赖关系；进度在 tasks.md 的复选框。项目可以在 config.yaml 配置生命周期动作（openspec/specs/lifecycle-actions/spec.md）。
- system-v3：harness/HARNESS.md 用文字描述了这些机制，但没有可注入的文本，也没有给执行者的上下文清单。
- system-v4：新增 harness/session-start.md、harness/state-reminders.md、templates/context-manifest.md、templates/task-brief.md。仍然是体系定义，不绑定具体钩子。

## 4. 多 Agent

- Superpowers：subagent-driven-development 每个任务分派一个新的实现者子代理，之后分派任务审查者，最后做一次整体审查。实现者提示模板 implementer-prompt.md 写明任务说明文件、开始前提问、不得再分派子代理、自检清单、报告文件和四种状态（DONE、DONE_WITH_CONCERNS、BLOCKED、NEEDS_CONTEXT）。审查者提示模板 task-reviewer-prompt.md 209 行。实现类子代理不得并行。实现者会提交。
- Trellis：.claude/agents/ 下有 trellis-implement、trellis-check、trellis-research；.trellis/agents/ 下有 architect、check、implement、plan、research，供 channel 运行时使用。实现和检查代理禁止 git commit、push、merge，由主会话提交；有递归限制；规定按顺序读取上下文；规定汇报格式。Copilot 的 parallel 提示（packages/cli/src/templates/copilot/prompts/parallel.prompt.md）让主仓库中的协调者不写代码，把工作交给工作区中的代理。
- mattpocock/skills：implement-spec 把工单当作任务图，找出可以开始的工单，每个工单一个实现者子代理，各自在独立工作区，由合并者子代理合入集成分支，最后做 code-review。子代理之间主要传递文件路径。
- OpenSpec：没有角色代理定义。
- system-v3：agents/ 下 8 个角色文件，每个约 15 行，只写职责、禁止事项和交接物。
- system-v4：角色文件补充了读取顺序、工作方式、递归限制、汇报格式；新增任务说明和上下文清单模板。

## 5. system-v3 的差距

1. 技能不是自包含的：多数只有十几行，靠“按 rules/xx 第 n 节”引用。单独加载一个技能时，执行者需要再去读共享规则，容易漏读。
2. 命令只是清单：没有每个命令的文件，也没有命令正文。
3. harness 只有说明：没有会话开始注入文本、按阶段的提醒、给执行者的上下文清单。
4. 角色定义太薄：没有读取顺序、汇报格式、状态值和递归限制。
5. 目录拆分学到了“分成多个技能和命令”的形式，但没有学到“每个单元自身就能执行”的做法。

## 6. system-v4 的改动

- 26 个技能改为自包含：把该技能适用的 rules/ 和 checklists/ 原文附在正文末尾，并把步骤中的“按 rules/xx 第 n 节”改成指向正文。rules/、checklists/ 原样保留，作为共享的规范原文。
- 新增 28 个命令文件，每个完整包含所调用技能的正文。
- 新增会话开始注入文本、按阶段提醒、上下文清单、任务说明模板。
- 扩充 8 个角色定义。
- 硬融合、规范约束、场景分级都保留。约束文字是原文复制，没有改写。

代价：同一条约束同时出现在 rules/ 和多个技能、命令文件中。修改约束时必须同步，否则会出现不一致。

## 7. system-v5 的改动
- system-v4 把规则原文附在技能末尾，公开项目都不是这样写的。system-v5 改为约束与步骤写在一起，或写成技能自己的约束小节，与 OpenSpec 的 Guardrails、Superpowers 的 Iron Law、Trellis 的 Non-Negotiable 小节、mattpocock/skills 把规则写进流程的做法一致。



## system-v24
在 v23 之上增加对抗审计、会话自动接力、模式路由，并落地 v23 之后讨论规格中的外部 agent 配置、等待上限、双入口、危险预检与澄清门槛。详见 DISCUSSION-v24.md。
