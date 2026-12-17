# 安装与初始化

本文件说明怎样把这套体系装进项目和团队使用的 AI 编码工具，以及怎样初始化 .dev/ 目录。第 2 节是通用步骤，第 3 节是安装脚本的用法，第 4 节是各工具（Claude Code、Codex、OpenCode、Pi、Antigravity CLI、DeepSeek Harness、Qoder、Cursor、Qoder CN）各自的安装方法和手动步骤。各路径的出处见 SOURCES.md 的“system-v7 工具安装出处”。

## 1. 体系由哪几部分组成

| 部分 | 位置 | 作用 |
|---|---|---|
| 技能 | skills/<技能名>/SKILL.md | 每个技能负责一个动作，正文自包含，已写入它需要遵守的约束 |
| 命令 | commands/<命令>.md，清单见 commands/COMMANDS.md | 用户主动发起的入口，完整包含所调用技能的正文 |
| 规则与清单 | rules/、checklists/ | 规范的来源，供维护体系时核对；日常执行以技能正文为准 |
| 角色 | agents/ | 多 Agent 分工时各角色的职责和约束。文件开头有 frontmatter：name（dev-<角色>）和 description，供 Claude Code、Qoder、Antigravity CLI 直接以软连接使用 |
| Harness | harness/ | 技能怎样被发现、触发、渐进加载、恢复 |
| 模板 | templates/ | 变更文件、经验条目、.dev/ 标准文件（templates/dev/） |
| 安装脚本 | scripts/install、scripts/install.py | 按工具把上面各部分放到正确位置，并记录安装清单，供升级时比对 |
| 会话接续工具 | scripts/sessions.py | 只读列出或提取各工具保存的会话，供 dev-session 使用。随体系本体安装，不需要单独安装 |
| 版本标识 | VERSION | 体系版本号，由维护者在发布新版本时更新 |
| 项目数据 | 项目中的 .dev/ | 每个项目自己的变更、规格、经验、术语、决定和日志 |

## 1.1 配置文件位置（与安装范围无关，system-v31）

无论体系是**项目级**安装（本体在 <项目>/.dev/system/）还是**用户级**安装（本体在 ~/.dev-system/）：

| 文件 | 始终位于 |
|---|---|
| external-agent-roles.yaml（本机全局模型/路由） | ~/.dev-system/（或 DEV_SYSTEM_HOME） |
| external-agents-state.json | 同上 |
| projects.yaml（本机已初始化项目登记） | 同上 |
| 项目自己的配置 | 该项目的 .dev/config.yaml |

项目级安装时 ~/.dev-system/ 可能尚不存在：首次登记项目、首次保存全局配置或首次 setup 时按需创建即可，**不要**把体系本体安装到 ~/.dev-system/，也不要往项目里额外写全局文件。

启动管理页（两种都要会）：

    # 项目级
    python3 .dev/system/scripts/dashboard.py
    # 用户级
    python3 ~/.dev-system/scripts/dashboard.py

同一台机器可混用两种安装：登记表只按项目绝对路径登记，不记录安装范围；切换项目时只读写该项目的 .dev/config.yaml 与 ~/.dev-system/ 下的全局配置。

## 2. 安装（通用步骤）

1. 把本体系的目录放到固定位置，作为“体系本体”。
   - 项目级安装：体系本体放在项目的 .dev/system/，随项目一起提交，团队成员共享同一版本。
   - 用户级（全局）安装：体系本体放在 ~/.dev-system/，对这个用户的所有项目生效。
2. 让工具能发现技能：在该工具读取技能的位置，为每个 dev-* 技能目录建一个软连接，指向体系本体的 skills/<技能名>/。只链接单个 dev-* 技能目录，目标目录中已有的其他技能（例如 .agents/skills/trellis-*）保持不动。
3. 让工具能调用命令：命令文件格式与本体一致的，同样用软连接指向体系本体的 commands/<命令>.md。格式必须改的，生成文件。
4. 接入会话开始：会话开始脚本、插件、扩展的唯一副本放在体系本体的 harness/hooks/，工具目录中的对应文件是指向它的软连接。它们在运行时读取体系本体的 harness/session-start.md。钩子配置文件（settings.json、hooks.json）里可能有项目自己的设置，只追加本体系的钩子，不用软连接替换。
5. 接入多 Agent：本体 agents/ 中的角色文件开头带 frontmatter（name: dev-<角色> 和 description）。角色格式与本体一致的 Claude Code、Qoder、Antigravity CLI，在角色目录中为每个角色建软连接 dev-<角色>.md，指向体系本体的 agents/<角色>.md。Codex（TOML）和 OpenCode（需要 mode: subagent）格式不同，由同一份原文生成文件，生成时去掉原文的 frontmatter（见第 3.7 节）。
6. 在入口文件内部写入引导段（templates/dev/entry-snippet.md），指向 .dev/README.md。引导段必须写在入口文件里，不能用软连接代替。

**两类文件。**
- 工具文件：体系本体、技能、命令、角色、会话开始注入、入口引导段、安装清单。项目级安装时在项目里（.dev/system/ 和各工具目录），用户级安装时在用户主目录下（~/.dev-system/ 和各工具的用户级目录）。用户级安装不向任何项目写入文件。
- 项目资产：项目自己的 .dev/README.md、.dev/config.yaml、.dev/imports.yaml、.dev/changes/、.dev/specs/、.dev/knowledge/、.dev/glossary/、.dev/decisions/、.dev/journal/ 等，始终在项目的 .dev/ 中，由 /dev-init 生成，安装脚本不创建也不改动。用户级安装不会把项目资产放到用户主目录。

**路径改写。** 技能通过软连接读取时，读到的是体系本体中的原文。源目录中的 templates/、rules/、checklists/、harness/、commands/、agents/、skills/ 是相对体系根目录写的，直接读会从项目根目录找错位置。因此安装脚本把体系本体复制到 .dev/system/（或 ~/.dev-system/）时，改写本体中这些目录下 Markdown 文件里指向体系内部的路径：
- 项目级改为 .dev/system/...；
- 用户级改为 ~/.dev-system/...（用 --home 指定了其他主目录时写该目录的绝对路径）。~ 由 AI 在读取文件时按用户主目录理解；如果所用工具的文件读取不展开 ~，可以让它改用 $HOME/.dev-system/...。这一点没有在各工具中实测。
- 只改写前面不是字母、数字、下划线、. / ~ $ @ - 的目录名，所以 .agents/skills/、.qoder/rules/、src/templates/ 这类带前缀的路径不改。
- 指向项目资产的路径（.dev/changes/、.dev/specs/、.dev/knowledge/、.dev/README.md 等）不改写，用户级安装后仍然是项目内的 .dev/...。
- INSTALL.md、DESIGN.md、SOURCES.md、COMPARISON.md 描述的是源目录结构，不改写。
- 原文中“路径相对于本体系根目录”的说明，改写后改为“路径已写成安装后的实际位置……”。

同一项目的团队成员应当使用同一版本的技能和命令。升级体系时整体替换，不逐个文件混用不同版本。升级方法见第 3.6 节。

## 3. 安装脚本

### 3.1 语言

脚本用 Python 3 编写（scripts/install.py），只用标准库，需要 Python 3.8 或更高版本。scripts/install 是一个 bash 包装，找到 python3 后转交给 install.py。选 Python 3 的理由：macOS、多数 Linux 发行版和开发环境通常已经装有 python3；标准库能处理 JSON 配置的解析和合并、UTF-8 中文文件、路径改写和软连接；同一份脚本在 macOS、Linux 上行为一致。Windows 上用 python scripts\install.py 运行；钩子命令在 Windows 上写成 python 而不是 python3。Windows 创建软连接需要开发人员模式或管理员权限，没有权限时脚本自动退回复制。

### 3.2 用法

在解压后的体系目录中运行：

~~~bash
# 先看会写入哪些文件，不实际写入
scripts/install --tool claude --project /path/to/project --dry-run

# 项目级安装（默认范围）到一个工具
scripts/install --tool claude --project /path/to/project

# 多个工具，或全部目标
scripts/install --tool claude,codex --project /path/to/project
scripts/install --tool all --project /path/to/project

# 用户级（全局）安装，对当前用户的所有项目生效
scripts/install --tool qoder --user

# 不用软连接，全部复制（不支持软连接的环境）
scripts/install --tool all --project /path/to/project --copy

# 已有文件内容不同时，默认只报告冲突，退出码为 1。确认后可选择：
scripts/install --tool claude --project /path/to/project --force   # 覆盖内容不同的文件，或把冲突的同名目录、软连接替换为本体系的软连接
scripts/install --tool claude --project /path/to/project --merge   # 钩子配置已存在时，把本体系的 SessionStart 钩子追加进去

# system-v25 新增目标
scripts/install --tool cursor --project /path/to/project --merge     # Cursor：安装技能、规则与 .cursor/hooks.json 护栏
scripts/install --tool qoder-cn --user --merge                       # Qoder CN 用户级：落到 ~/.qoder-cn/

# system-v25 护栏开关
scripts/install --tool claude --project /path/to/project --no-guards       # 不安装运行时护栏适配
scripts/install --tool all --project /path/to/project --with-git-hooks     # 额外安装 git pre-commit / pre-push 护栏（默认不装）
~~~

| 选项 | 作用 |
|---|---|
| --tool | claude、codex、opencode、pi、agy、deepseek、qoder、qoder-cn、cursor 或 all；可重复，也可用逗号分隔 |
| --scope project\|user，或 --user | 安装范围，默认 project |
| --project | 项目根目录，默认当前目录 |
| --home | 用户主目录，默认 ~，测试时可用 |
| --copy | 不用软连接，改为复制技能、可链接的命令、可链接的角色和会话开始文件；复制的内容与本体中的文件相同 |
| --dry-run | 只列出将新建、链接、追加、合并、覆盖的文件和冲突，不写入 |
| --force | 覆盖内容不同的已有文件，或替换冲突的同名目录和指向别处的软连接；不作用于入口文件和钩子配置。升级时表示放弃这些文件的本地修改，换成新版本 |
| --merge | 钩子配置文件已存在时追加本体系的 SessionStart 钩子，保留原有内容；含注释的 JSON 不合并，报告后请手动加入 |
| --entry-file | 指定写入引导段的入口文件 |
| --no-skills / --no-commands / --no-agents / --no-hooks / --no-entry | 跳过某一部分 |
| --with-guards / --no-guards | 安装运行时硬护栏适配（默认开启）/ 不安装（system-v25，见第 4.10 节） |
| --with-git-hooks | 可选：额外安装 git pre-commit / pre-push 护栏，默认不装；仅项目级、且项目是 git 仓库时有效（system-v25） |

### 3.3 脚本做什么

1. 把体系本体复制到项目的 .dev/system/（项目级）或 ~/.dev-system/（用户级），并按第 2 节改写本体中指向体系内部的路径。
2. 在体系本体的 harness/hooks/ 中生成所需的会话开始脚本、插件和扩展。
3. 在该工具的技能目录中，为每个技能各建一个软连接（system-v18 为 30 个），指向体系本体的 skills/<技能名>/。
4. 工具支持命令文件、且命令格式与本体一致时（Claude Code、OpenCode、Qoder），为 32 个命令文件（含 COMMANDS.md）各建一个软连接，指向体系本体的 commands/。Pi 的提示词模板生成文件。
5. 角色：Claude Code、Qoder、Antigravity CLI 在角色目录中为 8 个角色各建一个软连接 dev-<角色>.md，指向体系本体的 agents/<角色>.md。Codex 生成 8 个 .toml，OpenCode 生成 8 个带 mode: subagent 的 .md。文件名都加 dev- 前缀，避免和已有角色重名。
6. 会话开始注入：在工具的钩子目录、插件目录或扩展目录中建软连接，指向体系本体 harness/hooks/ 中的文件；钩子配置（Claude Code、Codex、Qoder、Antigravity CLI）按原方式写入或合并。DeepSeek Harness 不写入，改为提示手动 /dev-start。
7. 在入口文件末尾追加引导段，用 <!-- dev-system:entry:begin --> 和 <!-- dev-system:entry:end --> 包起来。

软连接都是相对路径，例如 .agents/skills/dev-init -> ../../.dev/system/skills/dev-init，项目整体移动后仍然有效。创建软连接失败时（例如 Windows 无权限、文件系统不支持），该目录下改为复制，并在输出的“说明”中写明原因。

### 3.4 冲突和重复执行

下面是首次安装、或没有安装清单时的规则。有清单时的升级规则见第 3.6 节。

- 目标文件不存在：新建（软连接位置则新建软连接）。
- 目标文件已存在且内容相同：跳过。
- 软连接位置已有软连接，且指向正确目标：跳过。
- 软连接位置已有软连接，但指向别处：不改动，列为冲突。
- 软连接位置已有同名的真实目录或文件，且不是本体系上次安装的内容：不改动，列为冲突。
- 目标文件已存在但内容不同：不改动，列为冲突。加 --force 才覆盖或替换。
- 入口文件：只在末尾追加，原内容不变。已有带标记的引导段时跳过；已有 /dev-init 写入的、指向 .dev/README.md 的“## 开发体系”段时也跳过，不重复追加。旧版引导段只有目录引导；升级后如果入口里还是旧版，由 /dev-init 的入口检查换成新的引导段。已有引导段但内容不同时报告冲突，不改动。
- 钩子配置文件已存在：默认报告冲突。加 --merge 时在 SessionStart 数组末尾追加，原有设置和其他钩子保留。
- 重复执行结果不变。
- 有冲突或错误时退出码为 1，其余情况为 0。

### 3.5 初始化

脚本只负责安装，不创建 .dev/ 下的项目数据。安装后在项目中执行 /dev-init（没有命令时使用 dev-init 技能）：它判断仓库形态，生成 .dev/ 结构和标准文件，不覆盖已有文件；发现 OpenSpec、Trellis 等旧工具文件时建议先用 /dev-import。没有另做初始化脚本，因为 dev-init 要按项目实际情况填写模板（config.yaml、guides 索引中有需要判断的内容），脚本直接复制模板会留下占位文字。

### 3.6 安装清单和升级

**版本标识。** 体系根目录的 VERSION 文件写明体系版本（当前为 system-v15）。版本由维护者在发布新版本时更新，安装脚本只读取它。

**安装清单。** 每次安装（非 dry-run）后，脚本写入清单文件：
- 项目级：.dev/system/.install-manifest.json
- 用户级：~/.dev-system/.install-manifest.json

清单记录体系版本、安装范围、安装过的工具、安装方式（软连接或复制），以及每个已安装文件安装后的 sha256 校验值：体系本体、生成的角色（Codex、OpenCode）、Pi 提示词模板，以及 --copy 或退回复制时复制出的文件。软连接单独记录在 links 中：位置、类型（symlink 或 copy）、软连接目标、类别和使用它的工具。入口引导段单独记录两个标记之间引导段内容的校验值。路径相对于项目根目录（用户级相对于用户主目录）。清单不记录钩子配置文件（如 .claude/settings.json），因为这些文件里可能有项目自己的设置；它们继续按原有逻辑处理。清单只由脚本维护，不要手工修改；项目级安装建议随项目一起提交，这样团队成员升级时用同一份记录。

**升级。** 用新版本体系目录里的脚本，对原来的项目或用户目录再运行一次同样的安装命令。建议先加 --dry-run 看结果。有清单时按下面的规则处理：

| 情况 | 处理 |
|---|---|
| 本体、角色、生成文件仍等于清单中上次安装的校验值，新版本内容不同 | 安装后没有本地修改，直接替换为新版本 |
| 文件与上次安装的校验值不同，与新版本也不同 | 安装后被本地修改过，列为冲突，不覆盖 |
| 软连接存在且指向正确目标 | 保持不变；本体更新后，软连接自然读到新内容 |
| 新版本新增的技能或命令 | 补上对应的软连接 |
| 新版本删除的技能或命令，对应位置仍是本体系的软连接 | 移除软连接 |
| 新版本删除的技能或命令，但软连接已被换成真实目录或文件 | 保留并报告 |
| 上次安装是复制（v9 的复制安装、--copy 或退回复制），副本等于上次安装的内容 | 替换为软连接（本次用 --copy 时更新为新版本副本） |
| 上次安装是复制，副本被本地修改过 | 列为冲突，不替换为软连接 |
| 新版本新增的文件 | 新建 |
| 新版本删除的文件，安装后没有本地修改 | 列出并移除 |
| 新版本删除的文件，安装后被本地修改过 | 保留并报告 |
| 已存在、内容不同、但不在上次清单中的文件 | 列为冲突，不覆盖 |

**从 v10 升级。** v10 为 Claude Code、Qoder、Antigravity CLI 生成角色文件（.claude/agents/dev-<角色>.md、.qoder/agents/dev-<角色>.md、.agents/agents/dev-<角色>.md，用户级为对应的用户级目录），并在清单 files 中记录。v11 把这些角色改为软连接，目标是本体 agents/<角色>.md，内容与 v10 生成的文件相同。升级时，v10 生成的角色文件没有本地修改的，替换为软连接；本地修改过的保留并报告冲突，确认放弃本地修改后可加 --force 换成软连接。Codex 和 OpenCode 的角色仍是生成文件，按原规则升级。

**从 v9 升级。** v9 把技能复制到各工具目录，清单中逐个记录了这些副本。v10 升级时，未修改的副本目录或命令文件替换为软连接；本地改过的保留并报告冲突。v9 为 OpenCode 装在 .opencode/skills/、为 Pi 装在 .pi/skills/、为 DeepSeek 装在 .dsh/skills/（用户级分别是 ~/.config/opencode/skills/、~/.pi/agent/skills/、~/.gemini/config/skills/、~/.dsh/skills/）的副本，v10 不再使用这些位置，未修改的副本会被移除，留下的空目录不清理。这样 OpenCode 不会同时从两处读到同一技能。v9 的会话开始脚本把引导文字写死在脚本里，v10 改为运行时读取 harness/session-start.md；未修改的旧脚本替换为软连接。

本地修改过的文件，如果用户决定放弃本地修改、换成新版本，加 --force 再运行一次；要保留本地修改，就不处理，但这样这个文件会停留在旧内容上，需要自己把本地修改合并进新版本。冲突的位置在清单中保留上次安装的记录，所以以后再运行仍然会报告冲突。

**入口引导段。** 两个标记之间的引导段仍等于上次安装的内容时，升级时只把这一段换成新版本引导段，入口文件的其他内容不变。引导段被本地改过时报告冲突，不改动；--force 不作用于入口文件。入口里由 /dev-init 写入、没有标记的引导段不由脚本替换。

**新版本删除的文件。** 只检查上次清单中记录过、并且属于本次指定工具的文件或软连接；只升级部分工具时，不处理其他工具的文件。共用的软连接（.agents/skills/）记录了使用它的全部工具，其中任一工具在本次升级范围内时才处理。移除的是文件本身，留下的空目录不清理。

**不碰项目数据。** 升级只处理清单中记录的体系文件、各工具目录中的技能、命令、角色和注入文件，以及入口引导段。.dev/changes、.dev/specs、.dev/knowledge、.dev/glossary、.dev/decisions、.dev/journal、.dev/config.yaml、.dev/imports.yaml、.dev/README.md 等项目数据不会被改动或删除。

**旧安装。** 以前版本安装的体系没有清单。这时 .dev/system/（或 ~/.dev-system/）已存在但没有清单，脚本提示这是旧安装，按原有逻辑处理：内容相同跳过，内容不同报告冲突，不覆盖。这次运行后会写入清单；旧安装中内容不同的文件没有被替换，所以不记入清单，以后仍报告冲突，确认后可用 --force 换成新版本。

升级后清单中的版本更新为新版本。重复运行结果不变。

### 3.7 哪些是软连接，哪些是生成文件

| 内容 | 项目级位置 | 用户级位置 | 方式 | 原因 |
|---|---|---|---|---|
| 技能 | .agents/skills/<技能名>（Codex、OpenCode、Pi、agy、DeepSeek 共用）；.claude/skills/<技能名>；.qoder/skills/<技能名> | ~/.agents/skills/<技能名>（同上五个工具共用）；~/.claude/skills/<技能名>；~/.qoder/skills/<技能名> | 软连接，指向本体 skills/<技能名>/ | 技能目录格式各工具相同，都读目录下的 SKILL.md。Claude Code 和 Codex 文档写明支持软连接的技能目录；其他工具未查到明确说明 |
| 命令：Claude Code | .claude/commands/ | ~/.claude/commands/ | 软连接，指向本体 commands/ | 直接读取 Markdown，frontmatter 只需 description，与本体一致 |
| 命令：OpenCode | .opencode/commands/ | ~/.config/opencode/commands/ | 软连接 | frontmatter 用 description，与本体一致 |
| 命令：Qoder | .qoder/commands/ | ~/.qoder/commands/ | 软连接 | frontmatter 中 description 必填，本体已有 |
| 命令：Pi | .pi/prompts/ | ~/.pi/agent/prompts/ | 生成文件 | Pi 能读取原命令文件的格式（description 可选），但不能链接：Pi 只替换模板中的 $@、$1 等占位符，命令文件里没有占位符时，命令后面输入的参数不会进入提示；生成文件加上“命令参数：$@”和 argument-hint 才能带入参数 |
| 命令：Codex、agy、DeepSeek | 不安装 | 不安装 | — | 直接用技能调用 |
| 角色：Claude Code、Qoder、agy | .claude/agents/dev-<角色>.md、.qoder/agents/dev-<角色>.md、.agents/agents/dev-<角色>.md | ~/.claude/agents/、~/.qoder/agents/、~/.gemini/config/agents/ 下的 dev-<角色>.md | 软连接，指向本体 agents/<角色>.md | 文档要求 frontmatter 中 name 和 description；v11 起本体 agents/ 的原文已带这两项，可以直接链接 |
| 角色：Codex | .codex/agents/*.toml | ~/.codex/agents/*.toml | 生成文件 | 角色文件是 TOML，必需 name、description、developer_instructions；生成时去掉原文的 frontmatter，name 和 description 取自原文 |
| 角色：OpenCode | .opencode/agents/ | ~/.config/opencode/agents/ | 生成文件 | 需要 frontmatter，并加 mode: subagent；生成时去掉原文的 frontmatter，改为 description 和 mode: subagent |
| 角色：Pi、DeepSeek | 不安装 | 不安装 | — | 没有查到角色文件目录 |
| 会话开始脚本：Claude Code、Codex、Qoder | .claude/hooks/、.codex/hooks/、.qoder/hooks/ 下的 dev-system-session-start.py | 对应的用户级 hooks 目录 | 软连接，指向本体 harness/hooks/dev-system-session-start.py | 脚本是安装时生成的，本体原来没有；v10 在本体 harness/hooks/ 放一份作为唯一副本 |
| 会话开始脚本：agy | .agents/hooks/dev-system-session-start.py | ~/.gemini/config/hooks/dev-system-session-start.py | 软连接，指向本体 harness/hooks/dev-system-session-start-agy.py | 输出格式是 JSON，与其他三个工具不同，所以单独一份 |
| 会话开始插件：OpenCode | .opencode/plugins/dev-system-session-start.js | ~/.config/opencode/plugins/ | 软连接，指向本体 harness/hooks/ | 同上 |
| 会话开始扩展：Pi | .pi/extensions/dev-system-session-start.ts | ~/.pi/agent/extensions/ | 软连接，指向本体 harness/hooks/ | 同上 |
| 钩子配置 | .claude/settings.json、.codex/hooks.json、.qoder/settings.json、.agents/hooks.json | 对应的用户级配置 | 写入或合并，不链接 | 里面可能有项目或用户自己的设置 |
| 入口引导段 | CLAUDE.md 或 AGENTS.md 等 | 各工具的用户级说明文件 | 写入入口文件内部，不链接 | 引导段必须是入口文件内容的一部分 |

会话开始脚本、插件和扩展运行时读取本体的 harness/session-start.md：先按脚本自身的真实位置（软连接解析后在 <本体>/harness/hooks/）找，找不到时向上找项目的 .dev/system，再找 ~/.dev-system。所以本体中的会话开始文字更新后，注入内容随之更新。退回复制时，脚本在工具目录中，靠向上查找项目的 .dev/system 或 ~/.dev-system。

### 3.8 用户级（全局）安装

- 用户级安装只安装这套工具：体系本体在 ~/.dev-system/，技能、命令、角色、会话开始文件在各工具的用户级目录，入口引导段写进各工具的用户级说明文件，清单在 ~/.dev-system/.install-manifest.json。它不向任何项目写文件。
- 项目资产始终在各项目的 .dev/ 中。用户级安装的技能、命令、会话开始文字和入口引导段中，指向项目资产的路径仍是 .dev/...，即当前项目的 .dev/；只有指向体系内部文件的路径写成 ~/.dev-system/...。
- 用户级安装后，项目里没有任何体系文件。团队其他人克隆项目时拿不到这套技能、命令和入口引导，除非他们自己也做用户级安装。需要团队共享时，用项目级安装。
- 项目级和用户级可以同时存在。两份本体内容不同：项目级本体中的内部路径是 .dev/system/...，用户级是 ~/.dev-system/...。两边的软连接各自指向自己的本体。
- 同名技能同时出现在项目级和用户级时，各工具的处理（依据此前收集的官方文档）：
  - Qoder：项目级优先。
  - OpenCode：后注册的来源优先；注册顺序中项目 .agents/skills 晚于全局 ~/.agents/skills，所以项目级优先。
  - DeepSeek Harness：按 rank，项目 .agents/skills（200）先于用户 ~/.agents/skills（500），数值小的优先，所以项目级优先。
  - Codex：同名技能不会合并，两个都可能出现在技能选择列表中。
  - Pi：同名冲突保留先发现的一个并给出警告；文档没有写明项目级和用户级谁先发现，不确定。
  - Claude Code、Antigravity CLI：没有查到项目级与用户级同名技能的优先规则，不确定。
  - 项目级和用户级版本不同时，同一技能可能表现不同。建议一个项目只用一种安装范围，或保持两边版本一致。
  - 会话开始注入同理：项目级和用户级都装了钩子时，两边可能各注入一次。这一点没有实测。

## 4. 各工具安装

下表中“项目级”指装进一个项目，“用户级”指对当前用户所有项目生效。命令调用方式按各工具文档的写法。

### 4.0 总表

system-v10 起，技能、格式一致的命令和会话开始脚本在这些位置是指向体系本体的软连接；system-v11 起，Claude Code、Qoder、Antigravity CLI 的角色也是软连接，Codex 和 OpenCode 的角色仍是生成文件。详见第 3.7 节。

| 工具 | 技能（项目级 / 用户级） | 命令（项目级 / 用户级） | 入口说明文件 | 会话开始注入 | 角色（项目级 / 用户级） | 插件或市场 |
|---|---|---|---|---|---|---|
| Claude Code | .claude/skills/ / ~/.claude/skills/ | .claude/commands/ / ~/.claude/commands/（旧格式，仍可用），调用 /dev-start | CLAUDE.md（没有 CLAUDE.md 时可读 AGENTS.md，v2.1.277 起） | SessionStart 钩子，配置在 .claude/settings.json / ~/.claude/settings.json | .claude/agents/ / ~/.claude/agents/ | 插件和市场 |
| Codex CLI | .agents/skills/ / ~/.agents/skills/ | 不安装；自定义提示词已弃用，改用技能，调用 $dev-start | AGENTS.md / ~/.codex/AGENTS.md | SessionStart 钩子，配置在 .codex/hooks.json / ~/.codex/hooks.json | .codex/agents/*.toml / ~/.codex/agents/*.toml | 插件 |
| OpenCode | .agents/skills/ / ~/.agents/skills/（兼容读取） | .opencode/commands/ / ~/.config/opencode/commands/，调用 /dev-start | AGENTS.md / ~/.config/opencode/AGENTS.md | 插件 .opencode/plugins/ / ~/.config/opencode/plugins/（v2 插件 API） | .opencode/agents/ / ~/.config/opencode/agents/ | 插件（opencode plugin add） |
| Pi | .agents/skills/ / ~/.agents/skills/ | 提示词模板 .pi/prompts/ / ~/.pi/agent/prompts/，调用 /dev-start；技能也可用 /skill:dev-start | AGENTS.md 或 CLAUDE.md / ~/.pi/agent/AGENTS.md | 扩展 .pi/extensions/ / ~/.pi/agent/extensions/ | 没有内置子代理 | Pi 包（pi install） |
| Antigravity CLI（agy） | .agents/skills/ / ~/.agents/skills/（也读，~/.gemini/config/skills/ 优先于它） | 没有单独的命令文件；技能自动成为斜杠命令，调用 /dev-start | AGENTS.md 或 GEMINI.md / ~/.gemini/AGENTS.md | SessionStart 钩子，配置在 .agents/hooks.json / ~/.gemini/config/hooks.json | .agents/agents/ / ~/.gemini/config/agents/ | 插件和市场（agy plugin install） |
| DeepSeek Harness | .agents/skills/ / ~/.agents/skills/ | 没有查到命令文件目录；技能可用 /dev-start 调用 | AGENTS.md 或 CLAUDE.md / ~/.dsh/AGENTS.md | 没有默认开启的会话开始钩子，手动 /dev-start | 没有查到角色定义文件目录 | 插件（插件市场） |
| Qoder | .qoder/skills/ / ~/.qoder/skills/ | .qoder/commands/ / ~/.qoder/commands/，调用 /dev-start | AGENTS.md / ~/.qoder/AGENTS.md | SessionStart 钩子，配置在 .qoder/settings.json / ~/.qoder/settings.json | .qoder/agents/ / ~/.qoder/agents/ | 插件 |
| Qoder CN | 项目级同 Qoder；用户级 ~/.qoder-cn/skills/ | 项目级同 Qoder；用户级 ~/.qoder-cn/commands/ | AGENTS.md / ~/.qoder-cn/AGENTS.md | SessionStart：用户级 ~/.qoder-cn/settings.json | 用户级 ~/.qoder-cn/agents/ | 插件 |
| Cursor | .agents/skills/（共享） | 不安装命令文件；技能 / AGENTS.md | AGENTS.md | 无 SessionStart；护栏见 .cursor/hooks.json（version:1） | 无单独角色目录；用 .dev/system/agents/ | — |

### 4.1 Claude Code

- 技能：在 .claude/skills/（项目级）或 ~/.claude/skills/（用户级）为每个 skills/<技能名>/ 建软连接，指向体系本体。Claude Code 文档写明技能目录项可以是指向别处目录的软连接。技能目录名就是 /<技能名>。
- 命令：在 .claude/commands/ 或 ~/.claude/commands/ 为 commands/*.md 建软连接，指向体系本体。Claude Code 已把自定义命令并入技能，.claude/commands/ 是旧格式，仍然可用，frontmatter 只需 description，原文件不用改。
- 入口：项目有 CLAUDE.md（或 .claude/CLAUDE.md）时写进 CLAUDE.md；都没有时脚本新建 CLAUDE.md。项目只有 AGENTS.md 时，脚本把引导段追加到 AGENTS.md：Claude Code v2.1.277 起在没有 CLAUDE.md 时读取 AGENTS.md，更早版本用 --entry-file CLAUDE.md。用户级写 ~/.claude/CLAUDE.md。
- 会话开始：.claude/hooks/dev-system-session-start.py 是指向本体 harness/hooks/ 的软连接，运行时读取 harness/session-start.md 并输出引导文字；在 .claude/settings.json（用户级 ~/.claude/settings.json）的 hooks.SessionStart 中登记。SessionStart 钩子的普通文本输出会作为上下文加入会话。
- 多 Agent：在 .claude/agents/（用户级 ~/.claude/agents/）为每个角色建软连接 dev-<角色>.md，指向体系本体的 agents/<角色>.md。本体角色文件开头已有 frontmatter name 和 description，与 Claude Code 要求的格式一致。
- 初始化：/dev-init。
- 脚本：scripts/install --tool claude --project <项目>

### 4.2 Codex CLI

- 技能：在 .agents/skills/（项目级）或 ~/.agents/skills/（用户级）为每个技能目录建软连接，指向体系本体。Codex 文档写明支持软连接的技能目录。Codex 从当前目录向上到仓库根目录查找 .agents/skills。
- 命令：不安装命令文件。Codex 的自定义提示词（~/.codex/prompts）已弃用，官方建议改用技能。调用方式是 $dev-start，或用 /skills 选择。
- 入口：项目级 AGENTS.md；用户级 ~/.codex/AGENTS.md（若已有 ~/.codex/AGENTS.override.md，脚本写到该文件）。
- 会话开始：.codex/hooks/dev-system-session-start.py 是指向本体 harness/hooks/ 的软连接，登记在 .codex/hooks.json（用户级 ~/.codex/hooks.json）的 hooks.SessionStart。SessionStart 钩子的普通文本输出会作为额外的开发者上下文加入。钩子默认开启；项目级钩子只在受信任的项目中加载，新钩子首次运行前需要用户审查并信任。
- 多 Agent：生成 .codex/agents/dev-<角色>.toml，包含必需的 name、description、developer_instructions。生成时去掉本体原文开头的 frontmatter，name 和 description 取自原文。
- 初始化：$dev-init 或直接说明“执行 dev-init”。
- 脚本：scripts/install --tool codex --project <项目>

### 4.3 OpenCode

- 技能：不再单独装到 .opencode/skills/。OpenCode 兼容读取 .agents/skills 和 ~/.agents/skills，使用其中指向体系本体的软连接，与 Codex、Pi、agy、DeepSeek 共用。
- 命令：在 .opencode/commands/ 或 ~/.config/opencode/commands/ 建软连接，指向体系本体，frontmatter 用 description，原文件不用改。
- 入口：项目级 AGENTS.md；用户级 ~/.config/opencode/AGENTS.md。
- 会话开始：OpenCode 没有命令式钩子配置，用插件注入。.opencode/plugins/dev-system-session-start.js（用户级 ~/.config/opencode/plugins/）在每次模型请求前把引导文字加入系统提示。该插件按 OpenCode v2 插件 API 编写（ctx.session.hook("context")）；OpenCode v1 的插件 API 不同，v1 用户删掉该插件，改为会话开始时手动 /dev-start。
- 多 Agent：生成 .opencode/agents/dev-<角色>.md，frontmatter 为 description 和 mode: subagent。生成时去掉本体原文开头的 frontmatter。
- 初始化：/dev-init。
- 脚本：scripts/install --tool opencode --project <项目>

### 4.4 Pi

用户说的 pi，按 Mario Zechner 的 Pi 编码代理处理。依据：OpenSpec 的工具列表把 pi 和 oh-my-pi 分成两项，pi 对应 .pi/skills 和 .pi/prompts；Pi 的仓库现在位于 earendil-works/pi，npm 包为 @earendil-works/pi-coding-agent，README 链接到作者的说明文章。如果用户指的是 Oh My Pi（omp），它用 .omp/ 目录，本说明不适用。

- 技能：不再单独装到 .pi/skills/。Pi 支持 .agents/skills/ 和 ~/.agents/skills/，使用其中指向体系本体的软连接。项目级技能在项目被信任后才加载。
- 命令：commands/*.md 改写为提示词模板，生成为文件放到 .pi/prompts/ 或 ~/.pi/agent/prompts/，文件名就是命令名，不用软连接（原因见第 3.7 节）。脚本把 frontmatter 改为 description 和 argument-hint，并在正文开头加一行“命令参数：$@”，把命令后面的文字带入。
- 入口：项目级 AGENTS.md（Pi 也读 CLAUDE.md）；用户级 ~/.pi/agent/AGENTS.md。
- 会话开始：Pi 没有命令式钩子，用扩展。.pi/extensions/dev-system-session-start.ts（用户级 ~/.pi/agent/extensions/）在 session_start 后的第一次 before_agent_start 注入一条引导消息，每个会话只注入一次。
- 多 Agent：Pi 默认不带子代理，没有查到角色定义目录。角色定义保留在体系本体的 agents/，由主会话按需读取。
- 初始化：/dev-init。
- 脚本：scripts/install --tool pi --project <项目>

### 4.5 Antigravity CLI（agy）

AGY 按 Google Antigravity 的命令行工具 Antigravity CLI 处理。依据：官方文档中命令行工具名为 agy（如 agy plugin、agy agents），并有 /agy-customizations 命令。Antigravity 还有 App 和 IDE，它们的技能目录大体相同，但插件和旧工作流的位置不同；本节按 CLI 写。

- 技能：在 .agents/skills/（项目级）或 ~/.agents/skills/（用户级）建软连接，指向体系本体。用户级不用 ~/.gemini/config/skills/，因为 Antigravity 也读 ~/.agents/skills/。旧的 .agent/skills 仍兼容。
- 命令：不安装命令文件。技能会自动成为斜杠命令 /<技能名>。旧的 workflows 已弃用，官方建议迁移到技能。OpenSpec 曾写入 .agent/workflows/，这里不沿用。
- 入口：项目级 AGENTS.md（也读 GEMINI.md）；用户级 ~/.gemini/AGENTS.md。
- 会话开始：.agents/hooks/dev-system-session-start.py 输出 {"injectSteps": [{"systemMessage": {"systemMessage": "…"}}]}；登记在 .agents/hooks.json（用户级 ~/.gemini/config/hooks.json）的 SessionStart 下。SessionStart 的处理程序直接列在事件下，不使用 matcher 分组。
- 多 Agent：在 .agents/agents/（用户级 ~/.gemini/config/agents/）为每个角色建软连接 dev-<角色>.md，指向体系本体的 agents/<角色>.md。本体角色文件开头已有 frontmatter name 和 description。
- 初始化：/dev-init。
- 脚本：scripts/install --tool agy --project <项目>

### 4.6 DeepSeek Harness

DeepSeek Harness 是 DeepSeek 开源的代理运行框架（仓库 deepseek-ai/deepseek-harness，命令 dsh），基于“一切皆插件”的架构，有桌面应用和 Web 界面。

- 技能：不再单独装到 .dsh/skills/。它也读 .agents/skills/ 和 ~/.agents/skills/，使用其中指向体系本体的软连接。技能放在技能根目录的下一层，不支持更深层的嵌套。frontmatter 必须有 name 和 description，name 为 kebab-case。
- 命令：没有查到用户可编写的命令文件目录；命令由插件注册。用户输入中的 /<技能名> 会直接加载该技能，所以用 /dev-start 调用。
- 入口：项目级 AGENTS.md 或 CLAUDE.md；用户级 ~/.dsh/AGENTS.md。
- 会话开始：没有查到默认开启的会话开始钩子。有一个实验性的 Claude Code 钩子桥接包，需要另外挂载并指定配置文件，脚本不配置它。会话开始时手动 /dev-start。
- 多 Agent：有子代理能力，但代理预设是 Cordis YAML 插件组合，没有查到按角色定义文件放置的目录。角色定义保留在体系本体的 agents/。
- 初始化：/dev-start 之后执行 /dev-init。
- 脚本：scripts/install --tool deepseek --project <项目>

### 4.7 Qoder

Qoder 有 IDE、CLI 和桌面端，三者的技能、命令、角色都放在 .qoder/ 下，本节的落点对三者通用。

- 技能：在 .qoder/skills/ 或 ~/.qoder/skills/ 为每个技能目录建软连接，指向体系本体。
- 命令：在 .qoder/commands/ 或 ~/.qoder/commands/ 建软连接，指向体系本体。frontmatter 中 description 必填，原文件不用改。调用 /dev-start。
- 入口：项目级 AGENTS.md；用户级 ~/.qoder/AGENTS.md。Qoder IDE 需要开启 AGENTS.md 兼容。
- 会话开始：.qoder/hooks/dev-system-session-start.py 输出引导文字；登记在 .qoder/settings.json（用户级 ~/.qoder/settings.json）的 hooks.SessionStart。SessionStart 钩子写到 stdout 的文本会成为新会话的上下文。
- 多 Agent：在 .qoder/agents/（用户级 ~/.qoder/agents/）为每个角色建软连接 dev-<角色>.md，指向体系本体的 agents/<角色>.md。本体角色文件开头已有 frontmatter name 和 description。
- 初始化：/dev-init。
- 脚本：scripts/install --tool qoder --project <项目>
- 用户的参考工具（Harness 工具箱）本身就放在 .qoder/ 下。安装不会覆盖其中已有文件；项目已有 .qoder/ 内容时，初始化交给 /dev-init，由其建议先用 /dev-import。
- Qoder CN（system-v25）：请使用独立目标 `qoder-cn`，不要用 `qoder` 目标代替。项目级与 Qoder 共用 `.qoder/`；用户级落到 `~/.qoder-cn/`（含 settings.json、skills/、commands/、agents/、hooks/、AGENTS.md）。详见第 4.9 节。执行方式的能力见 harness/manager.md。

### 4.8 Cursor（system-v25）

- 技能：项目级 `.agents/skills/`（与 Codex/OpenCode 共享约定）或按安装脚本落点；命令文件**不**安装，用 Agent 技能或 `AGENTS.md` 引导。
- 护栏：`.cursor/hooks.json` 必须含 `"version": 1`，事件名为小驼峰：`preToolUse`、`beforeSubmitPrompt`。适配脚本在 `.cursor/hooks/`（`cursor-pretool.sh`、`cursor-prompt.sh` 等）。
- 会话开始：无标准 SessionStart 命令钩子；依赖 `AGENTS.md` / 规则；护栏钩子与会话引导分离。
- 安装示例：`python3 scripts/install.py --tool cursor --project . --merge`

### 4.9 Qoder CN（system-v25）

- 安装目标名：`qoder-cn`。
- **用户级**落点：`~/.qoder-cn/`（含 `settings.json`、`skills/`、`commands/`、`AGENTS.md`）；脚本会探测该目录。
- **项目级**：与国际版共用 `.qoder/`（技能/命令/钩子），避免同一仓库两套项目配置分叉。
- 动态工作流目录差异：国际版 `~/.qoder/workflows`，国区 `~/.qoder-cn/workflows`；项目级均为 `.qoder/workflows`。
- 安装示例：`python3 scripts/install.py --tool qoder-cn --scope user --merge`

### 4.10 运行时硬护栏（system-v25）

- 核心：`scripts/guard.py`（也可经 `.dev/system/scripts/guard.py`）。默认模式 **observe**（只警告）；项目 `.dev/config.yaml`：

```yaml
guard:
  mode: observe   # 或 block
  rules:
    block-prompt-secrets: true
    block-dangerous-commands: true
    block-read-write-secrets: true
    block-edit-key-files: true
  key_files:
    - .dev/config.yaml
    - .github/workflows/**
```

- 四类规则：提示词密钥、危险命令（含与 `dev-finish` 一致的强推保护）、敏感文件读写、关键文件编辑。
- 安装开关：`--with-guards`（默认开）、`--no-guards`、`--with-git-hooks`（**默认不装**；装上后为所有宿主共用的 pre-commit/pre-push 兜底）。
- **边界（务必知晓）**：经 shell 重定向或脚本内部写文件，不一定被 Write/Edit 类钩子拦住；护栏是减损层，不是沙箱。异常或解析失败时会明确警告，并按模式安全处理，避免卡死会话。

### 4.11 手动安装步骤（不用脚本时）

以项目级为例，用户级把 .dev/system 换成 ~/.dev-system，把路径换成上表的用户级位置：

1. 复制整个体系目录到 .dev/system/。把 .dev/system 下 skills/、commands/、agents/、rules/、checklists/、harness/、templates/ 中 Markdown 文件里相对体系本体的 templates/、rules/、checklists/、harness/、commands/、agents/、skills/ 改为 .dev/system/ 下的对应路径（用户级改为 ~/.dev-system/）。不要改 .dev/changes/ 等项目资产路径。
2. 在该工具的技能目录中，为 .dev/system/skills/ 下每个技能目录建软连接：ln -s ../../.dev/system/skills/<技能名> <技能目录>/<技能名>。只链接 dev-* 技能，不动已有的其他技能。
3. Claude Code、OpenCode、Qoder：在命令目录中为 .dev/system/commands/*.md 建软连接。Pi：按 4.4 生成提示词模板文件。
4. 角色：Claude Code、Qoder、Antigravity CLI 在角色目录中建软连接：ln -s ../../.dev/system/agents/<角色>.md <角色目录>/dev-<角色>.md（.agents/agents/ 同样是 ../../.dev/system/agents/）。Codex、OpenCode 按 4.2、4.3 由本体 agents/ 的原文生成文件，去掉原文开头的 frontmatter。
5. 按 3.7 节准备会话开始脚本；手动安装时可以把脚本直接放在工具的钩子目录，并让它能找到 .dev/system/harness/session-start.md。按 4.1–4.7 登记钩子配置；没有的工具，在会话开始时手动 /dev-start。
6. 把 templates/dev/entry-snippet.md 的引导段追加到入口文件末尾。
7. 执行 /dev-init 初始化 .dev/。

手动安装不会生成安装清单。之后第一次用安装脚本安装时，会按旧安装处理（见第 3.6 节），并写入清单。

## 5. 初始化项目目录

安装完成后，在项目中执行 /dev-init（或 dev-init 技能）：

1. 判断仓库形态：单仓库、单仓库多包或多仓库。多仓库时确定规划仓，.dev/ 放在规划仓，各代码仓库写 .dev-link.yaml。
2. 检查已有内容：已有 .dev/ 时只补缺失文件；发现 OpenSpec、Trellis、Superpowers、Matt 技能、参考工具或旧版体系留下的文件时，转入 /dev-import。
3. 创建 .dev/ 标准结构：.dev/changes/、.dev/changes/archive/、.dev/specs/、.dev/knowledge/（含 guides/）、.dev/glossary/、.dev/decisions/、.dev/journal/，以及可选的 .dev/wiki/。
4. 生成标准文件：.dev/README.md、.dev/config.yaml、.dev/knowledge/guides/index.md 和入口引导段；其余文件按需生成（见 dev-init 的生成表）。
5. 可选：整理项目初始约定，写入 .dev/knowledge/<包>/<层>/。
6. 生成后检查：文件存在、链接有效、没有占位文字、没有覆盖已有文件、没有敏感信息。
7. 入口可达性检查：从项目入口文件能到 .dev/README.md，从 .dev/README.md 能到各索引。
8. 汇报结果和下一步。


5. 空仓库或缺少构建入口时，/dev-init **只提示**可运行 /dev-scaffold，自己不生成产品代码。
6. 多仓库从零搭建时按 S0–S3（空规划仓 / 仅清单 / 平铺待归拢 / 已有 repos/）对账，结果写入 config.yaml 的 repositories，不另建 service-map.yaml。

## 6. 导入已有工具文件

执行 /dev-import（或 dev-import 技能）：找出来源 → 按映射表对应 → 检查冲突 → 判断导入提示中的常见情况（引用改写、空文件、状态不一致、名称不同、不导入的文件） → 把映射和冲突给用户确认 → 写入，并在 .dev/imports.yaml 记录每个导入文件的来源和导入时的校验值 → 核对没有丢内容。原文件默认保留；导入后 .dev/ 是导入内容唯一继续修改的地方。以后再次导入时，按 .dev/imports.yaml 逐个比较来源当前内容、导入时校验值和 .dev/ 当前内容。映射表和详细规则见 skills/dev-import/SKILL.md。

## 7. AI 怎样学会这套目录

- 会话开始只注入很短的引导：读 .dev/README.md，按“何时必读”读取当前阶段需要的索引。
- 各阶段技能正文已经写明本阶段要读哪些文件和要遵守哪些约束，AI 不需要预先读完 rules/ 和全部经验库。
- 索引列出文件、用途和何时必读，指向具体文件。详见 harness/HARNESS.md 第 2 节。

## 8. 会话接续工具（system-v12）

scripts/sessions.py 随体系本体安装：项目级在 .dev/system/scripts/，用户级在 ~/.dev-system/scripts/。它只用 Python 3 标准库，只读各工具的会话存储，从不写入、修改或删除其中的文件。

用法：
- python3 <脚本> list [--tool 工具] [--limit N] [--all-projects] [--json]：列出当前项目的近期会话，包括工具、会话 id、最后更新时间、工作目录、标题或首条用户消息。
- python3 <脚本> brief <工具> <会话id> [--out 文件 | --record [变更名]]：提取接续简报。默认写到操作系统临时目录下的 dev-session-briefs/；--record 只在用户要求记录时使用，写到项目 .dev/changes/<变更名>/。
- python3 <脚本> sources：列出各工具的会话存储位置、恢复命令和来源。
- python3 <脚本> state：列出项目中未归档变更的状态，并标出是否有知识转储 context.md。

| 工具 | 会话存储位置 | 同一工具中的恢复方式 | 来源与核实情况 |
|---|---|---|---|
| Claude Code | ~/.claude/projects/<工作目录中非字母数字字符换成 ->/<会话id>.jsonl；CLAUDE_CONFIG_DIR 可改根目录 | claude --resume <会话id>；最近一个：claude --continue | 官方文档 Manage sessions。已核实 |
| Codex | $CODEX_HOME/sessions（默认 ~/.codex/sessions）下的 rollout-*.jsonl | codex resume <会话id>；最近一个：codex resume --last | 官方文档 App troubleshooting、CLI reference。已核实 |
| OpenCode | ~/.local/share/opencode/opencode.db；OPENCODE_DB 可改位置 | 交互界面 /sessions（或 Ctrl+X L）；opencode run --session <会话id>；opencode mini --session <会话id> | 官方文档 Troubleshooting、CLI commands、TUI。已核实。数据库表结构（session、message、part）官方文档未写，依据 Trellis 源码中对 OpenCode 存储的读取实现；以只读、immutable 方式打开 |
| Pi | ~/.pi/agent/sessions/--<路径>--/<时间>_<会话id>.jsonl | pi --session <会话id>；最近一个：pi --continue；会话中 /resume | 官方文档 Sessions and Context、Session Format。已核实 |
| Antigravity CLI | ~/.gemini/antigravity-cli/brain/<会话id>/.system_generated/logs/transcript.jsonl | agy --conversation <会话id>；最近一个：agy -c；会话中 /resume <会话id> | 位置见官方文档 Hooks 的 transcriptPath 说明，恢复方式见 Resume command。已核实。记录各字段和会话所属工作目录的索引官方未公开：工作目录先查官方说明的 cache/last_conversations.json，再参考第三方描述的 history.jsonl；确定不了工作目录的会话不列入本项目，会给出说明 |
| DeepSeek Harness | $DSH_HOME/sessions（默认 ~/.dsh/sessions）/<项目目录>--/<会话id>/session.vN.jsonl 或 .jsonl.zstd | dsh tui --resume <会话>；非交互 dsh --profile headless --session-id <会话id> | 本地克隆的源码：bundle/base 配置、session-persistence-jsonl、docs/cli-help.md。已核实。默认 zstd 压缩；Python 3.14 以下的标准库不能解压，此时尝试系统 zstd 命令，都没有时说明无法读取 |
| Qoder | ~/.qoder/projects/<处理后的项目路径名>/<会话id>.jsonl；QODER_CONFIG_DIR 可改根目录 | qoder --resume <会话id>；最近一个：qoder --continue；会话中 /resume | 官方文档 Session Management。已核实。记录各字段官方未公开，按与 Claude Code 相近的结构尽力解析 |

某个工具的存储读不出来时，脚本给出说明，其余工具照常列出；接续时退回用 .dev/changes 的文件和 git（dev-continue）。

知识转储：dev-dump 把转储写到项目的 .dev/changes/<变更名>/context.md，没有对应变更时写到 .dev/journal/ 下。用户级安装也不把转储写到用户主目录。v12 没有接入压缩前钩子，原因见 DESIGN.md 的 v12 补充。

## 9. 压缩前自动快照与接续简报（system-v13）

接续简报：brief 输出中“在同一工具中恢复”一行的 <会话id>、<会话> 已换成实际会话 id，可以直接复制。sources 仍列出带占位符的命令形式。

压缩前自动快照：sessions.py 新增 snapshot 子命令，由压缩前钩子或插件调用，把当前会话只读提取成自动快照，写入项目：
- 只有一个进行中的变更（状态不是“已完成”“已归档”的未归档变更）：.dev/changes/<变更名>/context-auto.md
- 没有进行中的变更：按 dev-dump 的规则写 .dev/journal/ 下；.dev/journal/ 下只有一个开发者目录时写到该目录
- 有多个进行中的变更：不猜测属于哪一个，写 .dev/journal/context-auto.md，并在文件中说明

快照开头标明是自动提取、未经整理，不替代模型整理的 context.md；已遮盖敏感信息。项目目录就是用户主目录时不写。snapshot 不向标准输出写内容，出错只写标准错误并以 0 退出，不影响压缩。可以手动运行：echo '{"session_id":"<会话id>"}' | python3 <脚本> snapshot --tool <工具>。

| 工具 | 压缩前时机 | v13 的接入 | 依据 |
|---|---|---|---|
| Claude Code | PreCompact 命令钩子；输入含 session_id、transcript_path、cwd、trigger | .claude/settings.json 增加 PreCompact，运行 sessions.py snapshot --tool claude | 官方 Hooks 参考 |
| Codex | PreCompact 命令钩子；公共输入含 session_id、transcript_path、cwd | .codex/hooks.json 增加 PreCompact | 官方 Hooks 文档 |
| Qoder | PreCompact 命令钩子；公共输入含 session_id、transcript_path、cwd | .qoder/settings.json 增加 PreCompact | 官方 CLI hooks reference |
| Pi | 扩展事件 session_before_compact；ctx.sessionManager 提供 getSessionId()、getSessionFile() | 会话开始扩展增加该事件处理，调用 snapshot | 官方 Extensions 文档 |
| OpenCode | v2 插件钩子 ctx.session.hook("compaction")，在生成检查点摘要的模型请求前运行；事件类型 SessionContextHook 含 sessionID | 会话开始插件增加该钩子，调用 snapshot。v1 插件不接入 | 官方 v2 插件文档 |
| Antigravity CLI | 钩子事件只有 SessionStart、PreToolUse、PreInvocation、PostInvocation、Stop，没有压缩前事件 | 不接入，保留提前转储 | 官方 Hooks 文档 |
| DeepSeek Harness | Claude Code、Codex 钩子兼容层都不支持 PreCompact | 不接入，保留提前转储 | 源码 packages/experimental/hooks-claude-code、hooks-codex 的 README |

Claude Code 会把 PreCompact 钩子的标准输出当作压缩摘要的指示，所以 snapshot 保持标准输出为空。Codex 的钩子首次使用或定义变化后需要在 /hooks 中确认信任。以上都没有在真实工具中触发压缩验证，只在模拟钩子输入和 Node 中模拟调用插件、扩展验证。

安装：钩子配置文件不存在时，同时写入 SessionStart 和 PreCompact。配置文件已存在且已有本体系的 SessionStart 钩子（例如从 v12 升级）时，只追加 PreCompact，原有内容保留。配置文件已存在但没有本体系的 SessionStart 钩子时，仍按原规则处理：不加 --merge 报冲突、不改动；加 --merge 时追加。含注释的配置不合并。用户级安装时钩子调用 ~/.dev-system/scripts/sessions.py，安装本身不往项目里写文件；快照在之后压缩时才写入项目。

从 v11 升级：v12 新增 skills/dev-session/、skills/dev-dump/、commands/dev-session.md、commands/dev-dump.md、scripts/sessions.py、templates/context-dump.md，并修改了 dev-continue 技能和命令、harness/session-start.md、harness/state-reminders.md、templates/state.yaml、templates/dev/README.md 和说明文档。新增文件直接新建，并补上对应的软连接；修改过的文件按第 3.6 节的清单规则处理，本地修改过的列为冲突，不覆盖。

从 v12 升级到 v13：sessions.py 的 snapshot、钩子配置中的 PreCompact、Pi 扩展和 OpenCode 插件中的压缩前处理随升级写入。修改过的体系文件、命令、技能按第 3.6 节的清单规则处理，本地修改过的列为冲突，不覆盖。

## 10. 变更管理脚本、日期目录与当前变更记录（system-v14）

scripts/changes.py 随体系本体安装：项目级在 .dev/system/scripts/，用户级在 ~/.dev-system/scripts/。它只用 Python 3 标准库，只读写项目的 .dev/。在项目根目录运行；不在根目录时用 --project 指定。它从当前目录向上找 .dev/，多仓库时沿代码仓库的 .dev-link.yaml 找规划仓。找不到 .dev/ 时不创建任何东西。

用法：
- python3 <脚本> list [--all] [--json]：列出未归档变更，标出当前变更、无日期前缀的目录和父子关系；--all 包括已归档变更。
- python3 <脚本> current [show | set <变更> | clear] [--session 键]：查看、设置或清除当前变更。--session 为该会话单独记录到 .dev/.runtime/sessions/<键>。
- python3 <脚本> new <变更名> [--date YYYY-MM-DD] [--parent 父变更] [--priority P] [--creator 人] [--assignee 人] [--level 级别] [--scenario 场景] [--no-current]：创建 .dev/changes/<YYYY-MM-DD>-<变更名>/ 和 state.yaml（v15 起不复制 templates/state.yaml，只写已知字段：change、phase 为规格、status 为进行中、next、tasks 计数、created、updated，以及通过参数给出的 level、scenario、priority、creator、assignee 和 parent；不含 <...> 占位文字，其余字段由后续步骤补写），默认把它记为当前变更。同名变更已存在（包括不带日期的同名目录）时拒绝创建。
- python3 <脚本> link <父变更> <子变更>...：在双方的 state.yaml 中记录父子关系。
- python3 <脚本> archive <变更> [--date YYYY-MM-DD] [--dry-run]：把变更目录移到 .dev/changes/archive/。目录名已以 YYYY-MM-DD- 开头时保持原名；否则加上日期。目标已存在时不移动。移动后把 state.yaml 标记为“已归档”，没有 completed 时写入日期，并清除指向它的当前变更记录。不合并增量规格，合并仍按 dev-archive 的步骤做。
- python3 <脚本> summary [<变更>]：当前变更或指定变更的简短摘要：阶段、状态、任务完成数、下一步、元数据、父子关系、转储和快照是否存在、其他进行中的变更、git 概况。
- python3 <脚本> resolve <名称>：把变更名解析成目录，带日期和不带日期的都能匹配。

变更名参数可以写完整目录名，也可以写不带日期的变更名。

当前变更记录位于项目的 .dev/.runtime/，是项目本地运行状态。v15 起，changes.py 创建当前变更记录时，如果项目根目录的 .gitignore 还没有忽略 .dev/.runtime/，就在末尾追加一行 .dev/.runtime/；没有 .gitignore 时新建一个只含这一行的文件。已有的行不改，不忽略整个 .dev/。已有更宽的规则（如 .dev/、.dev/.runtime、**/.runtime/）覆盖它时不再追加。用户级安装在安装时不写项目；这一步在之后于项目中运行 changes.py 时才发生。

压缩前自动快照：有多个进行中的变更时，如果会话级记录（按钩子给出的会话 id）或 .dev/.runtime/current-change 指向其中一个进行中的变更，快照写入该变更目录；否则仍写 .dev/journal/context-auto.md。sessions.py brief --record 不带变更名、且有多个未归档变更时，也使用这个记录；--record 的变更名可以不带日期前缀。

从 v13 升级到 v14：新增 scripts/changes.py。修改过的体系文件包括 rules/00-general.md、rules/02-spec-writing.md、rules/07-memory.md、dev-spec、dev-archive、dev-start、dev-continue、dev-status、dev-dump、dev-session、dev-import、dev-init、dev-docs 的技能和命令、harness/HARNESS.md、harness/session-start.md、checklists/archive-and-memory.md、templates/state.yaml、templates/dev/README.md、templates/dev/entry-snippet.md、scripts/sessions.py 和说明文档。新增文件直接新建；修改过的文件按第 3.6 节的清单规则处理，本地修改过的列为冲突，不覆盖。升级不改动项目已有的变更目录，也不创建 .dev/.runtime/。已写入入口文件的引导段属于入口引导段记录，按原有规则处理。

## 11. system-v15 的修正

- **新建的 state.yaml 不留占位文字。** 见第 10 节 new 的说明。templates/state.yaml 仍作为参考模板保留占位说明。
- **state.yaml 的读写。** changes.py 用标准库按 templates/state.yaml 记录的结构解析和更新：顶层映射、嵌套映射（workspace、tasks、paused、verification、review）、标量列表（skipped、children）、映射列表（approvals、agents、sessions）和简单的流式列表 [a, b]。更新时保留注释、空行、键的顺序和未知键，写回后重新读取并核对目标字段。遇到锚点、别名、标签、多行字符串、流式映射、制表符缩进、异常缩进、重复键等支持范围以外的写法时，脚本停止并报告，不改写文件；归档在移动目录之前就做这个检查。list 遇到这种文件时照常列出目录，相关字段显示为 ?。
- **脚本的可执行权限。** 安装脚本给体系本体 scripts/ 下以 shebang（`#!`）开头、内容与本次体系一致的文件加上可执行权限。system-v25 实际为：changes.py、dashboard.py、external_agents.py、guard.py、install、install.py、runner.py、sessions.py（scripts/tests/ 下的测试文件不处理），项目级和用户级都一样；升级时内容相同但缺少可执行权限的脚本也会补上。两种调用方式都可以：python3 <脚本路径> <参数>，或直接 <脚本路径> <参数>。
- **.gitignore。** 见上文当前变更记录一段。
- **新建变更目录。** dev-spec 和其他可能新建变更目录的技能、命令（dev-clarify、dev-explore、dev-research、dev-prototype、dev-debug 紧急模式、dev-refactor）都要求用 changes.py new 创建 <YYYY-MM-DD>-<变更名>/，不得按路径写法 .dev/changes/<变更名>/ 新建不带日期的目录。路径写法 .dev/changes/<变更名>/ 只指这个变更已有的目录，带不带日期前缀都算。已有的不带日期目录不自动改名。
- **流程衔接。** 路由表中中等级的路径补上 dev-plan，与 dev-spec 结束时交给 dev-plan、dev-plan 确认后进入 dev-implement 一致。dev-spec 和 rules/02-spec-writing.md 的变更目录文件表中，增量规格的位置由 .dev/specs/<能力路径>/spec.md 改为变更目录内的 specs/<能力路径>/spec.md。

从 v14 升级到 v15：没有新增或删除文件。修改过的体系文件按第 3.6 节的清单规则处理，本地修改过的列为冲突，不覆盖。升级不改动项目已有的变更目录、state.yaml 和 .gitignore。

## 12. system-v16 的新增内容

- 新增文件：harness/manager.md（管理者、执行方式、上下文、经验候选）、harness/scenarios.md（场景说明）、DISCUSSION-v16.md（讨论整理）。它们在体系本体中，安装脚本复制整个体系目录，所以会随本体安装；正文中的 harness/ 路径会改写成安装后的位置。
- 没有新增命令或技能，命令和技能的安装位置不变。
- state.yaml 新增可选字段 execution，记录用户选择的执行方式。changes.py 保留未知键，不需要改脚本。
- 变更目录中可能新增 review-requirements.md、review-design.md、review-plan.md。代码审查仍写 review.md。
- 脚本没有改动。

从 v15 升级到 v16：修改过的体系文件按第 3.6 节的清单规则处理，本地修改过的列为冲突，不覆盖。升级不改动项目已有的变更目录和 state.yaml。

## 13. system-v17 的新增内容

- 新增文件：DISCUSSION-v17.md（讨论整理）。没有新增命令或技能，安装位置不变。
- 项目 .dev/config.yaml 可以有可选段 execution（default、external、review_depth、silent），由 /dev-init 在新建 config.yaml 时写入实际值。已有项目的 config.yaml 不覆盖，也不自动补写这一段；没有这一段时按没有项目默认处理。
- state.yaml 的可选 execution 可以增加 external、external_required、review_depth、silent、revisions、fallback，只在有选择时写入。changes.py 保留未知键，不需要改脚本。
- 两个或三个审查者审查设计或计划时，变更目录中可能新增 review-design-architect.md、review-design-gaps.md、review-design-third.md、review-plan-architect.md、review-plan-gaps.md、review-plan-third.md。合并结论仍写 review-design.md、review-plan.md。
- 脚本没有改动。sessions.py 仍然只读取已保存的会话用于接续，不启动外部审查。

从 v16 升级到 v17：修改过的体系文件按第 3.6 节的清单规则处理，本地修改过的列为冲突，不覆盖。升级不改动项目已有的变更目录、state.yaml 和 config.yaml。

## 14. system-v18 的新增内容

- 新增技能 dev-improve（改进体系技能），安装方式和位置与其他 dev-* 技能相同：在技能目录中建软连接指向体系本体的 skills/dev-improve/。它没有对应命令。
- 新增可选入口命令 /dev（commands/dev.md），调用 dev-router。安装命令文件的工具（Claude Code、OpenCode、Qoder、Pi）会像其他命令一样安装它；Codex、Antigravity CLI、DeepSeek Harness 不安装命令文件，没有 /dev，直接描述要做的事仍然有效。原有 31 个命令保留。现在共 32 个命令、30 个技能。
- 新增脚本 scripts/dashboard.py：生成 .dev/ 的只读中文管理页面，默认写到 .dev/.runtime/dashboard.html。随体系本体安装，和 changes.py、sessions.py 放在一起，安装时加上可执行权限。它不会被安装、初始化或钩子自动运行，只在用户要求查看页面时手动运行。
- 入口引导段 templates/dev/entry-snippet.md 改为把“直接描述要做的事”写成默认入口。已安装项目里的旧引导段不会被升级自动替换；需要时可以按新模板更新，更新前先给用户看改动。
- 脚本 changes.py、sessions.py、install.py 没有改动。

从 v17 升级到 v18：新增的技能和命令按第 3.6 节补上软连接；修改过的体系文件按清单规则处理，本地修改过的列为冲突，不覆盖。升级不改动项目已有的变更目录、state.yaml、config.yaml 和其他项目数据。用户通过 dev-improve 修改过的体系文件同样按本地修改处理。

## 15. system-v21 的改动

- 新增清单 checklists/security-review.md：/dev-review 各阶段的安全审查清单。安装时随 checklists/ 目录一起复制到体系本体，不需要单独安装。
- 修改过的体系文件：skills/dev-review、dev-archive、dev-finish、dev-release 的技能及其命令文件，skills/dev-router 及 commands/dev.md、commands/dev-route.md，checklists/spec-review.md、checklists/code-review.md、checklists/archive-and-memory.md，rules/05-verification-review.md、rules/08-levels.md，harness/manager.md、harness/HARNESS.md，templates/review-report.md、templates/release-checklist.md、templates/dev/README.md，scripts/dashboard.py，commands/COMMANDS.md，以及说明文档。修改过的文件按第 3.6 节的清单规则处理，本地修改过的列为冲突，不覆盖。
- scripts/dashboard.py：默认改为在前台启动只监听 127.0.0.1 的本机只读服务，打印页面地址；加 --static 或 --output 时按原来的方式导出静态页面。仍然只在用户要求查看页面时手动运行，安装、初始化、钩子都不启动它。安装时照旧加上可执行权限。
- 没有新增命令或技能，仍是 32 个命令、30 个技能。
- 第 14 节中“默认写到 .dev/.runtime/dashboard.html”是 v18 当时的做法；v21 起默认启动本机只读服务，静态导出改为备用。

从 v20 升级到 v21：新增的清单随体系本体复制；修改过的体系文件按清单规则处理。升级不改动项目已有的变更目录、state.yaml、config.yaml 和其他项目数据。

## 16. system-v22 的改动

- 修改过的体系文件：scripts/dashboard.py，rules/07-memory.md，skills/dev-learn、dev-archive 的技能及其命令文件，checklists/archive-and-memory.md，templates/change/progress.md，harness/manager.md、harness/HARNESS.md，以及说明文档。修改过的文件按第 3.6 节的清单规则处理，本地修改过的列为冲突，不覆盖。
- scripts/dashboard.py 的用法不变：默认启动本机只读服务，--static 或 --output 导出静态页面。变化只在页面内容的显示方式。
- templates/change/progress.md 增加“记忆写回判断”小节，只影响之后新建的变更；已有变更的 progress.md 不改，dev-learn 记录术语表判断时可以直接加一行。
- 没有新增命令或技能，仍是 32 个命令、30 个技能。
- 升级不会自动给已有项目补写术语表。已有项目的术语表为空时，在下一次 dev-learn 判断时按新规则补收。

从 v21 升级到 v22：修改过的体系文件按清单规则处理。升级不改动项目已有的变更目录、state.yaml、config.yaml 和其他项目数据。

## 17. system-v24 的改动

- system-v24：对抗审计写在审查相关说明中；另增 scripts/runner.py、/dev-agents 与角色配置能力。

- 新增 scripts/external_agents.py（含 roles/set-role/family-check）与 scripts/runner.py（会话接力），随体系本体安装：项目级在 .dev/system/scripts/，用户级在 ~/.dev-system/scripts/。它只用 Python 3 标准库，维护本机外部编码工具清单 ~/.dev-system/external-agents.yaml。
- 安装脚本在安装或升级完成后（非 dry-run）自动运行一次 external_agents.py refresh，刷新本机清单。这一步不提问，失败也不影响安装结果。dry-run 只提示，不扫描、不写入。
- 项目级安装时，~/.dev-system/ 可能还不存在；这时只为这个清单创建 ~/.dev-system/，不在其中安装体系本体。清单不写进项目的 .dev/。
- 清单记录工具名、命令名、可执行文件的实际路径、非交互调用方式、扫描时间、体系版本和扫描原因。不记录登录状态、凭据或密钥。
- 手动操作：
~~~bash
scripts/external_agents.py scan      # 清单不存在时扫描并写入；已存在时只列出
scripts/external_agents.py list      # 列出清单
scripts/external_agents.py refresh   # 重新扫描
scripts/external_agents.py check     # 只检查；需要重新扫描时退出码为 3
~~~
- /dev-init 判断本机有没有其他可用的编码工具时，读这份清单；清单不存在时运行 scan 生成。不因此增加必须回答的问题。
- 没有新增命令或技能，仍是 32 个命令、30 个技能。

从 v22 升级到 v23：新增的脚本随体系本体复制，安装或升级后自动生成或刷新本机清单。升级不改动项目已有的变更目录、state.yaml、config.yaml 和其他项目数据。


## system-v24 补充

- 终端接力器：`scripts/runner.py`（`validate-handoff` / `next-prompt` / `status` / `run`）。
- 审查与裁定角色配置：`/dev-agents` 与 `external_agents.py set-role`。
- 外部审查默认等待：单次 180 秒，总计 300 秒。
- 会话拆分配置：项目 `.dev/config.yaml` 的 `sessions` 段。


## 18. system-v25 的改动

- 新增技能与命令：`/dev-scaffold`、`/dev-issue`（可选）。现为 **35** 个命令文件、**32** 个技能。
- 新增 `scripts/guard.py` 与 `harness/hooks/guard/` 下各宿主薄适配；`scripts/tests/test_guard.py`。
- `scripts/install.py`：目标增加 `cursor`、`qoder-cn`；`--with-guards` / `--no-guards` / `--with-git-hooks`。
- 模板 `templates/dev/config.yaml` 增加可选注释段 `guard`、`issue_tracker`。
- `dev-explore` / `dev-init` / `dev-learn` / `dev-debug` / `dev-plan` / `dev-verify` / `dev-prototype` 及对应命令文件已同步更新。
- 升级：将本目录作为新的体系本体安装到项目（`--merge`）；不覆盖已有 `.dev/config.yaml` 与变更目录。需要护栏时看第 4.10 节。

从 v24 升级到 v25：新增文件随本体复制；修改过的技能/命令/安装脚本按第 3.6 节清单规则处理。不改动项目已有变更数据。


## 19. system-v26 的改动

- 新增技能与命令：`/dev-extract`、`/dev-packs`。现为 **37** 个命令文件、**34** 个技能。
- 新增 `scripts/packs.py`（随本体安装，shebang 自动加可执行权限）。
- 新增 `harness/cli-invoke.md`；`scripts/external_agents.py` 增加 `invoke` / `show-invoke`。
- `/dev-scaffold` 模板三层查找；`templates/dev/config.yaml` 可选 `packs:` 段。
- 对抗审计：`dev-review` 强制优先 `external_agents.py invoke`。

资产包常用命令：

~~~bash
python3 scripts/packs.py add [<git-url>]   # 不传地址时使用默认资产包仓库
python3 scripts/packs.py sync --tool claude --project /path/to/project
python3 scripts/packs.py init-pack ~/my-pack --name my-pack --from-user-templates
python3 scripts/external_agents.py invoke --role 红方 --prompt-file p.md --out o.md --dry-run
~~~

从 v25 升级到 v26：将本目录作为新本体安装（`--merge`）。不覆盖已有 `.dev/config.yaml` 与变更目录。

### 19.1 默认资产包仓库（system-v26 补充）

- `packs.py add` 不传地址时，使用默认资产包仓库 `git@192.168.131.1:develop/components/ai-tools/ai_template.git`（默认包名 `ai_template`）。
- 覆盖优先级：命令行显式传入的地址 > 环境变量 `DEV_PACKS_DEFAULT_URL` > `~/.dev-system/packs.yaml` 的 `default_repo` > 内置默认地址。
- 查看与修改：`python3 scripts/packs.py list`、`python3 scripts/packs.py set-default <url>`、`python3 scripts/packs.py set-default --clear`。
- `init-pack` / `bundle` 提示推送目标时，默认引用解析后的仓库地址作为示例。
