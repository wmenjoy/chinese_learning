---
change: <变更目录名或变更名>
stage: <after-clarify | after-plan | manager-rotation>
from: <澄清会话 | 管理会话>
to: 管理会话
written_at: <YYYY-MM-DD HH:MM 北京时间>
---

# 交接包：交给管理会话

本文只作导航与核实清单。规格、设计、计划、确认记录以变更目录中的权威文件为准，这里不复制全文。

- `after-clarify`：澄清确认后的默认交接（中等、复杂级；用户明确拒绝时不写）。接手方从规格与设计开始管理。
- `after-plan`：计划确认后的可选交接（上下文已长、sessions.split 为 always 或用户要求时）。接手方从实现调度开始管理。
- `manager-rotation`：管理会话上下文变长时，在安全边界轮换给新的管理会话。

## 必读（按顺序）
1. `state.yaml`
2. `proposal.md`（澄清阶段写的是草稿或澄清记录）
3. `specs/`（如有）
4. `design.md`（如有）
5. `tasks.md`（如有；after-clarify 时通常还没有）
6. `progress.md`
7. `context.md`（对话里才有的工作记忆落点：明确不做的事、试过失败或被否决的方案及原因、用户口头偏好；交接前必须用 dev-dump 更新，没有可写「无额外」但仍应有文件）

## 已完成的里程碑
- stage 对应的完成点：
  - after-clarify：用户已确认需求与理解一致，清楚程度门槛已满足
  - after-plan：用户已确认设计与计划
  - manager-rotation：已完成到哪个阶段、哪些任务（按 tasks.md 与 progress.md）
- 确认记录：见 `state.yaml` 的 approvals

## 已确认的决定
- 需求确认：见 `state.yaml` 的 approvals
- 设计与计划确认（如已确认）：见 `state.yaml` 的 approvals

## 当前状态（交接前已核实）
- phase / next：以 `state.yaml` 为准
- 分支与工作区：以 `state.yaml` 的 workspace 为准
- 任务进度：以 `tasks.md` 为准
- 执行方式：引用 `state.yaml` 的 execution（如有）与项目 `.dev/config.yaml` 的 execution.default

## 在途工作
- 已派出、尚未收回汇报的子代理：（无则写「无」）
- 未合入的任务分支与 worktree：（无则写「无」）
- 待处理的汇报 / 审查报告：（无则写「无」）
- 合并状态：（无则写「无」）

## 交接时 git 快照
可用 `python3 <体系>/scripts/runner.py git-snapshot --project <项目根>` 生成后粘贴：
- branch:
- head:
- dirty:
- worktrees:
  - （无额外 worktree）

## 未决与约束
- 待用户决定的事：
- 用户说过的约束：（权威细节见 `context.md`）
- 明确不做的事：（权威细节见 `context.md`）

## 经验候选
- 该变更 progress.md「经验候选」小节中尚未处理的候选（直接引用，不复制；没有就不写）

## 下一步
- 接手后第一件要做或要分派的事：
  - after-clarify：起草规格与设计，中等、复杂级默认分派给 dev-planner 子代理
  - after-plan：按 tasks.md 分派第一批实现任务给 dev-implementer 子代理
  - manager-rotation：下一批要分派或核对的任务

## 启动语（半自动降级时给用户）
新开一个会话，输入：继续 <变更名> 的管理
