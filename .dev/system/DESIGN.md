# 开发体系设计说明（system-v6，基于 system-v5）

> v4 的改动和与四套来源的对比见 COMPARISON.md。v4 的主要变化：技能正文自包含（附上适用的规则和清单原文）；commands/ 下每个命令一个文件，完整包含所调用技能的正文；新增 harness/session-start.md、harness/state-reminders.md、templates/context-manifest.md、templates/task-brief.md；扩充 agents/ 角色定义。下文中关于 system-v3 的描述，凡与 COMPARISON.md 冲突的，以 COMPARISON.md 为准。

本目录定义一套独立的开发体系：多个职责单一的技能、一组命令入口、共享的规则与清单、状态文件和多 Agent 角色。它是**体系定义**，不绑定任何具体工具。不同工具对“技能”“命令”“子代理”“钩子”的支持方式不同，落地时再把这里的定义映射到目标工具（见第 9 节）。

运行时不依赖 OpenSpec、Superpowers、Trellis、mattpocock/skills 是否安装。hard-v2 中补回的规范约束全部复制到本目录的 rules/、checklists/、templates/，并分配给对应技能（见 SOURCES.md）。

## 1. 对用户两个问题的回答

1. **hard-v2 确实不是那样的体系。** 它是一份规则文档加附属文件，只有一个技能入口，没有按职责拆开的多个技能，也没有命令入口。四套来源都有“操作面”：OpenSpec 有斜杠命令和一一对应的技能；Trellis 有会话命令、按阶段调用的技能和角色代理；mattpocock/skills 有一组可单独调用的技能和一个路由技能；Superpowers 主要靠技能自动触发和会话开始钩子。system-v3 把融合结果拆成 26 个技能和 28 个命令（其中一个命令是显式路由入口 /dev-route）。
2. **设计视角需要换。** 规则文档回答“怎么做才规范”，体系要回答“谁在什么时候发起什么动作、状态在哪里、谁来判定完成、多个执行者怎么配合”。本设计从日常开发动作、第一性目标、软件生命周期、场景、harness、多 Agent 协调六个角度重新组织。

## 2. 设计依据

### 2.1 日常开发专家视角：开发者每天会发起的动作

| 日常动作 | 对应命令 |
|---|---|
| 开始一天或一个会话，看看做到哪了 | /dev-start、/dev-status |
| 有个想法，先想想 | /dev-explore |
| 需求说不清，需要讨论 | /dev-clarify |
| 把讨论结果写成规格和计划 | /dev-spec、/dev-plan |
| 规格写好了，开始做 | /dev-implement |
| 出 bug 了 | /dev-debug |
| 做完了，检查一下 | /dev-verify、/dev-review |
| 收尾、归档、提交 | /dev-archive、/dev-finish |
| 明天或换个会话接着做 | /dev-continue |
| 交给别人或另一个工具 | /dev-handoff |
| 接续上一次的 agent 会话 | /dev-session |
| 上下文过长，先把对话中的内容存下来 | /dev-dump |
| 查资料 | /dev-research |
| 试一下某个方案 | /dev-prototype |
| 整理代码结构 | /dev-refactor |
| 线上出问题，先止血 | /dev-hotfix |
| 升级依赖 | /dev-deps |
| 准备发布 | /dev-release |
| 看看代码库哪里该改 | /dev-audit（进入 dev-refactor 的找改进机会模式） |
| 处理新进来的需求、缺陷或 PR | /dev-triage |
| 写文档 | /dev-docs |
| 不确定走哪条路径 | /dev-route |
| 复盘、沉淀经验 | /dev-retro、/dev-learn |
| 多个执行者并行 | /dev-dispatch |
| 初始化这套体系 | /dev-init |

### 2.2 第一性原理：体系要保证什么

| 目标 | 含义 | 由什么保证 |
|---|---|---|
| 需求被正确理解 | 做出来的是用户真正要的 | 澄清技能、确认门槛、规格审查清单 |
| 变更可追溯 | 每次改动能说清为什么、改了什么、谁确认的 | 变更目录、执行记录中的裁决、会话日志 |
| 实现正确 | 代码符合规格和项目约定 | 测试纪律、写代码前准备、审查 |
| 结果可验证 | 完成的说法有证据 | 验证铁律、验证报告 |
| 经验可复用 | 踩过的坑不再踩 | 经验库、术语表、架构决定记录、复盘 |
| 过程可控 | 风险高的地方有人把关，风险低的地方不浪费 | 场景路由、分级、权限边界、确认点 |

### 2.3 软件生命周期映射

| 生命周期阶段 | 主责技能 | 相关命令 |
|---|---|---|
| 想法 | dev-explore | /dev-explore |
| 需求澄清 | dev-clarify | /dev-clarify |
| 调研 | dev-research | /dev-research |
| 原型 | dev-prototype | /dev-prototype |
| 规格 | dev-spec | /dev-spec |
| 设计 | dev-spec（设计文档）、dev-refactor（结构调整） | /dev-spec、/dev-refactor |
| 计划与拆分 | dev-plan | /dev-plan |
| 实现与测试 | dev-implement | /dev-implement |
| 排错 | dev-debug | /dev-debug、/dev-hotfix |
| 验证 | dev-verify | /dev-verify |
| 审查 | dev-review | /dev-review |
| 合并与发布 | dev-finish、dev-release | /dev-finish、/dev-release |
| 运维反馈 | dev-debug、dev-triage | /dev-debug、/dev-triage |
| 复盘 | dev-retro | /dev-retro |
| 知识沉淀 | dev-learn | /dev-learn、/dev-archive |
| 跨会话 | dev-continue、dev-handoff、dev-session、dev-dump | /dev-continue、/dev-handoff、/dev-session、/dev-dump |
| 依赖升级 | dev-deps | /dev-deps |
| 文档 | dev-docs | /dev-docs |
| 多 Agent 协调 | dev-dispatch | /dev-dispatch |

## 3. 体系结构

~~~
system-v3/
├── DESIGN.md                 本说明
├── SOURCES.md                来源版本、操作面、约束到新结构的对照
├── commands/COMMANDS.md      命令清单：命令、调用的技能、使用时机、落地映射
├── skills/
│   ├── dev-router/           总入口与场景路由
│   ├── dev-init/             初始化目录与项目约定
│   ├── dev-start/            会话开始，恢复上下文
│   ├── dev-status/           查看变更状态和下一步
│   ├── dev-explore/          探索想法
│   ├── dev-clarify/          澄清需求
│   ├── dev-research/         调研
│   ├── dev-prototype/        原型
│   ├── dev-spec/             写或更新规格与设计
│   ├── dev-plan/             拆分任务与计划
│   ├── dev-implement/        实现与测试
│   ├── dev-debug/            排错与紧急修复
│   ├── dev-verify/           验证
│   ├── dev-review/           审查与处理审查意见
│   ├── dev-archive/          归档与合并主规格
│   ├── dev-learn/            经验写回
│   ├── dev-finish/           提交与分支收尾
│   ├── dev-continue/         跨会话继续
│   ├── dev-handoff/          交接
│   ├── dev-session/          接续 agent 会话
│   ├── dev-dump/             知识转储
│   ├── dev-retro/            复盘
│   ├── dev-dispatch/         多 Agent 协调
│   ├── dev-triage/           需求与缺陷分流
│   ├── dev-refactor/         重构与架构改进
│   ├── dev-deps/             依赖升级
│   ├── dev-release/          发布准备
│   └── dev-docs/             文档
├── agents/                   角色定义：规划、调研、实现、验证、审查、合并、架构
├── harness/HARNESS.md        发现与触发、上下文注入、状态、交接、恢复、完成判定、权限、日志
├── rules/                    共享规范源（来自 hard-v2，未删减；与技能正文的关系见第 11 节）；新增 08-levels.md 承接 hard-v2 SKILL.md 的分级与豁免
├── checklists/               共享清单（来自 hard-v2，未删减）
└── templates/                共享模板（来自 hard-v2），另加状态、交接、分流、发布模板
~~~

三层关系：
- **命令**是用户主动发起的入口，一个命令调用一个主技能。
- **技能**是一段职责单一的流程，可以调用其他技能，也可以按路径读取 rules/、checklists/、templates/。
- **规则、清单、模板**是共享的规范内容，只存一份，多个技能引用。

## 4. 技能清单

触发方式分两类：**用户触发**表示通常由用户通过命令或明确请求启动；**自动触发**表示在满足条件时由流程自动进入。任何自动触发都受场景路由约束，轻量级不会被拉进重流程。

| 技能 | 职责 | 触发方式 | 读取的规则 |
|---|---|---|---|
| dev-router | 识别场景和级别，选择路径，说明理由 | 用户没有指定命令时自动 | skills/dev-router 路由表、rules/08-levels.md、rules/00 |
| dev-init | 判断仓库形态，生成 .dev/ 标准结构和标准文件；已有其他工具文件时转入 dev-import | 用户触发 | rules/00、rules/07 |
| dev-start | 会话开始：读取状态、进行中的变更、项目约定 | 会话开始时自动，或用户触发 | rules/00、rules/03 §1 |
| dev-status | 报告某个变更进行到哪一步、还差什么 | 用户触发 | harness/HARNESS.md |
| dev-explore | 在形成变更前把想法想清楚 | 用户触发 | rules/01 |
| dev-clarify | 多轮澄清需求，统一术语 | 复杂级自动；用户触发 | rules/01 |
| dev-research | 针对一手来源调研，写带出处的笔记 | 用户触发或规划阶段按需 | rules/00 §2 |
| dev-prototype | 用完即弃的原型，回答一个设计问题 | 用户触发或澄清阶段按需 | rules/01 §5 |
| dev-spec | 创建或更新变更目录中的提案、增量规格、设计 | 中等、复杂级自动；用户触发 | rules/02 §1–4 |
| dev-plan | 把规格拆成任务和步骤，计划自查 | 中等、复杂级自动 | rules/02 §5–6 |
| dev-implement | 按任务实现，测试驱动，记录进度 | 用户确认后 | rules/03、rules/06 §1–2 |
| dev-debug | 系统排错；紧急修复模式 | 遇到 bug 自动；用户触发 | rules/04 |
| dev-verify | 运行检查，对照规格，出验证报告 | 完成前自动 | rules/05 §1–2 |
| dev-review | 按阶段审查：需求、设计、计划、代码；处理收到的审查意见 | 复杂级自动；用户触发 | rules/05 §3–4 |
| dev-archive | 合并主规格并归档变更 | 中等、复杂级收尾 | rules/07 §1 |
| dev-learn | 判断并写回经验 | 收尾自动；用户触发 | rules/07 §2、§4、§5 |
| dev-finish | 提交计划、分支收尾选项、清理 | 收尾 | rules/06 §3–4 |
| dev-continue | 跨会话恢复进行中的变更 | 用户触发；会话开始时发现进行中变更 | harness/HARNESS.md |
| dev-handoff | 写交接文档给另一个会话、工具或同事 | 用户触发 | rules/00 §2 |
| dev-session | 读取各工具保存的上一次会话，生成接续简报，并与 .dev/changes 状态核对 | 用户触发 | INSTALL.md 会话接续工具 |
| dev-dump | 把对话中尚未落到文件的内容写成知识转储，应对上下文过长或压缩 | 用户触发；上下文变长、交接、换工具前建议 | rules/00 §1 |
| dev-retro | 复盘本次工作，提出环境改进 | 用户触发 | rules/07 §6、rules/04 复盘 |
| dev-dispatch | 拆分、分派、隔离、汇总多个执行者的工作 | 复杂级按需；用户触发 | rules/03 §5、agents/ |
| dev-triage | 把外部需求、缺陷、PR 分流成可处理的变更 | 用户触发 | rules/00 |
| dev-refactor | 重构和架构改进，保持行为不变 | 用户触发 | rules/02 §5.1、rules/03 §2 |
| dev-deps | 依赖升级 | 用户触发 | rules/03、rules/05 |
| dev-release | 发布准备清单 | 用户触发 | rules/05、rules/06 |
| dev-docs | 编写或更新文档 | 用户触发 | rules/00 §2 |

## 5. 命令清单

完整说明见 commands/COMMANDS.md。命令名使用 /dev-<动作> 的形式，只是体系内的标识；落地时按目标工具的命令写法改写。

| 命令 | 调用技能 | 什么时候用 |
|---|---|---|
| /dev-init | dev-init | 第一次在项目中使用本体系 |
| /dev-start | dev-start | 开始一个会话 |
| /dev-status | dev-status | 想知道某个变更进行到哪 |
| /dev-explore | dev-explore | 想法还不成形 |
| /dev-clarify | dev-clarify | 需求不清或需要讨论方案 |
| /dev-research | dev-research | 需要查资料或确认外部事实 |
| /dev-prototype | dev-prototype | 某个设计问题只能做出来才知道 |
| /dev-spec | dev-spec | 为中等或复杂改动写或修改规格 |
| /dev-plan | dev-plan | 规格确认后拆任务 |
| /dev-implement | dev-implement | 开始或继续实现 |
| /dev-debug | dev-debug | 有 bug、测试失败、异常行为 |
| /dev-hotfix | dev-debug（紧急模式） | 线上紧急问题 |
| /dev-verify | dev-verify | 检查是否完成、是否符合规格 |
| /dev-review | dev-review | 按阶段审查需求、设计、计划或代码改动，或处理收到的审查意见 |
| /dev-archive | dev-archive | 变更完成，归档 |
| /dev-learn | dev-learn | 记录经验 |
| /dev-finish | dev-finish | 提交、合并、开 PR |
| /dev-continue | dev-continue | 接着上次的工作 |
| /dev-handoff | dev-handoff | 交给别人或其他工具 |
| /dev-session | dev-session | 接续上一次的 agent 会话 |
| /dev-dump | dev-dump | 写知识转储 |
| /dev-retro | dev-retro | 复盘 |
| /dev-dispatch | dev-dispatch | 多个执行者并行 |
| /dev-triage | dev-triage | 处理新进来的需求、缺陷或 PR |
| /dev-refactor | dev-refactor | 重构或改进结构 |
| /dev-deps | dev-deps | 升级依赖 |
| /dev-release | dev-release | 准备发布 |
| /dev-docs | dev-docs | 写文档 |

## 6. 场景路由

路由由 dev-router 负责。先判断场景，再判断级别（轻量、中等、复杂，标准见 rules/08-levels.md 第 1 节），然后选择路径。

| 场景 | 识别特征 | 级别 | 路径 |
|---|---|---|---|
| 小改动 | 文案、一行修复、明确的小调整 | 轻量 | 直接改 → dev-verify（只跑相关检查）→ 汇报。豁免规格、确认、审查、归档 |
| 功能改动 | 一个功能或有行为变化的修复，范围小 | 中等 | dev-spec → dev-review（需求、设计）→ dev-plan → dev-review（计划）→ 用户确认 → dev-implement → dev-verify → dev-review（代码，自查）→ dev-archive → dev-learn → dev-finish |
| 复杂需求 | 需求不清、跨模块、高风险、多方案 | 复杂 | dev-explore（可选）→ dev-clarify → dev-research / dev-prototype（按需）→ dev-spec → dev-review（需求、设计）→ dev-plan → dev-review（计划）→ 用户确认 → 独立工作区 → dev-implement 或 dev-dispatch → dev-verify → dev-review（代码）→ dev-archive → dev-learn → dev-finish |
| bug | 行为不符合预期 | 按影响定级；默认中等 | dev-debug → 按级别补规格（中等以上记录原因和修复）→ dev-implement（先写回归测试）→ dev-verify → 收尾；反复出现时 dev-retro |
| 重构 | 改结构，不改行为 | 中等或复杂 | dev-refactor → 先保证有覆盖行为的测试 → 小步修改，每步测试保持通过 → dev-verify → dev-review；大范围机械重构按三步法 |
| 紧急修复 | 线上故障，需要尽快恢复 | 按复杂级的质量要求，缩短流程 | dev-debug 紧急模式：先止血（回滚、关闭开关等可逆措施）→ 找根因 → 最小修复加回归测试 → dev-verify → 事后补规格、复盘和经验写回 |
| 探索 / 原型 | 只是想看看，或验证一个问题 | 不进入实现流程 | dev-explore 或 dev-prototype；结论写入笔记；要转成正式改动时重新路由并确认 |
| 跨会话继续 | 已有进行中的变更 | 沿用原级别 | dev-continue：读状态文件、执行记录和 git 记录，从未完成处继续 |
| 多人 / 多 Agent 并行 | 多个可独立的任务或执行者 | 复杂 | dev-dispatch：拆分、分配工作区和分支、分派、汇总、集成审查 |
| 需求之外的工作 | 依赖升级、发布准备、文档、分流 | 按风险定级 | 对应 dev-deps、dev-release、dev-docs、dev-triage |

升级条件沿用 hard-v2：需求有歧义或工作量明显变大、范围扩散、同一问题修两次以上、发现高风险影响。出现时停下告知用户并升级。

## 7. Harness 机制

详见 harness/HARNESS.md。要点：

1. **发现与触发**：每个技能的 description 写明何时使用。dev-router 是唯一默认自动进入的入口；其他技能由命令、路由或上游技能调用。这样避免多个技能同时抢流程。
2. **上下文注入**：每个阶段开始时，按固定顺序读取状态文件、变更文件、项目约定和经验库索引。注入的是文件路径和必要摘要，不把全部内容塞进上下文。
3. **状态存放**：每个变更目录下有 state.yaml，记录级别、场景、当前阶段、确认记录、分支和工作区、阻塞原因。进度细节在 progress.md。跨会话恢复以文件和 git 记录为准。
4. **阶段交接**：阶段之间通过文件交接，每个阶段结束时更新 state.yaml，写明产出文件和完成标准是否满足。
5. **失败恢复**：中断后用 /dev-continue 恢复；执行记录中已完成的任务不重做；验证失败回到实现或排错；规格缺陷回到规格阶段。
6. **完成判定**：任务完成看任务完成条件；变更完成看验证报告没有严重问题且没有未验证的关键检查；最终是否合并由用户决定。
7. **权限与安全边界**：不可逆或破坏性操作、涉及安全的操作、影响工作区以外的操作（合并、推送、发布）必须先问用户；不删除未提交文件；不强推；不擅自推送；展示输出前遮盖敏感信息。
8. **日志与可观测性**：执行记录记录任务进度、裁决和延后事项；验证报告和审查报告留档在变更目录；会话日志记录每次会话。

## 8. 多 Agent 协调

详见 agents/ 下的角色定义和 skills/dev-dispatch/SKILL.md。要点：

| 角色 | 职责 | 不得做 |
|---|---|---|
| 协调者（主会话） | 路由、拆分、分派、汇总、提交、与用户沟通 | 不跳过验证和审查 |
| 规划者 | 澄清、规格、设计、任务拆分 | 不写产品代码 |
| 调研者 | 查代码和一手资料，写笔记 | 不改源码，不提交 |
| 实现者 | 按一个任务实现并自检 | 不推送、不合并，不再分派；只在自己的任务工作区和任务分支上、本变更已同意本地检查点提交时，提交本任务的改动（system-v20） |
| 验证者 | 运行检查，对照规格出报告 | 不做设计层面的重写 |
| 审查者 | 按维度审查，只读 | 不改工作区，不再分派审查者 |
| 合并者 | 把各分支合并到集成支，处理冲突 | 不擅自解决语义冲突 |
| 架构评审者 | 在设计前评估边界、约定、迁移、影响范围 | 不实现 |

- **拆分与依赖**：任务是纵向切片，标明依赖；依赖都完成的任务构成“可开始集合”。
- **并行与隔离**（system-v19）：以任务图为准。可开始集合中，任务互不依赖、计划涉及文件不重叠、并且每个任务都能有基于集成分支的独立工作区和分支时，才并行实现。有依赖、计划文件重叠、只有当前会话可用、工具不能同时派出多个执行者，或是轻量改动时，按顺序执行。每个并行实现者使用独立工作区和分支，基于集成分支。并行的一批完成后，由合并者按依赖顺序合回集成分支，运行完整测试和构建，再审查。详见 DISCUSSION-v19.md。
- **交接物**：分派时给文件路径（变更目录、任务、约定、前序提交），不给整个会话历史。汇报时给改动摘要、测试命令和结果、偏离及理由。
- **冲突处理**：合并冲突中语义不明的，停下交协调者或用户决定。规格与实现冲突以规格为准并记录裁决。
- **完成判定**：实现者的“完成”只是汇报；验证者和审查者给出结论；协调者核对证据；用户决定合并。实现者和审查者必须分离，实现者自查不能代替审查。

## 9. 落地到具体工具

- 支持技能目录的工具：把 skills/ 下各目录放入该工具的技能目录，把 rules/、checklists/、templates/、agents/ 放在技能能按相对路径读取的位置，或在每个技能中改成实际路径。
- 支持自定义命令的工具：按 commands/COMMANDS.md 为每个命令建一个命令文件，内容是该命令的说明加上所调用技能的完整正文（v4）。
- 不支持命令的工具：直接用技能名调用，或让 dev-router 根据请求路由。
- 支持会话开始钩子的工具：可以在会话开始时运行 dev-start；不支持时由用户调用 /dev-start。
- 安装的通用步骤和各类工具的对应位置见 INSTALL.md。
- 支持子代理的工具：按 agents/ 定义角色；不支持时由主会话依次扮演各角色，并在报告中说明审查是作者自查。

本说明不假定任何工具一定支持上述某种机制。

## 10. 与四套来源的对应

| 本体系 | OpenSpec | Superpowers | Trellis | mattpocock/skills |
|---|---|---|---|---|
| dev-router | openspec（入口技能） | using-superpowers（不采用其“任何回复前先调用”） | trellis-start 的分类路由 | ask-matt |
| dev-explore | /opsx:explore | brainstorming 的探索部分 | — | wayfinder（大范围探索） |
| dev-clarify | /opsx:explore | brainstorming | trellis-brainstorm | grill-me、grill-with-docs、grilling |
| dev-spec | /opsx:propose、/opsx:new、/opsx:continue、/opsx:ff、/opsx:update | brainstorming 的设计文档 | 任务的 prd.md、design.md | to-spec |
| dev-plan | tasks.md | writing-plans | implement.md | to-tickets |
| dev-implement | /opsx:apply | test-driven-development、executing-plans、subagent-driven-development、using-git-worktrees | trellis-before-dev | implement、tdd |
| dev-debug | — | systematic-debugging | trellis-break-loop | diagnosing-bugs |
| dev-verify | /opsx:verify | verification-before-completion | trellis-check | — |
| dev-review | reviewing-changes 文档 | requesting-code-review、receiving-code-review | trellis-check | code-review |
| dev-archive | /opsx:archive、/opsx:sync、/opsx:bulk-archive | — | task archive | — |
| dev-learn | — | — | trellis-update-spec、trellis-spec-bootstrap | domain-modeling |
| dev-finish | — | finishing-a-development-branch | 工作流 3.4 提交 | pr |
| dev-continue / dev-start | — | — | trellis-continue、trellis-start、/trellis:finish-work 记录会话 | — |
| dev-handoff | — | — | trellis-session-insight | handoff |
| dev-dispatch | — | dispatching-parallel-agents、subagent-driven-development | channel 运行时、parallel 提示、角色代理 | implement-spec |
| dev-research | — | — | research 角色代理 | research |
| dev-prototype | — | brainstorming 的 spike | — | prototype |
| dev-refactor | — | — | — | improve-codebase-architecture、codebase-design |
| dev-retro | — | — | trellis-break-loop | retro |
| dev-triage | — | — | — | triage |
| dev-init | /opsx:onboard | — | trellis-spec-bootstrap | setup-matt-pocock-skills |

## 11. system-v5：技能正文的组织方式

### 11.1 依据
核对了四套公开项目的技能文件（提交见 SOURCES.md）：
- OpenSpec：13 个技能。流程技能按 Steps、Output、Artifact Creation Guidelines 组织，并在流程之后放一个本技能自己的 Guardrails 小节，重述这个技能的约束。11 个技能有 Guardrails（openspec-apply-change、openspec-archive-change、openspec-bulk-archive-change、openspec-continue-change、openspec-explore、openspec-ff-change、openspec-new-change、openspec-onboard、openspec-propose、openspec-sync-specs、openspec-update-change）。openspec-verify-change 用 Verification Heuristics；路由技能 openspec 是索引。命令由 src/core/command-generation/ 生成，与技能来自同一组模板（src/core/templates/workflows/），命令正文就是流程本身。
- Superpowers：15 个技能。约束写成技能内部的小节，例如 The Iron Law（test-driven-development、systematic-debugging、verification-before-completion）、Red Flags、Common Rationalizations、Forbidden Responses，或者直接写在步骤里。writing-skills 的 Self-Contained Skill 一节主张内容不多时全部写在技能内。没有命令目录。
- Trellis：trellis-* 技能把步骤和清单写在正文中（如 trellis-check 的 Step 1 到 Step 6）；trellis-brainstorm 开头是 Non-Negotiable Planning Contract 和 Non-Negotiable Evidence Rule，trellis-update-spec 开头是 Code-Spec First Rule (CRITICAL)。命令 start.md、continue.md、finish-work.md 本身是分步流程，细节指向 .trellis/workflow.md。
- mattpocock/skills：规则写在流程小节里（如 engineering/tdd 的 What a good test is、Anti-patterns、Rules of the loop）。没有命令文件。

四套都没有把一份共享规范文档整段附在技能末尾。共同做法是：技能正文本身就是可执行流程，约束写在相关步骤里，并常常配一个本技能自己的约束小节（放在开头或流程之后）。

### 11.2 v5 的做法
- 删除 v4 在每个技能末尾附加的“规范（本技能执行时适用）”原文块。
- 每个技能写成可独立执行的流程。约束写在它所约束的步骤旁边；跨步骤的约束写成该技能自己的小节，如“铁律”（dev-implement、dev-debug、dev-verify）、“不可放松的规则”（dev-router、dev-clarify），或放在流程之后的“约束”小节。核对清单直接写进技能。
- v4 在每个技能末尾附了 rules/00 第 2 节的通用约束。为了不丢失，v5 在每个技能末尾放一个“通用约束（所有级别，适用于本技能的全过程）”小节，列出这 7 条；这是该技能自己的约束小节，不是 rules 原文附录。
- 命令文件保留头部（用途、调用的技能、参数、模式），后面完整列出所调用技能的新正文，与 OpenSpec 命令正文即流程的做法一致。命令由技能生成，改技能后需要重新生成命令。
- 8 个角色文件 agents/ 去掉“下文附全文”的说法，通用约束作为角色自己的“通用约束”小节列出，内容不变。

### 11.3 rules/ 与技能正文的一致性
- rules/ 和 checklists/ 保留为规范源，供审阅、对照来源和修改时使用；执行时以技能正文和命令文件为准，技能不再要求去读 rules/。
- 技能正文按 rules/ 的条目改写，不删条目，也不把“必须”“不得”改成更弱的说法。
- 修改约束时，先改 rules/ 或 checklists/，再改受影响的技能，然后重新生成 commands/。检查办法：逐条比对 rules/ 中含“必须”“不得”“应当”的行是否在技能正文中有对应内容，并确认措辞没有变弱。
- harness/HARNESS.md 中仍有指向 rules/03、rules/04 的引用，只是说明依据，不影响执行。


## 12. system-v6：.dev/ 目录、经验自循环、生成与导入

### 12.1 目录
- 项目数据统一放在 .dev/ 下：README.md、config.yaml、changes/（含 archive/）、specs/、knowledge/（含 guides/、open-questions.md、out-of-scope/）、glossary/、decisions/、journal/，可选 wiki/。
- 一次变更由 .dev/changes/<变更名>/ 标识；变更元数据由 .change.yaml 改名为 change.yaml；状态在 state.yaml；计划是 tasks.md，复选框是任务，进度以 tasks.md 为准。
- 行为规格在 .dev/specs/，工程约定在 .dev/knowledge/。
- 单仓库、单仓库多包、多仓库和父子变更的规则写在 rules/00-general.md 第 4.1 至 4.4 节。

### 12.2 经验自循环
写在 rules/07-memory.md“经验自循环”，并落实到 dev-learn（五条门槛、待确认清单、去重冲突、确认、淘汰）、dev-implement 和 dev-review、dev-verify（发现过时）、dev-deps（升级后检查）、dev-retro（定期核对）、dev-triage（读 out-of-scope）、dev-dispatch（协调者汇总候选经验）。

### 12.3 生成与导入
- dev-init 扩展为初始化与标准文件生成，写明每种文件何时生成、生成后怎样检查、入口可达性检查。
- 新增 dev-import 和 /dev-import：导入其他工具留下的文件，先给用户看映射和冲突，再写入，导入后核对。
- 新增 INSTALL.md：安装技能、命令、入口引导段的通用步骤和工具映射，以及初始化流程。

### 12.4 渐进加载
harness/HARNESS.md 第 2 节改为“入口 → 索引 → 具体文件”三层读取，列出各时机读什么、不读什么。harness/session-start.md 和 dev-start 在会话开始时只读入口和必要索引。

### 12.5 保持不变
硬融合、规范约束、场景分级、多技能和命令、harness、多 Agent 的设计与 v5 相同。技能正文仍然自包含，约束写在步骤或本技能自己的小节中。

## v12 补充：会话接续与知识转储

- **dev-session / /dev-session**：接续各编码工具自己保存的会话。scripts/sessions.py 只读七个工具的本地会话存储，列出当前项目的近期会话，或把一个会话提取成已遮盖敏感信息的接续简报，并给出该工具已核实的恢复命令。同一工具继续且有恢复命令时优先用工具自己的恢复；换工具或无法恢复时用简报。两种情况都回到 dev-continue，以 state.yaml、progress.md、tasks.md 和 git 为准。简报默认写到操作系统临时目录。会话存储位置和恢复命令的核实情况见 INSTALL.md。
- **dev-dump / /dev-dump**：应对上下文过长。把对话中尚未落到文件的当前目标、已确认的决定及确认人、被否决的方案、未决问题、用户说过的约束、停下的位置和下一步，写入 .dev/changes/<变更名>/context.md；没有对应变更时写入 .dev/journal/ 下。已有文件中的内容只写路径引用。触发时机：用户要求、上下文变长、即将压缩、交接或结束会话、换工具之前。压缩之后或新会话中，session-start 引导读取 context.md，dev-continue 和 dev-session 也读取它；与文件、git 不一致时以文件、git 为准。
- 压缩前钩子：Claude Code、Codex、Qoder 有 PreCompact 钩子，Pi 扩展有 session_before_compact 事件，OpenCode v1 插件有 experimental.session.compacting；但这些时机都发生在压缩过程中，钩子不能让模型先写文件。Antigravity CLI 的钩子事件中没有压缩前事件；DeepSeek Harness 的钩子兼容层不支持 PreCompact。因此 v12 不接入压缩前钩子，由技能在上下文变长时提前转储，压缩之后由会话开始注入指向转储。

## v13 补充：压缩前自动快照与可复制的恢复命令

- 压缩前钩子不能让模型写文件，但能运行命令。v13 让能在压缩前运行命令或代码的工具，在压缩前调用 scripts/sessions.py snapshot，把当前会话只读提取成自动快照 context-auto.md，写入项目。接入的工具：Claude Code、Codex、Qoder（PreCompact 命令钩子，输入含 session_id 和 transcript_path）、Pi（扩展事件 session_before_compact）、OpenCode v2（插件钩子 compaction，事件含 sessionID）。Antigravity CLI 没有压缩前钩子事件，DeepSeek Harness 的钩子兼容层不支持 PreCompact，这两个保持提前转储。依据见 INSTALL.md 第 9 节。
- 自动快照与模型整理的 context.md 分开存放，文件开头标明是自动提取。位置：只有一个进行中的变更时在该变更目录；没有进行中的变更时按 dev-dump 的规则放在 .dev/journal/ 下；多个进行中的变更时放在 .dev/journal/context-auto.md 并在文件中说明，不猜测属于哪个变更。快照复用 sessions.py 的提取和遮盖，不改动各工具的会话存储。
- 压缩之后，session-start 引导同时指向 context.md 和存在的 context-auto.md；两者与文件、git 不一致时以文件、git 为准。
- 接续简报中“在同一工具中恢复”一行的会话 id 占位符换成实际会话 id。

## v14 补充：借鉴 Trellis 的辅助结构

用户希望借鉴 Trellis 的辅助结构，并让我们按已有经验决定取舍。v14 的取舍如下。

- **变更目录带日期。** 新建的进行中变更目录是 .dev/changes/<YYYY-MM-DD>-<变更名>/，日期是创建日期。用完整年份，与已有的归档目录名前缀一致，跨年也能按名称排序；Trellis 的 MM-DD 前缀跨年不能排序。归档时，目录名已以 YYYY-MM-DD- 开头就保持原名，不再叠加日期；以前的不带日期目录归档时照旧加上当天日期。以前创建的不带日期目录仍然有效，不自动改名。按名称找变更时，先按目录名精确匹配，再匹配去掉日期前缀后相同的名称。归档目录保持 .dev/changes/archive/<YYYY-MM-DD>-<变更名>/，不按年月再分子目录。导入其他工具的变更时保留来源目录名。
- **任务元数据。** 不另建 task.json。state.yaml 增加可选字段 priority、creator、assignee、created、completed、commit、pr。分支、基础分支、工作区仍只记在 workspace 中。
- **父子变更。** 原规则把父子关系写在 change.yaml。v14 改为以 state.yaml 为唯一权威位置：父变更写 children，子变更写 parent，值是对方的目录名。旧项目只在 change.yaml 里记过的，读取时仍承认。父变更负责整体需求，子变更可以独立规划、实现、检查和归档。父子关系不是依赖关系，先后顺序仍写在 tasks.md。不要求每个变更都有子变更，只支持一层。
- **当前变更记录。** 项目的 .dev/.runtime/current-change 记录当前变更的目录名；知道会话标识时，可以用 .dev/.runtime/sessions/<会话键> 为该会话单独记录，会话级记录优先。它是项目运行状态，始终在项目 .dev/ 中，用户级安装也不写用户主目录。记录缺失或失效（指向的目录不存在、已归档、状态为已完成或已归档）时，照旧列出进行中的变更。有多个进行中的变更时，压缩前自动快照用这个记录决定写入哪个变更目录；dev-dump、dev-continue、dev-status、dev-start 也使用它。项目本来就忽略本地运行状态时，建议把 .dev/.runtime/ 加入 .gitignore；脚本不修改 .gitignore。
- **管理脚本。** 新增 scripts/changes.py，只用 Python 3 标准库，只操作项目的 .dev/：list 列出变更，current 查看、设置、清除当前变更，new 按日期命名创建变更目录和 state.yaml，link 记录父子关系，archive 把变更目录移入归档目录（不合并规格），summary 给出简短上下文摘要，resolve 把名称解析成目录。脚本属于工具体系：项目级安装在 .dev/system/scripts/，用户级在 ~/.dev-system/scripts/。
- **不搬的部分。** Trellis 的 implement.jsonl、check.jsonl 对应本体系的 context/<角色>.md；workspace/<开发者>/journal 对应 .dev/journal/；.trellis/spec 对应 .dev/knowledge/ 和 .dev/specs/。这些不重复引入。

## v15 补充：v14 遗留问题、日期目录创建与流程衔接

- changes.py new 生成的 state.yaml 只写已知字段，不留模板占位文字。
- changes.py 改为按 templates/state.yaml 的结构解析和更新 state.yaml，保留注释和未知键，写回后核对；超出支持范围的写法停止并报告。
- 安装时给体系脚本加上可执行权限。
- changes.py 创建 .dev/.runtime/ 时，确保项目 .gitignore 忽略 .dev/.runtime/，只追加一行。
- 所有新建变更目录的技能和命令都要求用 changes.py new 创建带日期的目录；路径写法 .dev/changes/<变更名>/ 只表示已有的变更目录。
- 中等级路由补上 dev-plan；增量规格在变更目录文件表中的路径改为变更目录内的 specs/。

## v16 补充：阶段审查、接续、管理者、执行方式、场景说明与经验候选

v15 之后的讨论结论整理在 DISCUSSION-v16.md。v16 不新增命令，不另起流程。

- **阶段审查。** /dev-review 用参数区分阶段：需求、设计、计划、代码。不带参数时，还没开始实现就审规划文件，已有代码改动就审代码。检查项沿用 checklists/spec-review.md、dev-plan 的“整体审查与规划总结”和 checklists/code-review.md。报告分文件：review-requirements.md、review-design.md、review-plan.md、review.md。
- **接续断点。** 每一步结束时，管理者写出下一步由谁做、做什么，并更新 state.yaml 的 next。只有需要用户拍板的事才停下。每个技能末尾新增“结束后的下一步与执行方式”。主线：dev-spec → /dev-review 需求、设计 → 修订后再审 → dev-plan → /dev-review 计划 → 用户确认 → dev-implement → dev-verify → /dev-review 代码 → 修复并再验证 → dev-archive。
- **管理者。** 当前会话就是管理者，参考 agentic-project-management 的分工，但不要求用户新开管理者会话或转发消息。协调者角色扩为日常流程中的管理者。轻量改动留在当前会话；中等和复杂变更默认管理者只沟通和调度。见 harness/manager.md。
- **上下文长度。** 角色结论写回变更目录，交回管理者的只是短汇报。角色只拿文件路径和任务说明。管理者对话变长时先 dev-dump 再开新会话。多个代理的交接文件写进变更目录。
- **执行方式由用户选择。** 当前会话、子代理、多个代理、工作流，按当前工具实际能力列出。选择记在 state.yaml 的可选字段 execution。各工具能力见 harness/manager.md 第 3 节。
- **场景说明。** 新增 harness/scenarios.md，在路由之上说明每种场景先查什么、确认什么、何时结束、写到哪里、接到哪条命令。
- **TDD。** 不另加流程。多智能体工具只是执行环境。
- **经验候选。** 用户提出每个阶段结束时自动总结经验教训。v16 没有按原话做成每步必写：不新增记录文件，经验在出现时记下，写进 progress.md 的“经验候选”小节；阶段结束时管理者只判断有没有候选；提交或归档前由 dev-learn 统一按五条门槛写回。理由见 DISCUSSION-v16.md。

## v17 补充：审查深度、执行选择、默认配置、沉默模式与外部工具审查

v16 之后的讨论方案在 scheme-after-v16.html，结论和相对 v16 的改动整理在 DISCUSSION-v17.md。v17 不新增命令，不另起流程。

- **执行方式与审查深度分开。** 执行方式决定谁来做；审查深度决定一个还是两三个独立审查者。
- **方案审查深度。** 轻量不做。中等的设计和计划审查用一个审查者，不能独立时标明作者自查。复杂级或涉及安全、迁移、跨模块、多种方案要选时，两个独立审查者看同一份固定稿：一个看架构边界、影响范围和被否决的方案，一个看缺口、验收是否可测、风险和验证方式。只有第三种明显不同的角度才加第三个。报告分开存放，管理者合并。最多修订两轮，仍有分歧交给用户。代码审查不自动改成两三个代理。
- **选项分两套。** 没有其他可用编码工具时：当前会话、本工具子代理、另开同工具会话。有其他已安装且可非交互运行的编码工具时，再加外部工具审查。
- **选择优先级。** 本次命令指定 > 本变更已记录的选择 > 项目默认配置 > 询问一次。
- **默认配置。** 项目 .dev/config.yaml 的可选段 execution，由 dev-init 写入实际值；保守默认不把外部工具设为默认，沉默模式关闭。
- **沉默模式。** 默认关闭。需求和方案确认后自动衔接实现到代码审查；范围变化、超范围问题、不可降级的执行方式失效、两轮后仍有分歧、提交推送合并归档和影响团队约定的写回，仍停下问用户。
- **外部工具审查。** 当前工具自己支持调用其他 agent 时用它自己的方式；否则借鉴 oh-my-claudecode 的非交互调用做法。分工具判断见 harness/manager.md 第 3.4 节。

## v18 补充：对话入口、命令分层、目标与接续、身份、技能迭代与只读页面

v17 之后的讨论和相对 v17 的改动整理在 DISCUSSION-v18.md。v18 保留原有命令，只增加一个可选入口 /dev；新增技能 dev-improve 和脚本 dashboard.py。

- **默认入口**：用户直接描述要做的事，由路由判断场景。没有会话钩子的工具也一样。
- **命令分层**：第一层没有命令；第二层可选 /dev 加平常话；第三层阶段命令；第四层维护命令。
- **刷新规格**：用户说“刷新规格”“同步规格”时，路由进入 dev-archive 的“只合并规格”。
- **交互说明自查**：规格阶段写完交互说明后，按该场景要确认的内容自查，再随设计审查一起看。
- **目标与进度**：已确认的目标以提案为准；进度汇报对照目标。
- **接续**：以 state.yaml 的阶段和 next 为准，下一步用平常话说明。
- **身份**：同一条生命周期按身份调整说话内容和汇报重点，不拆成多套技能。
- **技能迭代**：dev-improve，经用户确认后修改体系技能并验证。
- **只读管理页面**：dashboard.py 生成静态页面，放在 .dev/.runtime/。（system-v21 起改为默认启动本机只读服务，静态导出保留为备用，见下文 v21 补充。）

## v19 补充：并行实现与任务依赖

v18 之后用户问任务执行是否考虑了并行和依赖。v18 融合时同时保留了两套相反的规定，v19 以任务图为准统一。讨论和改动整理在 DISCUSSION-v19.md。

- **判断依据**：tasks.md 中每个任务的依赖和涉及文件。dev-dispatch 据此建立依赖图，找出可开始集合，再判断哪些任务可以组成并行批次。
- **可以并行**：可开始集合中，任务互不依赖、计划涉及文件不重叠，并且每个任务都能有基于集成分支的独立工作区和分支。
- **按顺序执行**：有依赖、计划文件重叠、只有当前会话可用、工具不能同时派出多个执行者、轻量改动，或用户不同意分开的工作区。
- **执行方式**：用户已经选定的执行方式优先，不因为并行再问一次。优先级不变。
- **合并与审查**：并行的一批完成后，合并者按依赖顺序合回集成分支，运行完整测试和构建，再审查。语义不明的冲突仍交用户决定。
- **例外**：依赖图成环，或做的过程中发现文件实际重叠时，停掉这批并行，改回顺序执行。
- **保留**：互不相关的排查仍可并行。总则“一次一个任务”保留，补充说明“互相影响”指有依赖或会改同一批文件。

## v20 补充：任务分支上的提交与清理时机

v19 留下一个缺口：实现者被规定“不提交、不推送、不合并”，合并者却要合入各实现者分支，而分支只带已提交的改动。v20 按任务从分派到收尾的生命周期补齐提交和清理。讨论和改动整理在 DISCUSSION-v20.md。

- **隔离**：并行任务继续用已融合的独立工作区规则（来自 Superpowers using-git-worktrees）建立各自的工作区和任务分支，不另设工作区技能或命令。工作区只隔开目录，不避免合并冲突，所以并行仍要求互不依赖、计划涉及文件不重叠。
- **本地检查点提交**：在自己任务工作区和任务分支上完成的任务，由实现者把本任务的改动提交到这条任务分支。只提交本任务的文件，测试没通过不提交，不推送，不合并，不提交到集成分支或 main。
- **一次同意**：同一个变更第一次分派任务工作区之前，没有约定过时由管理者问一次，记入 state.yaml 的 approvals。不同意时不建任务工作区，按顺序在集成分支的工作区里实现，改动留到收尾。
- **核对与合并**：管理者合并前查看实际改动、任务分支上的提交和测试输出。合并由合并者执行，是否合入由管理者决定；按依赖顺序合入集成分支，合并后运行完整测试和构建。
- **当前会话按顺序实现**：不逐个任务提交，改动留到收尾，按原有提交计划请用户确认。
- **集成分支上的检查点**：创建任务分支前，集成分支工作区里已完成但未提交的改动先作为本地检查点提交到集成分支，否则新任务分支拿不到它们。
- **沉默模式**：收尾时的交付提交、推送、合并到基础分支或共享分支仍停下。已同意本地检查点提交后，任务分支和集成分支上的本地检查点提交、任务分支合入本变更集成分支可以继续。
- **清理时机**：任务分支合入集成分支、合并后测试通过、这一批审查通过后，移除任务工作区；确认任务分支已合入后删除。合并失败、测试失败或审查还要改时保留。变更的集成分支和它的工作区等到分支收尾，只在用户选择本地合并且测试通过时清理。有未提交文件时不删除，列出后由用户决定。归档不删除分支。

## v21 补充：安全审查与本机只读管理页面

v20 之后，用户问“现在流程有安全审核吗？”。回答是没有单独的安全审核，安全只散落在分级、规格和代码审查的一行里。随后给出方案：在现有 /dev-review 里补安全检查，涉及安全、权限、支付时必须做，不新增命令。用户回复“好，按你的方案来一版”。做 v21 期间，用户又补充“管理页一块做”，把之前讨论的本机只读管理页面服务一起放进 v21。讨论和改动整理在 DISCUSSION-v21.md。

- **安全审查**：在 /dev-review 的需求、设计、计划、代码阶段加做，按新增的 checklists/security-review.md。不新增命令，不新增技能，不改变阶段参数和报告文件。
- **必须做**：变更涉及安全、权限或支付，包括做到一半发现后升级。需求、设计阶段检查安全、权限、隐私约束是否写明、能否验证；计划阶段检查安全敏感的工作是否有验证任务；代码阶段按清单逐项检查鉴权和权限边界、输入校验与注入、密钥与凭据、依赖、敏感数据与日志，涉及支付时再查支付。安全问题仍算严重。
- **按需做**：其他变更在代码阶段碰到信任边界、鉴权、密钥、外部输入或依赖时，按清单检查相关部分。只改文案这类改动仍只看原有的一行安全检查。
- **分级**：涉及安全、权限、支付的改动仍不得定为轻量级。
- **收尾**：涉及安全、权限、支付的变更，必须做的安全审查没有做，或仍有未解决的严重安全问题时，归档、分支收尾和发布准备不把它当作已经审查通过。不涉及这些方面的变更不加这项检查。
- **管理页面**：用户要求查看时，dashboard.py 在前台启动只读服务，只监听 127.0.0.1。每次打开或刷新都重新读取 .dev/，页面开着时每 15 秒自动重新读取。默认端口被占用时改用空闲端口并打印地址；地址带项目标识，标识不符时返回 404。服务不写文件，看完可停止，不是常驻守护进程。--static 保留静态导出，仍只在用户要求时生成。不新增命令，不新增依赖。参考 OpenWolf 的只有三点：按需启动、只在本机访问、打开后自动刷新。

## v22 补充：管理页面的记忆与进度显示、术语表为空时补收领域术语

v21 之后，用户在 agentmemory 项目里打开管理页面的记忆页，觉得记忆显示不正常；随后发现任务快完成时页面上看不到进度和记忆的更新，又发现任务完成后术语表仍是空的。讨论和改动整理在 DISCUSSION-v22.md。

- **记忆显示**：经验库按目录分组，标出包和层；每个目录的 index.md 放在最前并默认展开；条目用文档标题和 index.md 中的说明标注，路径和文件更新时间作为附注。
- **会话日志**：.dev/journal/ 在记忆中单独成节，按开发者分组。页面只显示已有日志；最近完成或归档的变更没有在日志中出现时，页面提示这一点，不补写日志。
- **空的术语表和决定记录**：写“尚未记录”。术语表为空时，页面列出各变更 progress.md 中已有的术语表判断（如有），不新建判断记录。
- **最近归档的变更**：完成日期最新的已归档变更默认展开目标和进度；更早的归档仍折叠，--archived 可全部展开。
- **当前变更**：页面只按明确的当前变更记录标记。记录在归档时被清除后，不再把唯一一个未归档的变更（例如遗留的导入变更）标为当前变更。changes.py 的命令行判断不变。
- **术语表**：术语表为空或还没有术语、而已有规格或项目文档已经稳定使用本项目领域术语时，结束时的 dev-learn 判断必须列出并写入这些术语，不得因为本次变更没有新造词而让术语表继续为空。只收领域概念；冲突时仍按原有规则请用户决定。写回判断在 progress.md 记一行术语表判断。
- 保留 v21 的安全审查和按需启动的本机只读管理页面服务。不新增命令，不新增技能。

## v23 补充：可选的多路独立产品研究、本机外部编码工具清单与争议项的交叉质证

v22 之后，用户说明自己要的不是审查，而是独立研究产品、再综合产品需求。随后认可两点：多路独立研究由用户选择，不是必做；外部编码工具预先扫描并记在本机，不用每次查找。讨论和改动整理在 DISCUSSION-v23.md。

- **多路独立产品研究（可选）**：放在探索之后、澄清之前，不新增命令，由 dev-research 承担。只在想法还没定、要做产品规划或用户主动要求时提出，给出建议和理由。用户的选择记入该变更 state.yaml 的 product_research，同一变更不再问。没选时保持一路；沉默模式中事先没选时也用一路。
- **做法**：管理者写共同的研究说明 research/brief.md；两到三路按角度独立研究，写入 research/product-lanes/，写清出处，区分事实、推断和不确定，并写出需要的需求、不该做的事、只有用户能决定的问题；各路互不读对方结论。全部完成后管理者综合成 research/requirements-draft.md：有依据的需求保留，只有一路发现的标明来源；产品事实不一致时回到出处核实；要不要做、做成什么样不一致时列成选项交给用户。草稿交给澄清，由用户确认。
- **本机外部编码工具清单**：新增 scripts/external_agents.py（scan、list、refresh、check）。清单在 ~/.dev-system/external-agents.yaml，记录工具名、命令名、实际路径、非交互调用方式、扫描时间和体系版本，不记录登录状态、凭据或密钥。项目级安装时 ~/.dev-system/ 不存在，扫描时只为这个清单创建该目录。
- **重新扫描**：清单不存在、记下的路径已不在、调用失败、用户要求刷新、本体系安装或升级。安装脚本在安装或升级后自动刷新一次，不提问，失败不影响安装；dry-run 不扫描。
- **偏好与路径分开**：项目 .dev/config.yaml 只记偏好（工具名），路径只在本机清单里。
- **争议项的交叉质证与裁定**：用户随后要求把对抗交叉复审也纳入 v23。采用修订后的做法，不设固定的反对方或辩护方：保留盲审的独立第一遍；独立报告收齐后只有争议项进入交叉质证；能对照代码、测试或文档核实的先核实；不能核实的，每个争议项一次有依据的反驳就够；裁定由没有参与这项争议的一方写出，优先用另一个模型家族，外部工具按本机清单调用，没有时用独立上下文并写明不是跨模型家族的核对；保留未解决的异议，仍未解决的严重分歧交给用户。
- **交叉质证的范围**：复杂级变更的设计、计划审查；涉及安全、迁移或跨模块的设计、计划、规格（需求）审查。规格审查因此在涉及安全、迁移或跨模块时扩展进入这个环节，但不因此自动增加审查者人数。轻量和中等变更中不涉及这些方面的，保持现有审查深度。代码审查不自动进入。
- 审查深度、审查者人数和两轮修订上限不变。查找外部工具时改为读本机清单。
- 不新增命令，不新增技能，仍是 32 个命令、30 个技能。


## v24 补充：对抗审计、会话自动接力、模式路由与 discussion-spec 落地

- **对抗审计**：替代 v23 争议项交叉质证。完整版用于复杂/高风险方案审查；精简版用于高风险代码审查。蓝方默认独立架构视角，作者逐条应诉，独立裁判交付修订稿与台账。
- **精简蜂群**：仅用于开放式架构/产品/多路线调研，最多 2 轮，收口为共识底线 + 对立候选，交用户拍板。
- **会话拆分与接力**：澄清规划与执行管理可按级别拆分；交接包 + `scripts/runner.py`；对话宿主降级为一句启动语。配置见 `.dev/config.yaml` 的 `sessions`。
- **discussion-spec-after-v23**：`/dev-agents`、技能名引用、等待 180/300、双入口、危险预检、澄清门槛；`.dev/specs/` 布局不变。
- **局部补强**：交接校验、失败日志带入下一轮、单审异厂提醒、暂停一页简报。
