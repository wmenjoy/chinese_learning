# .dev/ 目录说明

本目录存放本项目的开发体系文件。所有路径相对于仓库根目录；多仓库时相对于规划仓根目录。

| 要找的东西 | 看哪里 |
|---|---|
| 一次变更 | .dev/changes/<YYYY-MM-DD>-<变更名>/（创建日期加变更名）；以前的 .dev/changes/<变更名>/ 仍然有效 |
| 变更的状态（级别、阶段、确认、阻塞、下一步） | 该目录的 state.yaml |
| 变更元数据：优先级、创建人、负责人、创建和完成日期、提交、PR（可选） | 该目录 state.yaml 的 priority、creator、assignee、created、completed、commit、pr |
| 父子变更关系 | 父变更 state.yaml 的 children，子变更 state.yaml 的 parent |
| 只读管理页面（可选，用户要求查看时手动运行 dashboard.py 启动本机只读服务，地址由脚本打印） | 不落盘，每次打开重新读取 .dev/；用 --static 导出时写到 .dev/.runtime/dashboard.html，是生成当时的快照，不是项目资产 |
| 当前变更记录（多个进行中的变更时用来判断当前变更） | .dev/.runtime/current-change，或会话级 .dev/.runtime/sessions/<会话键>；项目本地运行状态 |
| 规格元数据（skip_specs、retire_capabilities） | 该目录的 change.yaml |
| 提案：为什么做、改什么 | 该目录的 proposal.md |
| 设计：怎么做 | 该目录的 design.md |
| 计划 | 该目录的 tasks.md |
| 一个任务 | tasks.md 中编号为 X.Y 的复选框 |
| 知识转储：对话中尚未落到文件的目标、决定、未决问题、停下的位置和下一步（dev-dump 写入） | 该目录的 context.md；没有对应变更时在 .dev/journal/ 下 |
| 压缩前自动快照：压缩前钩子对当前会话的只读提取，未经整理，不替代 context.md | 该目录的 context-auto.md；没有进行中的变更时在 .dev/journal/ 下，有多个进行中的变更时，当前变更记录指出其中一个就写在该变更目录，否则在 .dev/journal/context-auto.md |
| 接续过的 agent 会话（可选） | 该目录 state.yaml 的 sessions 字段 |
| 任务进度 | tasks.md 的复选框；完成证据记在 progress.md；state.yaml 的任务计数只作缓存 |
| 增量规格 | 该目录的 specs/<能力>/spec.md |
| 调研、验证报告、审查报告 | 该目录的 research/、verification.md、review.md（代码审查）；规划阶段审查报告为 review-requirements.md、review-design.md、review-plan.md；两个或三个审查者时另有 review-design-architect.md、review-design-gaps.md、review-plan-architect.md、review-plan-gaps.md 等 |
| 经验候选、多个代理的交接文件 | 该目录 progress.md 的“经验候选”小节；handoff/ |
| 已归档变更 | .dev/changes/archive/<YYYY-MM-DD>-<变更名>/（目录名已带日期时保持原名，不再加日期） |
| 系统当前行为（行为规格） | .dev/specs/<能力>/spec.md |
| 工程约定：语言规范、中间件规范、编码约定、接口约定、坑 | .dev/knowledge/<包>/<层>/，入口是 index.md |
| 做某事前要考虑什么 | .dev/knowledge/guides/index.md |
| 证据不足、待确认的经验 | .dev/knowledge/open-questions.md |
| 已决定不做的需求 | .dev/knowledge/out-of-scope/ |
| 术语 | .dev/glossary/GLOSSARY.md（多个上下文时见 GLOSSARY-MAP.md） |
| 架构决定 | .dev/decisions/NNNN-<短名>.md |
| 会话过程 | .dev/journal/<开发者>/ |
| 项目背景、对各文件的规则、包和仓库清单 | .dev/config.yaml |
| 从其他工具导入的文件的来源和导入时校验值（导入过才有） | .dev/imports.yaml，再次导入时读取 |
| wiki（可选） | .dev/wiki/，只做入口和解释 |

## 何时必读
- 开始会话：guides/index.md，以及进行中变更的 tasks.md 和 state.yaml。
- 写代码前：改动涉及的包和层的 knowledge index.md，以及它指向的具体约定文件；相关能力的行为规格。
- 审查时：上述约定，项目约定优先于通用建议。
- 分流新需求时：术语表、相关架构决定、out-of-scope 记录。

## 权威位置
同一种含义只有一个权威位置：系统行为以 .dev/specs/ 为准，工程约定以 .dev/knowledge/ 为准。wiki 和其他地方只写引用。
