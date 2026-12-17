# 来源版本、操作面与约束对照（system-v3）

本体系吸收了下面四个项目中的做法和约束，全部用自己的话重写。运行时不读取这些项目。

| 项目 | 吸收时的提交 | 提交时间（北京时间） | 最近的版本标签 | 许可证 |
|---|---|---|---|---|
| Fission-AI/OpenSpec | 3a36996 | 2026-12-15 14:14 | v2.4.1 | MIT |
| obra/superpowers | 522986d | 2026-12-12 08:00 | v7.1.0 | MIT |
| mindfold-ai/Trellis | f089cb3 | 2026-09-29 20:35 | v0.6.17（另有预发布 v0.7.0-beta.4） | AGPL-3.0 |
| mattpocock/skills | 665a2d0 | 2026-12-15 00:37 | v1.3.2 | MIT |

状态说明：
- **保留**：约束原意保留。
- **合并**：与其他来源的同类约束合成一条。
- **调整**：因分级或冲突处理而改变了适用范围，表中写明。
- **不收**：有意不吸收，表中写明原因。

## OpenSpec

| 来源约束 | 规范所在文件 | 负责技能 | 状态 |
|---|---|---|---|
| 变更目录包含 proposal、specs、design、tasks | rules/02 §1、templates/change/ | dev-spec、dev-plan | 保留 |
| 变更名 kebab-case；重名时继续已有变更 | rules/00 §4 | 全部技能（通用） | 保留 |
| 提案包含为什么、改什么、能力、影响；破坏性变更标注 | rules/02 §2、templates/change/proposal.md | dev-spec、dev-plan | 保留 |
| 能力按持久行为命名，不按本次工作命名；避免兜底名称 | rules/02 §2 | dev-spec、dev-plan | 保留 |
| 能力路径 kebab-case，沿用已有组织方式 | rules/00 §4、rules/02 §3.2 | 全部技能（通用） | 保留 |
| 修改的能力使用已有准确路径，不新造近似名，不移动改名 | rules/02 §2、§3.2 | dev-spec、dev-plan | 保留 |
| 填提案前查看已有能力并完整阅读相关主规格 | rules/02 §2 | dev-spec、dev-plan | 保留 |
| 每个变更至少一个能力，或声明 skip_specs；不得编造要求 | rules/02 §2、templates/change/change-meta.yaml | dev-spec、dev-plan | 保留 |
| 提案简短，重在为什么，不写怎么做 | rules/02 §2 | dev-spec、dev-plan | 保留 |
| 规格写可观察行为、输入输出、错误、外部约束；不写类名、库、实现步骤 | rules/02 §3.1 | dev-spec、dev-plan | 保留 |
| 每个列出的能力一份增量规格；不重写已有文件 | rules/02 §3.2 | dev-spec、dev-plan | 保留 |
| 新增、修改、移除、改名四类增量；修改必须完整；移除必须写原因和迁移办法；改名用原名/新名 | rules/02 §3.3、templates/change/spec-delta.md | dev-spec、dev-plan | 保留（hard/ 漏了改名） |
| 要求用三级标题，场景必须用四级标题 | rules/02 §3.3 | dev-spec、dev-plan | 保留 |
| 每条要求至少一个场景；每个场景有触发和结果 | rules/02 §3.3 | dev-spec、dev-plan | 保留 |
| 新能力必须有用途一节（不少于 50 字符）；已有能力的增量不加用途 | rules/02 §3.3 | dev-spec、dev-plan | 保留 |
| 一条要求一件事；可观察；默认“必须” | rules/02 §3.4 | dev-spec、dev-plan | 保留 |
| 新增要求正文不超过 500 字符 | rules/02 §3.4 | dev-spec、dev-plan | 保留 |
| 修改要求复制整块，标题一致；不为缩短而改写 | rules/02 §3.4 | dev-spec、dev-plan | 保留 |
| 只增加关注点时用新增 | rules/02 §3.4 | dev-spec、dev-plan | 保留 |
| 场景要真正检验要求；覆盖边界和错误；标题说明情况 | rules/02 §3.5 | dev-spec、dev-plan | 保留 |
| 设计的适用条件 | rules/02 §4 | dev-spec、dev-plan | 调整：复杂级一律写设计 |
| 设计各节：背景、目标/非目标、决定、风险、迁移、未决问题 | rules/02 §4、templates/change/design.md | dev-spec、dev-plan | 保留 |
| 会影响规格、方案、任务的问题必须现在解决，问用户不猜 | rules/02 §4 | dev-spec、dev-plan | 保留 |
| 任务用复选框 - [ ] X.Y；只有 x 算完成 | rules/02 §5 | dev-plan、dev-refactor | 保留 |
| 任务按依赖排序，小到一次能完成 | rules/02 §5 | dev-plan、dev-refactor | 合并任务拆分 |
| 每个任务写验证方式；集成检查才单列验证任务 | rules/02 §5 | dev-plan、dev-refactor | 保留 |
| 每组任务带自己的测试和文档，不集中到最后 | rules/02 §5 | dev-plan、dev-refactor | 保留 |
| 写任务前解决设计中的未决问题 | rules/02 §5 | dev-plan、dev-refactor | 保留 |
| 归档步骤放“后续流程”，不计入进度 | rules/02 §5 | dev-plan、dev-refactor | 保留 |
| 任务清单是动态的 | rules/02 §5 | dev-plan、dev-refactor | 保留 |
| 实现时保持改动小而集中；完成后勾选并确认进度 | rules/03 §3 | dev-implement、dev-refactor、dev-deps | 保留 |
| 任务不清、设计问题、范围超出、出错时暂停询问 | rules/03 §3 | dev-implement、dev-refactor、dev-deps | 保留 |
| 验证三维度、三级问题、未验证不算通过、不声称可归档 | rules/05 §2、templates/verification-report.md | dev-verify、dev-release | 保留 |
| 移除要求要先找原文；改名要求检查行为仍在 | rules/05 §2 | dev-verify、dev-release | 保留 |
| 计划审查顺序、提案/规格/任务的红旗、两分钟清单 | checklists/spec-review.md | dev-spec、dev-plan | 保留 |
| 归档前检查文件和任务；未完成时请用户确认 | rules/07 §1 | dev-archive | 保留 |
| 归档名加日期前缀，不叠加日期；目标存在时先停下 | rules/07 §1 | dev-archive | 保留 |
| 合并规则、新主规格只能由新增创建、退役需声明、残留内容阻止退役 | rules/07 §1 | dev-archive | 保留 |
| 合并后核对，不一致不归档；主规格不留增量标题 | rules/07 §1 | dev-archive | 保留 |
| 文件随时可改，没有审批关口；代码与规格不一致时双向修正；何时修改、何时新建 | rules/02 §1、rules/00 §5 | dev-spec、dev-plan | 调整：中等、复杂级增加写代码前确认 |
| 一个变更一个意图，过大时拆分；繁简跟风险走 | rules/02 §6、rules/00 §1 | dev-spec、dev-plan | 保留 |
| 命令行、store、schema、多工具安装、JSON 错误码 | — | — | 不收：属于工具实现，硬融合不依赖命令行 |
| 项目自带 config.yaml 中针对该项目的规则（跨平台路径等） | — | — | 不收：是 OpenSpec 自己项目的规则，不是通用约束 |

## Superpowers

| 来源约束 | 规范所在文件 | 负责技能 | 状态 |
|---|---|---|---|
| 先判断请求是否已经说清；单文件小工具直接做 | rules/01 §1 | dev-clarify、dev-explore、dev-prototype | 保留 |
| 先读上下文再提问；不问已回答的问题 | rules/01 §1 | dev-clarify、dev-explore、dev-prototype | 合并 |
| 只问会改变结果的问题；一次一个；开放式问题在前 | rules/01 §2 | dev-clarify、dev-explore、dev-prototype | 合并 |
| 需要覆盖的方面（目标、非目标、反目标等） | rules/01 §3 | dev-clarify、dev-explore、dev-prototype | 保留 |
| 单独列出两三个方案、代价和推荐 | rules/01 §5 | dev-clarify、dev-explore、dev-prototype | 保留 |
| 实现方式由谁决定的判断；沿用已有技术 | rules/01 §5 | dev-clarify、dev-explore、dev-prototype | 保留 |
| 文字草图和可视化展示 | rules/01 §5 | dev-clarify、dev-explore、dev-prototype | 保留（简化） |
| 试验可以少测试，不走计划流程；保留试验成果需重新确认 | rules/01 §5、rules/00 §2 | dev-clarify、dev-explore、dev-prototype | 保留 |
| 复述理解，区分用户说的和自己补的 | rules/01 §4、rules/00 §2 | dev-clarify、dev-explore、dev-prototype | 保留 |
| 按大小决定设计详略；变大时升级 | rules/01 §8、rules/08-levels.md §1 | dev-clarify、dev-explore、dev-prototype | 合并分级 |
| 设计文档内容；实现者视角的预检查 | rules/01 §8 | dev-clarify、dev-explore、dev-prototype | 保留 |
| 批准前不得构建；两个例外 | rules/01 §8 | dev-clarify、dev-explore、dev-prototype | 调整：轻量级豁免 |
| 多个独立项目时分开处理 | rules/01 §8 | dev-clarify、dev-explore、dev-prototype | 保留 |
| 设计文档和计划的默认存放位置与按路径提交 | — | — | 不收：改用统一的变更目录，避免多处存规格 |
| 计划面向没看过代码的执行者；文件结构先行 | rules/02 §5.1 | dev-plan、dev-refactor | 部分保留：文件清单写入任务 |
| 任务粒度；步骤粒度；每步只允许一种合理解读 | rules/02 §5.1 | dev-plan、dev-refactor | 保留 |
| 计划头部：全局约束、容易漏掉的情况 | rules/02 §5.2 | dev-plan、dev-refactor | 保留 |
| 计划自查五项 | rules/02 §5.3 | dev-plan、dev-refactor | 保留 |
| 计划完成后请用户选择执行方式 | rules/08-levels.md §3 | dev-router 及各阶段技能 | 调整：改为确认规格和任务，执行方式按级别默认 |
| 没有失败测试不得写生产代码；先写的代码必须删除 | rules/03 §2.2 | dev-implement、dev-refactor、dev-deps | 保留 |
| 适用范围和例外（原型、生成代码、配置需询问） | rules/03 §2.1 | dev-implement、dev-refactor、dev-deps | 保留 |
| 红绿整理循环；确认红和确认绿必须做 | rules/03 §2.3 | dev-implement、dev-refactor、dev-deps | 保留 |
| 完整测试命令；任何失败都要点名 | rules/03 §2.3 | dev-implement、dev-refactor、dev-deps | 保留 |
| 好测试标准；写好测试的四条规则 | rules/03 §2.6 | dev-implement、dev-refactor、dev-deps | 合并 |
| 测试困难时的处理 | rules/03 §2.7 | dev-implement、dev-refactor、dev-deps | 保留 |
| 修 bug 必须先写测试 | rules/03 §2.8 | dev-implement、dev-refactor、dev-deps | 保留 |
| 排错铁律；四阶段；多组件取证；回溯数据流 | rules/04 | dev-debug（含紧急模式）、dev-retro | 保留 |
| 一次一个假设；最小验证 | rules/04 阶段 4 | dev-debug（含紧急模式）、dev-retro | 调整：疑难 bug 先列 3 到 5 个假设 |
| 三次修复失败后质疑设计并与用户讨论 | rules/04 阶段 5 | dev-debug（含紧急模式）、dev-retro | 保留 |
| 找不到根因时的处理 | rules/04 | dev-debug（含紧急模式）、dev-retro | 保留 |
| 排错红旗 | rules/04 | dev-debug（含紧急模式）、dev-retro | 保留 |
| 验证铁律和证据对照表 | rules/05 §1 | dev-verify、dev-release | 保留 |
| 审查者模板：检查项、分级、输出、只读、不再分派 | rules/05 §3、templates/review-report.md | dev-review | 合并 |
| 规格没写到的行为按合理使用者期待判断；未作判断清单 | rules/05 §3.4、§3.5 | dev-review | 保留 |
| 收到审查意见的步骤、禁止的回应、外部意见核实、处理顺序、异议 | rules/05 §4 | dev-review | 保留 |
| 工作区：先检测、征得同意、优先自带工具、核对起点、目录优先级、必须被忽略、基线测试 | rules/06 §1 | dev-implement、dev-dispatch | 调整：复杂级必须，中等级按条件 |
| 不在 main 上直接开发 | rules/06 §2 | dev-implement、dev-dispatch | 保留 |
| 执行记录、裁决格式、恢复时不重做 | rules/03 §4、templates/change/progress.md | dev-implement、dev-refactor、dev-deps | 保留 |
| 四种必须停下的情况；连续执行不打断 | rules/03 §3 | dev-implement、dev-refactor、dev-deps | 保留 |
| 任务完成条件 | rules/03 §4 | dev-implement、dev-refactor、dev-deps | 保留 |
| 最终审查只修一轮；次要问题延后 | rules/05 §3.6 | dev-review | 保留 |
| 分派执行者的上下文、不得嵌套、实现者不得并行 | rules/03 §5 | dev-dispatch | 保留 |
| 逐任务审查不得跳过；审查范围起点；不得预先左右审查 | rules/03 §5 | dev-dispatch | 保留 |
| 并行排查的适用与不适用 | rules/03 §5 | dev-dispatch | 保留 |
| 分支收尾顺序；完整测试；确认基础分支 | rules/06 §4 | dev-finish | 保留 |
| 选项菜单；不得主动提议丢弃；丢弃需输入 discard | rules/06 §4 | dev-finish | 保留 |
| 合并后测试失败则停止；PR 后保留工作区；不强推 | rules/06 §4 | dev-finish | 保留 |
| 从未提交的文件不得删除；询问用户；无回答则保留 | rules/06 §4 | dev-finish | 保留 |
| 每次对话开始都要先调用技能 | — | — | 不收：会抢占本流程 |
| 编写技能、诊断 Superpowers 本身、各平台工具对照 | — | — | 不收：与开发流程无关或与特定工具绑定 |
| 排错辅助文档（回溯、多层防御、按条件等待） | rules/04 阶段 2 | dev-debug（含紧急模式）、dev-retro | 部分保留：回溯数据流的要点 |

## Trellis

| 来源约束 | 规范所在文件 | 负责技能 | 状态 |
|---|---|---|---|
| 五条核心原则 | rules/00 §1 | 全部技能（通用） | 保留 |
| 经验库按包和层组织，index.md 是入口，含开发前检查和质量检查 | rules/00 §4、rules/03 §1 | 全部技能（通用） | 保留 |
| 思考清单目录 | rules/03 §1、rules/07 §2 | dev-implement、dev-refactor、dev-deps | 保留 |
| 经验库填写要求：实际约定、例子、禁止写法、常见错误 | rules/07 §2 | dev-learn、dev-clarify、dev-init | 保留 |
| 修改前先搜索；新建工具函数前先搜索 | rules/03 §1 | dev-implement、dev-refactor、dev-deps | 保留 |
| 跨层、复用的思考触发条件 | checklists/before-dev.md、rules/03 §1 | dev-implement | 部分保留 |
| 任务目录内容、父子任务、任务状态 | templates/change/progress.md、rules/02 §5.1 | dev-implement、dev-continue | 调整：状态由变更目录和执行记录承担，不另建任务目录，避免两处存任务 |
| 请求分级：小任务可不建任务 | rules/08-levels.md §1、§4 | dev-router 及各阶段技能 | 合并分级 |
| 轻量任务可只写需求；复杂任务必须有设计和执行计划 | rules/08-levels.md §4、rules/02 §4 | dev-router 及各阶段技能 | 合并 |
| 创建任务需同意；同意建任务不等于同意实现 | rules/01 §8 | dev-clarify、dev-explore、dev-prototype | 合并确认门槛 |
| 代码能回答的不问用户；只问用户才知道的事 | rules/00 §2、rules/01 | 全部技能（通用） | 合并 |
| 一次一个问题，附决定、原因、建议、代价 | rules/01 §2 | dev-clarify、dev-explore、dev-prototype | 合并 |
| 建议不等于决定 | rules/01 §2 | dev-clarify、dev-explore、dev-prototype | 保留 |
| 回到问题本身的分析五步 | rules/01 §6 | dev-clarify、dev-explore、dev-prototype | 保留 |
| 需求收敛条件；最终规划总结内容 | checklists/spec-review.md、rules/08-levels.md §3 | dev-spec、dev-plan | 合并 |
| 需求文档整理：合并不重复、保留决定和对应关系 | rules/00 §2 | 全部技能（通用） | 部分保留：单一权威位置 |
| 需求、设计、执行计划各自写什么 | rules/02 | dev-spec、dev-plan | 合并进提案、设计、任务清单 |
| 规划总结之后的明确同意才能实现；实质修改后重新确认 | rules/01 §8 | dev-clarify、dev-explore、dev-prototype | 保留 |
| 写代码前读任务文件、索引、具体约定、共享清单 | rules/03 §1、checklists/before-dev.md | dev-implement、dev-refactor、dev-deps | 保留 |
| 非小改动写改动边界五项；范围变大先说明 | rules/03 §1 | dev-implement、dev-refactor、dev-deps | 保留 |
| 检查：识别改动、读文件和约定、运行项目检查 | rules/05 §2、checklists/verification.md | dev-verify、dev-release | 合并 |
| 检查：代码质量、测试覆盖、经验库是否需要更新 | checklists/code-review.md、rules/07 §2 | dev-review | 合并 |
| 范围纪律五项 | rules/00 §2、rules/05 §3.3 | 全部技能（通用） | 保留 |
| 跨层检查 | rules/05 §3.3 | dev-review | 保留 |
| 机械问题直接修；设计判断交用户；不扩大范围 | rules/05 §3.6 | dev-review | 保留 |
| 最后一次检查必须覆盖全部范围 | rules/05 §2 | dev-verify、dev-release | 部分保留：验证针对整个变更 |
| 回退：需求缺陷回到规划 | rules/02 §1 | dev-spec、dev-plan | 合并 |
| 写回触发情形；放经验库还是思考清单 | rules/07 §2 | dev-learn、dev-clarify、dev-init | 保留 |
| 接口和基础设施类改动的七部分 | rules/07 §2、templates/knowledge/spec-entry.md | dev-learn、dev-clarify、dev-init | 保留 |
| 写回质量检查 | rules/07 §2 | dev-learn、dev-clarify、dev-init | 保留 |
| 提交：学习风格、区分自己改的文件、一次确认、不 amend、不推送、拒绝后不再提方案 | rules/06 §3 | dev-finish | 保留 |
| 经验库更新与代码同批提交；工作提交先于记录提交 | rules/06 §3 | dev-finish | 保留 |
| 结束时检查未提交文件，区分本任务与并行工作 | rules/07 §3 | dev-finish、dev-start | 部分保留 |
| 会话日志格式、每文件 2000 行 | rules/07 §3、templates/knowledge/journal-entry.md | dev-finish、dev-start | 保留 |
| 反复修不好的复盘 | rules/04 | dev-debug（含紧急模式）、dev-retro | 保留 |
| 核实自动审查结果、常见误报 | rules/05 §3.7 | dev-review | 保留 |
| 面向各平台的钩子、子代理定义、多代理频道、命令行脚本 | — | — | 不收：与特定工具和平台绑定 |
| 经验库模板中针对 Trellis 自身代码的规范 | — | — | 不收：是 Trellis 项目自身的约定，只吸收组织结构 |

## mattpocock/skills

| 来源约束 | 规范所在文件 | 负责技能 | 状态 |
|---|---|---|---|
| 决定树、按轮次提问、问题编号并给建议、“是”即接受建议 | rules/01 §2、§4 | dev-clarify、dev-explore、dev-prototype | 调整：默认一次一个问题 |
| 查事实是自己的事 | rules/00 §2 | 全部技能（通用） | 合并 |
| 前沿为空且用户确认理解一致才结束，之前不得行动 | rules/01 §4 | dev-clarify、dev-explore、dev-prototype | 保留 |
| 规格写法：问题、方案、用户故事、实现决定、测试决定、范围外 | rules/02 | dev-spec、dev-plan | 合并进提案和设计；不另建规格文件 |
| 规格和工单避免文件路径和代码片段；原型片段例外 | rules/00 §5 | 全部技能（通用） | 调整 |
| 先定测试切入点；优先已有的、更高的切入点；与用户确认 | rules/02 §4、rules/03 §2.5 | dev-spec、dev-plan | 调整：按级别 |
| 纵向切片、依赖关系、请用户确认拆分 | rules/02 §5.1 | dev-plan、dev-refactor | 保留 |
| 大范围重构分三步 | rules/02 §5.1 | dev-plan、dev-refactor | 保留 |
| 先做小重构让改动变容易 | rules/02 §5.1 | dev-plan、dev-refactor | 保留 |
| 工单发布到工单系统 | — | — | 不收：任务清单承担拆分结果，避免第三处存任务 |
| 测试放在切入点；只测已确认的切入点 | rules/03 §2.5 | dev-implement、dev-refactor、dev-deps | 调整：按级别 |
| 三种测试反模式 | rules/03 §2.6 | dev-implement、dev-refactor、dev-deps | 合并 |
| 纵向切片，不横向一次写完所有测试 | rules/03 §2.4 | dev-implement、dev-refactor、dev-deps | 保留 |
| 先红后绿；一次一个切片 | rules/03 §2.3、§2.4 | dev-implement、dev-refactor、dev-deps | 合并 |
| 整理属于审查阶段 | rules/00 §5 | 全部技能（通用） | 调整：通过后可整理，审查再检查 |
| 实现时定期类型检查、运行单个测试、最后跑完整测试 | rules/03 §2.3 | dev-implement、dev-refactor、dev-deps | 合并 |
| 排错前遮盖敏感信息 | rules/00 §2 | 全部技能（通用） | 保留 |
| 先建立复现方式的十种办法；收紧；偶发问题；无法建立时停下 | rules/04 阶段 1 | dev-debug（含紧急模式）、dev-retro | 合并 |
| 复现并缩小 | rules/04 阶段 2 | dev-debug（含紧急模式）、dev-retro | 合并 |
| 3 到 5 个可证伪假设，先给用户看 | rules/04 阶段 4 | dev-debug（含紧急模式）、dev-retro | 调整：用于疑难 bug |
| 检查手段对应该假设；调试器优先；日志加前缀；性能先测量 | rules/04 阶段 4 | dev-debug（含紧急模式）、dev-retro | 保留 |
| 回归测试需要合适的切入点；没有时记录 | rules/04 阶段 5 | dev-debug（含紧急模式）、dev-retro | 保留 |
| 清理清单；提交说明写根因 | rules/04 阶段 6 | dev-debug（含紧急模式）、dev-retro | 保留 |
| 术语冲突要指出；模糊词要澄清；用场景检验；对照代码；当场更新 | rules/01 §7 | dev-clarify、dev-explore、dev-prototype | 保留 |
| 术语表格式规则；多上下文地图 | rules/07 §4、templates/knowledge/glossary.md | dev-learn、dev-clarify、dev-init | 保留 |
| 架构决定记录的三条标准、格式、编号、变更处理 | rules/07 §5、templates/knowledge/adr.md | dev-learn、dev-clarify、dev-init | 保留 |
| 深层模块的设计原则：接口小、删除测试、接口即测试面、两个适配器才算真切入点、可测试性三条 | rules/02 §4、rules/05 §3.3 | dev-spec、dev-plan | 部分保留：切入点和测试面的原则并入设计和审查 |
| 审查两个维度分开报告；坏味道清单；项目约定优先 | rules/05 §3.3 | dev-review | 合并为三个维度 |
| 审查的固定比较点；未跟踪文件也要看 | rules/05 §3.2 | dev-review | 部分保留 |
| 复盘工作环境的各类改进 | rules/07 §6 | dev-retro | 保留 |
| 交接文档写法 | skills/dev-handoff、templates/handoff.md | dev-handoff | 保留（system-v3 新增技能） |
| PR 描述写法 | rules/06 §4 | dev-finish | 部分保留：延后事项写入 PR |
| 工单分流 | skills/dev-triage、templates/triage.md | dev-triage | 保留（system-v3 新增技能） |
| 路由（ask-matt） | skills/dev-router | dev-router | 合并：作为路由思路 |
| 问卷 | templates/questionnaire.md，由 dev-triage 按需使用 | dev-triage | 部分保留 |
| 教学、向导、写作类技能 | — | — | 不收：不属于开发流程 |

## 四套来源的操作面

以下名称来自各仓库在上表提交时的文件，按原名列出。

### OpenSpec
- 斜杠命令（docs/commands.md）：默认 core 配置为 /opsx:propose、/opsx:explore、/opsx:apply、/opsx:update、/opsx:sync、/opsx:archive；扩展配置另有 /opsx:new、/opsx:continue、/opsx:ff、/opsx:verify、/opsx:bulk-archive、/opsx:onboard。不同工具的写法有 /opsx:propose、/opsx-propose、/openspec-propose、/skill:openspec-propose、$openspec-propose。旧版命令：/openspec:proposal、/openspec:apply、/openspec:archive。
- 技能（skills/）：openspec、openspec-propose、openspec-explore、openspec-apply-change、openspec-update-change、openspec-sync-specs、openspec-archive-change、openspec-new-change、openspec-continue-change、openspec-ff-change、openspec-verify-change、openspec-bulk-archive-change、openspec-onboard。
- 对应关系：每个 /opsx:<动作> 命令对应一个 openspec-<动作>-change 或同名技能；命令只是技能的入口。
- 命令行：openspec init、list、show、validate、archive、status、view、config、schema、store、doctor、update 等。
- 生命周期：explore 在想法阶段；propose/new/continue/ff/update 在规格和计划阶段；apply 在实现阶段；verify 在验证阶段；sync/archive/bulk-archive 在归档阶段。没有专门的排错、审查、发布技能；审查见 docs/reviewing-changes.md。

### Superpowers
- 技能（skills/）：using-superpowers、brainstorming、writing-plans、executing-plans、subagent-driven-development、dispatching-parallel-agents、test-driven-development、systematic-debugging、verification-before-completion、requesting-code-review、receiving-code-review、using-git-worktrees、finishing-a-development-branch、writing-skills、diagnosing-superpowers。
- 没有命令目录。仓库提供 SessionStart 钩子（hooks/），会话开始时注入 using-superpowers，由它要求在回复前检查是否有适用技能。
- 对应关系：技能之间按流程互相衔接，例如 brainstorming 之后是 writing-plans，再是 executing-plans 或 subagent-driven-development；实现中使用 test-driven-development；完成前使用 verification-before-completion 和 requesting-code-review；最后 finishing-a-development-branch。
- 生命周期：澄清和设计（brainstorming）、计划（writing-plans）、实现（executing-plans、subagent-driven-development、test-driven-development、using-git-worktrees）、排错（systematic-debugging）、验证（verification-before-completion）、审查（requesting-code-review、receiving-code-review）、分支收尾（finishing-a-development-branch）、并行（dispatching-parallel-agents）。

### Trellis
- 会话命令：通用模板中有 start、continue、finish-work（packages/cli/src/templates/common/commands/）；不同平台放置位置不同，README_CN 中写作 /trellis:finish-work。仓库自身的 .claude/commands/trellis/ 另有 continue、finish-work、create-manifest、improve-ut、publish-skill。
- 技能：trellis-before-dev、trellis-brainstorm、trellis-break-loop、trellis-check、trellis-update-spec；部分平台另有 trellis-start；附带 trellis-channel、trellis-meta、trellis-session-insight、trellis-spec-bootstrap。
- Copilot 提示（.prompt.md）：start、before-dev、brainstorm、break-loop、check、check-cross-layer、update-spec、finish-work、parallel、record-session、onboard、integrate-skill、create-command。
- 角色代理（.trellis/agents/）：architect、check、implement、plan、research。
- 命令行：trellis init、update、upgrade、uninstall、mem、channel、workflow、platforms、ablate 等。
- 钩子：多个平台有 session-start 钩子，注入工作流和上下文。
- 生命周期：start 进入会话并分类；brainstorm 在需求阶段；before-dev 在实现前；check、check-cross-layer 在验证和审查；update-spec、break-loop 在经验沉淀和复盘；finish-work、record-session 记录会话；continue 跨会话继续。角色代理承担规划（plan）、调研（research）、实现（implement）、检查（check）、架构（architect）。

### mattpocock/skills
- 没有命令文件，通过技能名调用。
- 用户调用（标记 disable-model-invocation）：ask-matt、grill-me、grill-with-docs、to-spec、to-tickets、implement、implement-spec、improve-codebase-architecture、retro、triage、wayfinder、handoff、setup-matt-pocock-skills、to-questionnaire 等。
- 模型可调用：grilling、tdd、diagnosing-bugs、code-review、domain-modeling、codebase-design、prototype、research、pr、wizard 等。
- 对应关系：ask-matt 是路由，告诉用户该用哪个技能；to-spec 之后 to-tickets，再 implement；implement-spec 按工单分派实现子代理，在集成分支上合并，再做 code-review。
- 生命周期：分流（triage）、探索（wayfinder）、澄清（grill-me、grill-with-docs、grilling）、规格（to-spec）、拆分（to-tickets）、实现（implement、tdd）、排错（diagnosing-bugs）、审查（code-review）、架构改进（improve-codebase-architecture、codebase-design）、原型（prototype）、调研（research）、PR（pr）、复盘（retro）、交接（handoff）、领域建模（domain-modeling）。

## 许可证提示
Trellis 为 AGPL-3.0，其余为 MIT。本版本用自己的话重写，没有整段复制原文，但部分清单和结构与来源相近。若要分享或放入团队仓库，建议请懂许可证的人确认。这里不构成法律结论。

## 上游跟进
1. 建议每季度检查一次，或在某个项目发布大版本时检查。
2. 对比上表提交之后技能正文、模板、schema 和工作流文档的变化。
3. 只吸收改变约束或解决实际问题的变化，继续用自己的话改写，并更新本对照表。

## 跟进记录
- 2026-12-15：建立 hard-v2。
- 2026-12-15：system-v3 沿用 hard-v2 的全部约束条目，增加“负责技能”列；交接文档、分流、路由、问卷由新增技能承接；新增 rules/08-levels.md 承接 hard-v2/SKILL.md 的分级与豁免。

## system-v4 说明
- 2026-12-15：system-v4 把各技能适用的规则和清单原文附进技能正文，并生成包含技能正文的命令文件。rules/、checklists/ 与 system-v3 相同，上面的对照表仍然适用；“负责技能”一列表示该约束现在也写在对应技能正文中。

## system-v5 说明
- 2026-12-15：system-v5 按公开项目的写法重写技能：删除末尾附的规则原文，把约束写进对应步骤或本技能自己的约束小节。rules/、checklists/ 与 system-v4 相同，仍作为规范源；上面的对照表仍然适用。


## system-v7 工具安装出处

以下页面于 2026-12-15（北京时间）查阅。路径以这些页面为准。

### Claude Code
- 技能、命令文件位置与 frontmatter：https://code.claude.com/docs/en/skills
- 入口文件 CLAUDE.md 与 AGENTS.md：https://code.claude.com/docs/en/memory
- SessionStart 钩子与 settings.json 位置：https://code.claude.com/docs/en/hooks
- 子代理目录与 frontmatter：https://code.claude.com/docs/en/sub-agents
- 插件：https://code.claude.com/docs/en/plugins

### Codex CLI
- 技能位置（.agents/skills、~/.agents/skills）与调用：https://developers.openai.com/codex/skills （跳转到 https://learn.chatgpt.com/docs/build-skills）
- 自定义提示词已弃用：https://developers.openai.com/codex/custom-prompts
- AGENTS.md：https://developers.openai.com/codex/guides/agents-md
- 钩子位置与 SessionStart 输出：https://developers.openai.com/codex/hooks
- 自定义代理 TOML：https://developers.openai.com/codex/subagents
- 插件：https://developers.openai.com/codex/plugins

### OpenCode
- 技能：https://opencode.ai/docs/skills/
- 命令：https://opencode.ai/docs/commands/
- AGENTS.md：https://opencode.ai/docs/rules/
- 代理：https://opencode.ai/docs/agents/
- 插件目录：https://opencode.ai/docs/plugins/ ，插件 API：https://opencode.ai/docs/build/plugins/server
- V1 插件事件（对照用）：https://opencode.ai/v1/docs/plugins/

### Pi
- 技能：https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/skills.md
- 提示词模板：https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/prompt-templates.md
- 配置目录、上下文文件：https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/configuration.md
- 扩展与 before_agent_start：https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/extensions.md
- Pi 包：https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/packages.md
- 默认不带子代理：https://github.com/earendil-works/pi/blob/main/packages/coding-agent/README.md
- pi 与 oh-my-pi 的区分（来源工具的记录）：src/OpenSpec/docs/supported-tools.md

### Antigravity CLI（agy）
- 技能：https://antigravity.google/docs/skills/
- 规则与 AGENTS.md / GEMINI.md：https://antigravity.google/docs/rules/
- 钩子与 SessionStart：https://antigravity.google/docs/hooks/
- 自定义子代理：https://antigravity.google/docs/subagents/
- 插件：https://antigravity.google/docs/plugins/
- 工作流弃用：https://antigravity.google/docs/migration/workflows-to-skills/

### DeepSeek Harness
- 产品页：https://www.deepseek.com/en/harness/
- 仓库：https://github.com/deepseek-ai/deepseek-harness （查阅提交 5cbf6b8，2026-12-14 15:48 北京时间）
- 技能根目录与 frontmatter：仓库 packages/skill/skill-filesystem/README.md
- 技能调用 /name：仓库 packages/skill/tool-skill/README.md
- 说明文件 AGENTS.md / CLAUDE.md：仓库 packages/context/agent-instructions/README.md
- 命令由插件注册：仓库 docs/subsystems/commands.md
- Claude Code 钩子桥接（实验性）：仓库 packages/experimental/hooks-claude-code/README.md
- 代理预设：仓库 packages/preset/agent-preset/README.md

### Qoder
- CLI 技能：https://docs.qoder.com/cli/Skills
- CLI 命令：https://docs.qoder.com/cli/commands
- CLI 钩子与 SessionStart：https://docs.qoder.com/cli/hooks
- CLI 子代理：https://docs.qoder.com/cli/subagent
- CLI AGENTS.md：https://docs.qoder.com/cli/memory
- CLI 插件：https://docs.qoder.com/cli/plugins-reference
- IDE 技能：https://docs.qoder.com/extensions/skills
- IDE 命令：https://docs.qoder.com/user-guide/commands
- IDE 自定义代理：https://docs.qoder.com/extensions/subagent
- IDE 规则与 AGENTS.md 兼容：https://docs.qoder.com/user-guide/rules
