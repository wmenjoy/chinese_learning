# 命令清单

## 说明

- 命令是用户主动发起的入口。每个命令调用一个主技能；主技能在流程中可以再调用其他技能。
- 命令名写成 /dev-<动作>，只是体系内的标识。不同工具的命令写法不同（例如 /名字、/前缀:名字、$名字），落地时按目标工具改写。本文件不假定任何工具支持某种命令或安装方式。
- 用户不发命令、直接描述需求时，由 dev-router 识别场景并路由。
- 路径已写成安装后的实际位置（原文相对于本体系根目录）。

## 命令

| 命令 | 调用技能 | 什么时候用 | 用户触发 / 自动 |
|---|---|---|---|
| /dev-init | dev-init | 第一次在项目中使用本体系，或补齐、重新生成 .dev/ 标准文件；判断仓库形态，生成标准文件，检查入口可达性 | 用户 |
| /dev-extract | dev-extract | 从当前项目勾选并脱敏可复用资产，写入用户模板或打成可推送资产包 | 用户 |
| /dev-scaffold | dev-scaffold | 空仓库或需补齐工程骨架：探测→选栈→官方脚手架优先→验真→写回 .dev；与 /dev-init 分离 | 用户；init 发现空仓时提示 |
| /dev-start | dev-start | 开始一个会话，看看进行中的变更和上次做到哪 | 用户，或会话开始时（工具支持钩子时） |
| /dev-status | dev-status | 想知道某个变更进行到哪、还差什么 | 用户 |
| /dev-route | dev-router | 不确定该走哪条路径，或想让体系判断场景和级别 | 用户；没有命令时自动 |
| /dev-explore | dev-explore | 想法还不成形，想先讨论清楚 | 用户 |
| /dev-clarify | dev-clarify | 需求不清、有多种方案、需要讨论设计 | 用户；复杂级自动 |
| /dev-research | dev-research | 需要查资料、确认外部事实或了解代码库某一部分 | 用户；规划阶段按需 |
| /dev-prototype | dev-prototype | 某个设计问题只能做出来才知道 | 用户；澄清阶段按需 |
| /dev-spec | dev-spec | 为中等或复杂改动创建或修改规格和设计 | 用户；中等、复杂级自动 |
| /dev-plan | dev-plan | 规格写好后拆任务、定计划 | 用户；中等、复杂级自动 |
| /dev-implement | dev-implement | 开始或继续实现 | 用户确认后 |
| /dev-debug | dev-debug | 有 bug、测试失败、异常行为 | 用户；遇到问题时自动 |
| /dev-hotfix | dev-debug（紧急模式） | 线上紧急问题，需要先止血 | 用户 |
| /dev-verify | dev-verify | 检查是否真的完成、是否符合规格 | 用户；宣称完成前自动 |
| /dev-review | dev-review | 按阶段审查需求、设计、计划或代码改动（参数：需求、设计、计划、代码；不带参数时按当前阶段选择），或处理收到的审查意见 | 用户；复杂级自动 |
| /dev-archive | dev-archive | 中等或复杂变更完成，合并主规格并归档；也可批量归档或只合并规格 | 用户；收尾时自动 |
| /dev-learn | dev-learn | 记录这次得到的经验；提交或归档前汇总 progress.md 的经验候选、审查和排错记录 | 用户；收尾时自动判断 |
| /dev-finish | dev-finish | 提交、合并、开 PR、处理分支 | 用户 |
| /dev-continue | dev-continue | 接着上次没做完的变更 | 用户；会话开始发现进行中变更时建议 |
| /dev-handoff | dev-handoff | 把工作交给另一个会话、工具或同事 | 用户 |
| /dev-agents | 配置审查与裁定用的外部 agent 与模型（偶尔用） |
| /dev-session | dev-session | 接续上一次的 agent 会话，同一工具或其他工具 | 用户 |
| /dev-dump | dev-dump | 上下文过长或即将压缩、交接、结束会话、换工具之前，写知识转储 | 用户；上下文变长、交接、换工具前建议 |
| /dev-retro | dev-retro | 复盘一次工作，或同一个问题反复出现 | 用户 |
| /dev-dispatch | dev-dispatch | 多个执行者并行，或按角色分工 | 用户；复杂级按需 |
| /dev-triage | dev-triage | 处理新进来的需求、缺陷报告或 PR | 用户 |
| /dev-packs | dev-packs | 按 git 约定安装/更新/同步外部技能与模板资产包，或打包用户模板 | 用户 |
| /dev-issue | dev-issue | 可选：从本地自建 GitLab 领取并处理**一个**工单（标签状态机；绝不自动合并） | 用户（非日常主线） |
| /dev-refactor | dev-refactor | 重构、改进结构；不指定目标时先找改进机会（对应设计说明中的“代码库审查”） | 用户 |
| /dev-audit | dev-refactor（找改进机会模式） | 看看代码库哪里值得改进 | 用户 |
| /dev-deps | dev-deps | 升级依赖、运行环境或工具链 | 用户 |
| /dev-release | dev-release | 准备发布一个版本 | 用户 |
| /dev-docs | dev-docs | 编写或更新文档 | 用户 |
| /dev-import | dev-import | 项目里已有 OpenSpec、Trellis、Superpowers、Matt 技能、参考工具或旧版体系留下的文件，需要导入 .dev/ | 用户；初始化时发现已有工具文件则建议 |

共 31 个命令，调用 29 个技能（system-v17 时的数量；其后版本数量见文末）。/dev-hotfix 和 /dev-audit 分别是 dev-debug 和 dev-refactor 的模式入口，不另设技能。

## 命令文件

.dev/system/commands/ 下每个命令有一个文件，文件名是命令名，例如 .dev/system/commands/dev-spec.md。每个命令文件写明什么时候用、调用哪个技能、参数含义，并**完整包含所调用技能的正文**，这样加载命令后不必再去找技能文件。/dev-hotfix 和 /dev-audit 的命令文件另外写明以哪种模式执行。

这是体系定义。落地到具体工具时，按该工具的命令文件格式（frontmatter 字段、参数占位符、目录位置）改写；本文件不假定任何工具支持某种安装方式。不支持命令的工具直接用技能名调用，或交给 dev-router。

## 命令之间的关系

主线（中等、复杂级）：/dev-start → /dev-route → /dev-clarify → /dev-spec → /dev-plan → 用户确认 → /dev-implement → /dev-verify → /dev-review → /dev-archive → /dev-learn → /dev-finish。

支线：任何阶段出现 bug 转入 /dev-debug；上下文中断后用 /dev-continue 回到主线；要接续某个工具保存的上一次会话时用 /dev-session；上下文过长、交接或换工具前用 /dev-dump 写知识转储；需要交给别人时用 /dev-handoff；复杂需求可并行时用 /dev-dispatch。

安装技能、命令和入口引导段的方法见 INSTALL.md。

## system-v16：管理者、执行方式与接续

- 当前会话是管理者。每条命令结束时，管理者写出下一步由谁做、做什么；只有需要用户拍板的事才停下。
- 准备把一步交给角色时，按 .dev/system/harness/manager.md 确定执行方式。用户可以在命令后面指定执行方式：当前会话、子代理、多个代理、工作流。没有指定时，沿用 state.yaml 中记录的选择；没有记录时询问用户。轻量改动留在当前会话，不问。

## system-v17：审查深度、选择优先级、默认配置与沉默模式

- 执行方式（谁来做）和审查深度（几个独立审查者）分开决定。用户可以在命令后面指定其中之一或两者。
- 优先级：本次命令指定 > 本变更 state.yaml 已记录的选择 > 项目 .dev/config.yaml 的 execution 默认 > 都没有且这一步需要选择时问一次。
- 执行方式的选项按当时有没有其他可用的编码工具分成两套：没有时是当前会话、本工具的子代理（能起时）、另开同工具会话；有其他已安装、可非交互运行的编码工具时，再加外部工具审查。工作流仍按 v16 的条件列出。
- 设计审查和计划审查：中等用一个审查者；复杂级或涉及安全、迁移、跨模块、多种方案要选时用两个独立审查者。详见 .dev/system/harness/manager.md 第 3–6 节和 dev-review。
- 安全审查（system-v21）：在 /dev-review 各阶段加做，按 .dev/system/checklists/security-review.md，没有新命令。变更涉及安全、权限、支付时，需求、设计、计划、代码阶段都必须做安全检查；其他变更在代码阶段碰到信任边界、鉴权、密钥、外部输入或依赖时按需做。必须做而没有做，或仍有未解决的严重安全问题时，归档、收尾和发布准备不把它当作已经审查通过。
- 沉默模式默认关闭。需求和方案都经用户确认后，实现、验证、代码审查和范围内修复自动衔接；提交、推送、合并、归档等仍需用户确认。
- 不新增命令。
- 命令后面的其他文字仍是本次请求的内容，例如变更名或问题描述。
- 判断场景时读 .dev/system/harness/scenarios.md。

主线（中等、复杂级，v16）：/dev-start → /dev-route → /dev-clarify → /dev-spec → /dev-review（需求、设计）→ 有严重或重要问题则修订后再审 → /dev-plan → /dev-review plan → 用户确认 → /dev-implement → /dev-verify → /dev-review（代码）→ 修复并再验证 → /dev-archive → /dev-learn → /dev-finish。

## system-v18：对话入口与命令分层

- **默认入口是对话。** 用户直接描述要做的事，不需要先记住命令。没有指定命令时由 dev-router 判断场景和级别。没有安装会话钩子的工具也一样，不要求先调用 /dev-start。
- 原有 31 个命令全部保留，已安装的用法不失效。v18 只增加一个可选入口 /dev，并新增技能 dev-improve（没有对应命令）。现在共 32 个命令、30 个技能。

| 层 | 入口 | 给谁用 |
|---|---|---|
| 第一层 | 没有命令。直接说“做这个”“接着上次”“现在到哪了”“把规格同步到主规格” | 所有人，默认用法 |
| 第二层 | 可选入口 /dev，后面跟平常话。只在安装命令文件的工具中可用（Claude Code、OpenCode、Qoder、Pi）；Codex、Antigravity CLI、DeepSeek Harness 不安装命令文件，这一层不存在，第一层照常有效 | 习惯用斜杠命令的人 |
| 第三层 | 阶段命令：/dev-explore、/dev-clarify、/dev-spec、/dev-plan、/dev-implement、/dev-verify、/dev-review、/dev-debug、/dev-archive | 已经知道要跳到某一步的人 |
| 第四层 | 偶尔使用的维护命令：/dev-init、/dev-scaffold、/dev-extract、/dev-packs、/dev-issue、/dev-import、/dev-dump、/dev-session、/dev-handoff、/dev-dispatch、/dev-deps、/dev-release、/dev-docs、/dev-triage、/dev-retro、/dev-learn、/dev-finish、/dev-refactor、/dev-audit、/dev-hotfix、/dev-research、/dev-prototype、/dev-route、/dev-start、/dev-continue、/dev-status | 需要时查清单使用，不作为上手内容 |

- /dev-start、/dev-continue、/dev-status 仍然可用，但上手说明不把它们当作必须记住的入口。
- 汇报里出现命令名时，只作附注，前面先用平常话说明下一步。

## system-v19：并行实现与任务依赖

- 命令数量不变，仍是 32 个命令、30 个技能。没有新增或删除命令。
- /dev-dispatch 按 tasks.md 的依赖和涉及文件判断并行批次：可开始集合中，任务互不依赖、计划涉及文件不重叠、且各自能有基于集成分支的独立工作区和分支时可以并行实现；否则按顺序执行。规则见 .dev/system/skills/dev-dispatch/SKILL.md 第 2 步。

## system-v20：任务分支上的提交与清理时机

- 命令数量不变，仍是 32 个命令、30 个技能。没有新增或删除命令，也没有新增工作区技能。
- /dev-dispatch 补充：在自己任务工作区和任务分支上完成的任务，由实现者把本任务的改动作为本地检查点提交到这条任务分支，不推送、不合并；同一个变更第一次分派任务工作区之前，没有约定过时问用户一次；合并前管理者核对实际改动、提交和测试输出。任务工作区和任务分支在合入集成分支、合并后测试通过、这一批审查通过后清理。规则见 .dev/system/skills/dev-dispatch/SKILL.md 第 3、5、9 步和 .dev/system/rules/06-git-finish.md 第 3A、5 节。
- /dev-implement 补充：当前会话按顺序实现时不逐个任务提交，改动留到收尾按提交计划请用户确认。
- /dev-finish 补充：实现中做过的本地检查点提交在收尾的提交计划里一并列出，并说明不改写已有提交；尚未提交的改动仍按原有步骤请用户确认。

## system-v23：可选的多路独立产品研究、本机外部工具清单与争议项的交叉质证

- 多路独立产品研究是可选项，不是审查，不新增命令，仍用 /dev-research。放在探索之后、澄清之前：想法还没定、要做产品规划，或用户主动要求时提出，给出建议和理由，由用户选择。选了记入该变更 state.yaml 的 product_research，同一变更不再问；没选时保持原来的一次调研或澄清。
- 选了以后，管理者写一份共同的研究说明，两到三路按角度独立研究，互不读对方结论；全部完成后综合成需求草稿，交给澄清由用户确认。详见 dev-research 和 .dev/system/harness/manager.md 第 16 节。
- 本机外部编码工具清单 ~/.dev-system/external-agents.yaml 记录本机已安装、可非交互运行的编码工具的路径和调用方式。判断有没有其他可用的编码工具、调用外部工具时读这份清单，不每次查找。详见 .dev/system/harness/manager.md 第 5.5 节。
- 不新增命令，仍是 32 个命令、30 个技能。
- （历史）争议项交叉质证曾为 system-v23 做法；system-v24 起由**对抗审计**替代，见下文 system-v24 节与 .dev/system/harness/manager.md 第 17 节。


## system-v24：对抗审计、会话接力、双入口与配置

- `/dev-agents`：偶尔配置审查/裁定/蓝红裁判的工具与模型；同家族提醒。实现见 `scripts/external_agents.py`。
- 终端入口：`scripts/runner.py`（validate-handoff / next-prompt / status / run）与安装、扫描、配置类确定性操作。
- 会话入口：澄清、规格、计划、实现等仍只在对话里；需要判断与确认的事不复制成终端命令。
- 两边共用实现：安装与外部 agent 调用走同一套脚本。
- 规划确认后的会话拆分与自动接力见 .dev/system/harness/manager.md 第 18 节；模式路由见第 19 节。
- `.dev/specs/` 仍按能力分目录（OpenSpec 风格），不改为按技术层组织。


## system-v25：脚手架、工单、护栏与探索方法

- 新增 **/dev-scaffold**（技能 dev-scaffold）：与 /dev-init 严格分离；探测→选栈→官方/社区脚手架 CLI 优先→构建/测试验真→写回 `.dev/knowledge/` 与 `config.yaml`。
- 新增可选 **/dev-issue**（技能 dev-issue）：每次一个 issue；兼容官方 GitLab MCP（18.6+）与社区 `zereight/gitlab-mcp`，`glab` 可选兜底；标签状态机；绝不自动合并。
- 运行时护栏：`scripts/guard.py` + 八宿主薄适配；`install.py` 支持 `cursor`、`qoder-cn` 与可选 git hooks。
- `/dev-explore` 增加产品脑暴与需求排序可选方法；`/dev-init` 增加多仓 S0–S3 分支与证据强弱规则。
- 局部补强：`dev-learn` 经验落位表、`dev-debug` L1–L5、`dev-plan`/`dev-verify` E2E 清单、`dev-prototype` 先出演示计划。
- 命令数量：相对 system-v24（33 个命令文件、30 个技能）新增 `/dev-scaffold` 与 `/dev-issue`，现为 **35** 个命令文件、**32** 个技能（另有无命令的 `dev-improve`；路由经 `/dev-route` 调用 `dev-router`；`/dev-hotfix`、`/dev-audit` 仍为模式入口）。


## system-v26：资产包闭环与统一 invoke

- 新增 **/dev-extract**、**/dev-packs**；脚本 **scripts/packs.py**（add/list/update/sync/remove/init-pack/bundle）。
- `/dev-scaffold` 模板三层：项目内 → 用户级 → 已安装资产包。
- `external_agents.py invoke` / `show-invoke`；指南 `.dev/system/harness/cli-invoke.md`；对抗审计强制优先 invoke。
- 相对 system-v25（35 个命令文件、32 个技能）新增 2 个命令与 2 个技能，现为 **37** 个命令文件、**34** 个技能。
