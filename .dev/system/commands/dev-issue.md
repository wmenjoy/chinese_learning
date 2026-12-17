---
description: 从本地自建 GitLab 等领取并处理一个工单（可选，非日常主线）
---
# /dev-issue

- 什么时候用：从本地自建 GitLab 等领取并处理一个工单（可选，非日常主线）
- 调用技能：dev-issue
- 触发方式：用户
- 参数：命令后面的文字是本次请求的内容，例如变更名、问题描述或依赖名。没有参数时按下文步骤处理。

本文件是命令入口。下面完整列出所调用技能的正文，因此加载本命令后不需要再去找技能文件。路径已写成安装后的实际位置，原文中相对本体系根目录（.dev/system/commands/ 的上一级）。

命令名 /dev-issue 只是体系内的标识；落地到具体工具时，按该工具的命令文件格式和写法改写，本文件不假定任何工具支持某种安装方式。

---

## 处理自建 GitLab Issue（可选，非日常主线）

每次执行只处理 **1 个** 工作项。本技能不进入日常主线路由；由用户显式调用 `/dev-issue`。

### 连接与凭证（严禁写死）
- 实例 URL 与 Token **绝不**写入技能正文、仓库文件或对话可提交内容。
- 默认走 **GitLab MCP**（宿主 MCP 配置 / 环境变量）：
  - 官方服务器（GitLab 18.6+）：`https://<实例>/api/v4/mcp`（OAuth `mcp` 范围或细粒度 PAT）
  - 社区 `zereight/gitlab-mcp`：`GITLAB_API_URL=https://<实例>/api/v4` + `GITLAB_PERSONAL_ACCESS_TOKEN`（可用普通 PAT）
- 可选兜底：`glab`（`GITLAB_HOST=<主机名>` + `glab auth login`）
- 项目偏好仅写在 `.dev/config.yaml` 可选段 `issue_tracker`（无密钥）：

```yaml
## issue_tracker:
##   provider: gitlab
##   mcp_server_name: gitlab   # 宿主 MCP 配置中的服务器名
##   label_prefix: qoder       # 或 dev；标签形如 <prefix>:todo
##   fallback: glab            # glab | none
```

### 标签状态机
工作项与 MR 共用（`todo` 只打在工作项上）。前缀取 `issue_tracker.label_prefix`，默认 `qoder` 以兼容既有仓库，可改为 `dev`。

| 标签 | 含义 |
|------|------|
| `<p>:todo` | 待领取 |
| `<p>:doing` | 已领取，处理中 |
| `<p>:review` | MR 已开，等待审查 |
| `<p>:rework` | 需返工 |
| `<p>:blocked` | 需求不清或需人工 |
| `<p>:manual` | 禁止自动处理 |
| `<p>:approved` | 人工通过，等待合并 |

流转：`todo → doing → review`；`review → rework → doing → review`；`doing → blocked`；**绝不自动合并**（`approved` 与合并只由人工完成）。

### 第零步：前置自检（失败则结束，不领取）
1. 生成本轮 `run_id`（建议 `issue-<yyyyMMddHHmmss>`）。
2. 读取 `.dev/config.yaml` 的 `issue_tracker`（可缺省）。
3. 检查 GitLab MCP 是否已配置且能做一次**只读**探测（如列项目或读当前 project）。失败则**停下**，输出配置引导：
   - 说明官方 MCP 与社区 MCP 的适用条件
   - 如何在宿主里配置服务器名、URL、Token（Token 放环境变量或 0600 本机文件）
   - 可选：`glab` 安装与 `GITLAB_HOST` + `glab auth login`
4. 定位 `repo_dir`（启动目录或其唯一 git 子目录）；多候选则结束。
5. `git status --porcelain` 必须为空；`origin` 与默认分支可 fetch。
6. 禁止自动处理已带 `<p>:doing|review|blocked|manual|approved` 的项。

### 第一步：领取
1. 列出 `opened` 且标签为 `<p>:todo` 或 `<p>:rework` 的项；按优先级与更新时间选 1 个。
2. 领取前二次确认标签仍可领；改为 `<p>:doing`；评论 `<run_id> claimed`。
3. 读回确认；失败则结束。

### 第二步：理解与分流
- 需求不清 → 评论缺失信息，`doing → blocked`，结束。
- 已有他人 MR 且非返工 → 评论链接，`doing → review`，结束。
- 返工：以 MR 评审意见为输入，评论本轮处理清单。
- 需要本体系澄清/规格时：创建或关联 `.dev/changes/<日期>-<名>/`，走 `dev-clarify` / `dev-spec` / `dev-implement` / `dev-verify` / `dev-review`，**不另建** Qoder 式 `changes/` 目录。

### 第三步：实现
在 `repo_dir` 同步默认分支；分支名 `feature/issue-<iid>`（远端已有则复用）。最小改动；跑相关 lint/测试。

### 第四步：提交与 MR
推送后：已有同分支 MR 则复用，否则创建。描述含关闭关键字、变更说明、验证结果。工作项与 MR 标签改为 `<p>:review`。**不要**合并、不要关闭工作项（除非平台在合并后自动关闭）。

### 失败恢复
任何提前结束都输出原因，并在工作项评论写明 `run_id`、阶段、原因、是否已产生分支/MR。临时失败可 `doing → todo`；需求不清 `doing → blocked`。

### 约束
- 绝不自动合并；禁止强推、删远端分支、跳过 git hooks（除非工作项写明且用户确认）。
- 不在技能内写死 URL/Token。
- 通用约束：遮盖密钥；不扩大范围。

### 完成后
汇报 Issue、分支、MR 链接、标签、验证结果、下一步（等人审）。
