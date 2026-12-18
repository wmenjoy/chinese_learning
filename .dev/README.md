# .dev/ 目录说明

本目录存放本项目的开发体系文件。所有路径相对于仓库根目录。

| 要找的东西 | 看哪里 |
|---|---|
| 一次变更 | .dev/changes/\<YYYY-MM-DD\>-\<变更名\>/；以前的不带日期目录仍然有效 |
| 变更状态 | 该目录的 state.yaml |
| 当前变更记录 | .dev/.runtime/current-change（运行时，勿提交） |
| 提案 / 设计 / 计划 | proposal.md、design.md、tasks.md |
| 增量规格 | 该目录的 specs/\<能力\>/spec.md |
| 已归档变更 | .dev/changes/archive/ |
| 系统当前行为（行为规格） | .dev/specs/\<能力\>/spec.md |
| 工程约定 | .dev/knowledge/\<包\>/\<层\>/，入口是 index.md |
| 做某事前要考虑什么 | .dev/knowledge/guides/index.md |
| 证据不足、待确认 | .dev/knowledge/open-questions.md |
| 已决定不做 | .dev/knowledge/out-of-scope/ |
| 术语 | .dev/glossary/GLOSSARY.md |
| 架构决定 | .dev/decisions/ |
| 会话过程 | .dev/journal/ |
| 项目背景与清单 | .dev/config.yaml |
| 开发体系本体（技能/规则/安装） | .dev/system/（system-v31） |

## 何时必读

- 开始会话：guides/index.md，以及进行中变更的 tasks.md 和 state.yaml。
- 写代码前：改动涉及的 knowledge index，以及相关能力的行为规格。
- 审查时：上述约定，项目约定优先于通用建议。
- 分流新需求时：术语表、相关架构决定、out-of-scope。

## 权威位置

同一种含义只有一个权威位置：系统行为以 .dev/specs/ 为准，工程约定以 .dev/knowledge/ 为准。

## 产品规划引用（Project 外文档）

本仓实现以仓库内 `.dev/` 为准。跨会话产品策略与执行计划目前在 Cursor Project 库：

- 策略：`/cursor/stores/self/docs/optimization-strategy.md`
- 计划：`/cursor/stores/self/plans/optimization-strategy.plan.md`
- Harness 接入：`/cursor/stores/self/docs/system-skills-harness.md`

落仓内规格时，从上述文档摘入 `.dev/specs/` / 变更提案，避免两处权威正文。
