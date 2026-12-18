# 模板、资产包仓库、分支与提交规范（system-v27）

本规范统一约定：本地模板库、本地可写工作仓、远程资产包仓库，以及发布时的分支和提交写法。\`/dev-extract\`、\`/dev-packs\`、\`/dev-scaffold\` 和 \`scripts/packs.py\` 都按本文件执行。

## 1. 模板规范

### 1.1 命名
- 模板名使用短 kebab-case：\`^[a-z0-9][a-z0-9-]*$\`，例如 \`java-service\`、\`go-api\`、\`k8s-deploy\`。
- 禁止空格、中文路径、下划线、大写字母。
- 禁止用真实业务项目名、公司名或客户名命名。
- 技能名同样遵守 kebab-case；核心 \`dev-*\` 技能不得放进资产包。

### 1.2 目录分类
| 类别 | 本地模板库 | 资产包仓库内 |
|---|---|---|
| 脚手架模板 | \`~/.dev-system/templates/scaffold/<模板名>/\` | \`.dev/system/templates/scaffold/<模板名>/\` |
| 运维模板 | \`~/.dev-system/templates/ops/<模板名>/\` | \`.dev/system/templates/ops/<模板名>/\` |
| 知识约定 | \`~/.dev-system/templates/knowledge/<名>.md\` | \`knowledge/<名>.md\` |
| 技能 | — | \`.dev/system/skills/<技能名>/SKILL.md\` |

### 1.3 最小元数据 template.yaml
本地 \`~/.dev-system/templates/<kind>/<name>/template.yaml\` 与仓库内 \`.dev/system/templates/<kind>/<name>/template.yaml\` 使用同一格式：

\`\`\`yaml
name: "java-service"
kind: "scaffold"          # scaffold | ops
stack: "java"
version: "0.1.0"
description: "Java 服务最小骨架"
variables:
  - name: "project_name"
    description: "项目名"
    default: ""
    required: true
updated_at: "2026-12-17"
\`\`\`

- \`packs.py publish\` 在目标模板缺少 \`template.yaml\` 时自动生成，并扫描文件中的 \`{{var}}\` 占位符填入 \`variables\`。
- \`/dev-scaffold\` 渲染模板时优先读取 \`template.yaml\` 的变量清单与默认值。

### 1.4 脱敏红线
- 占位符统一写成 \`{{var_name}}\`。
- 禁止硬编码密钥、令牌、私钥、密码。
- 禁止写入内网 IP、内部域名。
- 禁止写入业务专有表名、枚举；改为 \`{{entity_name}}\` 等占位符。
- \`publish\` 发现疑似敏感内容时给出警告，不替用户决定是否继续。

## 2. 仓库规范

| 角色 | 位置 | 说明 |
|---|---|---|
| 只读消费副本 | \`~/.dev-system/packs/<包名>/\` | 由 \`packs.py add/update\` 管理，供 \`/dev-scaffold\` 读取；不要在这里改模板 |
| 本地可写工作仓（发布用） | 默认 \`~/.dev-system/pack-repos/<包名>/\`，如 \`~/.dev-system/pack-repos/ai_template/\` | \`packs.py publish\` 在这里增量写入、提交 |
| 远程资产包仓库 | 默认 \`git@192.168.131.1:develop/components/ai-tools/ai_template.git\` | 团队共享；由 \`add\` 拉取，由用户确认后推送 |

本地工作仓路径优先级：**\`--repo\` 参数 > 环境变量 \`DEV_PACKS_LOCAL_REPO\` > \`~/.dev-system/packs.yaml\` 的 \`local_repo\` > 默认路径**。用 \`packs.py set-local-repo [<path>] [--clear]\` 设置、查看、清除；\`packs.py list\` 同时显示默认远端仓和默认本地工作仓。

### 2.1 三种场景
- **场景 A（已有远端仓，日常默认）**：检查本地工作仓；不存在则 \`git clone <remote>\`；已存在则先确认工作区干净，再 \`git pull --ff-only\`。然后增量写入目标模板并合并 \`pack.yaml\`。**绝不执行 \`git init\`。**
- **远端地址解析**：\`publish\` 始终通过 \`resolve_default_url\` 解析默认远端：\`--remote\` 参数 > 环境变量 \`DEV_PACKS_DEFAULT_URL\` > \`~/.dev-system/packs.yaml\` 的 \`default_repo\` > 内置默认 \`git@192.168.131.1:develop/components/ai-tools/ai_template.git\`。所有提示中的克隆、关联、推送命令都输出解析后的真实地址，不输出占位符。
- **已有本地仓但没有 \`origin\`**：未传 \`--local-only\` 时，自动执行本地 \`git remote add origin <解析后的默认远端>\`，并提示“已自动关联默认远端 origin: <地址>”。这只是本地 git config，不联网、不 \`pull\`、不推送。
- **场景 B（纯本地仓，显式 \`--local-only\`）**：只有显式传 \`--local-only\` 时才保持无 \`origin\`，直接增量写入、合并 \`pack.yaml\`，并在本地当前分支提交；提示以后共享时的命令会带上解析后的默认远端地址。\`--local-only\` 与 \`--push\` 不能同时使用，且要求本地工作仓已存在。
- **场景 C（全新空仓首次建仓）**：只有这种情况才使用 \`packs.py init-pack\`（或 \`bundle\`）并 \`git init\`。

\`publish\` 遇到已存在但不是 git 仓库的目录时停止，不会初始化它。

### 2.2 同名冲突保护
目标仓库已有同名模板时，默认拒绝覆盖并返回非零退出码。更新必须显式加 \`--update\`，否则换一个名字。

### 2.3 pack.yaml 增量合并
发布时保留原有 \`name\`、\`version\`、\`description\` 和所有已有 \`skills\`、\`templates\`、\`knowledge\`、\`recommended_stacks\`，只去重追加本次条目。仓库里其他已有模板不动。

## 3. 分支与提交规范

### 3.1 分支
- 有远端时，\`--commit\` 默认切到特性分支：新增用 \`tpl/add-<name>\`，更新用 \`tpl/update-<name>\`，便于走 MR/PR。
- 显式传 \`--local-only\` 或 \`--direct\` 时，直接提交到当前分支。自动关联了默认远端的工作仓按“有远端”处理，切特性分支。
- \`--branch <分支名>\` 指定自定义分支。

### 3.2 Commit Message（Conventional Commits）
| 操作 | 提交信息 |
|---|---|
| 新增模板 | \`feat(template): add <kind>/<name>\` |
| 更新模板 | \`feat(template): update <kind>/<name>\` |
| 新增 / 更新技能 | \`feat(skill): add <name>\` / \`feat(skill): update <name>\` |
| 新增 / 更新知识 | \`docs(knowledge): add <name>\` / \`docs(knowledge): update <name>\` |
| 首次建仓 | \`chore(pack): init <pack_name> pack\` |

一次发布多个资产时，标题写 \`feat(template): publish <N> assets\`，正文逐条列出上面的规范信息。

### 3.3 推送确认铁律
- 默认只写文件，或本地提交，然后输出 \`git status\` 与变更摘要。
- **绝不自动 \`git push\`。**
- 脚本给出建议的推送命令（含真实远端地址）；只有用户确认并显式传 \`--push\`（且同时传 \`--commit\`）时才推送。
- **本地提交 ≠ 远端发布**：\`--commit\` 只把改动提交到本地工作仓；关联 \`origin\` 也只是本地配置。远端仓库只有在推送之后才会有这次提交。

## 4. 常用命令

\`\`\`bash
# 发布一个模板到默认本地工作仓（不存在时从默认远端克隆）
python3 scripts/packs.py publish --from ~/.dev-system/templates/scaffold/java-service --kind scaffold --name java-service --commit

# 更新同名模板
python3 scripts/packs.py publish --from ./out/java-service --kind scaffold --name java-service --update --commit

# 批量发布用户模板库
python3 scripts/packs.py publish --from-user-templates --commit

# 只看计划
python3 scripts/packs.py publish --from ./out/go-api --kind scaffold --dry-run

# 本地工作仓
python3 scripts/packs.py set-local-repo ~/.dev-system/pack-repos/ai_template
python3 scripts/packs.py list
\`\`\`
