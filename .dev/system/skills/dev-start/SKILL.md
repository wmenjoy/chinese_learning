---
name: dev-start
description: 开始一个开发会话时使用。恢复上下文：进行中的变更、状态、项目约定和最近的会话记录。
---
# 会话开始

## 步骤
- 若会话开始线索出现「外部代理路由有更新」一行提示：顺手问要不要原地 /dev-agents refresh；用户忽略或说跳过则直接继续任务，绝不阻塞主线。
1. 查看 git 状态、当前分支、最近提交。
   多仓库时，先通过代码仓库根目录的 .dev-link.yaml 找到规划仓，在规划仓中读取 .dev/。
   读取 .dev/README.md，按其中的目录地图和“何时必读”决定本次读什么。不得一次读完 .dev/ 下的全部文件。没有 .dev/ 时，告诉用户可以先初始化项目目录（附注：/dev-init）。
2. 列出 .dev/changes/ 下未归档的变更（目录可能带 YYYY-MM-DD- 前缀，也可能不带），读取各自的 state.yaml，确认当前阶段和下一步。有多个进行中的变更时，查看当前变更记录 .dev/.runtime/current-change（或会话级的 .dev/.runtime/sessions/<会话键>）；它指向一个进行中的变更时，把它作为当前变更并在汇报中说明。记录缺失或失效时照旧列出。可以用 python3 .dev/system/scripts/changes.py list 或 summary 辅助（用户级安装为 ~/.dev-system/scripts/changes.py）。
3. 读取 .dev/knowledge/guides/index.md，了解项目约定的入口；需要时再读相关包和层的 index.md。索引只是指路，真正写代码前要读它指向的约定文件。
4. 读取最近的会话日志，了解上次做到哪、下一步是什么。
5. 汇报：进行中的变更及阶段、未提交的改动、建议的下一步。
6. 如果只有一个进行中的变更且用户要继续，进入 dev-continue。没有具体任务时，等用户说明，或交给 dev-router。

## 约束
- 不修改文件。
- 发现未提交的改动时只报告，不处理。没有用户同意不得处理、提交或删除这些改动。
- 恢复进度以文件和 git 记录为准，不以记忆为准。

## 文件位置
| 内容 | 默认位置 |
|---|---|
| 一次变更 | .dev/changes/<YYYY-MM-DD>-<变更名>/（创建日期加变更名）；以前的 .dev/changes/<变更名>/ 仍然有效 |
| 当前变更记录 | .dev/.runtime/current-change，或会话级 .dev/.runtime/sessions/<会话键>；项目本地运行状态 |
| 父子关系 | 父变更 state.yaml 的 children，子变更 state.yaml 的 parent |
| 规格元数据（skip_specs、retire_capabilities） | .dev/changes/<变更名>/change.yaml |
| 提案、设计、任务清单 | .dev/changes/<变更名>/proposal.md、design.md、tasks.md |
| 增量规格 | .dev/changes/<变更名>/specs/<能力路径>/spec.md |
| 执行记录 | .dev/changes/<变更名>/progress.md |
| 调研笔记 | .dev/changes/<变更名>/research/ |
| 已归档变更 | .dev/changes/archive/<YYYY-MM-DD>-<变更名>/ |
| 主规格 | .dev/specs/<能力路径>/spec.md |
| 项目级上下文与各文件规则 | .dev/config.yaml |
| 经验库 | .dev/knowledge/<包>/<层>/，入口为各目录的 index.md |
| 思考清单 | .dev/knowledge/guides/ |
| 会话日志 | .dev/journal/<开发者>/journal-N.md，附 index.md |
| 术语表 | .dev/glossary/GLOSSARY.md；多个领域上下文时用 .dev/glossary/GLOSSARY-MAP.md 指向各处 |
| 架构决定记录 | .dev/decisions/NNNN-<短名>.md |

- 项目里已经有 openspec/、.trellis/、docs/superpowers/、根目录 GLOSSARY.md、docs/adr/、.qoder/ 等其他工具留下的目录时，不得另建平行目录；按 dev-import 处理，或按 .dev/config.yaml 中记录的实际位置读取。
- 变更名必须使用小写字母、数字和连字符（kebab-case）。名称不合法时请用户给出合法名称；同名变更已存在时，建议继续那个变更。
- 能力路径的每一段都必须是 kebab-case，可以有多层。必须沿用项目已有的组织方式；项目是平铺结构时，不得新加一层领域目录。

## 结束后的下一步与执行方式
- 结束时，管理者用平常话写出下一步做什么、要用户决定什么，并更新 state.yaml 的 next。接续以 state.yaml 的阶段和 next 为准。命令名如果出现，只作附注。只有需要用户拍板的事才停下；停下时写明要决定什么、可选做法、建议，以及用户决定后由谁接着做。
- 轻量改动可以只在结束时总结一次，不必每步都写；轻量改动没有变更目录时，在结束汇报中用一两句说明，不为此新建变更目录。
- 汇报时用平常话写明建议的下一步做什么、要用户决定什么；命令名只作附注。开始会话留在管理者会话。
- 管理者职责、执行方式的选择和上下文控制见 .dev/system/harness/manager.md。

## 通用约束（所有级别，适用于本技能的全过程）
- 代码、测试、配置、文档、已有规格和历史记录能回答的问题，必须自己去查，不得问用户。只问用户才知道的事：想要的效果、范围边界、偏好、能接受的风险。
- 不得顺手扩大范围：不做任务没要求的整理；不为将来可能的需要添加抽象、配置、开关或兜底分支；不改验收条件没提到的文件；不在调用处绕过问题，而要在问题真正所在的地方修。
- 用户说过的范围算数。发现请求有局限或还能做得更多时，用一行备注指出，不得擅自扩大。
- 自己补上的默认值或判断，必须说出来，并标明是自己的判断，不得写成用户同意过的内容。
- 不得在没有用户同意的情况下，把用完即弃的原型或试验代码并入正式代码。保留它属于新的请求，要重新走确认。
- 展示命令输出、日志或抓取的材料前，必须先遮盖密钥、令牌、密码等敏感信息，用 <已遮盖> 代替。遮盖后的内容不足以诊断问题时，说明情况并请用户协助。
- 规格、约定、记忆文件中同一种含义只能有一个权威位置。其他地方需要提及时写引用，不得复制一份。
- 本文中的 .dev/changes/<变更名>/ 指这个变更的目录，目录名可能是 <YYYY-MM-DD>-<变更名>，也可能是以前的不带日期的 <变更名>；这只是路径写法，新建变更目录时不得照它命名，必须用 changes.py new 创建带日期的目录。
