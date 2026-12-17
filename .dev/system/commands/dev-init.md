---
description: 第一次在项目中使用本体系
---
# /dev-init

- 什么时候用：第一次在项目中使用本体系，或补齐、重新生成 .dev/ 标准文件
- 调用技能：dev-init
- 触发方式：用户
- 参数：命令后面的文字是本次请求的内容。没有参数时按下文步骤处理。

本文件是命令入口。下面完整列出所调用技能的正文，因此加载本命令后不需要再去找技能文件。路径已写成安装后的实际位置，原文中相对本体系根目录（.dev/system/commands/ 的上一级）。

---

## 初始化与标准文件生成

### 由谁执行（system-v24）
- 主会话发现项目缺少 `.dev/`、需要初始化时，**优先派 subagent** 执行本技能，只把短汇报交回主会话：仓库形态、生成了哪些文件、待确认项。避免初始化过程占满澄清上下文。
- 当前工具没有子代理时，在当前会话执行；完成后建议用户新开会话再开始澄清（或由终端接力器处理）。
- 提示语要求对方执行时写技能名 `dev-init`，不写绝对目录。

### 步骤
- **外部代理路由（system-v30）**：若本机尚无 ~/.dev-system/external-agent-roles.yaml，顺手静默 external_agents.py scan 并询问是否现在探活启用多工具路由（跳过则静默走宿主子代理）；已有全局配置时直接继承，零打扰。安装/升级绝不会覆盖已有路由 YAML。

#### 1. 判断仓库形态
- 看当前目录：只有一个代码仓库且没有 repos/ 时，是单仓库；一个 git 仓库里有多个包或模块时，是单仓库多包，仍算单仓库。
- 有 repos/ 且下面有代码仓库，或者根目录下平铺多个含 .git 的目录时，是多仓库工作区。
- 无法从结构判断时，问用户。


#### 1.1 多仓库工作区：从零搭建与对账（system-v25）
当目标是**多仓工作区**（规划仓 + 多个代码仓），按起始状态分支处理。**不**另建 `service-map.yaml`；仓库清单只写回 `.dev/config.yaml` 的 `repositories`。

**S0–S3 起始状态识别**
| 状态 | 特征 | 动作 |
|---|---|---|
| S0 空规划仓 | 几乎无代码仓、无 `repos/` | 与用户确认仓库清单（名称、url、角色），再进入 clone |
| S1 仅有清单 | 有文档/表格列出仓库，磁盘上还没有 | 按清单 clone 到 `repos/<名>/` |
| S2 平铺多仓 | 根目录下多个含 `.git` 的目录，尚未归拢 | 列出将迁入 `repos/` 的映射，**经用户确认后**再移动；更新路径 |
| S3 已有 `repos/` | 结构基本正确 | 对账：磁盘 vs `config.yaml` 的 `repositories`，补缺、标多余、不擅自删除 |

流程要点：
1. 识别 S0–S3，向用户说明当前状态与拟采取的步骤。
2. 需要 clone 时按清单执行；失败的仓库记入待确认，不假装成功。
3. S2 归拢前列出「当前路径 → `repos/<名>`」对照表，用户确认后再动。
4. 对账结果写回 `.dev/config.yaml` 的 `repositories`（name / path / role / url）；单个仓内可查的端口与依赖关系不写死在配置里。
5. 各代码仓根目录放 `.dev-link.yaml` 指向规划仓；代码仓不另建变更与规格目录。

#### 1.2 空仓与缺失构建文件
- 探测到空仓库，或缺少清单/构建入口（如 `package.json`、`pyproject.toml`、`go.mod`、`Cargo.toml`、`pom.xml` 等）时：**只提示**可运行 `/dev-scaffold` 生成骨架。
- **本技能不写产品代码、不调用脚手架 CLI、不安装业务依赖。** 骨架属于构建，由 `dev-scaffold` 负责。
- 探测到明确技术栈后，可用一行提示：若团队有共享模板或外部技能，可用 `/dev-packs add <git-url>`（**不自动安装**）。

#### 1.3 证据强弱与全局规则（system-v25）
整理项目约定或写入可共享规则时，按证据强弱排序：
1. **强**：当前代码 + 能跑通的测试/CI + 用户书面确认。
2. **中**：多处一致的代码惯例、已合并的文档。
3. **弱**：单次对话说法、过时注释、个别文件的偶然写法。
- **多数一致才进全局规则**：同一约定在多个模块/包中反复出现，或有测试/CI 锁定，才写入 `.dev/knowledge/` 的共享约定或入口引导；单点现象只记在局部或 `open-questions.md`。
- 证据不足时写“待确认”，不写成事实。


#### 2. 检查已有内容
1. 已有 .dev/ 时，只补缺失的文件，不覆盖已有文件。
2. 查找其他工具留下的内容：openspec/、.trellis/、docs/superpowers/、docs/plans/、根目录 GLOSSARY.md 或 CONTEXT.md、docs/adr/、.qoder/、AGENTS.md、service-map.yaml、已有 wiki，以及旧版体系留下的 changes/、specs/、memory/。
3. 找到任何一项时，不得另建一套与之平行、内容重复的目录。告诉用户找到了什么，建议先调用 dev-import 列出映射和冲突；用户选择继续沿用原目录时，在 .dev/config.yaml 的 paths 中记录实际位置。
4. 多仓库时：确认规划仓。规划仓根目录放 .dev/；各代码仓库根目录放 .dev-link.yaml（.dev/system/templates/dev/dev-link.yaml），代码仓库自己不另建变更和规格目录。

#### 3. 生成标准文件
按下表生成。模板在 .dev/system/templates/dev/ 和 .dev/system/templates/knowledge/。

| 文件 | 什么时候生成 | 模板 |
|---|---|---|
| .dev/README.md | 初始化时必须 | .dev/system/templates/dev/README.md |
| .dev/config.yaml | 初始化时必须 | .dev/system/templates/dev/config.yaml |
| .dev/changes/、.dev/changes/archive/、.dev/specs/ | 初始化时建立目录；变更文件在创建变更时生成 | — |
| .dev/.runtime/ | 第一次记录当前变更时由 changes.py 或按需创建，不需要初始化。changes.py 创建它时，如果项目 .gitignore 还没有忽略 .dev/.runtime/，会追加一行 .dev/.runtime/；没有 .gitignore 时新建 | — |
| .dev/knowledge/guides/index.md | 初始化时 | .dev/system/templates/dev/knowledge-index.md |
| .dev/knowledge/<包>/<层>/index.md | 用户同意整理项目约定时，按实际的包和层生成 | .dev/system/templates/dev/knowledge-index.md |
| .dev/knowledge/open-questions.md | 第一次出现证据不足的候选经验时 | .dev/system/templates/dev/open-questions.md |
| .dev/knowledge/out-of-scope/<概念>.md | 第一次有需求被决定不做时 | .dev/system/templates/dev/out-of-scope.md |
| .dev/glossary/GLOSSARY.md | 第一个术语确定时 | .dev/system/templates/knowledge/glossary.md |
| .dev/glossary/GLOSSARY-MAP.md | 出现多个领域上下文时 | — |
| .dev/decisions/NNNN-<短名>.md | 第一次出现满足三条标准的架构决定时 | .dev/system/templates/knowledge/adr.md |
| .dev/journal/<开发者>/ | 第一次记录会话时 | .dev/system/templates/knowledge/journal-entry.md |
| .dev/wiki/README.md | 用户要求时，可选 | .dev/system/templates/dev/wiki-README.md |
| 项目入口文件中的引导段 | 初始化时；已有入口文件则追加，不覆盖 | .dev/system/templates/dev/entry-snippet.md |
| 变更文件：change.yaml、state.yaml、proposal.md、design.md、tasks.md、specs/、progress.md | 由 dev-spec、dev-plan 在创建和推进变更时生成 | .dev/system/templates/change/、.dev/system/templates/state.yaml |

生成规则：
- 生成前先读模板，再按项目实际情况填写。模板中的示例技术栈和示例业务只是写法示例，不得当成项目事实。
- 没有依据的内容不写成事实；拿不准的写“待确认”，并记入 .dev/knowledge/open-questions.md。
- 不覆盖已有文件。已有文件需要修改时，先列出改动请用户确认。
- 多仓库时，config.yaml 的 repositories 列出各代码仓库的名称、路径和地址；单仓库多包时，packages 列出各包路径。只记录单个仓库里查不到的信息，端口、依赖关系用时现查。
- 项目默认配置（system-v17）：新建 .dev/config.yaml 时，写入可选段 execution。可以问用户一次：平时希望谁来执行（当前会话、子代理、多个代理；本机有其他已安装、可非交互运行的编码工具时还可以选外部工具），方案审查默认按级别、一个还是两个审查者，要不要打开沉默模式。用户不回答或没有被问到时，写入保守默认：default 在当前工具能起子代理时写子代理，否则写当前会话；review_depth 写按级别；silent 写 false。不把外部工具设为默认。写入的都是实际值，不留占位文字。
- 会话拆分（system-v24）：可同时询问或写入可选段 sessions：`split`（auto|always|never，默认 auto）、`model_tier`（strong|weak|unknown，默认 unknown）、`relay`（auto|manual，默认 auto）。用户不回答时写保守默认。只有用户明确要求把某个外部工具作为默认时，才写 default 为外部工具，并写 external 为该工具名；否则不写 external。
- 本机外部编码工具清单（system-v23）：判断“本机有没有其他已安装、可非交互运行的编码工具”时，读本机清单 ~/.dev-system/external-agents.yaml，不每次查找工具在哪。清单不存在时运行 <体系本体>/scripts/external_agents.py scan 生成（项目级 .dev/system/scripts/，用户级 ~/.dev-system/scripts/）；清单提示需要重新扫描时运行 refresh。这一步不提问，不写项目的 .dev/。详见 .dev/system/harness/manager.md 第 5.5 节。
- 已有 .dev/config.yaml 时不覆盖，也不自动补写 execution 段。没有这一段时，按没有项目默认处理。不写用户全局默认。
- 本机项目登记（system-v31）：.dev/ 生成成功后，把本项目登记进本机登记表 ~/.dev-system/projects.yaml（或 DEV_SYSTEM_HOME）。运行：python3 <体系本体>/scripts/dashboard.py --register-project <项目根绝对路径>（项目级安装时 <体系本体>/scripts/ 即 .dev/system/scripts/；用户级安装即 ~/.dev-system/scripts/）。登记表只记项目名与绝对路径，不记录安装范围；若 ~/.dev-system/ 尚不存在会按需创建该目录与登记文件，但绝不会把体系本体安装进去，也不会往项目里写全局文件。已登记则更新最近打开时间即可。这一步不提问。

#### 4. 整理项目初始约定（可选）
询问用户是否现在整理项目约定。同意时，阅读代码库实际做法，写入 .dev/knowledge/<包>/<层>/，每个目录写 index.md，列出开发前检查和质量检查。记录实际约定，不写理想做法；附例子，列出禁止的写法和常见错误。写法要求：具体、可执行；附代码或操作例子；说明原因；一个小节只讲一个概念；不重复。

#### 5. 生成后检查
- [ ] .dev/README.md 和 config.yaml 存在，README 中的目录说明与实际目录一致。
- [ ] 所有相对链接和索引指向的文件真实存在，没有死链。
- [ ] 没有遗留的占位文字（尖括号占位、“待补”以外未填写的 TODO）；保留的待确认项已写入 open-questions.md。
- [ ] 没有覆盖已有文件；没有与其他工具目录平行的重复内容。
- [ ] 索引文件与所在目录的文件一致。
- [ ] 多仓库时，各代码仓库的 .dev-link.yaml 指向的规划仓存在。
- [ ] 文件中没有密钥、令牌等敏感信息。
- [ ] 本项目已登记到 ~/.dev-system/projects.yaml（或 DEV_SYSTEM_HOME）；登记未把体系本体装进 ~/.dev-system/。

#### 5.1 入口可达性检查
站在一个新会话的角度，确认 AI 能从入口找到各部分：
- [ ] 项目入口文件存在引导段，并链接到 .dev/README.md。引导段包含收到工程请求时的分流、所有级别都必须遵守的约束、以谁为准和禁区；如果只有旧版的目录引导，换成 .dev/system/templates/dev/entry-snippet.md 的新内容，不改入口文件的其他内容。
- [ ] .dev/README.md 的目录地图覆盖 .dev/ 下实际存在的每个目录。
- [ ] 从 .dev/README.md 出发，沿链接能到达 config.yaml、guides/index.md、各包各层 index.md；术语表、决定记录、open-questions 等按需创建的文件，在目录地图中有位置说明。
- [ ] 每个 index.md 都有“开发前检查”和“质量检查”，指向的文件存在。
- [ ] 多仓库时，从代码仓库的 .dev-link.yaml 能找到规划仓的 .dev/README.md。

#### 6. 汇报
告诉用户仓库形态、生成了哪些文件、跳过了哪些已有文件、发现的其他工具目录，以及下一步可以做什么。下一步用平常话说明：之后直接描述要做的事即可，不需要先记住命令。命令名只作附注。

### 命名
- 变更名必须使用小写字母、数字和连字符（kebab-case）。名称不合法时请用户给出合法名称；同名变更已存在时，建议继续那个变更。
- 能力路径的每一段都必须是 kebab-case，可以有多层。必须沿用项目已有的组织方式；项目是平铺结构时，不得新加一层领域目录。

### 目录标识
- 一次变更：.dev/changes/ 下的一个变更目录。新建的是 <YYYY-MM-DD>-<变更名>/，用 changes.py new 创建；以前的 <变更名>/ 仍然有效，不改名。
- 变更状态：该目录的 state.yaml。
- 计划：该目录的 tasks.md；其中每个复选框 X.Y 是一个任务，任务进度以 tasks.md 为准，state.yaml 中的任务计数只作缓存。
- 行为规格：.dev/specs/；工程约定（语言规范、中间件规范等）：.dev/knowledge/。

### 完成标准
目录存在；已有目录没有被覆盖；生成后检查全部通过或已说明未通过项。

### 结束后的下一步与执行方式
- 结束时，管理者用平常话写出下一步做什么、要用户决定什么，并更新 state.yaml 的 next。接续以 state.yaml 的阶段和 next 为准。命令名如果出现，只作附注。只有需要用户拍板的事才停下；停下时写明要决定什么、可选做法、建议，以及用户决定后由谁接着做。
- 轻量改动可以只在结束时总结一次，不必每步都写；轻量改动没有变更目录时，在结束汇报中用一两句说明，不为此新建变更目录。
- 初始化后告诉用户下一步可以调用的命令，例如直接描述需求或用 /dev-route。
- 管理者职责、执行方式的选择和上下文控制见 .dev/system/harness/manager.md。

### 完成门槛配置（system-v27）
初始化或补齐配置时，可以询问项目的构建、lint、测试命令，以及是否启用改动行覆盖率（报告路径与格式：go / lcov / cobertura）和阈值。写入 `.dev/config.yaml` 的 `quality_gates` 与 `observability.events`（默认 auto）。不强制；用户跳过则保持注释模板。

### 通用约束（所有级别，适用于本技能的全过程）
- 代码、测试、配置、文档、已有规格和历史记录能回答的问题，必须自己去查，不得问用户。只问用户才知道的事：想要的效果、范围边界、偏好、能接受的风险。
- 不得顺手扩大范围：不做任务没要求的整理；不为将来可能的需要添加抽象、配置、开关或兜底分支；不改验收条件没提到的文件；不在调用处绕过问题，而要在问题真正所在的地方修。
- 用户说过的范围算数。发现请求有局限或还能做得更多时，用一行备注指出，不得擅自扩大。
- 自己补上的默认值或判断，必须说出来，并标明是自己的判断，不得写成用户同意过的内容。
- 不得在没有用户同意的情况下，把用完即弃的原型或试验代码并入正式代码。保留它属于新的请求，要重新走确认。
- 展示命令输出、日志或抓取的材料前，必须先遮盖密钥、令牌、密码等敏感信息，用 <已遮盖> 代替。遮盖后的内容不足以诊断问题时，说明情况并请用户协助。
- 规格、约定、记忆文件中同一种含义只能有一个权威位置。其他地方需要提及时写引用，不得复制一份。
