# 上下文清单：.dev/changes/<变更名>/context/<角色>.md

用途：规划阶段为之后的执行者列出它需要读取的文件。分派时把这份清单的路径交给执行者，执行者按清单读取，不需要整个会话历史。每个角色一份：implementer、reviewer、verifier。

| 文件 | 为什么需要 |
|---|---|
| .dev/changes/<变更名>/proposal.md | 目标和范围 |
| .dev/changes/<变更名>/specs/<能力>/spec.md | 验收依据 |
| .dev/changes/<变更名>/design.md | 技术决定（如有） |
| .dev/changes/<变更名>/tasks.md 中的任务 <编号> | 本任务的要求 |
| .dev/knowledge/<包>/<层>/<约定>.md | 本任务涉及的项目约定 |
| .dev/changes/<变更名>/research/<笔记>.md | 相关调研（如有） |

规则：
- 只列与本任务有关的文件，不把整个经验库列进去。
- 清单不代替任务本身；任务要求以 tasks.md 和规格为准。
