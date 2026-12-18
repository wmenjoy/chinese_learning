---
description: 从当前项目勾选并脱敏可复用资产，写入用户模板或打成可推送资产包
---
# /dev-extract

- 什么时候用：想从当前项目抽出脚手架/CI/约定/技能草稿，供本机或其它机器复用时
- 调用技能：dev-extract
- 触发方式：用户
- 参数：命令后面的文字是本次请求的内容。没有参数时按下文步骤处理。

本文件是命令入口。下面完整列出所调用技能的正文，因此加载本命令后不需要再去找技能文件。路径已写成安装后的实际位置，原文中相对本体系根目录（.dev/system/commands/ 的上一级）。

命令名 /dev-extract 只是体系内的标识；落地到具体工具时，按该工具的命令文件格式和写法改写，本文件不假定任何工具支持某种安装方式。

---

## 抽取可复用资产（模板 / 技能草稿）

### 目的
从**当前项目**只读扫描高复用、低耦合资产，经用户勾选与脱敏后，写入用户模板库，或打成标准资产包（可 `git push`，供其他机器 `/dev-packs add <git-url>`）。

### 步骤

#### 1. 只读扫描 → 清单
扫描并列出四类资产，**逐项**标出复用价值（高/中/低）与耦合度（高/中/低）：

| 类别 | 典型内容 |
|---|---|
| (a) 技术栈骨架 | 目录结构、构建/依赖清单、lint/测试配置 |
| (b) 通用工程约定 | 可脱离本业务复用的编码/目录/提交流程约定 |
| (c) 运维与 CI 模板 | Dockerfile、GitHub Actions / GitLab CI、Makefile |
| (d) 可复用工作流/技能草稿 | 非核心的自定义技能或提示词片段 |

输出表格：路径、类别、复用价值、耦合度、建议动作（纳入 scaffold / ops / knowledge / skill 草稿 / 跳过）。
**不得**在本步写入任何文件。

#### 2. 用户勾选确认
把清单交给用户勾选。**绝不擅自全抽。** 未勾选的项跳过。

#### 3. 脱敏与参数化
对勾选项自动剥离并替换：
- 项目名、公司名、内部域名 → `{{project_name}}` / `{{org_domain}}` 等
- 硬编码密钥、令牌、私钥、内网地址 → 删除或改为占位符，**禁止**写入模板库
- 业务表名、专用枚举 → `{{module_name}}` / `{{entity_name}}` 等

脱敏后请用户再确认一览；仍含疑似密钥则停止该项。

#### 4. 两种落盘出口（由用户选一种或两种都做）
命名、目录、元数据、本地工作仓、分支与提交规范统一见 `.dev/system/harness/pack-conventions.md`。

1. **写入本地模板库**（本机复用）
   - 骨架 → `~/.dev-system/templates/scaffold/<模板名>/`
   - 运维 → `~/.dev-system/templates/ops/<模板名>/`
   - 约定 → `~/.dev-system/templates/knowledge/<名>.md`
   - 模板名用短 kebab-case（如 `java-service`、`go-api`），不用真实业务项目名。
   - 脚手架和运维模板目录同时写入 `template.yaml`（`name`、`kind`、`stack`、`version`、`description`、`variables`、`updated_at`），`variables` 列出模板中的 `{{var}}` 占位符。
   - 同名模板已存在时先问用户是更新还是换名，不静默覆盖。
2. **增量发布到资产包仓库**（跨机器共享，日常默认）
   - 调用 `scripts/packs.py publish --from <模板目录> --kind scaffold|ops|knowledge|skill --name <名> [--commit]`，或 `publish --from-user-templates` 批量发布本地模板库。
   - `publish` 使用本地可写工作仓（默认 `~/.dev-system/pack-repos/ai_template/`）：不存在时从解析后的默认远端克隆（默认 `git@192.168.131.1:develop/components/ai-tools/ai_template.git`），已存在且有远端时先确认干净再 `git pull --ff-only`；已存在但没有 `origin` 时，**自动执行本地 `git remote add origin <默认远端>`**（不联网）并提示已关联；只有显式 `--local-only` 才保持纯本地；**绝不对已有仓执行 `git init`**，也不新建目录重新建仓。
   - 只增量写入本次模板并合并 `pack.yaml`，仓库中其他模板保持不变；同名模板默认拒绝覆盖，更新须用户同意后加 `--update`。
   - 提交按规范：有远端时切 `tpl/add-<name>` 或 `tpl/update-<name>`，提交信息如 `feat(template): add scaffold/java-service`。
   - **本地提交 ≠ 远端发布**：`--commit` 只提交到本地工作仓。
   - **绝不自动推送。** 展示 `git status` 与变更摘要，给出带真实远端地址的推送命令，用户确认后才推送（显式 `--push`）。汇报时不要说“未配置 remote”，也不要让用户手填 `<仓库地址>`；如果 `origin` 确实没有关联，先检查是否传了 `--local-only`。
   - 只有**全新空仓库首次建仓**时，才用 `scripts/packs.py init-pack <目录> --name <包名>` 并 `git init`。

#### 5. 汇报
列出：勾选结果、脱敏替换摘要、写入路径或资产包目录、本地提交（分支与提交号）、`origin` 关联的真实远端地址、是否已推送，以及建议的推送命令与 `/dev-packs add` 命令。

### 约束
- 只读扫描；写入仅发生在用户确认之后。
- 不抽取含真实密钥的文件；不覆盖用户未同意的目标路径。
- 不把核心 `dev-*` 技能打进资产包。
- 发布到资产包仓库时不要求用户为每个模板新建目录或 `git init`。
- 通用约束：不擅自扩大范围；展示前遮盖敏感信息。

### 结束后的下一步
- 本机立刻复用：`/dev-scaffold`（三层模板查找会看到用户级模板）。
- 分享给团队：推送资产包仓库后告知对方 `/dev-packs add <git-url>`。
