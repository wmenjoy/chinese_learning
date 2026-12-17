# Harness 机制

本文件说明技能如何被找到、触发、衔接和收束。它描述体系需要的机制，不绑定具体工具；工具是否提供钩子、子代理、命令，落地时再判断。

## 1. 发现与触发
- 每个技能的 frontmatter 中 description 写明“什么时候使用”，供支持技能发现的工具建立索引。
- 触发来源有四种：用户命令（.dev/system/commands/COMMANDS.md）；用户的自然语言请求，经 dev-router；上游技能在流程中调用；会话开始（工具支持钩子时运行 dev-start）。
- dev-router 是唯一默认自动进入的入口。其他技能只在被命令、路由或上游技能调用时进入，避免多个技能同时争夺流程。
- 自动触发受场景路由和分级约束（.dev/system/rules/08-levels.md）：轻量级不会被自动拉进规格、确认、审查、归档。

## 2. 上下文注入：渐进加载

.dev/ 下的内容可能很多。AI 不需要、也不得一次读完所有文件。按“入口 → 索引 → 具体文件”三层读取，每一层只读当前阶段需要的部分。

### 2.1 三层结构
1. **入口**：.dev/README.md。它是目录地图：列出每个目录和文件标识什么，以及“何时必读”表。项目入口文件（例如 AGENTS.md 或该工具使用的说明文件）中放一段引导，指向 .dev/README.md。入口和引导段都应当很短。
2. **索引**：.dev/knowledge/ 下各包各层的 index.md、.dev/knowledge/guides/index.md、进行中变更的 state.yaml 和 tasks.md。索引应当短，列出文件、用途、何时必读，不复制约定正文。
3. **具体文件**：索引指向的约定文件、行为规格、设计、决定记录等。只读索引指向且与当前任务相关的文件。

### 2.2 什么时候读什么
| 时机 | 读 | 不读 |
|---|---|---|
| 会话开始（注入） | 项目入口文件中的引导段；.dev/README.md；.dev/changes/ 下未归档变更各自的 state.yaml；.dev/knowledge/guides/index.md | 约定正文、全部规格、归档变更、会话日志全文 |
| 接到请求、路由时 | 用户请求；必要时相关能力的 .dev/specs/ 规格标题 | 与请求无关的包和层 |
| 澄清、设计时 | 相关规格、术语表、相关架构决定 | 实现层的约定细节，除非影响设计 |
| 写代码前 | 改动涉及的包和层的 index.md 中“开发前检查”指向的约定文件；当前变更的 tasks.md、design.md、增量规格 | 其他包和层的约定 |
| 验证、审查时 | 相关 index.md 的“质量检查”指向的约定；增量规格 | 无关约定 |
| 分流新需求时 | 术语表、相关架构决定、.dev/knowledge/out-of-scope/ | 会话日志 |
| 收尾、写回时 | 写回目标文件、.dev/knowledge/open-questions.md 中相关条目 | 全部经验库 |
| 经验库中的 .dev/journal/、archive/、wiki/ | 只在需要了解历史、查找旧决定或用户要求时读 | 默认不读 |

### 2.3 读取顺序
每个阶段开始时按固定顺序读取，读到够用为止：
1. .dev/README.md（本次会话已经读过时不重复读）。
2. .dev/changes/<变更名>/state.yaml：级别、阶段、确认记录、下一步。变更目录可能带 YYYY-MM-DD- 前缀；有多个进行中的变更时，先看当前变更记录 .dev/.runtime/current-change。
3. 本阶段需要的变更文件：规格阶段读提案；实现阶段读 tasks.md、design.md、progress.md。
4. .dev/knowledge/ 中与改动相关的索引和它指向的约定（开发前检查见 .dev/system/checklists/before-dev.md）。
5. 需要时：术语表、.dev/decisions/、最近的会话日志。

注入的是文件路径和必要摘要，不把全部内容放进上下文。分派给其他执行者时同样只给路径（见第 4 节）。上下文被压缩后，按 state.yaml 和 tasks.md 恢复，再按上表重新读当前阶段需要的内容。

### 2.4 索引的维护
- 新增或移动约定文件时，同步更新所在目录的 index.md；删除文件时删除对应索引项。
- index.md 与目录不一致、索引指向不存在的文件时，视为需要修正的问题。

## 3. 状态存放
| 内容 | 位置 |
|---|---|
| 变更的级别、阶段、确认、分支、阻塞、验证和审查结论 | .dev/changes/<变更名>/state.yaml（.dev/system/templates/state.yaml） |
| 变更元数据：优先级、创建人、负责人、创建和完成日期、提交、PR（可选）；父子关系 | 该变更 state.yaml 的 priority、creator、assignee、created、completed、commit、pr，以及 parent、children |
| 当前变更记录 | .dev/.runtime/current-change，或会话级 .dev/.runtime/sessions/<会话键>；项目本地运行状态，不写用户主目录 |
| 任务进度、裁决、延后事项 | .dev/changes/<变更名>/progress.md |
| 任务完成情况 | .dev/changes/<变更名>/tasks.md |
| 验证、审查结论 | verification.md、review.md（代码审查）；规划阶段审查为 review-requirements.md、review-design.md、review-plan.md |
| 经验候选 | progress.md 的“经验候选”小节 |
| 规格元数据（skip_specs、retire_capabilities） | .dev/changes/<变更名>/change.yaml |
| 跨变更的经验和会话记录 | .dev/knowledge/、.dev/journal/ |
| 代码状态 | git 记录 |

- 每个阶段结束、暂停、阻塞、获得或失去确认时，更新 state.yaml。
- 跨会话恢复以文件和 git 记录为准，不以对话记忆为准。

## 4. 阶段之间的交接
- 阶段之间通过文件交接，不依赖上一个阶段的对话内容。
- 阶段结束时，负责技能确认本阶段完成标准满足，写明产出文件，更新 state.yaml 的 phase 和 next。
- 下一个阶段开始时先读 state.yaml，确认上一阶段已完成；需要确认的阶段（写代码前）检查 approvals 中有用户确认，且确认后没有未重新确认的实质修改。
- 交给另一个会话、工具或人时，用 dev-handoff 写交接文档。

## 5. 失败与中断的恢复
| 情况 | 恢复方式 |
|---|---|
| 会话中断、上下文被压缩 | /dev-continue 读取状态，从第一个未完成任务继续；已完成任务不重做。有知识转储 context.md 时一并读取；有压缩前自动快照 context-auto.md 时可以参考 |
| 接续某个工具保存的上一次会话 | /dev-session 读取该会话生成接续简报，再按 /dev-continue 核对 |
| 上下文过长、交接、换工具前 | /dev-dump 写知识转储 |
| 验证失败 | 回到 dev-implement；是 bug 时进入 dev-debug |
| 审查发现严重问题 | 回到 dev-implement 修复，再重新验证 |
| 发现规格缺陷 | 回到 dev-spec 修正，并检查相关文件是否仍然一致；实质修改后重新确认 |
| 实现中暂停（任务不清、范围超出） | 在 state.yaml 记录暂停原因和位置，询问用户 |
| 同一问题修两次以上 | 升级级别，并按 .dev/system/rules/04 写复盘 |
| 合并冲突语义不明 | 停下，交协调者或用户决定 |

## 6. 完成判定
- 任务完成：满足 .dev/system/rules/03-implementation.md 的任务完成条件，复选框标为 x。
- 变更完成：dev-verify 的报告没有严重问题，且没有未验证的关键检查；按级别需要审查的，审查结论没有未处理的严重或重要问题。
- 归档完成：通过 .dev/system/checklists/archive-and-memory.md 的归档部分。
- 最终是否合并、发布、部署由用户决定。实现者或作者说“完成”只是汇报，不是判定。

## 7. 权限与安全边界
- 必须先问用户：合并、推送、强推、发布、部署、打标签；删除文件或分支；回滚线上；修改项目配置或说明文件；把原型并入正式代码。
- 不修改已有提交；不擅自推送；不强推；不删除从未提交的文件。
- 用户未要求的改动不做；发现顺带想改的地方，记下来告诉用户。
- 展示输出、写笔记或交接文档前遮盖敏感信息。
- 向外部系统（工单、PR 评论）回复前请用户确认内容。
- 子代理受各自角色的限制（.dev/system/agents/）：调研者不提交；实现者不推送、不合并，只在自己的任务工作区和任务分支上、并且本变更已同意本地检查点提交时，提交本任务的改动（.dev/system/rules/06-git-finish.md 第 3A 节）；审查者只读。

## 8. 日志与可观测性
- progress.md：任务进度、裁决、延后事项。复杂级必须，中等级应当。
- verification.md、review.md：验证和审查的证据与结论。规划阶段的审查报告是 review-requirements.md、review-design.md、review-plan.md。
- progress.md 的“经验候选”：出现可复用经验时记下的候选，提交或归档前由 dev-learn 汇总。
- 管理者、执行方式、上下文控制和场景说明见 .dev/system/harness/manager.md、.dev/system/harness/scenarios.md。
- state.yaml：当前阶段、跳过的步骤、参与的执行者。
- .dev/journal/：会话日志。复杂级必须，中等级应当。
- 用户要求跳过某项流程时，在 state.yaml 的 skipped 和汇报中说明。
- 汇报完成时给出：做了什么、验证命令和结果、跳过了什么、延后事项、需要用户决定的事。

## 9. v4 补充：可直接使用的注入文本和交接文件
- .dev/system/harness/session-start.md：会话开始（含清空、压缩之后）要注入的文字。
- .dev/system/harness/state-reminders.md：按 state.yaml 的阶段给出的每轮提醒，用于防止漏掉必需步骤。
- .dev/system/templates/context-manifest.md：规划阶段为执行者整理的上下文清单，放在 .dev/changes/<变更名>/context/<角色>.md。
- .dev/system/templates/task-brief.md：分派单个任务时的任务说明，全局约束照抄准确值。
- 执行者的完整报告写入 .dev/changes/<变更名>/reports/task-<编号>-report.md，返回给协调者的只是简短状态。

这些文件是体系定义。工具是否支持钩子或每轮注入，落地时再判断；不支持时由 dev-start、dev-status、dev-continue 读取状态后给出同样的信息。

## 10. system-v18 补充：对话入口、接续、技能迭代与只读页面
- 默认入口是用户直接描述要做的事，由 dev-router 判断场景。没有会话钩子的工具也一样，不要求先调用 /dev-start。命令分层见 .dev/system/commands/COMMANDS.md。
- 阶段接续以 state.yaml 的 phase 和 next 为准。每一步结束时管理者用平常话写出下一步做什么、要用户决定什么，命令名只作附注。
- 用户说“刷新规格”“同步规格”时，路由进入 dev-archive 的“只合并规格”。
- 用户说“改进这个技能”时，路由进入 dev-improve。它修改的是体系本体中的技能，经用户确认后才改，并按安装清单规则处理，升级不覆盖本地修改过的文件。
- 用户要求查看管理页面时，手动在前台运行 scripts/dashboard.py，启动只监听 127.0.0.1 的本机只读服务，把脚本打印的地址告诉用户。每次打开或刷新页面都重新读取 .dev/，页面开着时每 15 秒自动重新读取。看完后停止服务（Ctrl+C）。需要静态文件时加 --static，导出 .dev/.runtime/dashboard.html。页面只读，服务不修改项目文件，默认流程不依赖它（system-v21）。页面显示方式见 .dev/system/harness/manager.md 第 15 节（system-v22 起记忆按包和层分组，最近归档的变更展开目标和进度）。
