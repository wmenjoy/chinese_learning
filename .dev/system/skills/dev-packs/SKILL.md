---
name: dev-packs
description: 按 git 约定安装、更新、同步或打包外部技能与模板资产包
---
# 资产包：技能 + 模板统一管理

## 目的
用**一条命令 / 一个技能**管理外部技能包与可共享模板：指定 git 地址即可按约定下载、更新、同步；用户模板可打包再推送，形成闭环。

## 脚本入口
项目级：`.dev/system/scripts/packs.py`；用户级：`~/.dev-system/scripts/packs.py`；体系目录：`scripts/packs.py`。

```bash
python3 scripts/packs.py add [<git-url-or-local-path>] [--name] [--ref] [--include a,b] [--scope user|project] [--dry-run]
python3 scripts/packs.py list
python3 scripts/packs.py update [name]
python3 scripts/packs.py sync [--tool claude,cursor] [--project .] [--copy] [--dry-run]
python3 scripts/packs.py remove <name>
python3 scripts/packs.py init-pack <目录> --name <包名> [--from-user-templates] [--skills-dir <目录>]
python3 scripts/packs.py bundle <目录> --name <包名> [--from-user-templates]   # init-pack 别名；同样仅用于全新空仓首次建仓
python3 scripts/packs.py publish --from <源> --kind scaffold|ops|knowledge|skill [--name <名>] [--repo <本地仓>] [--remote <git-url>] [--update] [--branch <分支>] [--direct] [--commit] [--push] [--local-only] [--dry-run]
python3 scripts/packs.py publish --from-user-templates [--kind ...] [--name ...] [--commit]
python3 scripts/packs.py set-local-repo [<path>] [--clear]
```

对话中调用 `/dev-packs`，用平常话说明要 add / list / update / sync / remove / 打包即可。

## 资产包约定
### 有 pack.yaml（推荐）
- 字段：`name`、`version`、`description`、`skills`、`templates`、`knowledge`、`recommended_stacks`
- 目录：`.dev/system/skills/<技能名>/SKILL.md`、`.dev/system/templates/scaffold/<栈>/`、`.dev/system/templates/ops/<名>/`、`knowledge/`

### 无 pack.yaml（社区仓库）
自动发现 `.dev/system/skills/*/SKILL.md` 或顶层 `*/SKILL.md`；有 `.dev/system/templates/` 则一并收录。

## 注册表与安装位置
- 注册表：`~/.dev-system/packs.yaml`
- 包目录：`~/.dev-system/packs/<name>/`
- 模板索引：`~/.dev-system/templates/packs/<name>/...`（由 `sync` 维护，供 `/dev-scaffold` 第三层查找）
- 项目可选：`.dev/config.yaml` 增加 `packs:` 段声明依赖的包名（文档约定；安装仍由本机 `packs.py add` 完成）

## 发布：publish 与本地工作仓（system-v27）
完整规范见 `.dev/system/harness/pack-conventions.md`。

- **init-pack / bundle 仅用于全新空仓库首次建仓。** 向已有资产包仓库增量追加或更新模板，一律用 `publish`。
- 两类本地目录要分清：
  - 只读消费副本 `~/.dev-system/packs/<包名>/`：由 `add/update` 管理，供 `/dev-scaffold` 读取。
  - 本地可写工作仓 `~/.dev-system/pack-repos/<包名>/`（默认 `ai_template`）：`publish` 在这里写入和提交。优先级：`--repo` > `DEV_PACKS_LOCAL_REPO` > `packs.yaml` 的 `local_repo` > 默认路径。
- 场景：
  - 已有远端仓（日常默认）：工作仓不存在则克隆，存在则干净时 `git pull --ff-only`，脏则停止；绝不 `git init`。
  - 工作仓已存在但没有 `origin`：未传 `--local-only` 时，自动执行本地 `git remote add origin <解析后的默认远端>`（不联网、不 pull、不推送），提示“已自动关联默认远端 origin: <地址>”。
  - 纯本地（显式 `--local-only`）：保持无 `origin`，直接增量写入并在本地当前分支提交；之后共享的提示命令带解析后的默认远端地址。
  - 全新空仓：才用 `init-pack` + `git init`。
- 同名模板默认拒绝覆盖；更新需 `--update`。
- `pack.yaml` 增量合并，保留已有条目与字段，仓库中其他模板不动。
- 分支：有远端时默认 `tpl/add-<name>` / `tpl/update-<name>`；无远端或 `--direct` 时提交当前分支；`--branch` 自定义。
- 提交信息：`feat(template): add|update <kind>/<name>`、`feat(skill): add|update <name>`、`docs(knowledge): add|update <name>`。
- **本地提交 ≠ 远端发布**：`--commit` 只提交到本地工作仓，关联 `origin` 也只是本地配置。
- **默认不推送。** 输出 `git status`、变更摘要和建议的推送命令（含真实远端地址，不用 `<仓库地址>` 占位符）；只有用户确认并显式 `--push`（配合 `--commit`）才推送。
- 先用 `--dry-run` 看计划：不改文件、不联网。

## 硬规则：核心冲突保护
**禁止覆盖任何核心 `dev-*` 技能。** `add` / `update` / `sync` / `init-pack` 遇到同名 `dev-*` 一律跳过并告警。

## 闭环怎么走
1. 在项目 A：`/dev-extract` 勾选 → 写入用户模板，再用 `packs.py publish` 增量发布到资产包工作仓（全新空仓才用 `init-pack`）  
2. `git push` 资产包仓库  
3. 在机器 B：`/dev-packs add <git-url>` → `packs.py sync --tool <宿主>`  
4. `/dev-scaffold` 选栈时看到「资产包模板」来源  

## 精选外部技能包推荐与按需启用原则
**绝不默认全装。** 只在用户要求或探测到匹配技术栈时提示：

| 场景 | 建议 |
|---|---|
| 前端 React/Next | 按需添加社区 React/测试相关技能包（若有团队维护的 git 地址） |
| Python 数据/API | 按需添加 lint/pytest 工作流类技能包 |
| 通用 git/PR | 仅在团队统一约定后添加，避免与核心 `dev-finish` 抢流程 |
| 未知来源大包 | 先 `--dry-run`，再 `--include` 白名单 |

`/dev-init` 或 `/dev-scaffold` 探测到技术栈后，可**一行提示**：“若需共享模板/外部技能，可用 `/dev-packs add <git-url>`”，不自动安装。

## 步骤（对话）
1. 确认用户意图：add / list / update / sync / remove / 发布（publish）/ 首次建仓（init-pack）。  
2. add：核对 url、是否 `--ref`、是否白名单；执行脚本；转述跳过的核心技能。  
3. sync：确认宿主与项目/用户级；执行后列出链接结果。  
4. 打包：确认目标目录与是否 `--from-user-templates`；完成后给出 push 与对端 add 命令。

## 约束
- 不写凭据进 packs.yaml 或 pack.yaml。  
- 不覆盖核心 `dev-*`。  
- 通用约束适用。

## 默认资产包仓库（system-v26 补充）
- `packs.py add` 的地址**可以省略**。不传地址时使用默认资产包仓库 `git@192.168.131.1:develop/components/ai-tools/ai_template.git`（默认包名 `ai_template`）。
- 覆盖优先级：**命令行显式传入的地址** > 环境变量 `DEV_PACKS_DEFAULT_URL` > `~/.dev-system/packs.yaml` 的 `default_repo` > 内置默认地址。
- 查看当前默认：`packs.py list` 或 `packs.py set-default`；修改：`packs.py set-default <url>`；恢复内置默认：`packs.py set-default --clear`。
- `init-pack` / `bundle` 完成后，提示的推送目标示例会引用解析后的默认仓库地址。
- 默认仓库是否可达取决于网络与权限；脚本不会在 dry-run 时连接远端。
