---
description: 项目里已有其他工具留下的规格、约定、术语表、决定记录或任务文件，需要导入 .dev/
---
# /dev-import

- 什么时候用：项目里已有其他工具留下的规格、约定、术语表、决定记录或任务文件，需要导入 .dev/
- 调用技能：dev-import
- 触发方式：用户
- 参数：命令后面的文字是本次请求的内容，例如变更名、问题描述或依赖名。没有参数时按下文步骤处理。

本文件是命令入口。下面完整列出所调用技能的正文，因此加载本命令后不需要再去找技能文件。路径已写成安装后的实际位置，原文中相对本体系根目录（.dev/system/commands/ 的上一级）。

命令名 /dev-import 只是体系内的标识；落地到具体工具时，按该工具的命令文件格式和写法改写，本文件不假定任何工具支持某种安装方式。

---

## 导入已有工具文件

### 步骤

#### 1. 找出来源
检查项目中是否存在下列内容，列出找到的每一项和其中的文件数：
- OpenSpec：openspec/（specs/、changes/、config.yaml，以及 explorations/ 等其他子目录）。
- Trellis：.trellis/（spec/、tasks/、workspace/）。
- Superpowers：docs/superpowers/（specs/、plans/）、docs/plans/。
- mattpocock/skills 留下的内容：根目录 GLOSSARY.md、GLOSSARY-MAP.md 及其旧名 CONTEXT.md、CONTEXT-MAP.md、docs/adr/、.out-of-scope/。
- 参考工具（Harness 工具箱）：.qoder/rules/、docs/、AGENTS.md、service-map.yaml、docs/open-questions.md。
- 旧版本体系留下的 changes/、specs/、memory/。
- 已有 wiki。

一项都没有时，告诉用户，转入 dev-init 正常生成。

#### 2. 按映射表对应到 .dev/
| 来源 | 导入到 | 说明 |
|---|---|---|
| openspec/specs/<能力>/spec.md | .dev/specs/<能力>/spec.md | 行为规格，原样复制 |
| openspec/changes/<变更名>/ | .dev/changes/<变更名>/ | 进行中的变更；.change.yaml 改名为 change.yaml。保留来源目录名，不另加日期前缀 |
| openspec/changes/archive/<名称>/ | .dev/changes/archive/<名称>/ | 已归档变更 |
| openspec/config.yaml | .dev/config.yaml | 其中的 context 和 rules 合并进对应字段 |
| openspec/ 下的 explorations/、initiatives/ 等 | .dev/changes/ 下对应变更的 research/，或 .dev/knowledge/open-questions.md | 逐项判断，列给用户 |
| .trellis/spec/<包>/<层>/ | .dev/knowledge/<包>/<层>/ | 工程约定，含各目录 index.md |
| .trellis/spec/guides/ | .dev/knowledge/guides/ | 思考清单 |
| .trellis/tasks/<任务>/ | .dev/changes/<任务名>/ | prd.md 的需求转为 proposal.md；design.md 对应 design.md；implement.md 的步骤转为 tasks.md 复选框；task.json 的状态转为 state.yaml。保留来源目录名，包括 Trellis 的 MM-DD- 前缀，不另加日期；导入后的目录按原名使用 |
| Trellis task.json 中的 priority、creator、assignee、createdAt、completedAt、branch、base_branch、commit、pr_url | 该变更 state.yaml 的 priority、creator、assignee、created、completed、workspace.branch、workspace.base、commit、pr | 只导入有值的字段；不另建 task.json |
| Trellis task.json 中的 parent、children | 子变更 state.yaml 的 parent、父变更 state.yaml 的 children | 值改为导入后的目录名 |
| .trellis/tasks/archive/ | .dev/changes/archive/ | 归档任务。Trellis 在 archive/ 下按年月分子目录（如 archive/2026-05/<任务>/）时，把任务目录直接放到 .dev/changes/archive/ 下，保留任务目录名，不保留年月这一层 |
| .trellis/workspace/<开发者>/ | .dev/journal/<开发者>/ | 会话日志和 index.md |
| docs/superpowers/specs/<日期>-<名称>-design.md | .dev/changes/<名称>/design.md（该变更已存在时）或 .dev/changes/archive/<日期>-<名称>/design.md | 设计文档；描述系统行为的部分如需成为规格，列给用户决定是否补写增量规格 |
| docs/superpowers/plans/<日期>-<名称>.md、docs/plans/<日期>-<名称>*.md | .dev/changes/archive/<日期>-<名称>/ 下的 design.md 或 tasks.md | 按内容是设计还是计划判断 |
| 根目录 GLOSSARY.md | .dev/glossary/GLOSSARY.md | 术语表 |
| 旧名 CONTEXT.md、CONTEXT-MAP.md | .dev/glossary/GLOSSARY.md、GLOSSARY-MAP.md | 内容是领域术语表时导入；只是项目说明文件时不导入，列给用户 |
| 根目录 GLOSSARY-MAP.md | .dev/glossary/GLOSSARY-MAP.md | 多上下文地图 |
| docs/adr/NNNN-*.md | .dev/decisions/NNNN-<短名>.md | 保留原编号 |
| .out-of-scope/<概念>.md | .dev/knowledge/out-of-scope/<概念>.md | 已决定不做的需求 |
| .qoder/rules/*.md | .dev/knowledge/<包>/<层>/ 或 .dev/knowledge/guides/ | “现在就要遵守什么”的规则，按主题放入对应层，并在 index.md 中列出 |
| docs/ 中的架构、约定、指南文档 | .dev/knowledge/<包>/<层>/ | 完整约定和依据；只描述现状的文档不导入，列给用户 |
| docs/open-questions.md | .dev/knowledge/open-questions.md | 待确认问题 |
| AGENTS.md | 保留原位；追加 .dev/system/templates/dev/entry-snippet.md 引导段 | 入口文件，不搬走 |
| service-map.yaml | .dev/config.yaml 的 repositories | 只取仓库名称、位置、角色等单个仓库里查不到的信息 |
| .qoder/hooks/、.qoder/skills/、.qoder/settings*.json | 不导入 | 与具体工具绑定；列出来，由用户决定是否继续使用 |
| 旧版 changes/、specs/、memory/spec/、memory/journal/ | 分别到 .dev/changes/、.dev/specs/、.dev/knowledge/、.dev/journal/ | memory/spec/guides/ 到 .dev/knowledge/guides/ |
| 已有 wiki 中的规范 | 工程约定到 .dev/knowledge/，系统行为到 .dev/specs/ | 需用户同意；wiki 页面改为链接和解释 |

#### 3. 检查冲突
逐项检查，写进冲突清单：
- 目标位置已有同名文件。
- 两个来源映射到同一目标，例如 .trellis/spec/ 和 .qoder/rules/ 都是工程约定。
- 内容互相矛盾，例如同一术语定义不同、同一约定写法相反。
- 归档变更名称冲突，或名称不符合 kebab-case。
- 来源文件引用了将被移动的路径。哪些引用需要改写，按第 3a 步判断。

冲突处理原则：
- 不覆盖、不自动合并内容互相矛盾的文件。列出双方差异，请用户选择保留哪一方、合并或改名。
- 内容完全相同的重复文件只导入一份，另一份记为重复。
- 同主题但内容互补时，建议合并到一个文件，合并稿先给用户看。

#### 3a. 判断导入提示中的常见情况
真实导入时，工具给出的导入提示里常出现下面几种情况。逐项判断，把结论和理由写进给用户的清单：

1. 引用改写：只改写指向本项目中已导入（或本次将导入）文件的路径。判断依据有两条：该路径在本项目中是否真实存在；它是否属于本次导入的文件。
   - 两条都满足：改写成导入后的 .dev/ 路径，并在清单中写明改写前后的路径和所在行。
   - 来源工具自带的通用内容（例如通用思考清单、上游模板或上游说明）中出现的路径，如果是上游示例，在本项目中并不存在，或者不属于本次导入的文件：原样保留，不改写，并在清单中说明它是上游示例路径。
   - 指向本项目中存在、但本次不导入的文件（例如来源工具自己的脚本或配置）的路径：不改写，在清单中列出，由用户决定导入后怎样处理。
   - 无法判断时列为待确认，不擅自改写。
2. 空文件：只有标题、没有正文的日志等空文件，照常导入，在清单中注明是空文件。
3. 状态不一致：来源记录的状态与它的清单或内容不一致时（例如状态为进行中，但清单已全部完成），导入为进行中的变更，不放进归档目录；它的 state.yaml 中 phase 记为“待确认”，status 记为“进行中”，并在 state.yaml 或 progress.md 中写明不一致的原因。不擅自归档，告诉用户之后核对确认，确认已完成的可以用 dev-archive 归档。
4. 名称：来源元数据中的 id 与所在目录名不同时，目标保留目录名，并在清单中注明 id 和目录名分别是什么。
5. 不导入的文件：按类别列出，每类写文件数和原因，并说明保留在原处：
   - 来源工具的工具脚本；
   - 来源工具的角色定义；
   - 来源工具自身的配置和元数据（配置文件、版本记录、模板校验值、忽略规则等）；
   - 会话运行状态；
   - 在 .dev/ 中没有对应目标的索引；
   - 与来源工具绑定的技能、钩子或工具目录。
6. 同名冲突和目标目录是否已存在：按第 3 步检查结果如实写出。

这些情况只是提示，不是用户的决定。需要用户决定的项（例如状态待确认的变更、无法判断的引用）要明确请用户确认。

#### 3b. 再次导入时先比对
.dev/imports.yaml 已存在、且来源目录仍在时，本次导入按第 8 步“再次导入和同步”逐个比对，不重复复制已经导入的文件。

#### 4. 先给用户看，再写入
把下面内容列给用户，等待确认：
- 映射表：每个来源文件 → 目标文件；需要转换格式的文件单独标出。
- 冲突清单和每项的处理建议。
- 不导入的文件，按第 3a 步第 5 条的类别列出及原因。
- 第 3a 步中各类情况的判断结果：改写的引用、保留的上游示例路径、空文件、状态不一致的变更、保留目录名的变更。
- 原文件的处理方式（见第 6 步），包括导入后以哪边为准。

用户没有确认前，不得写入任何文件。用户只确认一部分时，只导入确认的部分。

#### 5. 写入
1. .dev/ 不存在时，先按 dev-init 生成 .dev/README.md、config.yaml 和基础目录，不覆盖导入目标。
2. 按确认后的映射复制文件。原文件保持不动。
3. 需要转换格式的文件（Trellis 任务、.change.yaml 改名等）按映射说明转换；导入的变更目录保留来源名称，不改成 <YYYY-MM-DD>-<变更名>，带不带日期前缀的目录都能正常使用；转换中放不下的内容原样保留在同一变更目录下，文件名加 imported- 前缀，不得丢弃。
4. 更新索引：导入的约定加入所在目录的 index.md；.dev/README.md 保持与实际目录一致。
5. 按第 3a 步第 1 条的判断更新引用：只改写指向本项目中已导入文件的路径；上游示例路径原样保留。
6. 在 .dev/config.yaml 的 imported_from 中记录来源和日期。
7. 在 .dev/imports.yaml 中记录每个导入文件：来源路径、目标路径、导入时内容的校验值（sha256；来源文件和目标文件各记一个，因为格式转换后两者不同）。格式见下文“导入记录”。

#### 6. 原文件和导入后以哪边为准
- 默认保留原文件，不删除、不移动，便于回退。
- 导入完成后，.dev/ 是导入内容唯一继续修改的地方。原目录保留作备份，不再往里写。导入完成后告诉用户这一点：如果之后继续在原位置修改，两份内容会不一致；原目录后来发生的改动，按第 8 步再次导入时比对处理。
- 如果团队仍在使用原来的工具、必须继续修改原目录，就先不复制这些内容：在 .dev/config.yaml 的 paths 中记录原目录的实际位置，继续以原目录为准。等团队不再使用原工具时，再按本技能导入。
- 只有用户明确要求时，才删除或移走原文件；删除前确认导入核对已通过。

#### 导入记录
.dev/imports.yaml 由 dev-import 在首次导入时创建，格式如下：

```yaml
# .dev/imports.yaml：导入记录，用于再次导入时比对
version: 1
imports:
  - source: <来源文件路径>
    target: <.dev/ 中的目标路径>
    source_sha256: <导入时来源文件的 sha256>
    target_sha256: <导入时目标文件的 sha256；引用改写后记改写后的值>
    imported_at: <YYYY-MM-DD>
    note: <可空：空文件、保留目录名、状态待确认等>
```

校验值用 sha256。记录里只写路径和校验值，不写文件内容，也不写敏感信息。

#### 7. 导入后核对
- 文件数：每个来源目录的文件数 = 导入的文件数 + 明确不导入的文件数 + 记为重复的文件数。对不上时逐个找出原因。
- 内容：逐个比较导入文件与来源文件；格式转换的文件逐节核对，来源中的每一节都能在目标或 imported- 文件中找到。
- 冲突：每一项冲突都有用户的处理决定，并且已按决定执行。
- 引用：.dev/ 内的相对链接都指向存在的文件。检查指向旧位置的引用时，区分本项目路径和上游示例路径：指向本项目中已导入文件的旧路径不应遗留；按第 3a 步判定为上游示例的路径原样保留，不算遗留。指向本项目中未导入文件的旧路径，列出并说明。
- 导入记录：每个导入文件在 .dev/imports.yaml 中都有记录，校验值与当前文件一致。
- 索引：index.md 与目录一致。
- 入口：从 .dev/README.md 能找到导入的规格、约定、术语和决定记录。
- 把核对结果写成清单给用户，有不一致时说明并询问是否回退该部分。

#### 8. 再次导入和同步
来源目录在导入后仍被修改过，或者用户要求再次导入时：
1. 读取 .dev/imports.yaml。没有这份记录时（以前导入的内容），告诉用户无法判断导入后哪边改过，按第 3 步检查冲突的方式逐个比较来源和 .dev/ 中的文件，把差异给用户决定。
2. 对每个已记录的文件，比较三份内容：来源当前内容的校验值、记录中的 source_sha256、.dev/ 当前内容。判断 .dev/ 是否改过时，比较 .dev/ 当前内容的校验值和记录中的 target_sha256。
   - 来源和 .dev/ 都没变：不动。
   - 只有来源变了：列出差异，用户确认后更新 .dev/ 中的副本，并更新记录中的两个校验值。
   - 只有 .dev/ 变了：不动，也不用来源覆盖。
   - 两边都变了：列为冲突，展示双方差异，由用户决定保留哪一方或怎样合并，不自动覆盖。
3. 来源中新增的文件：列为新增候选，用户确认后按前面的步骤导入，并写入导入记录。
4. 来源中已删除的文件：列出，不自动删除 .dev/ 中的副本，由用户决定。
5. 写入任何内容之前都要等用户确认，和首次导入相同。

### 约束
- 导入只复制和转换，不改写来源内容的含义。
- 不导入密钥、令牌等敏感信息；发现时遮盖并告诉用户。
- 规格、约定、记忆文件中同一种含义只能有一个权威位置。导入后同一内容出现在两处时，保留权威位置，另一处改为引用，并在核对结果中说明。

### 完成标准
用户确认过映射和冲突；导入文件已写入；核对清单全部通过或已说明不一致项；原文件按用户决定处理。

### 结束后的下一步与执行方式
- 结束时，管理者用平常话写出下一步做什么、要用户决定什么，并更新 state.yaml 的 next。接续以 state.yaml 的阶段和 next 为准。命令名如果出现，只作附注。只有需要用户拍板的事才停下；停下时写明要决定什么、可选做法、建议，以及用户决定后由谁接着做。
- 轻量改动可以只在结束时总结一次，不必每步都写；轻量改动没有变更目录时，在结束汇报中用一两句说明，不为此新建变更目录。
- 导入完成后汇报结果，并说明下一步：执行 /dev-start 或描述需求。
- 管理者职责、执行方式的选择和上下文控制见 .dev/system/harness/manager.md。

### 通用约束（所有级别，适用于本技能的全过程）
- 代码、测试、配置、文档、已有规格和历史记录能回答的问题，必须自己去查，不得问用户。只问用户才知道的事：想要的效果、范围边界、偏好、能接受的风险。
- 不得顺手扩大范围：不做任务没要求的整理；不为将来可能的需要添加抽象、配置、开关或兜底分支；不改验收条件没提到的文件；不在调用处绕过问题，而要在问题真正所在的地方修。
- 用户说过的范围算数。发现请求有局限或还能做得更多时，用一行备注指出，不得擅自扩大。
- 自己补上的默认值或判断，必须说出来，并标明是自己的判断，不得写成用户同意过的内容。
- 不得在没有用户同意的情况下，把用完即弃的原型或试验代码并入正式代码。保留它属于新的请求，要重新走确认。
- 展示命令输出、日志或抓取的材料前，必须先遮盖密钥、令牌、密码等敏感信息，用 <已遮盖> 代替。遮盖后的内容不足以诊断问题时，说明情况并请用户协助。
- 规格、约定、记忆文件中同一种含义只能有一个权威位置。其他地方需要提及时写引用，不得复制一份。
